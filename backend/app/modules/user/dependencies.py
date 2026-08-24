from fastapi import Header

from ...shared.errors import UnauthorizedError
from ...shared.security import TokenError, decode_token
from ...shared.utils import object_id
from .repository import UserRepository


def get_user_from_token(token: str) -> dict:
    """
    Plain (non-DI) auth check, usable outside a normal FastAPI HTTP request —
    e.g. from the `voice` module's WebSocket handler, which authenticates via
    a query param instead of the Authorization header.

    Raises UnauthorizedError with the exact same messages `login_required`
    used in Flask.
    """
    if not token:
        raise UnauthorizedError("Access denied. No token provided.")

    try:
        payload = decode_token(token)
    except TokenError as error:
        raise UnauthorizedError(error.message)

    user_id = object_id(payload.get("id"))
    user = UserRepository.find_by_id(user_id) if user_id else None
    if not user or not user.get("isActive", True):
        raise UnauthorizedError("Token is no longer valid. Please log in again.")

    return user


def get_current_user(authorization: str = Header(default="")) -> dict:
    """FastAPI dependency equivalent of Flask's `login_required` decorator."""
    token = authorization.replace("Bearer ", "", 1).strip() if authorization.startswith("Bearer ") else ""
    return get_user_from_token(token)
