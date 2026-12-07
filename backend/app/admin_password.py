import getpass

from app.auth import hash_password


def main() -> None:
    password = getpass.getpass("Admin password: ")
    if not 12 <= len(password) <= 512:
        raise SystemExit("Use 12 to 512 characters.")
    if password != getpass.getpass("Repeat password: "):
        raise SystemExit("Passwords do not match.")
    print(f"ADMIN_PASSWORD_HASH={hash_password(password)}")


if __name__ == "__main__":
    main()
