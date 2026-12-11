import os
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, URL, create_engine
from sqlalchemy.orm import Session


def database_url() -> URL:
    return URL.create(
        drivername="postgresql+psycopg",
        username=os.getenv("POSTGRES_USER", "places"),
        password=os.environ["POSTGRES_PASSWORD"],
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        database=os.getenv("POSTGRES_DB", "places"),
    )


def create_database_engine() -> Engine:
    return create_engine(database_url(), pool_pre_ping=True, connect_args={"connect_timeout": 10})


@lru_cache(maxsize=1)
def application_engine() -> Engine:
    return create_database_engine()


def get_db() -> Iterator[Session]:
    with Session(application_engine(), expire_on_commit=False) as session:
        yield session
