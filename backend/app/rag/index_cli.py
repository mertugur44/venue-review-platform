import argparse
import logging
from dataclasses import asdict

from sqlalchemy import func, select

from app.db import create_database_engine
from app.rag.indexing import backfill
from app.rag.local_embeddings import LocalEmbeddingProvider


BACKFILL_LOCK = 0x56454E5545524147


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill venue review embeddings with a local model.")
    parser.add_argument("--place", type=int, help="Only reconcile the given place and its historical reviews.")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--download", action="store_true", help="Allow downloading public model weights.")
    args = parser.parse_args()
    if args.place is not None and not 1 <= args.place <= 2_147_483_647:
        parser.error("--place must be a valid positive place ID")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    engine = None
    try:
        engine = create_database_engine()
        with engine.connect() as connection:
            locked = connection.scalar(select(func.pg_try_advisory_lock(BACKFILL_LOCK)))
            connection.commit()
            if not locked:
                raise RuntimeError("Another RAG backfill is running")
            try:
                provider = LocalEmbeddingProvider.load(allow_download=args.download, device=args.device)
                result = backfill(connection, provider, place_id=args.place)
            finally:
                if not connection.invalidated:
                    connection.execute(select(func.pg_advisory_unlock(BACKFILL_LOCK)))
                    connection.commit()
    except Exception as exc:
        logging.error("Backfill stopped: %s", exc)
        return 1
    finally:
        if engine is not None:
            engine.dispose()

    print(f"model={provider.model_id} dimensions={provider.dimensions} device={provider.device}")
    print(" ".join(f"{key}={value}" for key, value in asdict(result).items()))
    return int(bool(result.failed_sources or result.changed_sources))


if __name__ == "__main__":
    raise SystemExit(main())
