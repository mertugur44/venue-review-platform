import logging
import os
import threading
import time

import httpx


logger = logging.getLogger(__name__)
DEFAULT_MIN_INTERVAL_SECONDS = 60.0

_lock = threading.Lock()
_last_triggered_monotonic: float | None = None
_last_sent_fingerprint: str | None = None
_pending_fingerprint: str | None = None
_pending_reason: str | None = None
_pending_timer: threading.Timer | None = None


def _deploy_hook_url() -> str | None:
    url = os.getenv("RENDER_FRONTEND_DEPLOY_HOOK_URL", "").strip()
    if not url:
        return None
    if not url.startswith("https://"):
        logger.warning("Ignoring frontend deploy hook without https scheme")
        return None
    return url


def _min_interval_seconds() -> float:
    raw = os.getenv("RENDER_FRONTEND_DEPLOY_HOOK_MIN_INTERVAL_SECONDS", "").strip()
    if not raw:
        return DEFAULT_MIN_INTERVAL_SECONDS
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_MIN_INTERVAL_SECONDS
    return max(0.0, value)


def _send_hook(url: str, fingerprint: str, reason: str) -> None:
    global _last_sent_fingerprint
    try:
        response = httpx.post(url, timeout=10)
    except httpx.HTTPError as exc:
        logger.error(
            "Frontend deploy hook failed reason=%s error=%s; static homepage may stay stale until a manual Render Static Site deploy.",
            reason,
            type(exc).__name__,
        )
        return
    if 200 <= response.status_code < 300:
        with _lock:
            _last_sent_fingerprint = fingerprint
        logger.info("Frontend deploy hook accepted status=%s reason=%s", response.status_code, reason)
    else:
        logger.error(
            "Frontend deploy hook returned status=%s reason=%s; static homepage may stay stale until a manual Render Static Site deploy.",
            response.status_code,
            reason,
        )


def _fire_pending(url: str) -> None:
    global _last_triggered_monotonic, _pending_timer, _pending_fingerprint, _pending_reason
    with _lock:
        fingerprint = _pending_fingerprint
        reason = _pending_reason or "catalogue_change"
        _pending_timer = None
        _pending_fingerprint = None
        _pending_reason = None
        if not fingerprint or fingerprint == _last_sent_fingerprint:
            return
        _last_triggered_monotonic = time.monotonic()
    _send_hook(url, fingerprint, reason)


def trigger_frontend_deploy(fingerprint: str, reason: str) -> bool:
    """Best-effort debounced Render Static Site deploy hook, deduplicated by page-1 fingerprint."""
    global _last_triggered_monotonic, _pending_timer, _pending_fingerprint, _pending_reason
    url = _deploy_hook_url()
    if not url or not fingerprint:
        return False

    now = time.monotonic()
    interval = _min_interval_seconds()
    with _lock:
        if fingerprint == _last_sent_fingerprint and _pending_timer is None:
            return False
        if _pending_timer is not None:
            _pending_fingerprint = fingerprint
            _pending_reason = reason
            return True
        elapsed = None if _last_triggered_monotonic is None else now - _last_triggered_monotonic
        if elapsed is not None and elapsed < interval:
            delay = max(0.05, interval - elapsed)
            _pending_fingerprint = fingerprint
            _pending_reason = reason
            timer = threading.Timer(delay, _fire_pending, args=(url,))
            timer.daemon = True
            _pending_timer = timer
            timer.start()
            return True
        _last_triggered_monotonic = now

    worker = threading.Thread(target=_send_hook, args=(url, fingerprint, reason), daemon=True)
    worker.start()
    return True


def reset_deploy_hook_state() -> None:
    global _last_triggered_monotonic, _last_sent_fingerprint, _pending_fingerprint, _pending_reason, _pending_timer
    with _lock:
        if _pending_timer is not None:
            _pending_timer.cancel()
        _pending_timer = None
        _last_triggered_monotonic = None
        _last_sent_fingerprint = None
        _pending_fingerprint = None
        _pending_reason = None
