import os
import secrets
from collections import deque
from dataclasses import dataclass, field
from hashlib import scrypt
from hmac import compare_digest
from threading import Lock
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import AccountRole, User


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
Database = Annotated[Session, Depends(get_db)]
OwnerCredentials = tuple[str, bytes, bytes]


@dataclass(frozen=True)
class AccountIdentity:
    id: int | None
    display_name: str
    role: AccountRole
    session_version: int | None = None


@dataclass(frozen=True)
class BrowserSession:
    expires_at: float
    account_id: int | None
    owner: OwnerCredentials | None = field(default=None, repr=False)
    session_version: int | None = None


sessions: dict[str, BrowserSession] = {}
login_failures: deque[float] = deque()
auth_lock = Lock()
login_lock = Lock()
session_router = APIRouter(prefix="/api/v1/admin", tags=["admin session"])


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=512)


def password_digest(password: str, salt: bytes) -> bytes:
    return scrypt(password.encode(), salt=salt, n=2**16, r=8, p=1, dklen=32, maxmem=96 * 1024**2)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{password_digest(password, salt).hex()}"


def _decode_password_hash(value: str) -> tuple[bytes, bytes] | None:
    try:
        salt_hex, digest_hex = value.split(":")
        salt, digest = bytes.fromhex(salt_hex), bytes.fromhex(digest_hex)
    except ValueError:
        return None
    if len(salt) == 16 and len(digest) == 32:
        return salt, digest
    return None


def configured_credentials() -> OwnerCredentials | None:
    username = os.getenv("ADMIN_USERNAME", "")
    stored = _decode_password_hash(os.getenv("ADMIN_PASSWORD_HASH", ""))
    return (username, *stored) if username and stored is not None else None


def normalize_account_email(value: str) -> str:
    return value.strip().lower()


def _find_account(db: Session, username: str) -> User | None:
    email = normalize_account_email(username)
    if "@" not in email or not email.isprintable():
        return None
    return db.scalar(select(User).where(User.email == email))


def _active_identity(user: User | None) -> AccountIdentity | None:
    if user is None or not user.is_active or user.role not in ("admin", "editor"):
        return None
    return AccountIdentity(user.id, user.display_name, user.role, user.session_version)


def _authenticate(body: LoginInput, db: Session, owner: OwnerCredentials | None) -> AccountIdentity | None:
    user = _find_account(db, body.username)
    if user is not None:
        stored = _decode_password_hash(user.password_hash or "")
        identity = _active_identity(user)
    elif owner is not None:
        username, salt, digest = owner
        stored = (salt, digest)
        identity = AccountIdentity(None, username, "admin") if compare_digest(
            body.username.encode(), username.encode(),
        ) else None
    else:
        stored = identity = None

    # Unknown accounts still pay the same scrypt cost as known accounts.
    salt, digest = stored if stored is not None else (bytes(16), bytes(32))
    matches = compare_digest(password_digest(body.password, salt), digest)
    return identity if stored is not None and matches else None


def require_browser_header(request: Request) -> None:
    # Cross-origin browsers cannot send this header without a CORS preflight.
    if request.headers.get("X-Admin-Request") != "1":
        raise HTTPException(status_code=403, detail="Admin request header required")


def authenticated_session(request: Request, db: Session) -> AccountIdentity | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    with auth_lock:
        state = sessions.get(token)
        if state is None or state.expires_at <= monotonic():
            sessions.pop(token, None)
            return None

    if state.account_id is not None:
        identity = _active_identity(db.get(User, state.account_id))
    else:
        identity = None
        owner = configured_credentials()
        if owner is not None and owner == state.owner and _find_account(db, owner[0]) is None:
            identity = AccountIdentity(None, owner[0], "admin")

    with auth_lock:
        if sessions.get(token) is not state:
            return None
        if identity is None or identity.session_version != state.session_version or state.expires_at <= monotonic():
            sessions.pop(token, None)
            return None
        return identity


def _require_session_header(request: Request) -> None:
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        require_browser_header(request)


def require_account(request: Request, db: Database) -> AccountIdentity:
    account = authenticated_session(request, db)
    if account is None:
        raise HTTPException(status_code=401, detail="Admin authentication required")
    _require_session_header(request)
    return account


AdminOrEditor = Annotated[AccountIdentity, Depends(require_account)]


def secure_cookie() -> bool:
    return os.getenv("ADMIN_COOKIE_SECURE", "true").lower() != "false"


@session_router.post("/login", status_code=204)
def login(body: LoginInput, request: Request, response: Response, db: Database) -> None:
    require_browser_header(request)
    owner = configured_credentials()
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

        account = _authenticate(body, db, owner)
        if account is None:
            login_failures.append(monotonic())
            raise HTTPException(status_code=401, detail="Invalid admin credentials")

        login_failures.clear()
    with auth_lock:
        now = monotonic()
        for expired in [token for token, state in sessions.items() if state.expires_at <= now]:
            del sessions[expired]
        sessions.pop(request.cookies.get(COOKIE, ""), None)
        if len(sessions) >= MAX_SESSIONS:
            del sessions[next(iter(sessions))]
        token = secrets.token_urlsafe(32)
        sessions[token] = BrowserSession(
            now + SESSION_SECONDS, account.id,
            owner=owner if account.id is None else None, session_version=account.session_version,
        )
    response.set_cookie(
        COOKIE, token, max_age=SESSION_SECONDS, path=COOKIE_PATH, httponly=True,
        samesite="strict", secure=secure_cookie(),
    )


@session_router.get("/session", status_code=204)
def session(account: AdminOrEditor) -> None:
    return None


@session_router.post("/logout", status_code=204, dependencies=[Depends(require_browser_header)])
def logout(request: Request, response: Response) -> None:
    with auth_lock:
        sessions.pop(request.cookies.get(COOKIE, ""), None)
    response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, samesite="strict", secure=secure_cookie())


@dataclass(frozen=True)
class AdminAreaAccess:
    role: AccountRole
    account_id: int | None
    method: Literal["bearer", "session"]


def require_admin_area(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(admin_bearer)],
    db: Database,
) -> AdminAreaAccess:
    token = os.getenv("ADMIN_API_TOKEN", "")
    if (
        len(token) >= 32
        and credentials is not None
        and compare_digest(credentials.credentials.encode(), token.encode())
    ):
        return AdminAreaAccess("admin", None, "bearer")
    account = authenticated_session(request, db)
    if account is None:
        raise HTTPException(
            status_code=401,
            detail="Admin authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    _require_session_header(request)
    return AdminAreaAccess(account.role, account.id, "session")


def require_admin(access: Annotated[AdminAreaAccess, Depends(require_admin_area)]) -> Literal["bearer", "session"]:
    if access.role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return access.method
