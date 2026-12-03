import os


def production_mode() -> bool:
    explicit = os.getenv("APP_ENV", "").strip().lower()
    if explicit:
        return explicit == "production"
    return os.getenv("RAG_MODE", "local").strip().lower() == "production"
