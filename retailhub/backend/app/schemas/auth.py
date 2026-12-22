from datetime import datetime

from app.schemas.common import UTCDateTime
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models import UserRole


def check_password(value: str) -> str:
    if len(value.encode()) > 72:
        raise ValueError("password is too long (72 bytes maximum)")
    return value


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)

    _password = field_validator("password")(check_password)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    password: str = Field(min_length=8)

    _password = field_validator("password")(check_password)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    first_name: str
    last_name: str
    role: UserRole
    is_verified: bool
    created_at: UTCDateTime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class Message(BaseModel):
    message: str
