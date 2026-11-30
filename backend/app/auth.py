import os
import secrets
from collections import deque
from hashlib import scrypt
from hmac import compare_digest
from threading import Lock
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, Security
from pydantic import BaseModel, Field
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


admin_bearer = HTTPBearer(
    scheme_name="AdminBearer",
    description="Single-admin token configured on the server.",
    auto_error=False,
)

COOKIE = "venue_admin"
COOKIE_PATH = "/api/v1/admin"
SESSION_SECONDS = 8 * 60 * 60
LOGIN_WINDOW = 5 * 60
MAX_LOGIN_FAILURES = 8
MAX_SESSIONS = 32
sessions: dict[str, float] = {}
login_failures: deque[float] = deque()
auth_lock = Lock()
login_lock = Lock()
session_router = APIRouter(prefix="/api/v1/admin", tags=["admin session"])


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=512)


def password_digest(password: str, salt: bytes) -> bytes:
    return scrypt(password.encode(), salt=salt, n=2**16, r=8, p=1, dklen=32, maxmem=96 * 1024**2)


def configured_credentials() -> tuple[str, bytes, bytes] | None:
    username = os.getenv("ADMIN_USERNAME", "")
    try:
        salt_hex, digest_hex = os.getenv("ADMIN_PASSWORD_HASH", "").split(":")
        salt, digest = bytes.fromhex(salt_hex), bytes.fromhex(digest_hex)
    except ValueError:
        return None
    if username and len(salt) == 16 and len(digest) == 32:
        return username, salt, digest
    return None


def require_browser_header(request: Request) -> None:
    # Cross-origin browsers cannot send this header without a CORS preflight.
    if request.headers.get("X-Admin-Request") != "1":
        raise HTTPException(status_code=403, detail="Admin request header required")


def authenticated_session(request: Request) -> str | None:
    token = request.cookies.get(COOKIE)
    if token:
        with auth_lock:
            if sessions.get(token, 0) > monotonic():
                return token
            sessions.pop(token, None)
    return None


def secure_cookie() -> bool:
    return os.getenv("ADMIN_COOKIE_SECURE", "true").lower() != "false"


@session_router.post("/login", status_code=204)
def login(body: LoginInput, request: Request, response: Response) -> None:
    require_browser_header(request)
    credentials = configured_credentials()
    if credentials is None:
        raise HTTPException(status_code=503, detail="Admin login is not configured")

    username, salt, digest = credentials
    with login_lock:
        now = monotonic()
        while login_failures and now - login_failures[0] >= LOGIN_WINDOW:
            login_failures.popleft()
        if len(login_failures) >= MAX_LOGIN_FAILURES:
            retry_after = int(LOGIN_WINDOW - (now - login_failures[0])) + 1
            raise HTTPException(
                status_code=429, detail="Too many login attempts",
                headers={"Retry-After": str(retry_after)},
            )

        password_matches = compare_digest(password_digest(body.password, salt), digest)
        if not (compare_digest(body.username.encode(), username.encode()) and password_matches):
            login_failures.append(monotonic())
            raise HTTPException(status_code=401, detail="Invalid admin credentials")

        login_failures.clear()
    with auth_lock:
        now = monotonic()
        for expired in [token for token, expires in sessions.items() if expires <= now]:
            del sessions[expired]
        sessions.pop(request.cookies.get(COOKIE, ""), None)
        if len(sessions) >= MAX_SESSIONS:
            del sessions[next(iter(sessions))]
        token = secrets.token_urlsafe(32)
        sessions[token] = now + SESSION_SECONDS
    response.set_cookie(
        COOKIE, token, max_age=SESSION_SECONDS, path=COOKIE_PATH, httponly=True,
        samesite="strict", secure=secure_cookie(),
    )


@session_router.get("/session", status_code=204)
def session(request: Request) -> None:
    if authenticated_session(request) is None:
        raise HTTPException(status_code=401, detail="Admin authentication required")


@session_router.post("/logout", status_code=204, dependencies=[Depends(require_browser_header)])
def logout(request: Request, response: Response) -> None:
    with auth_lock:
        sessions.pop(request.cookies.get(COOKIE, ""), None)
    response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, samesite="strict", secure=secure_cookie())


def require_admin(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(admin_bearer)],
) -> Literal["bearer", "session"]:
    token = os.getenv("ADMIN_API_TOKEN", "")
    if (
        len(token) >= 32
        and credentials is not None
        and compare_digest(credentials.credentials.encode(), token.encode())
    ):
        return "bearer"
    if authenticated_session(request) is not None:
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            require_browser_header(request)
        return "session"
    raise HTTPException(
        status_code=401,
        detail="Admin authentication required",
        headers={"WWW-Authenticate": "Bearer"},
    )
