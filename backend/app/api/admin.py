"""Administrator endpoints: doctor approval, audit log, settings."""
from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core import permissions as P
from app.core import security
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.deps import Ctx, require_permission
from app.models import UserStatus
from app.repositories import audit as audit_repo
from app.repositories import settings as settings_repo
from app.repositories import users as users_repo
from app.schemas.auth import UserOut
from app.services import uploads
from app.services.auth import user_out
from app.services.storage import get_storage

router = APIRouter(prefix="/api/admin", tags=["admin"])


class ReasonIn(BaseModel):
    reason: str = Field(default="", max_length=500)


def _get_user(ctx: Ctx, user_id: uuid.UUID):
    user = users_repo.get(ctx.db, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found.")
    return user


@router.get("/users", response_model=list[UserOut])
def list_users(status_filter: UserStatus | None = None, ctx: Ctx = Depends(require_permission(P.USERS_MANAGE))):
    return [user_out(u) for u in users_repo.list_users(ctx.db, status_filter)]


@router.get("/users/counts")
def user_counts(ctx: Ctx = Depends(require_permission(P.USERS_MANAGE))):
    return users_repo.count_by_status(ctx.db)


def _set_status(ctx: Ctx, user_id: uuid.UUID, new_status: UserStatus, action: str, reason: str = ""):
    user = _get_user(ctx, user_id)
    if user.id == ctx.user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot change your own account status.")
    user.status = new_status
    user.status_reason = reason or None
    if new_status == UserStatus.APPROVED:
        user.approved_by, user.approved_at = ctx.user.id, utcnow()
        user.failed_logins, user.locked_until = 0, None
    else:
        users_repo.revoke_all_for_user(ctx.db, user.id)
    ctx.audit(action, "user", user.id, details={"reason": reason} if reason else None)
    return user_out(user)


@router.post("/users/{user_id}/approve", response_model=UserOut)
def approve(user_id: uuid.UUID, ctx: Ctx = Depends(require_permission(P.USERS_MANAGE))):
    return _set_status(ctx, user_id, UserStatus.APPROVED, "admin.approve")


@router.post("/users/{user_id}/reject", response_model=UserOut)
def reject(user_id: uuid.UUID, data: ReasonIn, ctx: Ctx = Depends(require_permission(P.USERS_MANAGE))):
    if not data.reason.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Please give a reason for rejection.")
    return _set_status(ctx, user_id, UserStatus.REJECTED, "admin.reject", data.reason.strip())


@router.post("/users/{user_id}/suspend", response_model=UserOut)
def suspend(user_id: uuid.UUID, data: ReasonIn, ctx: Ctx = Depends(require_permission(P.USERS_MANAGE))):
    return _set_status(ctx, user_id, UserStatus.SUSPENDED, "admin.suspend", data.reason.strip())


@router.post("/users/{user_id}/reactivate", response_model=UserOut)
def reactivate(user_id: uuid.UUID, ctx: Ctx = Depends(require_permission(P.USERS_MANAGE))):
    return _set_status(ctx, user_id, UserStatus.APPROVED, "admin.reactivate")


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: uuid.UUID, ctx: Ctx = Depends(require_permission(P.USERS_MANAGE))):
    """Sets a one-time temporary password. Give it to the doctor in person or by
    phone; they must change it at next sign-in."""
    user = _get_user(ctx, user_id)
    temp = security.generate_temp_password()
    user.password_hash = security.hash_password(temp)
    user.password_changed_at = utcnow().replace(microsecond=0)
    user.must_change_password = True
    user.failed_logins, user.locked_until = 0, None
    users_repo.revoke_all_for_user(ctx.db, user.id)
    ctx.audit("admin.reset_password", "user", user.id)
    return {"temporary_password": temp}


@router.post("/users/{user_id}/reset-mfa", response_model=UserOut)
def reset_mfa(user_id: uuid.UUID, ctx: Ctx = Depends(require_permission(P.USERS_MANAGE))):
    user = _get_user(ctx, user_id)
    user.totp_enabled, user.totp_secret, user.backup_code_hashes, user.last_totp_step = False, None, None, None
    users_repo.revoke_all_for_user(ctx.db, user.id)
    ctx.audit("admin.reset_mfa", "user", user.id)
    return user_out(user)


# --- Audit log -----------------------------------------------------------------

