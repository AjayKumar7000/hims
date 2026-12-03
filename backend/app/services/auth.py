"""Registration, login, two-factor authentication and sessions."""
from __future__ import annotations

import io
import uuid
from base64 import b64encode
from datetime import timedelta

import qrcode
import qrcode.image.svg
from fastapi import HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import get_settings
from app.core.db import utcnow
from app.core import permissions as P
from app.core.deps import ACCESS_COOKIE, CSRF_COOKIE, REFRESH_COOKIE
from app.core.ratelimit import client_ip
from app.models import RefreshToken, User, UserStatus
from app.repositories import audit as audit_repo
from app.repositories import settings as settings_repo
from app.repositories import users as users_repo
from app.schemas.auth import RegisterIn, UserOut

GENERIC_LOGIN_ERROR = "Incorrect Doctor ID or password."
MFA_TOKEN_MINUTES = 5


ADMIN_PERMISSIONS = (P.USERS_MANAGE, P.SETTINGS_MANAGE, P.AUDIT_READ)


def is_admin_account(user: User) -> bool:
    return any(user.has_permission(p) for p in ADMIN_PERMISSIONS)


def mfa_applies(db: Session, user: User) -> bool:
    """Two-step sign-in: always for admin accounts (when 'mfa_required' is on);
    for doctors only when the admin turns on 'mfa_required_doctors'."""
    if is_admin_account(user):
        return bool(settings_repo.get(db, "mfa_required")) or user.totp_enabled
    return bool(settings_repo.get(db, "mfa_required_doctors"))


def user_out(user: User) -> UserOut:
    out = UserOut.model_validate(user)
    out.has_signature = bool(user.signature_storage_key)
    out.permissions = sorted(user.role.permission_codes)
    return out


def _audit(db: Session, request: Request, action: str, user: User | None = None, success: bool = True,
           actor: str | None = None, details: dict | None = None) -> None:
    audit_repo.append(
        db, action=action, user_id=user.id if user else None, actor=(user.doctor_id if user else actor),
        target_type="user", target_id=str(user.id) if user else None, success=success,
        ip=client_ip(request), user_agent=request.headers.get("user-agent", ""), details=details,
    )


# --- Registration ------------------------------------------------------------

def register(db: Session, request: Request, data: RegisterIn) -> User:
    min_len = int(settings_repo.get(db, "password_min_length") or 12)
    problems = security.password_problems(
        data.password, min_length=min_len,
        personal=[data.doctor_id, data.email.split("@")[0], *data.full_name.split()],
    )
    if problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, " ".join(problems))
    if users_repo.get_by_doctor_id(db, data.doctor_id) or users_repo.get_by_email(db, data.email):
        # Same message either way, so the form can't be used to discover accounts.
        _audit(db, request, "auth.register", success=False, actor=data.doctor_id, details={"reason": "duplicate"})
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this Doctor ID or email already exists.")
    role = users_repo.get_role(db, "DOCTOR")
    if role is None:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "System is not initialised (run seed).")
    user = users_repo.add(db, User(
        doctor_id=data.doctor_id, full_name=data.full_name, email=data.email.lower(), phone=data.phone,
        department=data.department, password_hash=security.hash_password(data.password),
        status=UserStatus.PENDING, role_id=role.id,
    ))
    _audit(db, request, "auth.register", user)
    return user


# --- Login -------------------------------------------------------------------

