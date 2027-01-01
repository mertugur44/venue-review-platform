import logging
import os
from collections import deque
from collections.abc import Callable
from functools import lru_cache
from hashlib import sha256
from ipaddress import IPv6Address, ip_address, ip_network
from threading import Lock
from time import monotonic

from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry
from starlette.exceptions import HTTPException
from starlette.requests import Request

from app.runtime import production_mode


logger = logging.getLogger(__name__)
DEFAULT_CLIENT_REQUESTS = 10
DEFAULT_CLIENT_WINDOW = 60
DEFAULT_GLOBAL_REQUESTS = 1_000
DEFAULT_GLOBAL_WINDOW = 24 * 60 * 60
REDIS_KEY_PREFIX = "tadimetre:{assistant-chat}:v1"
REDIS_CONNECT_TIMEOUT_SECONDS = 1.5
REDIS_SOCKET_TIMEOUT_SECONDS = 1.5
REDIS_HEALTH_CHECK_INTERVAL = 30
REDIS_RETRY_AFTER = 5
rate_lock = Lock()
client_requests: dict[str, deque[float]] = {}
global_requests: deque[float] = deque()
next_redis_warning = 0.0

# Check both limits before incrementing either. Windows start with the first accepted request.
CONSUME = """
local retry_ms = 0
for i = 1, 2 do
    local count = tonumber(redis.call('GET', KEYS[i]) or '0')
    if count >= tonumber(ARGV[i]) then
        retry_ms = math.max(retry_ms, redis.call('PTTL', KEYS[i]), 1)
    end
end
if retry_ms > 0 then
    return math.ceil(retry_ms / 1000)
end
for i = 1, 2 do
    if redis.call('INCR', KEYS[i]) == 1 then
        redis.call('EXPIRE', KEYS[i], ARGV[i + 2])
    end
end
return 0
"""


def _build_redis_client(url: str, *, connect_timeout: float, socket_timeout: float) -> Redis:
    # Automatic retries are intentionally disabled because CONSUME is a mutating Lua EVAL;
    # replaying after a lost response would double-charge client and global rate counters.
    return Redis.from_url(
        url,
        socket_connect_timeout=connect_timeout,
        socket_timeout=socket_timeout,
        retry=Retry(NoBackoff(), 0),
        health_check_interval=REDIS_HEALTH_CHECK_INTERVAL,
        max_connections=32,
    )


@lru_cache(maxsize=1)
def redis_client(url: str) -> Redis:
    return _build_redis_client(
        url,
        connect_timeout=REDIS_CONNECT_TIMEOUT_SECONDS,
        socket_timeout=REDIS_SOCKET_TIMEOUT_SECONDS,
    )


def _positive_int(name: str, default: int, maximum: int) -> int:
    digits = os.getenv(name, "").strip().lstrip("0")
    if len(digits) <= len(str(maximum)) and digits.isascii() and digits.isdecimal():
        value = int(digits)
        if value <= maximum:
            return value
    return default


def _client_key(request: Request) -> str:
    # Uvicorn resolves forwarded addresses only for configured trusted peers.
    try:
        address = ip_address(request.client.host) if request.client else None
    except ValueError:
        return "unknown"
    if isinstance(address, IPv6Address):
        if address.scope_id is not None:
            return "unknown"
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ip_network((address, 64), strict=False))
    return str(address) if address is not None else "unknown"


def _trim(bucket: deque[float], now: float, window: int) -> None:
    while bucket and now - bucket[0] >= window:
        bucket.popleft()


def _memory_retry_after(
    key: str, client_limit: int, client_window: int, global_limit: int, global_window: int,
) -> int:
    now = monotonic()
    with rate_lock:
        bucket = client_requests.get(key)
        if bucket is not None:
            _trim(bucket, now, client_window)
        _trim(global_requests, now, global_window)

        retry_after = 0
        if bucket and len(bucket) >= client_limit:
            retry_after = int(client_window - (now - bucket[0])) + 1
        if len(global_requests) >= global_limit:
            retry_after = max(retry_after, int(global_window - (now - global_requests[0])) + 1)
        if retry_after:
            return retry_after

        if bucket is None:
            bucket = client_requests[key] = deque()
        bucket.append(now)
        global_requests.append(now)

        if len(client_requests) > 4096:
            for stale_key, stale_bucket in list(client_requests.items()):
                _trim(stale_bucket, now, client_window)
                if not stale_bucket:
                    del client_requests[stale_key]
    return 0


def _redis_warning(error: Exception, elapsed_ms: float) -> None:
    global next_redis_warning
    with rate_lock:
        now = monotonic()
        if now < next_redis_warning:
            return
        next_redis_warning = now + 60
    logger.warning("Assistant Redis rate limiter unavailable kind=%s ms=%.1f", type(error).__name__, elapsed_ms)


def enforce_rate_limit(
    request: Request,
    *,
    deadline: float | None = None,
    clock: Callable[[], float] = monotonic,
) -> None:
    if deadline is not None and deadline - clock() <= 0:
        raise TimeoutError("Assistant deadline exhausted before rate limit")
    url = os.getenv("REDIS_URL", "").strip()
    if not url and not production_mode():
        return

    client_limit = _positive_int("RAG_ASSISTANT_RATE_LIMIT_REQUESTS", DEFAULT_CLIENT_REQUESTS, 10_000)
    client_window = _positive_int("RAG_ASSISTANT_RATE_LIMIT_WINDOW_SECONDS", DEFAULT_CLIENT_WINDOW, 86_400)
    global_limit = _positive_int("RAG_ASSISTANT_GLOBAL_RATE_LIMIT_REQUESTS", DEFAULT_GLOBAL_REQUESTS, 100_000)
    global_window = _positive_int("RAG_ASSISTANT_GLOBAL_RATE_LIMIT_WINDOW_SECONDS", DEFAULT_GLOBAL_WINDOW, 86_400)
    key = _client_key(request)

    if url:
        client_hash = sha256(key.encode()).hexdigest()
        started = monotonic()
        ephemeral: Redis | None = None
        try:
            remaining = (deadline - clock()) if deadline is not None else None
            if remaining is not None and remaining <= 0:
                raise TimeoutError("Assistant deadline exhausted before rate limit")
            if remaining is not None and remaining < REDIS_SOCKET_TIMEOUT_SECONDS:
                ephemeral = _build_redis_client(url, connect_timeout=remaining, socket_timeout=remaining)
                client = ephemeral
            else:
                client = redis_client(url)
            retry_after = client.eval(
                CONSUME, 2, f"{REDIS_KEY_PREFIX}:client:{client_hash}", f"{REDIS_KEY_PREFIX}:global",
                client_limit, global_limit, client_window, global_window,
            )
        except TimeoutError:
            raise
        except (RedisError, ValueError, TypeError) as exc:
            _redis_warning(exc, (monotonic() - started) * 1000)
            raise HTTPException(status_code=503, headers={"Retry-After": str(REDIS_RETRY_AFTER)}) from None
        finally:
            if ephemeral is not None:
                ephemeral.close()
    else:
        retry_after = _memory_retry_after(key, client_limit, client_window, global_limit, global_window)
    if deadline is not None and deadline - clock() <= 0:
        raise TimeoutError("Assistant deadline exhausted during rate limit")
    if retry_after:
        logger.info("Assistant request limited backend=%s retry_after=%d", "redis" if url else "memory", retry_after)
        raise HTTPException(
            status_code=429, detail="Assistant rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
