"""Loopback-only FastAPI process for the frontend contract suite. Use an empty migrated test DB."""

import os
from tempfile import TemporaryDirectory

import uvicorn
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.auth import hash_password
from app.db import create_database_engine, get_db
from app.main import app


def run():
    if os.getenv("RUN_POSTGRES_TESTS") != "1" or os.getenv("POSTGRES_HOST") != "127.0.0.1":
        raise SystemExit("Requires RUN_POSTGRES_TESTS=1 and a disposable loopback PostgreSQL database")
    if os.getenv("APP_ENV", "").strip().lower() == "production":
        raise SystemExit("Use a dedicated test environment")

    with TemporaryDirectory() as photos, create_database_engine().connect() as connection:
        if connection.scalar(text("SELECT EXISTS (SELECT 1 FROM places) OR EXISTS (SELECT 1 FROM users)")):
            raise SystemExit("Requires an empty test database")
        os.environ.pop("ADMIN_API_TOKEN", None)
        os.environ.update(
            ADMIN_USERNAME="contract-admin",
            ADMIN_PASSWORD_HASH=hash_password("contract-test-password"),
            PHOTO_STORAGE_BACKEND="local",
            PHOTO_STORAGE_DIR=photos,
        )

        def session():
            with Session(connection, expire_on_commit=False, join_transaction_mode="create_savepoint") as db:
                yield db

        app.dependency_overrides[get_db] = session
        try:
            uvicorn.run(app, host="127.0.0.1", port=8765, lifespan="off")
        finally:
            app.dependency_overrides.pop(get_db)
            connection.rollback()


if __name__ == "__main__":
    run()