def _audit_row(r) -> dict:
    return {
        "id": r.id, "at": r.at, "user_id": r.user_id, "actor": r.actor, "action": r.action,
        "target_type": r.target_type, "target_id": r.target_id, "success": r.success,
        "ip": r.ip, "user_agent": r.user_agent, "details": r.details,
    }


@router.get("/audit")
def audit_list(
    action: str | None = None,
    user_id: uuid.UUID | None = None,
    target_id: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = 1,
    page_size: int = 50,
    ctx: Ctx = Depends(require_permission(P.AUDIT_READ)),
):
    page_size = max(1, min(page_size, 200))
    rows = audit_repo.search(ctx.db, user_id=user_id, action=action, target_id=target_id,
                             date_from=date_from, date_to=date_to, offset=(max(page, 1) - 1) * page_size,
                             limit=page_size)
    return {"items": [_audit_row(r) for r in rows], "page": page, "page_size": page_size}


@router.get("/audit/export")
def audit_export(ctx: Ctx = Depends(require_permission(P.AUDIT_READ))):
    ctx.audit("admin.audit_export")
    ctx.db.commit()

    def gen():
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["id", "at", "user_id", "actor", "action", "target_type", "target_id", "success", "ip",
                    "details", "prev_hash", "row_hash"])
        for r in audit_repo.iter_all(ctx.db):
            w.writerow([r.id, r.at.isoformat(), r.user_id, r.actor, r.action, r.target_type, r.target_id,
                        r.success, r.ip, r.details, r.prev_hash, r.row_hash])
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate(0)

    return StreamingResponse(gen(), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=hims-audit-log.csv"})


@router.get("/audit/verify")
def audit_verify(ctx: Ctx = Depends(require_permission(P.AUDIT_READ))):
    ok, n, bad = audit_repo.verify_chain(ctx.db)
    return {"ok": ok, "rows_checked": n, "first_bad_row_id": bad}


# --- Settings ---------------------------------------------------------------------

class SettingsIn(BaseModel):
    hospital_name: str | None = Field(default=None, max_length=200)
    hospital_address: str | None = Field(default=None, max_length=500)
    hospital_phone: str | None = Field(default=None, max_length=64)
    hospital_email: str | None = Field(default=None, max_length=200)
    admission_types: list[str] | None = None
    severities: list[str] | None = None
    genders: list[str] | None = None
    discharge_conditions: list[str] | None = None
    mfa_required: bool | None = None
    mfa_required_doctors: bool | None = None
    idle_timeout_minutes: int | None = Field(default=None, ge=5, le=120)
    share_within_department: bool | None = None
    ai_tidy_enabled: bool | None = None
    ai_summary_agent_enabled: bool | None = None
    password_min_length: int | None = Field(default=None, ge=10, le=64)
    timezone: str | None = Field(default=None, max_length=64)


@router.get("/settings")
def get_settings_admin(ctx: Ctx = Depends(require_permission(P.SETTINGS_MANAGE))):
    values = settings_repo.get_all(ctx.db)
    values["has_logo"] = bool(values.pop("logo_storage_key", None))
    return values


@router.put("/settings")
def update_settings(data: SettingsIn, ctx: Ctx = Depends(require_permission(P.SETTINGS_MANAGE))):
    changes = data.model_dump(exclude_none=True)
    if changes.get("timezone"):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(changes["timezone"].strip())
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "Unknown time zone. Use a name like Asia/Kolkata or Europe/London.") from e
        changes["timezone"] = changes["timezone"].strip()
    for key in ("admission_types", "severities", "genders", "discharge_conditions"):
        if key in changes:
            cleaned = [" ".join(v.split())[:32] for v in changes[key] if v.strip()]
            if not cleaned:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{key} needs at least one option.")
            changes[key] = list(dict.fromkeys(cleaned))
    settings_repo.set_many(ctx.db, changes, ctx.user.id)
    ctx.audit("admin.settings_update", details={"keys": sorted(changes)})
    return get_settings_admin(ctx)


@router.post("/settings/logo")
async def upload_logo(file: UploadFile = File(...), ctx: Ctx = Depends(require_permission(P.SETTINGS_MANAGE))):
    data = await file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    clean, _ = uploads.validate_image_only(data)
    old = settings_repo.get(ctx.db, "logo_storage_key")
    key = get_storage().put(clean, prefix="branding")
    settings_repo.set_many(ctx.db, {"logo_storage_key": key}, ctx.user.id)
    if old:
        get_storage().delete(old)
    ctx.audit("admin.logo_upload")
    return {"ok": True}
