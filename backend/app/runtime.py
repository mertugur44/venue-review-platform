import os


def production_mode() -> bool:
    return os.getenv("APP_ENV", "").strip().lower() == "production"
