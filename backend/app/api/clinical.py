"""Doctor-facing endpoints: patients, admissions, sections, uploads, summaries."""
from __future__ import annotations

import asyncio
import json
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response, StreamingResponse

from app.core import permissions as P
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.deps import Ctx, get_ctx, require_permission
from app.core.ratelimit import enforce
from app.models import SECTIONS
from app.repositories import clinical as repo
from app.repositories import settings as settings_repo
from app.schemas import clinical as S
from app.services import ai
from app.services import clinical as svc
from app.services import summary as summary_svc
from app.services import summary_agent
from app.services.storage import get_storage

router = APIRouter(prefix="/api", tags=["clinical"])

NO_STORE = {"Cache-Control": "no-store"}


@router.get("/options")
def options(ctx: Ctx = Depends(get_ctx)):
    """Dropdown options and other non-secret settings for the logged-in user."""
    values = settings_repo.get_all(ctx.db)
    out = {k: values[k] for k in settings_repo.PUBLIC_KEYS}
    out["sections"] = [{"key": k, "title": t, "group": g} for k, (t, g) in SECTIONS.items()]
    return out


# --- Patients & admissions ---------------------------------------------------------

@router.post("/patients/check-uhid")
def check_uhid(data: S.UhidCheckIn, ctx: Ctx = Depends(require_permission(P.PATIENTS_CREATE))):
    return svc.check_uhid(ctx, data.uhid)


@router.post("/admissions", response_model=S.AdmissionDetail, status_code=201)
def create_admission(data: S.AdmissionCreate, allow_duplicate_uhid: bool = False,
                     ctx: Ctx = Depends(require_permission(P.PATIENTS_CREATE))):
    adm = svc.create_admission(ctx, data, allow_duplicate_uhid)
    return svc.detail(ctx, adm)


@router.post("/admissions/search")
def search(data: S.SearchIn, ctx: Ctx = Depends(get_ctx)):
    # POST (not GET) so names and UHIDs never appear in URLs or proxy logs.
    return svc.search(ctx, data)


