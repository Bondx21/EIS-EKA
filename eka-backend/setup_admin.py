"""Run locally; copy the generated server environment values into your host."""
import getpass
import re

from admin_security import make_password_hash


def main():
    username = input("Admin ID (3–80 letters, numbers, . _ @ -): ").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.@-]{3,80}", username):
        raise SystemExit("Choose a valid admin ID.")
    password = getpass.getpass("Admin password (at least 12 characters): ")
    if len(password) < 12 or len(password) > 256:
        raise SystemExit("Use a password between 12 and 256 characters.")
    if password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords did not match.")
    print("\nSet these environment values on the backend only:")
    print(f"ADMIN_USERNAME={username}")
    print(f"ADMIN_PASSWORD_HASH={make_password_hash(password)}")
    print("ADMIN_SESSION_SECONDS=3600")


if __name__ == "__main__":
    main()
