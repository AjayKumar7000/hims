"""Append-only audit log with a tamper-evident hash chain.

There is intentionally no update or delete function in this module.
"""
from __future__ import annotations

import hashlib
import json
import threading
import uuid
from collections.abc import Iterator
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.models import AuditLog

GENESIS = "0" * 64
_local_lock = threading.Lock()


def _row_hash(prev_hash: str, row: AuditLog) -> str:
    payload = json.dumps(
        {
            "prev": prev_hash,
            "at": row.at.isoformat(),
            "user_id": str(row.user_id) if row.user_id else None,
            "actor": row.actor,
            "action": row.action,
            "target_type": row.target_type,
            "target_id": row.target_id,
            "success": row.success,
            "ip": row.ip,
            "details": row.details,
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def append(
    db: Session,
    *,
    action: str,
    user_id: uuid.UUID | None = None,
    actor: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    success: bool = True,
    ip: str | None = None,
    user_agent: str | None = None,
    details: dict | None = None,
) -> AuditLog:
    # Serialise writers so the chain stays linear.
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(724001)"))
    with _local_lock:
        last = db.scalar(select(AuditLog.row_hash).order_by(AuditLog.id.desc()).limit(1))
        prev = last or GENESIS
        row = AuditLog(
            # Whole seconds: some databases (e.g. MySQL DATETIME) drop fractions,
            # which would break the hash check.
            at=utcnow().replace(microsecond=0),
            user_id=user_id,
            actor=actor,
            action=action,
            target_type=target_type,
            target_id=target_id,
            success=success,
            ip=ip,
            user_agent=(user_agent or "")[:255] or None,
            details=details,
            prev_hash=prev,
            row_hash="",
        )
        row.row_hash = _row_hash(prev, row)
        db.add(row)
        db.flush()
        return row


def search(
    db: Session,
    *,
    user_id: uuid.UUID | None = None,
    action: str | None = None,
    target_id: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    offset: int = 0,
    limit: int = 50,
) -> list[AuditLog]:
    q = select(AuditLog).order_by(AuditLog.id.desc())
    if user_id:
        q = q.where(AuditLog.user_id == user_id)
    if action:
        q = q.where(AuditLog.action == action)
    if target_id:
        q = q.where(AuditLog.target_id == target_id)
    if date_from:
        q = q.where(AuditLog.at >= date_from)
    if date_to:
        q = q.where(AuditLog.at <= date_to)
    return list(db.scalars(q.offset(offset).limit(limit)))


def iter_all(db: Session, batch: int = 1000) -> Iterator[AuditLog]:
    last_id = 0
    while True:
        rows = list(db.scalars(select(AuditLog).where(AuditLog.id > last_id).order_by(AuditLog.id).limit(batch)))
        if not rows:
            return
        yield from rows
        last_id = rows[-1].id


def verify_chain(db: Session) -> tuple[bool, int, int | None]:
    """Returns (ok, rows_checked, first_bad_row_id)."""
    prev = GENESIS
    n = 0
    for row in iter_all(db):
        n += 1
        if row.prev_hash != prev or _row_hash(prev, row) != row.row_hash:
            return False, n, row.id
        prev = row.row_hash
    return True, n, None
