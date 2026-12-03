"""User, role and refresh-token data access."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.models import Permission, RefreshToken, Role, User, UserStatus


# --- Users ------------------------------------------------------------------

def get(db: Session, user_id: uuid.UUID) -> User | None:
    return db.get(User, user_id)


def get_by_doctor_id(db: Session, doctor_id: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.doctor_id) == doctor_id.strip().lower()))


def get_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))


def list_users(db: Session, status: UserStatus | None = None, role: str | None = None) -> list[User]:
    q = select(User).join(Role).order_by(User.created_at.desc())
    if status:
        q = q.where(User.status == status)
    if role:
        q = q.where(Role.name == role)
    return list(db.scalars(q))


def count_by_status(db: Session) -> dict[str, int]:
    rows = db.execute(select(User.status, func.count()).group_by(User.status))
    return {s.value if hasattr(s, "value") else s: n for s, n in rows}


def add(db: Session, user: User) -> User:
    db.add(user)
    db.flush()
    return user


def department_peer_ids(db: Session, department: str) -> list[uuid.UUID]:
    if not department:
        return []
    return list(db.scalars(select(User.id).where(func.lower(User.department) == department.lower())))


# --- Roles --------------------------------------------------------------------

def get_role(db: Session, name: str) -> Role | None:
    return db.scalar(select(Role).where(Role.name == name))


def ensure_role(db: Session, name: str, description: str, permission_codes: list[str]) -> Role:
    role = get_role(db, name)
    if role is None:
        role = Role(name=name, description=description)
        db.add(role)
    perms = []
    for code in permission_codes:
        p = db.scalar(select(Permission).where(Permission.code == code))
        if p is None:
            p = Permission(code=code, description=code)
            db.add(p)
        perms.append(p)
    role.permissions = perms
    db.flush()
    return role


# --- Refresh tokens -------------------------------------------------------------

def add_refresh(db: Session, token: RefreshToken) -> None:
    db.add(token)
    db.flush()


def get_refresh_by_hash(db: Session, token_hash: str) -> RefreshToken | None:
    return db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))


def revoke_family(db: Session, family_id: uuid.UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def revoke_all_for_user(db: Session, user_id: uuid.UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def revoke(db: Session, token: RefreshToken, when: datetime | None = None) -> None:
    token.revoked_at = when or utcnow()
