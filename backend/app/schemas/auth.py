from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models import UserStatus

_ID_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_/.")


class RegisterIn(BaseModel):
    doctor_id: str = Field(min_length=3, max_length=64)
    full_name: str = Field(min_length=2, max_length=128)
    email: EmailStr
    phone: str = Field(default="", max_length=32)
    department: str = Field(default="", max_length=128)
    password: str = Field(min_length=1, max_length=128)
    confirm_password: str = Field(min_length=1, max_length=128)

    @field_validator("doctor_id")
    @classmethod
    def _doctor_id(cls, v: str) -> str:
        v = v.strip()
        if not set(v) <= _ID_CHARS:
            raise ValueError("Doctor ID may contain letters, numbers and - _ / . only.")
        return v

    @field_validator("full_name", "department")
    @classmethod
    def _strip(cls, v: str) -> str:
        return " ".join(v.split())

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        v = v.strip()
        if v and not all(c.isdigit() or c in "+- ()" for c in v):
            raise ValueError("Phone number may contain digits, spaces, + - ( ) only.")
        return v

    @model_validator(mode="after")
    def _match(self):
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        return self


class LoginIn(BaseModel):
    doctor_id: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class MfaVerifyIn(BaseModel):
    mfa_token: str
    code: str = Field(min_length=6, max_length=32)  # 6-digit code or a backup code


class MfaSetupIn(BaseModel):
    mfa_token: str


class MfaEnableIn(BaseModel):
    mfa_token: str
    code: str = Field(min_length=6, max_length=8)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)
    confirm_password: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def _match(self):
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        return self


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    doctor_id: str
    full_name: str
    email: str
    phone: str
    department: str
    status: UserStatus
    status_reason: str | None
    role_name: str
    totp_enabled: bool
    must_change_password: bool
    created_at: datetime
    approved_at: datetime | None
    last_login_at: datetime | None
    has_signature: bool = False
    permissions: list[str] = []


class LoginOut(BaseModel):
    status: str  # "ok" | "mfa_required" | "mfa_setup_required"
    mfa_token: str | None = None
    user: UserOut | None = None
    backup_codes: list[str] | None = None
