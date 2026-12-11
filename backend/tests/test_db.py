import pytest
from sqlalchemy import event

from app.db import create_database_engine


def test_engine_applies_connect_timeout_to_configured_postgres(monkeypatch):
    monkeypatch.setenv("POSTGRES_HOST", "database.example.test")
    monkeypatch.setenv("POSTGRES_PORT", "6543")
    monkeypatch.setenv("POSTGRES_DB", "venues")
    monkeypatch.setenv("POSTGRES_USER", "pooler-user")
    monkeypatch.setenv("POSTGRES_PASSWORD", "test:p@ss")

    class ConnectIntercepted(Exception):
        pass

    engine = create_database_engine()
    try:
        @event.listens_for(engine, "do_connect")
        def inspect_connection(dialect, connection_record, args, kwargs):
            assert kwargs["host"] == "database.example.test"
            assert kwargs["port"] == 6543
            assert kwargs["dbname"] == "venues"
            assert kwargs["user"] == "pooler-user"
            assert kwargs["password"] == "test:p@ss"
            assert kwargs["connect_timeout"] == 10
            raise ConnectIntercepted

        with pytest.raises(ConnectIntercepted):
            engine.connect()
    finally:
        engine.dispose()
