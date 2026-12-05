from typing import Optional

from pydantic import BaseModel, field_validator


class PatchUserBody(BaseModel):
    role: Optional[str] = None
    isActive: Optional[bool] = None

    @field_validator("role")
    @classmethod
    def _valid_role(cls, value):
        if value is not None and value not in ("user", "admin"):
            raise ValueError("role must be 'user' or 'admin'")
        return value


class PatchQuestionBody(BaseModel):
    disabled: Optional[bool] = None
    flagged: Optional[bool] = None