@router.get("/admissions/{admission_id}", response_model=S.AdmissionDetail)
def get_admission(admission_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    adm = svc.get_admission(ctx, admission_id)
    ctx.audit("admission.view", "admission", adm.id)
    return svc.detail(ctx, adm)


@router.patch("/admissions/{admission_id}", response_model=S.AdmissionDetail)
def update_admission(admission_id: uuid.UUID, data: S.AdmissionUpdate, ctx: Ctx = Depends(get_ctx)):
    adm = svc.update_admission(ctx, admission_id, data)
    return svc.detail(ctx, adm)


@router.delete("/admissions/{admission_id}", status_code=204)
def delete_admission(admission_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    svc.soft_delete_admission(ctx, admission_id)
    return Response(status_code=204)


@router.put("/admissions/{admission_id}/sections/{key}", response_model=S.SectionOut)
def update_section(admission_id: uuid.UUID, key: str, data: S.SectionUpdate, ctx: Ctx = Depends(get_ctx)):
    return svc.section_out(svc.update_section(ctx, admission_id, key, data))


@router.post("/admissions/{admission_id}/sections/{key}/tidy", response_model=S.TidyOut)
def tidy_section(admission_id: uuid.UUID, key: str, ctx: Ctx = Depends(get_ctx)):
    if not settings_repo.get(ctx.db, "ai_tidy_enabled"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "AI tidy-up is turned off by the administrator.")
    adm = svc.get_admission(ctx, admission_id, write=True)
    sec = repo.get_section(ctx.db, adm.id, key)
    if sec is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    suggestion, model = ai.tidy(SECTIONS[key][0], sec.text)
    ctx.audit("section.ai_tidy", "admission", adm.id, details={"section": key, "model": model})
    return S.TidyOut(original=sec.text, suggestion=suggestion, model=model)


@router.put("/admissions/{admission_id}/medications", response_model=list[S.MedicationRow])
def set_medications(admission_id: uuid.UUID, data: S.MedicationListIn, ctx: Ctx = Depends(get_ctx)):
    return [S.MedicationRow.model_validate(m) for m in svc.set_medications(ctx, admission_id, data)]


# --- Attachments ---------------------------------------------------------------------

@router.post("/admissions/{admission_id}/attachments", response_model=S.AttachmentOut, status_code=201)
async def upload(admission_id: uuid.UUID, request: Request, section_key: str = Form(...),
                 file: UploadFile = File(...), ctx: Ctx = Depends(get_ctx)):
    enforce(request, "upload", get_settings().upload_rate_per_minute)
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"File is larger than {get_settings().max_upload_mb} MB.")
    att = svc.add_attachment(ctx, admission_id, section_key, file.filename or "upload", data)
    return S.AttachmentOut.model_validate(att)


@router.get("/attachments/{attachment_id}/file")
def attachment_file(attachment_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    att, _ = svc.get_attachment(ctx, attachment_id)
    ctx.audit("attachment.view", "attachment", att.id)
    return Response(get_storage().get(att.storage_key), media_type=att.content_type,
                    headers={**NO_STORE, "Content-Disposition": "inline",
                             "Content-Security-Policy": "default-src 'none'; sandbox"})


@router.get("/attachments/{attachment_id}/ocr", response_model=S.OCROut)
def attachment_ocr(attachment_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    att, _ = svc.get_attachment(ctx, attachment_id)
    ocr = repo.latest_ocr(ctx.db, att.id)
    if ocr is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "OCR result not available yet.")
    return S.OCROut(attachment_id=att.id, provider=ocr.provider, raw_text=ocr.raw_text, confidence=ocr.confidence,
                    low_confidence_words=ocr.low_confidence_words or [], page_count=ocr.page_count,
                    duration_ms=ocr.duration_ms, created_at=ocr.created_at)


@router.post("/attachments/{attachment_id}/retry", response_model=S.AttachmentOut)
def retry(attachment_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    return S.AttachmentOut.model_validate(svc.retry_attachment(ctx, attachment_id))


@router.delete("/attachments/{attachment_id}", status_code=204)
def delete_attachment(attachment_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    svc.delete_attachment(ctx, attachment_id)
    return Response(status_code=204)


# --- Discharge summary ---------------------------------------------------------------

@router.get("/admissions/{admission_id}/summary/preview")
def summary_preview(admission_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    return summary_svc.preview(ctx, admission_id)


@router.post("/admissions/{admission_id}/summary/ai-draft")
def summary_ai_draft(admission_id: uuid.UUID, request: Request, ctx: Ctx = Depends(get_ctx)):
    """The local AI model reads all sections and SUGGESTS text. Nothing is saved here."""
    if not settings_repo.get(ctx.db, "ai_summary_agent_enabled"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The AI summary agent is turned off by the administrator.")
    enforce(request, "ai_draft", 5)
    return summary_agent.draft(ctx, admission_id)


@router.get("/admissions/{admission_id}/summary/draft.pdf")
def summary_draft_pdf(admission_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    pdf = summary_svc.draft_pdf(ctx, admission_id)
    return Response(pdf, media_type="application/pdf",
                    headers={**NO_STORE, "Content-Disposition": 'inline; filename="discharge-summary-DRAFT.pdf"'})


@router.post("/admissions/{admission_id}/summary/finalise", response_model=S.AdmissionDetail)
def finalise(admission_id: uuid.UUID, data: S.FinaliseIn, ctx: Ctx = Depends(get_ctx)):
    summary_svc.finalise(ctx, admission_id, data.version, data.acknowledge_incomplete)
    return svc.detail(ctx, svc.get_admission(ctx, admission_id))


@router.post("/admissions/{admission_id}/summary/amend", response_model=S.AdmissionDetail)
def amend(admission_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    return svc.detail(ctx, summary_svc.amend(ctx, admission_id))


@router.post("/admissions/{admission_id}/discharge", response_model=S.AdmissionDetail)
def discharge(admission_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    return svc.detail(ctx, summary_svc.mark_discharged(ctx, admission_id))


@router.get("/summaries/{summary_id}/pdf")
def summary_pdf(summary_id: uuid.UUID, ctx: Ctx = Depends(get_ctx)):
    pdf, summary = summary_svc.summary_pdf(ctx, summary_id)
    name = f"discharge-summary-v{summary.version_no}-{summary.verification_code}.pdf"
    return Response(pdf, media_type="application/pdf",
                    headers={**NO_STORE, "Content-Disposition": f'inline; filename="{name}"'})


# --- Live updates (Server-Sent Events) -----------------------------------------------

@router.get("/admissions/{admission_id}/events")
async def events(admission_id: uuid.UUID, request: Request, ctx: Ctx = Depends(get_ctx)):
    svc.get_admission(ctx, admission_id)  # access check
    ctx.db.commit()

    async def stream():
        last = None
        loops = 0
        while not await request.is_disconnected() and loops < 1800:  # ~1 h, then client reconnects
            with SessionLocal() as db:
                marker = await asyncio.to_thread(repo.change_marker, db, admission_id)
            if marker != last:
                if last is not None:
                    yield f"event: changed\ndata: {json.dumps({'admission_id': str(admission_id)})}\n\n"
                last = marker
            else:
                yield ": keep-alive\n\n"
            loops += 1
            await asyncio.sleep(2)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={**NO_STORE, "X-Accel-Buffering": "no"})


# --- Public verification --------------------------------------------------------------

public_router = APIRouter(prefix="/api/public", tags=["public"])


@public_router.get("/verify/{code}")
def verify(code: str, request: Request):
    enforce(request, "verify", 20)
    with SessionLocal() as db:
        return summary_svc.verify(db, code)


@public_router.get("/health")
def health(deep: bool = Query(False)):
    out = {"status": "ok"}
    if deep:
        from app.ocr.factory import get_provider

        ok, msg = get_provider().is_available()
        out["ocr"] = {"ok": ok, "message": msg, "provider": get_settings().ocr_provider}
    return out