def login(db: Session, request: Request, response: Response, doctor_id: str, password: str) -> dict:
    s = get_settings()
    user = users_repo.get_by_doctor_id(db, doctor_id)
    now = utcnow()

    if user and user.locked_until and user.locked_until > now:
        security.verify_password(password, None)  # equal timing
        _audit(db, request, "auth.login", user, success=False, details={"reason": "locked"})
        mins = max(1, int((user.locked_until - now).total_seconds() // 60) + 1)
        raise HTTPException(status.HTTP_423_LOCKED, f"Too many failed attempts. Try again in {mins} minute(s).")

    if not security.verify_password(password, user.password_hash if user else None):
        if user:
            user.failed_logins += 1
            if user.failed_logins >= s.max_failed_logins:
                user.locked_until = now + timedelta(minutes=s.lockout_minutes)
                user.failed_logins = 0
                _audit(db, request, "auth.lockout", user, success=False)
        _audit(db, request, "auth.login", user, success=False, actor=doctor_id, details={"reason": "bad_password"})
        db.commit()  # keep the failure count even though we raise
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GENERIC_LOGIN_ERROR)

    assert user is not None
    user.failed_logins = 0
    user.locked_until = None
    if security.needs_rehash(user.password_hash):
        user.password_hash = security.hash_password(password)

    if user.status != UserStatus.APPROVED:
        _audit(db, request, "auth.login", user, success=False, details={"reason": user.status.value})
        db.commit()
        msg = {
            UserStatus.PENDING: "Your account is awaiting administrator approval.",
            UserStatus.REJECTED: "Your registration was not approved."
            + (f" Reason: {user.status_reason}" if user.status_reason else "")
            + " Please contact the administrator.",
            UserStatus.SUSPENDED: "Your account is suspended. Please contact the administrator.",
        }[user.status]
        raise HTTPException(status.HTTP_403_FORBIDDEN, msg)

    if not mfa_applies(db, user):
        # Doctors sign in with Doctor ID + password only (unless the admin turns
        # "two-step sign-in for doctors" on in Settings).
        start_session(db, request, response, user)
        return {"status": "ok", "user": user_out(user)}

    _audit(db, request, "auth.password_ok", user)
    if user.totp_enabled:
        return {"status": "mfa_required", "mfa_token": security.create_token(user.id, "mfa", MFA_TOKEN_MINUTES)}
    return {"status": "mfa_setup_required",
            "mfa_token": security.create_token(user.id, "mfa_setup", MFA_TOKEN_MINUTES * 2)}


def _user_from_mfa_token(db: Session, token: str, purpose: str) -> User:
    data = security.decode_token(token, purpose)
    if not data:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This sign-in step has expired. Please sign in again.")
    user = users_repo.get(db, uuid.UUID(data["sub"]))
    if user is None or user.status != UserStatus.APPROVED:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in again.")
    return user


def verify_mfa(db: Session, request: Request, response: Response, token: str, code: str) -> dict:
    user = _user_from_mfa_token(db, token, "mfa")
    if user.locked_until and user.locked_until > utcnow():
        raise HTTPException(status.HTTP_423_LOCKED, "Too many failed attempts. Try again later.")
    step = security.verify_totp(user.totp_secret or "", code, user.last_totp_step)
    used_backup = False
    if step is None and "-" in code and user.backup_code_hashes:
        remaining = security.use_backup_code(code, list(user.backup_code_hashes))
        if remaining is not None:
            user.backup_code_hashes = remaining
            used_backup = True
    if step is None and not used_backup:
        user.failed_logins += 1
        if user.failed_logins >= get_settings().max_failed_logins:
            user.locked_until = utcnow() + timedelta(minutes=get_settings().lockout_minutes)
            user.failed_logins = 0
        _audit(db, request, "auth.mfa", user, success=False)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect code.")
    if step is not None:
        user.last_totp_step = step
    user.failed_logins = 0
    _audit(db, request, "auth.mfa", user, details={"backup_code": used_backup})
    start_session(db, request, response, user)
    return {"status": "ok", "user": user_out(user)}


def mfa_setup(db: Session, token: str) -> dict:
    user = _user_from_mfa_token(db, token, "mfa_setup")
    if user.totp_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Two-factor authentication is already set up.")
    if not user.totp_secret:
        user.totp_secret = security.new_totp_secret()
    hospital = settings_repo.get(db, "hospital_name") or "HIMS"
    uri = security.totp_uri(user.totp_secret, user.doctor_id, f"HIMS ({hospital})")
    img = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage)
    buf = io.BytesIO()
    img.save(buf)
    return {
        "secret": user.totp_secret,
        "qr_svg_data_uri": "data:image/svg+xml;base64," + b64encode(buf.getvalue()).decode(),
    }


def mfa_enable(db: Session, request: Request, response: Response, token: str, code: str) -> dict:
    user = _user_from_mfa_token(db, token, "mfa_setup")
    if not user.totp_secret:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Start the setup first.")
    step = security.verify_totp(user.totp_secret, code, None)
    if step is None:
        _audit(db, request, "auth.mfa_enable", user, success=False)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect code. Check your phone's time is correct.")
    codes, hashes = security.new_backup_codes()
    user.totp_enabled = True
    user.last_totp_step = step
    user.backup_code_hashes = hashes
    _audit(db, request, "auth.mfa_enable", user)
    start_session(db, request, response, user)
    return {"status": "ok", "user": user_out(user), "backup_codes": codes}


