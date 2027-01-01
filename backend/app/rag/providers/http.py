import io
import json
import logging
import math
import re
import selectors
import socket
import ssl
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from time import perf_counter
from urllib.parse import urlsplit


_STDLIB_HTTPS_CONNECTION = HTTPSConnection


DAILY_QUOTA_EXHAUSTED = 3036
OUT_OF_CAPACITY = 3040
# Client-facing HTTP Retry-After header representation ceiling (24 hours).
# Retry eligibility uses RetryAfter directly so valid longer delays are never dropped or shortened into retries.
MAX_CLIENT_RETRY_AFTER = 24 * 60 * 60
MAX_EXACT_RETRY_DIGITS = 12
READ_CHUNK_BYTES = 8192


@dataclass(frozen=True, slots=True)
class RetryAfter:
    """Validated positive provider Retry-After directive separated from bounded header formatting."""

    seconds: int | None
    exceeds_cap: bool = False

    @property
    def header_seconds(self) -> int:
        if self.exceeds_cap or self.seconds is None:
            return MAX_CLIENT_RETRY_AFTER
        return min(self.seconds, MAX_CLIENT_RETRY_AFTER)


def _normalize_retry_after(value: int | RetryAfter | None) -> RetryAfter | None:
    if isinstance(value, RetryAfter):
        return value
    if type(value) is int and value >= 1:
        return RetryAfter(seconds=value, exceeds_cap=False)
    return None


class ProviderError(RuntimeError):
    """A refused request. Cloudflare Workers AI uses 429/3036 for daily free quota and 429/3040 for capacity."""

    def __init__(self, status: int, code: int | None, retry_after: int | RetryAfter | None = None):
        super().__init__(f"Provider returned HTTP {status} code {code}")
        self.status, self.code = status, code
        self.retry_after_directive = _normalize_retry_after(retry_after)
        self.retry_after = (
            self.retry_after_directive.header_seconds if self.retry_after_directive is not None else None
        )
        self.daily_quota_exhausted = status == 429 and code == DAILY_QUOTA_EXHAUSTED
        self.rate_limited = status == 429 and code not in (DAILY_QUOTA_EXHAUSTED, OUT_OF_CAPACITY)
        self.retryable = status >= 500 or code == OUT_OF_CAPACITY


class _DeadlineSocket:
    """Enforce an absolute monotonic deadline on every socket read/write, including HTTP header parsing.

    Preserves stdlib TLS verification and http.client parsing without custom HTTP framing.
    Closing the local socket stops client waiting; it does not guarantee upstream cancellation.
    """

    def __init__(self, sock, deadline: float):
        self._sock = sock
        self._deadline = deadline

    def _remaining(self) -> float:
        remaining = self._deadline - perf_counter()
        if remaining <= 0:
            raise TimeoutError("Provider request deadline exceeded")
        return remaining

    def recv(self, bufsize: int, flags: int = 0) -> bytes:
        self._sock.settimeout(self._remaining())
        data = self._sock.recv(bufsize, flags)
        if perf_counter() >= self._deadline:
            raise TimeoutError("Provider response read exceeded deadline")
        return data

    def recv_into(self, buffer, nbytes: int = 0, flags: int = 0) -> int:
        self._sock.settimeout(self._remaining())
        count = self._sock.recv_into(buffer, nbytes, flags)
        if perf_counter() >= self._deadline:
            raise TimeoutError("Provider response read exceeded deadline")
        return count

    def send(self, data, flags: int = 0) -> int:
        self._sock.settimeout(self._remaining())
        return self._sock.send(data, flags)

    def sendall(self, data, flags: int = 0) -> None:
        self._sock.settimeout(self._remaining())
        self._sock.sendall(data, flags)

    def makefile(self, mode: str = "rb", buffering: int | None = None, **_kwargs):
        if hasattr(self._sock, "_io_refs"):
            self._sock._io_refs += 1
        raw = socket.SocketIO(self, mode)
        if buffering == 0:
            return raw
        size = buffering if buffering and buffering > 0 else io.DEFAULT_BUFFER_SIZE
        return io.BufferedReader(raw, buffer_size=size)

    def _decref_socketios(self) -> None:
        decref = getattr(self._sock, "_decref_socketios", None)
        if decref is not None:
            decref()

    def close(self) -> None:
        self._sock.close()

    def __getattr__(self, name: str):
        return getattr(self._sock, name)


