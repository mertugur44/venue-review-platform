import os
from hmac import compare_digest
from typing import Annotated

from fastapi import HTTPException, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


admin_bearer = HTTPBearer(
    scheme_name="AdminBearer",
    description="Single-admin token configured on the server.",
    auto_error=False,
)


def require_admin(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(admin_bearer)],
) -> None:
    token = os.getenv("ADMIN_API_TOKEN", "")
    if (
        len(token) < 32
        or credentials is None
        or not compare_digest(credentials.credentials.encode(), token.encode())
    ):
        raise HTTPException(
            status_code=401,
            detail="Admin authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
