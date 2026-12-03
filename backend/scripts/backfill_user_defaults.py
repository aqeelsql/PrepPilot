"""
Idempotent backfill for the `role` and `isActive` fields the admin module
relies on. Not required to run — every read site already treats a missing
`role` as "user" and a missing `isActive` as True — but it makes those
defaults explicit and visible on old documents (e.g. for a direct database
browse) and slightly speeds up the admin users list (no $or on a missing
field).

Run from backend/:
    python -m scripts.backfill_user_defaults
"""

from app.database import get_db, init_db


def main():
    init_db()
    db = get_db()
    role_result = db.users.update_many({"role": {"$exists": False}}, {"$set": {"role": "user"}})
    active_result = db.users.update_many({"isActive": {"$exists": False}}, {"$set": {"isActive": True}})
    print(f"role backfilled on {role_result.modified_count} user(s).")
    print(f"isActive backfilled on {active_result.modified_count} user(s).")


if __name__ == "__main__":
    main()
