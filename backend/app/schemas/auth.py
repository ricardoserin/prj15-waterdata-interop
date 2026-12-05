import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.common import ORM


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=254, description="Usuario o correo")
    password: str = Field(min_length=1, max_length=256)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class RoleBrief(ORM):
    code: str
    name: str
    dashboard: str


class MeOut(ORM):
    id: uuid.UUID
    username: str
    email: str
    full_name: str
    role: RoleBrief
    permissions: list[str]
    must_change_password: bool
    last_login_at: datetime | None


class PasswordResetRequestIn(BaseModel):
    email: EmailStr


class PasswordResetConfirmIn(BaseModel):
    token: str = Field(min_length=20, max_length=128)
    new_password: str = Field(min_length=1, max_length=256)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class UserOut(ORM):
    id: uuid.UUID
    username: str
    email: str
    full_name: str
    role: RoleBrief
    is_active: bool
    must_change_password: bool
    locked_until: datetime | None
    last_login_at: datetime | None
    created_at: datetime


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    email: EmailStr
    full_name: str = Field(min_length=3, max_length=160)
    role: str
    password: str = Field(min_length=1, max_length=256)
    must_change_password: bool = True

    @field_validator("username")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class UserUpdate(BaseModel):
    email: EmailStr | None = None
    full_name: str | None = Field(default=None, min_length=3, max_length=160)
    role: str | None = None
    is_active: bool | None = None


class AdminPasswordReset(BaseModel):
    temporary_password: str = Field(min_length=1, max_length=256)


class PermissionOut(ORM):
    code: str
    module: str
    description: str


class RoleOut(ORM):
    id: int
    code: str
    name: str
    description: str
    dashboard: str
    permissions: list[PermissionOut]


class RolePermissionsUpdate(BaseModel):
    permissions: list[str]
