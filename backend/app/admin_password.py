import getpass
import secrets

from app.auth import password_digest


def main() -> None:
    password = getpass.getpass("Admin password: ")
    if not 12 <= len(password) <= 512:
        raise SystemExit("Use 12 to 512 characters.")
    if password != getpass.getpass("Repeat password: "):
        raise SystemExit("Passwords do not match.")
    salt = secrets.token_bytes(16)
    print(f"ADMIN_PASSWORD_HASH={salt.hex()}:{password_digest(password, salt).hex()}")


if __name__ == "__main__":
    main()
