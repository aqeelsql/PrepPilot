import jwt

from ..config import settings
from .utils import now_utc


class TokenError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def generate_token(user_id) -> str:
    expires_at = now_utc() + settings.jwt_delta()
    return jwt.encode({"id": str(user_id), "exp": expires_at}, settings.JWT_SECRET, algorithm="HS256")


def decode_token(token: str) -> dict:
    """Raises TokenError with the exact same messages the old Flask login_required used."""
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise TokenError("Token expired. Please log in again.")
    except jwt.InvalidTokenError:
        raise TokenError("Invalid token.")