def _wait_socket(sock, events: int, remaining: float) -> bool:
    with selectors.DefaultSelector() as selector:
        selector.register(sock, events)
        return bool(selector.select(timeout=remaining))


def _connect_with_deadline(connection, deadline: float) -> None:
    """Establish TCP and (for HTTPSConnection) TLS within the remaining absolute monotonic deadline.

    Uses Python's standard SSLContext certificate and hostname verification.
    Note: synchronous DNS resolution (socket.getaddrinfo) and OS-level multi-address TCP connect
    behavior inside socket.create_connection cannot be preempted below the OS resolver boundary.
    """
    if not isinstance(connection, _STDLIB_HTTPS_CONNECTION):
        if hasattr(connection, "connect"):
            connection.connect()
            if perf_counter() >= deadline:
                raise TimeoutError("Provider connection exceeded deadline")
            if getattr(connection, "sock", None) is not None:
                connection.sock = _DeadlineSocket(connection.sock, deadline)
        return

    remaining = deadline - perf_counter()
    if remaining <= 0:
        raise TimeoutError("Provider connection deadline exhausted before TCP connect")
    connection.timeout = remaining
    HTTPConnection.connect(connection)

    raw_sock = connection.sock
    tls_sock = None
    try:
        remaining = deadline - perf_counter()
        if remaining <= 0:
            raise TimeoutError("Provider TCP connection exceeded deadline")
        server_hostname = connection._tunnel_host if connection._tunnel_host else connection.host
        tls_sock = connection._context.wrap_socket(
            raw_sock, server_hostname=server_hostname, do_handshake_on_connect=False,
        )
        connection.sock = tls_sock
        tls_sock.setblocking(False)
        while True:
            remaining = deadline - perf_counter()
            if remaining <= 0:
                raise TimeoutError("Provider TLS handshake exceeded deadline")
            try:
                tls_sock.do_handshake()
                break
            except ssl.SSLWantReadError:
                if not _wait_socket(tls_sock, selectors.EVENT_READ, remaining):
                    raise TimeoutError("Provider TLS handshake exceeded deadline") from None
            except ssl.SSLWantWriteError:
                if not _wait_socket(tls_sock, selectors.EVENT_WRITE, remaining):
                    raise TimeoutError("Provider TLS handshake exceeded deadline") from None
        remaining = deadline - perf_counter()
        if remaining <= 0:
            raise TimeoutError("Provider TLS handshake exceeded deadline")
        tls_sock.settimeout(remaining)
        connection.sock = _DeadlineSocket(tls_sock, deadline)
    except BaseException:
        connection.sock = None
        if tls_sock is not None:
            tls_sock.close()
        elif raw_sock is not None:
            raw_sock.close()
        raise


def _set_socket_timeout(connection: HTTPSConnection, remaining: float) -> None:
    if remaining <= 0:
        raise TimeoutError("Provider request deadline exceeded")
    sock = getattr(connection, "sock", None)
    if sock is not None and hasattr(sock, "settimeout"):
        sock.settimeout(remaining)


def _read_bounded(connection: HTTPSConnection, response, *, limit: int, deadline: float) -> bytes:
    """Read up to limit bytes within an absolute monotonic deadline.

    Bounds slow or fragmented responses even when individual socket recv calls keep resetting.
    Closing the local socket stops waiting on the client side; it does not guarantee upstream cancellation.
    """
    streamed = hasattr(response, "isclosed")
    reader = getattr(response, "read1", response.read)
    chunks: list[bytes] = []
    total = 0
    while total < limit:
        remaining = deadline - perf_counter()
        _set_socket_timeout(connection, remaining)
        requested = min(READ_CHUNK_BYTES, limit - total) if streamed else limit - total
        chunk = reader(requested)
        if perf_counter() >= deadline:
            raise TimeoutError("Provider response read exceeded deadline")
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
        if not streamed or response.isclosed():
            break
    return b"".join(chunks)


def _error_code(connection: HTTPSConnection, response, deadline: float) -> int | None:
    """Read only the numeric code within the remaining deadline. The body text is never kept."""
    try:
        remaining = deadline - perf_counter()
        if remaining <= 0:
            return None
        snippet = _read_bounded(connection, response, limit=4096, deadline=deadline)
        found = re.search(rb'"(?:internal_?)?code"\s*:\s*"?(\d{4,5})\b', snippet, re.I)
    except (OSError, HTTPException, TimeoutError):
        return None
    return int(found[1]) if found else None


