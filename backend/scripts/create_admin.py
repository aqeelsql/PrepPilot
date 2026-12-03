"""
Creates or promotes an admin user. The only way to get an admin account —
there is no API endpoint for it.

Run from backend/:
    python -m scripts.create_admin

Prompts interactively (email, password via getpass — never echoed, never
taken as a command-line argument so it can't end up in shell history).
"""

import getpass
import sys

from app.database import get_db, init_db
from app.modules.user.repository import UserRepository
from app.modules.user.service import _hash_password
from app.shared.utils import now_utc


def main():
    init_db()
    get_db()  # fail fast if Mongo is unreachable, before prompting for input

    email = input("Admin email: ").strip().lower()
    if "@" not in email or "." not in email:
        print("That doesn't look like a valid email address.")
        sys.exit(1)

    password = getpass.getpass("Admin password: ")
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        print("Passwords do not match.")
        sys.exit(1)
    if len(password) < 8:
        print("Password must be at least 8 characters.")
        sys.exit(1)

    existing = UserRepository.find_by_email(email)
    if existing:
        UserRepository.update_by_id(existing["_id"], {"role": "admin", "isActive": True, "password": _hash_password(password)})
        print(f"Promoted existing user {email} to admin.")
        return

    full_name = input("Full name (for a new account): ").strip() or "Admin"
    parts = full_name.split()
    UserRepository.create(
        {
            "fullName": full_name,
            "firstName": parts[0],
            "lastName": " ".join(parts[1:]),
            "email": email,
            "password": _hash_password(password),
            "role": "admin",
            "lastLogin": now_utc(),
        }
    )
    print(f"Created admin user {email}.")


if __name__ == "__main__":
    main()
