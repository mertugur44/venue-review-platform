import re
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app.auth import Database, configured_credentials, hash_password, normalize_account_email, require_admin
from app.models import User


router = APIRouter(prefix="/api/v1/admin/editors", tags=["admin editors"], dependencies=[Depends(require_admin)])
EditorId = Annotated[int, Path(gt=0, le=2_147_483_647)]
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
ATOM = r"[a-z0-9!#$%&'*+/=?^_\x60{|}~-]+"
EMAIL = re.compile(rf"{ATOM}(?:\.{ATOM})*@{LABEL}(?:\.{LABEL})+")

EDITOR_FIELDS = User.id, User.display_name, User.email, User.role, User.is_active, User.created_at


class EditorCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    display_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^\x00]*$"),
    ]
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
    password: Annotated[SecretStr, Field(min_length=12, max_length=512)]

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        email = normalize_account_email(value)
        if not EMAIL.fullmatch(email) or len(email.partition("@")[0]) > 64:
            raise ValueError("Invalid email address")
        return email


class EditorStatus(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    is_active: bool


class EditorAccount(BaseModel):
    id: int
    display_name: str
    email: str
    role: Literal["editor"]
    is_active: bool
    created_at: datetime


@router.get("", response_model=list[EditorAccount])
def list_editors(db: Database):
    return list(db.execute(select(*EDITOR_FIELDS).where(User.role == "editor").order_by(User.id)).mappings())


@router.post("", status_code=201, response_model=EditorAccount)
def create_editor(body: EditorCreate, db: Database):
    owner = configured_credentials()
    if owner is not None and normalize_account_email(owner[0]) == body.email:
        raise HTTPException(status_code=409, detail="Email already in use")

    statement = (
        insert(User)
        .values(
            display_name=body.display_name, email=body.email,
            password_hash=hash_password(body.password.get_secret_value()), role="editor", is_active=True,
        )
        .on_conflict_do_nothing(index_elements=[User.email])
        .returning(*EDITOR_FIELDS)
    )
    editor = db.execute(statement).mappings().one_or_none()
    if editor is None:
        raise HTTPException(status_code=409, detail="Email already in use")
    db.commit()
    return editor


@router.patch("/{editor_id}", response_model=EditorAccount)
def set_editor_status(editor_id: EditorId, body: EditorStatus, db: Database):
    statement = update(User).where(User.id == editor_id, User.role == "editor").values(is_active=body.is_active)
    if not body.is_active:
        statement = statement.values(session_version=User.session_version + 1)
    editor = db.execute(statement.returning(*EDITOR_FIELDS)).mappings().one_or_none()
    if editor is None:
        raise HTTPException(status_code=404, detail="Editor account not found")
    db.commit()
    return editor