def _parse_retry_after(header: str | None, *, now: datetime | None = None) -> RetryAfter | None:
    """Parse valid RFC 9110 Retry-After (delta-seconds or HTTP-date) without dropping valid long delays."""
    if not header:
        return None
    cleaned = header.strip()
    if not cleaned:
        return None
    if cleaned.isascii() and cleaned.isdecimal():
        digits = cleaned.lstrip("0")
        if not digits:
            return None
        if len(digits) > MAX_EXACT_RETRY_DIGITS:
            return RetryAfter(seconds=None, exceeds_cap=True)
        return RetryAfter(seconds=int(digits), exceeds_cap=False)
    try:
        parsed = parsedate_to_datetime(cleaned)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    reference = now or datetime.now(timezone.utc)
    try:
        delta_seconds = (parsed - reference).total_seconds()
    except OverflowError:
        return RetryAfter(seconds=None, exceeds_cap=True)
    if not math.isfinite(delta_seconds) or delta_seconds <= 0:
        return None
    return RetryAfter(seconds=math.ceil(delta_seconds), exceeds_cap=False)


def _retry_after(response, *, now: datetime | None = None) -> RetryAfter | None:
    header = response.getheader("Retry-After") if hasattr(response, "getheader") else None
    return _parse_retry_after(header, now=now)


@dataclass(frozen=True, slots=True)
class JsonEndpoint:
    base_url: str
    timeout: float
    api_key: str = field(default="", repr=False)

    @classmethod
    def hosted(cls, base_url: str, timeout: float, api_key: str) -> "JsonEndpoint":
        base_url = base_url.rstrip("/")
        address = urlsplit(base_url)
        if (
            not address.hostname or address.username is not None or address.password is not None
            or any(char.isspace() or ord(char) < 32 or char in "?#\\" for char in base_url)
            or address.scheme != "https"
        ):
            raise ValueError("Hosted provider base URL must be HTTPS")
        if address.port is not None and address.port < 1:
            raise ValueError("Hosted provider URL requires a valid port")
        if not api_key or any(not 33 <= ord(char) <= 126 for char in api_key):
            raise ValueError("Hosted provider requires a valid API key")
        return cls(base_url, timeout, api_key)

    def post(self, resource: str, body: dict, *, max_bytes: int) -> dict:
        if self.timeout <= 0:
            raise TimeoutError("Provider request deadline exceeded")
        address = urlsplit(self.base_url)
        started = perf_counter()
        deadline = started + self.timeout
        connection = HTTPSConnection(address.hostname, address.port, timeout=self.timeout)
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            _connect_with_deadline(connection, deadline)
            connection.request(
                "POST", f"{address.path}{resource}", body=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers=headers,
            )
            _set_socket_timeout(connection, deadline - perf_counter())
            with connection.getresponse() as response:
                if perf_counter() >= deadline:
                    raise TimeoutError("Provider response exceeded deadline")
                if response.status != 200:
                    error = ProviderError(
                        response.status, _error_code(connection, response, deadline), _retry_after(response),
                    )
                    logging.getLogger(__name__).info(
                        "Hosted provider resource=%s status=%d code=%s retryable=%s daily_quota=%s "
                        "retry_after=%s ms=%.1f",
                        resource, error.status, error.code, error.retryable, error.daily_quota_exhausted,
                        error.retry_after, (perf_counter() - started) * 1000,
                    )
                    raise error
                payload = _read_bounded(connection, response, limit=max_bytes + 1, deadline=deadline)
                if len(payload) > max_bytes:
                    raise ValueError("Provider response exceeded the byte limit")
                # A bounded read may return partial data without raising IncompleteRead.
                if response.length:
                    raise ValueError("Provider response body is incomplete")
            if perf_counter() >= deadline:
                raise TimeoutError("Provider response exceeded deadline")
            result = json.loads(payload)
            if not isinstance(result, dict):
                raise ValueError("Provider response must be a JSON object")
            return result
        finally:
            connection.close()


def timeout_seconds(value: str) -> float:
    timeout = float(value)
    if not 0 < timeout <= 60:
        raise ValueError("Provider timeout must be in (0, 60] seconds")
    return timeout
