import json
import logging
import re
from dataclasses import dataclass, field
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlsplit


OUT_OF_CAPACITY = 3040


class ProviderError(RuntimeError):
    """A refused request. Cloudflare uses HTTP 429 for a spent daily allowance and for a busy model."""

    def __init__(self, status: int, code: int | None):
        super().__init__(f"Provider returned HTTP {status} code {code}")
        self.status, self.code = status, code
        self.retryable = status >= 500 or code == OUT_OF_CAPACITY


def _error_code(response) -> int | None:
    """Read only the numeric code. The message may repeat parts of the prompt, so it is never kept."""
    try:
        found = re.search(rb'"(?:internal_?)?code"\s*:\s*"?(\d{4,5})\b', response.read(4096), re.I)
    except (OSError, HTTPException):
        return None
    return int(found[1]) if found else None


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
        address = urlsplit(self.base_url)
        connection = HTTPSConnection(address.hostname, address.port, timeout=self.timeout)
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            connection.request(
                "POST", f"{address.path}{resource}", body=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers=headers,
            )
            with connection.getresponse() as response:
                if response.status != 200:
                    error = ProviderError(response.status, _error_code(response))
                    logging.getLogger(__name__).info(
                        "Hosted provider resource=%s status=%d code=%s", resource, error.status, error.code,
                    )
                    raise error
                payload = response.read(max_bytes + 1)
                if len(payload) > max_bytes:
                    raise ValueError("Provider response exceeded the byte limit")
                # A bounded read may return partial data without raising IncompleteRead.
                if response.length:
                    raise ValueError("Provider response body is incomplete")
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