# --- Sessions -------------------------------------------------------------------

def _set_cookie(response: Response, name: str, value: str, max_age: int, path: str = "/", httponly: bool = True):
    s = get_settings()
    response.set_cookie(
        name, value, max_age=max_age, path=path, domain=s.cookie_domain,
        secure=s.cookie_secure, httponly=httponly, samesite="strict",
    )


def _issue(db: Session, request: Request, response: Response, user: User,
           family_id: uuid.UUID, family_started) -> None:
    s = get_settings()
    idle = int(settings_repo.get(db, "idle_timeout_minutes") or s.idle_timeout_minutes)
    access = security.create_token(
        user.id, "access", s.access_token_minutes, {"pwd": int(user.password_changed_at.timestamp())}
    )
    raw, h = security.new_refresh_token()
    users_repo.add_refresh(db, RefreshToken(
        user_id=user.id, token_hash=h, family_id=family_id, family_started_at=family_started,
        expires_at=utcnow() + timedelta(minutes=idle), ip=client_ip(request),
        user_agent=request.headers.get("user-agent", "")[:255],
    ))
    _set_cookie(response, ACCESS_COOKIE, access, s.access_token_minutes * 60)
    _set_cookie(response, REFRESH_COOKIE, raw, idle * 60, path="/api/auth")


def start_session(db: Session, request: Request, response: Response, user: User) -> None:
    user.last_login_at = utcnow()
    now = utcnow()
    _issue(db, request, response, user, uuid.uuid4(), now)
    _audit(db, request, "auth.login", user)


def refresh(db: Session, request: Request, response: Response) -> User:
    s = get_settings()
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.")
    token = users_repo.get_refresh_by_hash(db, security.hash_refresh(raw))
    now = utcnow()
    if token is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.")
    user = users_repo.get(db, token.user_id)
    if token.revoked_at is not None:
        # A rotated token was used again: possible theft. Kill the whole session family.
        users_repo.revoke_family(db, token.family_id)
        _audit(db, request, "auth.refresh_reuse", user, success=False)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session ended for security reasons. Please sign in again.")
    if token.expires_at <= now:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "You were signed out after a period of inactivity.")
    if token.family_started_at + timedelta(hours=s.absolute_session_hours) <= now:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has ended. Please sign in again.")
    if user is None or user.status != UserStatus.APPROVED:
        users_repo.revoke_family(db, token.family_id)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.")
    users_repo.revoke(db, token, now)
    _issue(db, request, response, user, token.family_id, token.family_started_at)
    return user


def logout(db: Session, request: Request, response: Response) -> None:
    raw = request.cookies.get(REFRESH_COOKIE)
    if raw:
        token = users_repo.get_refresh_by_hash(db, security.hash_refresh(raw))
        if token:
            users_repo.revoke_family(db, token.family_id)
            _audit(db, request, "auth.logout", users_repo.get(db, token.user_id))
    clear_cookies(response)


def clear_cookies(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(ACCESS_COOKIE, path="/", domain=s.cookie_domain)
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth", domain=s.cookie_domain)
    response.delete_cookie(CSRF_COOKIE, path="/", domain=s.cookie_domain)


def change_password(db: Session, request: Request, response: Response, user: User,
                    current: str, new: str) -> None:
    if not security.verify_password(current, user.password_hash):
        _audit(db, request, "auth.change_password", user, success=False)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Current password is incorrect.")
    min_len = int(settings_repo.get(db, "password_min_length") or 12)
    problems = security.password_problems(
        new, min_length=min_len, personal=[user.doctor_id, user.email.split("@")[0], *user.full_name.split()]
    )
    if security.verify_password(new, user.password_hash):
        problems.append("New password must be different from the current one.")
    if problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, " ".join(problems))
    user.password_hash = security.hash_password(new)
    user.password_changed_at = utcnow().replace(microsecond=0)
    user.must_change_password = False
    users_repo.revoke_all_for_user(db, user.id)
    _audit(db, request, "auth.change_password", user)
    _issue(db, request, response, user, uuid.uuid4(), utcnow())
