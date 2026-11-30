import os

from sqlalchemy import Engine, URL, create_engine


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
    return create_engine(database_url(), pool_pre_ping=True)
