from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import Response as RawResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import Ctx, get_ctx, get_current_user
from app.core.ratelimit import enforce
from app.models import User
from app.schemas.auth import (
    ChangePasswordIn,
    LoginIn,
    LoginOut,
    MfaEnableIn,
    MfaSetupIn,
    MfaVerifyIn,
    RegisterIn,
    UserOut,
)
from app.services import auth as auth_service
from app.services import uploads
from app.services.storage import get_storage

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", status_code=201)
def register(data: RegisterIn, request: Request, db: Session = Depends(get_db)):
    enforce(request, "register", 5)
    auth_service.register(db, request, data)
    return {"message": "Registration received. You can sign in once an administrator approves your account."}


@router.post("/login", response_model=LoginOut)
def login(data: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    enforce(request, "login", get_settings().login_rate_per_minute)
    return auth_service.login(db, request, response, data.doctor_id, data.password)


@router.post("/mfa/verify", response_model=LoginOut)
def mfa_verify(data: MfaVerifyIn, request: Request, response: Response, db: Session = Depends(get_db)):
    enforce(request, "login", get_settings().login_rate_per_minute)
    return auth_service.verify_mfa(db, request, response, data.mfa_token, data.code)


@router.post("/mfa/setup")
def mfa_setup(data: MfaSetupIn, request: Request, db: Session = Depends(get_db)):
    enforce(request, "login", get_settings().login_rate_per_minute)
    return auth_service.mfa_setup(db, data.mfa_token)


@router.post("/mfa/enable", response_model=LoginOut)
def mfa_enable(data: MfaEnableIn, request: Request, response: Response, db: Session = Depends(get_db)):
    enforce(request, "login", get_settings().login_rate_per_minute)
    return auth_service.mfa_enable(db, request, response, data.mfa_token, data.code)


@router.post("/refresh", response_model=UserOut)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    try:
        user = auth_service.refresh(db, request, response)
    except HTTPException:
        auth_service.clear_cookies(response)
        raise
    return auth_service.user_out(user)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    auth_service.logout(db, request, response)
    response.status_code = 204
    return response


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return auth_service.user_out(user)


@router.post("/change-password", status_code=204)
def change_password(data: ChangePasswordIn, request: Request, response: Response,
                    db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    enforce(request, "login", get_settings().login_rate_per_minute)
    auth_service.change_password(db, request, response, user, data.current_password, data.new_password)
    response.status_code = 204
    return response


@router.post("/signature", response_model=UserOut)
async def upload_signature(file: UploadFile = File(...), ctx: Ctx = Depends(get_ctx)):
    data = await file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    clean, _ = uploads.validate_image_only(data)
    old = ctx.user.signature_storage_key
    ctx.user.signature_storage_key = get_storage().put(clean, prefix="signatures")
    if old:
        get_storage().delete(old)
    ctx.audit("user.signature_upload", "user", ctx.user.id)
    return auth_service.user_out(ctx.user)


@router.get("/signature")
def get_signature(ctx: Ctx = Depends(get_ctx)):
    if not ctx.user.signature_storage_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No signature uploaded.")
    return RawResponse(get_storage().get(ctx.user.signature_storage_key), media_type="image/png",
                       headers={"Cache-Control": "no-store"})
