from fastapi import Header, Request

from ...shared.errors import ForbiddenError
from ..user.dependencies import get_user_from_token


def require_admin(request: Request, authorization: str = Header(default="")) -> dict:
    """Admin-only FastAPI dependency. Re-resolves the user (and their role)
    from the DB on every call via get_user_from_token — never trusts the JWT
    alone — so a demoted or disabled admin loses access on their very next
    request. Raises UnauthorizedError (401) for a missing/invalid/expired
    token or a disabled account (get_user_from_token already covers that),
    ForbiddenError (403) for a valid, active, non-admin user."""
    token = authorization.replace("Bearer ", "", 1).strip() if authorization.startswith("Bearer ") else ""
    user = get_user_from_token(token)
    if (user.get("role") or "user") != "admin":
        raise ForbiddenError("Admin access required.")
    return user


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else ""
