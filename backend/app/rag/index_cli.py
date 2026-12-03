import argparse
import logging
from dataclasses import asdict
from time import sleep

from sqlalchemy import Connection, func, select

from app.db import create_database_engine
from app.rag.embeddings import IndexEmbeddingProvider
from app.rag.factory import load_index_embeddings
from app.rag.indexing import backfill


BACKFILL_LOCK = 0x56454E5545524147


def reconcile(
    connection: Connection, provider: IndexEmbeddingProvider, *, place_id: int | None, interval: int | None,
) -> int:
    while True:
        result = backfill(connection, provider, place_id=place_id)
        failed = bool(result.failed_sources or result.changed_sources)
        if interval is None or failed or result.indexed_chunks or result.removed_chunks:
            print(" ".join(f"{key}={value}" for key, value in asdict(result).items()), flush=True)
        if interval is None:
            return int(failed)
        sleep(interval)


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill venue review embeddings with the configured RAG provider.")
    parser.add_argument("--place", type=int, help="Only reconcile the given place and its historical reviews.")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--download", action="store_true", help="Allow downloading public model weights.")
    parser.add_argument("--watch", type=int, metavar="SECONDS", help="Continuously reconcile committed source changes.")
    args = parser.parse_args()
    if args.place is not None and not 1 <= args.place <= 2_147_483_647:
        parser.error("--place must be a valid positive place ID")
    if args.watch is not None and (args.place is not None or not 1 <= args.watch <= 3600):
        parser.error("--watch requires 1–3600 seconds and a full corpus run")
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
                provider = load_index_embeddings(allow_download=args.download, device=args.device)
                device = getattr(provider, "device", "hosted")
                print(f"model={provider.model_id} dimensions={provider.dimensions} device={device}", flush=True)
                return reconcile(connection, provider, place_id=args.place, interval=args.watch)
            finally:
                if not connection.invalidated:
                    connection.execute(select(func.pg_advisory_unlock(BACKFILL_LOCK)))
                    connection.commit()
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        logging.error("Backfill stopped: %s", exc)
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
