"""Evaluate the public fixture in a disposable, migrated PostgreSQL database."""
import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import create_database_engine, get_db
from app.main import app
from app.models import Place
from app.rag import factory
from app.rag.indexing import backfill
from evaluation.evaluate import HERE, run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--hosted", action="store_true", help="Use configured Cloudflare providers")
    parser.add_argument("--cases", default="cases.txt")
    parser.add_argument("--intent-timeout", action="store_true", help="Fail intent calls without fabricating responses")
    args = parser.parse_args()
    if args.hosted and args.intent_timeout:
        parser.error("Choose hosted or timeout mode")
    if os.getenv("POSTGRES_HOST") != "tadimetre-quality-db":
        raise SystemExit("Use the isolated tadimetre-quality-db container")
    os.environ.update(APP_ENV="production", RAG_INDEX_WATCH="0", RAG_ASSISTANT_RATE_LIMIT_REQUESTS="100")
    os.environ.pop("REDIS_URL", None)
    engine = create_database_engine()
    with engine.connect() as conn:
        transaction = conn.begin()
        try:
            if conn.scalar(select(Place.id).limit(1)) is not None:
                raise SystemExit("Expected an empty disposable catalogue")
            places = json.loads((HERE / "catalogue.json").read_text(encoding="utf-8"))
            with Session(conn, join_transaction_mode="create_savepoint") as db:
                for place in places:
                    db.add(Place(**place, address="Fixture", status="published", last_visit_date=date(2026, 1, 1)))
                db.commit()

            def session():
                with Session(conn, join_transaction_mode="create_savepoint") as db:
                    yield db

            app.dependency_overrides[get_db] = session
            if args.hosted:
                provider = factory.cached_embeddings()
                if not factory.load_generation():
                    raise SystemExit("Configure the hosted LLM before running")
                result = backfill(conn, provider)
                if result.failed_sources or result.changed_sources or not result.indexed_chunks:
                    raise SystemExit(f"Fixture indexing failed: {result}")
                print(provider.model_id, result, file=sys.stderr)
            else:
                # Exercise only deterministic application paths. Never simulate model answers.
                if args.intent_timeout:
                    from app.rag.providers.http import JsonEndpoint

                    os.environ.update(
                        RAG_HOSTED_LLM_BASE_URL="https://disabled.invalid/v1",
                        RAG_HOSTED_LLM_MODEL="timeout-test", RAG_HOSTED_LLM_API_KEY="timeout-test",
                    )

                    def timeout(*args, **kwargs):
                        raise TimeoutError

                    JsonEndpoint.post = timeout
                else:
                    app.dependency_overrides[factory.get_generation_loader] = lambda: lambda: None

                def unavailable():
                    raise RuntimeError("Hosted embeddings required")

                app.dependency_overrides[factory.get_embedding_loader] = lambda: unavailable
            with TestClient(app) as client:
                def send(payload):
                    response = client.post("/api/v1/assistant/chat", json=payload)
                    return response.status_code, response.json()

                run(send, args.output, args.cases, offline=not args.hosted)
        finally:
            transaction.rollback()
            app.dependency_overrides.clear()
    engine.dispose()


if __name__ == "__main__":
    main()
