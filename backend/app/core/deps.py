"""FastAPI dependencies: current user, permission checks, audit context."""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.ratelimit import client_ip
from app.core.security import decode_token
from app.models import User, UserStatus
from app.repositories import audit as audit_repo
from app.repositories import users as users_repo

ACCESS_COOKIE = "hims_access"
REFRESH_COOKIE = "hims_refresh"
CSRF_COOKIE = "hims_csrf"


@dataclass
class Ctx:
    """Everything a service needs about the current request."""

    db: Session
    user: User
    ip: str
    user_agent: str

    def audit(self, action: str, target_type: str | None = None, target_id=None,
              success: bool = True, details: dict | None = None) -> None:
        audit_repo.append(
            self.db, action=action, user_id=self.user.id, actor=self.user.doctor_id,
            target_type=target_type, target_id=str(target_id) if target_id else None,
            success=success, ip=self.ip, user_agent=self.user_agent, details=details,
        )


def _unauthorised(msg: str = "Please sign in.") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, msg)


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise _unauthorised()
    data = decode_token(token, "access")
    if not data:
        raise _unauthorised("Your session has expired. Please sign in again.")
    user = users_repo.get(db, uuid.UUID(data["sub"]))
    if user is None or user.status != UserStatus.APPROVED:
        raise _unauthorised()
    # Tokens issued before a password change are no longer valid.
    if data.get("pwd") != int(user.password_changed_at.timestamp()):
        raise _unauthorised("Your session has expired. Please sign in again.")
    return user


def get_ctx(request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Ctx:
    if user.must_change_password and request.url.path not in {
        "/api/auth/change-password", "/api/auth/me", "/api/auth/logout",
    }:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You must change your password before continuing.")
    return Ctx(db=db, user=user, ip=client_ip(request), user_agent=request.headers.get("user-agent", "")[:255])


def require_permission(code: str):
    def checker(ctx: Ctx = Depends(get_ctx)) -> Ctx:
        if not ctx.user.has_permission(code):
            ctx.audit("permission.denied", details={"permission": code}, success=False)
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to do this.")
        return ctx

    return checker
