"""Patients, admissions, clinical sections, medications and attachments.

Access rules (checked on EVERY call, never trust ids from the browser):
* A doctor can read and edit admissions they own.
* If the admin turns on `share_within_department`, doctors can READ (not edit)
  admissions of colleagues in the same department.
* Users with `patients.read_all` can read everything (no default role has it).
Anything else returns 404, so ids of other doctors' patients can't be probed.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy.orm.exc import StaleDataError

from app.core import permissions as P
from app.core.crypto import blind_index, sha256_hex
from app.core.db import utcnow
from app.core.deps import Ctx
from app.models import (
    SECTIONS,
    Admission,
    AdmissionStatus,
    Attachment,
    AttachmentStatus,
    Medication,
    MedicationList,
    Patient,
)
from app.repositories import clinical as repo
from app.repositories import settings as settings_repo
from app.repositories import users as users_repo
from app.schemas import clinical as S
from app.services import uploads
from app.services.storage import get_storage

LOCKED_STATUSES = {AdmissionStatus.FINALISED, AdmissionStatus.DISCHARGED}


# --- Access helpers ------------------------------------------------------------

def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")


def can_read(ctx: Ctx, adm: Admission) -> bool:
    if ctx.user.has_permission(P.PATIENTS_READ_ALL):
        return True
    if not ctx.user.has_permission(P.PATIENTS_READ_OWN):
        return False
    if adm.doctor_user_id == ctx.user.id:
        return True
    if settings_repo.get(ctx.db, "share_within_department") and ctx.user.department:
        return (adm.department or "").lower() == ctx.user.department.lower()
    return False


def can_write(ctx: Ctx, adm: Admission) -> bool:
    return adm.doctor_user_id == ctx.user.id and ctx.user.has_permission(P.PATIENTS_EDIT)


def get_admission(ctx: Ctx, admission_id: uuid.UUID, *, write: bool = False) -> Admission:
    adm = repo.get_admission(ctx.db, admission_id)
    if adm is None or not can_read(ctx, adm) or (write and not can_write(ctx, adm)):
        ctx.audit("access.denied", "admission", admission_id, success=False)
        raise _not_found()
    return adm


def ensure_unlocked(adm: Admission) -> None:
    if adm.status in LOCKED_STATUSES:
        raise HTTPException(
            status.HTTP_423_LOCKED,
            "This discharge summary is finalised and read-only. Use 'Amend' to create a new version.",
        )


def _check_option(ctx: Ctx, key: str, value: str | None, label: str) -> None:
    if value is None:
        return
    options = settings_repo.get(ctx.db, key) or []
    if value not in options:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{label} must be one of: {', '.join(options)}.")


def _conflict(message: str, current) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, {"message": message, "current": current})


def _mark_in_progress(adm: Admission) -> None:
    # Only touch the admission row when the status really changes, so editing a
    # section doesn't invalidate the admission's version on other devices.
    if adm.status == AdmissionStatus.DRAFT:
        adm.status = AdmissionStatus.IN_PROGRESS


# --- Output builders -------------------------------------------------------------

def patient_out(p: Patient) -> S.PatientOut:
    return S.PatientOut.model_validate(p)


def section_out(sec) -> S.SectionOut:
    title, group = SECTIONS.get(sec.key, (sec.key, None))
    out = S.SectionOut.model_validate(sec)
    out.title, out.group = title, group
    return out


def list_item(adm: Admission) -> S.AdmissionListItem:
    return S.AdmissionListItem(
        id=adm.id, patient=patient_out(adm.patient), admission_type=adm.admission_type, bed_no=adm.bed_no,
        severity=adm.severity, status=adm.status, admitted_at=adm.admitted_at, discharged_at=adm.discharged_at,
        doctor_name=adm.doctor.full_name, updated_at=adm.updated_at,
    )


def detail(ctx: Ctx, adm: Admission) -> S.AdmissionDetail:
    order = list(SECTIONS)
    sections = sorted(adm.sections, key=lambda s: order.index(s.key) if s.key in order else 99)
    meds: dict[str, list[S.MedicationRow]] = {m.value: [] for m in MedicationList}
    for m in repo.list_medications(ctx.db, adm.id):
        meds[m.list_type.value].append(S.MedicationRow.model_validate(m))
    summaries = []
    for s in repo.list_summaries(ctx.db, adm.id):
        by = users_repo.get(ctx.db, s.finalised_by)
        summaries.append(S.SummaryVersionOut(
            id=s.id, version_no=s.version_no, status=s.status.value, verification_code=s.verification_code,
            finalised_at=s.finalised_at, finalised_by_name=by.full_name if by else "", content_hash=s.content_hash,
        ))
    others = [a.id for a in repo.admissions_for_patient(ctx.db, adm.patient_id) if a.id != adm.id and can_read(ctx, a)]
    return S.AdmissionDetail(
        id=adm.id, patient=patient_out(adm.patient), admission_type=adm.admission_type, bed_no=adm.bed_no,
        severity=adm.severity, department=adm.department, status=adm.status, admitted_at=adm.admitted_at,
        discharged_at=adm.discharged_at, condition_at_discharge=adm.condition_at_discharge,
        follow_up_date=adm.follow_up_date, follow_up_with=adm.follow_up_with,
        doctor_name=adm.doctor.full_name, doctor_id=adm.doctor.doctor_id, version=adm.version,
        locked=adm.status in LOCKED_STATUSES, sections=[section_out(s) for s in sections],
        attachments=[S.AttachmentOut.model_validate(a) for a in repo.list_attachments(ctx.db, adm.id)],
        medications=meds, summaries=summaries, other_admissions=others,
    )


# --- Patients & admissions ----------------------------------------------------------

def check_uhid(ctx: Ctx, uhid: str) -> dict:
    matches = repo.find_patients_by_uhid(ctx.db, uhid)
    ctx.audit("patient.uhid_check", details={"found": bool(matches)})
    if not matches:
        return {"exists": False}
    p = matches[0]
    visible = any(can_read(ctx, a) for a in repo.admissions_for_patient(ctx.db, p.id)) or p.created_by == ctx.user.id
    out = {"exists": True, "patient_id": str(p.id)}
    if visible:
        out["patient"] = patient_out(p).model_dump(mode="json")
    return out


def create_admission(ctx: Ctx, data: S.AdmissionCreate, allow_duplicate_uhid: bool = False) -> Admission:
    _check_option(ctx, "admission_types", data.admission.admission_type, "Type of admission")
    _check_option(ctx, "severities", data.admission.severity, "Severity")

    if data.patient_id:
        patient = repo.get_patient(ctx.db, data.patient_id)
        if patient is None:
            raise _not_found()
        # Linking to an existing patient is allowed when the doctor already has
        # access, or proves they know the patient's hospital number (UHID).
        known = patient.created_by == ctx.user.id or any(
            can_read(ctx, a) for a in repo.admissions_for_patient(ctx.db, patient.id)
        )
        uhid_ok = bool(data.patient and data.patient.uhid and patient.uhid
                       and blind_index(data.patient.uhid) == patient.uhid_index)
        if not (known or uhid_ok):
            raise _not_found()
        ctx.audit("patient.link_existing", "patient", patient.id)
    else:
        if data.patient is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Patient details are required.")
        _check_option(ctx, "genders", data.patient.gender, "Gender")
        if data.patient.uhid and repo.find_patients_by_uhid(ctx.db, data.patient.uhid) and not allow_duplicate_uhid:
            raise HTTPException(status.HTTP_409_CONFLICT, {
                "message": "A patient with this UHID already exists. Use the existing patient, or confirm "
                           "this is a different person.",
                "code": "duplicate_uhid",
            })
        p = data.patient
        patient = repo.add_patient(ctx.db, Patient(
            name=p.name, name_index=blind_index(p.name), uhid=p.uhid, uhid_index=blind_index(p.uhid),
            age=p.age, gender=p.gender, contact=p.contact, created_by=ctx.user.id,
        ))
        ctx.audit("patient.create", "patient", patient.id)

    a = data.admission
    adm = repo.add_admission(ctx.db, Admission(
        patient_id=patient.id, doctor_user_id=ctx.user.id, department=ctx.user.department,
        admission_type=a.admission_type, bed_no=(a.bed_no or "").strip(), severity=a.severity,
        admitted_at=a.admitted_at or utcnow(), status=AdmissionStatus.DRAFT,
    ))
    ctx.audit("admission.create", "admission", adm.id)
    return adm


def search(ctx: Ctx, f: S.SearchIn) -> dict:
    if ctx.user.has_permission(P.PATIENTS_READ_ALL):
        doctor_ids = None
    elif ctx.user.has_permission(P.PATIENTS_READ_OWN):
        doctor_ids = {ctx.user.id}
        if settings_repo.get(ctx.db, "share_within_department") and ctx.user.department:
            doctor_ids |= set(users_repo.department_peer_ids(ctx.db, ctx.user.department))
    else:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to view patients.")

    rows = repo.list_admissions(
        ctx.db, doctor_ids=doctor_ids, admission_type=f.admission_type, severity=f.severity,
        status=f.status, date_from=f.date_from, date_to=f.date_to,
    )
    rows = [r for r in rows if can_read(ctx, r)]
    if f.q and f.q.strip():
        q = " ".join(f.q.lower().split())
        rows = [
            r for r in rows
            if q in r.patient.name.lower()
            or (r.patient.uhid and q == r.patient.uhid.lower())
            or q == (r.bed_no or "").lower()
        ]
    total = len(rows)
    start = (f.page - 1) * f.page_size
    ctx.audit("admission.search", details={"results": total})
    return {"items": [list_item(r) for r in rows[start:start + f.page_size]], "total": total,
            "page": f.page, "page_size": f.page_size}


def update_admission(ctx: Ctx, admission_id: uuid.UUID, data: S.AdmissionUpdate) -> Admission:
    adm = get_admission(ctx, admission_id, write=True)
    if data.version != adm.version:
        raise _conflict("These details were changed on another device. Review the latest version.",
                        detail(ctx, adm).model_dump(mode="json"))
    clinical_change = any(
        v is not None for v in (data.patient, data.admission_type, data.bed_no, data.severity, data.admitted_at,
                                data.discharged_at, data.condition_at_discharge, data.follow_up_date,
                                data.follow_up_with)
    )
    if clinical_change:
        ensure_unlocked(adm)
    _check_option(ctx, "admission_types", data.admission_type, "Type of admission")
    _check_option(ctx, "severities", data.severity, "Severity")
    _check_option(ctx, "discharge_conditions", data.condition_at_discharge, "Condition at discharge")

    if data.patient is not None:
        _check_option(ctx, "genders", data.patient.gender, "Gender")
        p = adm.patient
        if data.patient_version is not None and data.patient_version != p.version:
            raise _conflict("Patient details were changed on another device.", detail(ctx, adm).model_dump(mode="json"))
        p.name, p.name_index = data.patient.name, blind_index(data.patient.name)
        p.uhid, p.uhid_index = data.patient.uhid, blind_index(data.patient.uhid)
        p.age, p.gender, p.contact = data.patient.age, data.patient.gender, data.patient.contact

    for field in ("admission_type", "bed_no", "severity", "admitted_at", "discharged_at",
                  "condition_at_discharge", "follow_up_date", "follow_up_with"):
        value = getattr(data, field)
        if value is not None:
            setattr(adm, field, value.strip() if isinstance(value, str) else value)
    if data.discharged_at and data.discharged_at < adm.admitted_at:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Discharge date cannot be before admission date.")

    if data.status is not None and data.status != adm.status:
        allowed = {AdmissionStatus.DRAFT, AdmissionStatus.IN_PROGRESS, AdmissionStatus.READY_FOR_REVIEW}
        if data.status not in allowed or adm.status in LOCKED_STATUSES:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "Use Finalise / Amend / Discharge to change this status.")
        adm.status = data.status
    elif clinical_change:
        _mark_in_progress(adm)
    try:
        ctx.db.flush()
    except StaleDataError as e:
        raise _conflict("These details were changed on another device.", None) from e
    ctx.audit("admission.update", "admission", adm.id)
    return adm


def soft_delete_admission(ctx: Ctx, admission_id: uuid.UUID) -> None:
    adm = repo.get_admission(ctx.db, admission_id)
    if adm is None:
        raise _not_found()
    if not ctx.user.has_permission(P.PATIENTS_DELETE) and not (
        can_write(ctx, adm) and adm.status == AdmissionStatus.DRAFT
    ):
        raise _not_found()
    adm.deleted_at = utcnow()
    ctx.audit("admission.delete", "admission", adm.id)


# --- Sections --------------------------------------------------------------------------

def update_section(ctx: Ctx, admission_id: uuid.UUID, key: str, data: S.SectionUpdate):
    if key not in SECTIONS:
        raise _not_found()
    adm = get_admission(ctx, admission_id, write=True)
    ensure_unlocked(adm)
    sec = repo.get_section(ctx.db, adm.id, key)
    if sec is None:
        raise _not_found()
    if data.version != sec.version:
        raise _conflict("This section was changed on another device (or new OCR text arrived).",
                        section_out(sec).model_dump(mode="json"))
    changed = sec.text != data.text
    sec.text = data.text
    if data.reviewed is not None:
        sec.reviewed = data.reviewed
    sec.updated_by = ctx.user.id
    sec.updated_at = utcnow()
    _mark_in_progress(adm)
    try:
        ctx.db.flush()
    except StaleDataError as e:
        raise _conflict("This section was changed on another device.", None) from e
    ctx.audit("section.update", "admission", adm.id,
              details={"section": key, "text_changed": changed, "reviewed": sec.reviewed})
    return sec


# --- Medications -------------------------------------------------------------------------

def set_medications(ctx: Ctx, admission_id: uuid.UUID, data: S.MedicationListIn) -> list[Medication]:
    adm = get_admission(ctx, admission_id, write=True)
    ensure_unlocked(adm)
    rows = [
        Medication(drug=r.drug.strip(), dose=r.dose.strip(), route=r.route.strip(), frequency=r.frequency.strip(),
                   duration=r.duration.strip(), notes=r.notes.strip(), confirmed=r.confirmed,
                   source=r.source if r.source in {"MANUAL", "OCR"} else "MANUAL")
        for r in data.rows
    ]
    repo.replace_medications(ctx.db, adm.id, data.list_type, rows)
    _mark_in_progress(adm)
    ctx.audit("medications.update", "admission", adm.id, details={"list": data.list_type.value, "rows": len(rows)})
    return repo.list_medications(ctx.db, adm.id, data.list_type)


# --- Attachments ---------------------------------------------------------------------------

def add_attachment(ctx: Ctx, admission_id: uuid.UUID, section_key: str, filename: str, data: bytes) -> Attachment:
    if section_key not in SECTIONS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown section.")
    adm = get_admission(ctx, admission_id, write=True)
    ensure_unlocked(adm)
    clean, content_type = uploads.validate_clinical_upload(data)
    key = get_storage().put(clean, prefix="attachments")
    safe_name = "".join(c for c in (filename or "upload")[:120] if c.isprintable() and c not in '\\/:*?"<>|') or "upload"
    att = repo.add_attachment(ctx.db, Attachment(
        admission_id=adm.id, section_key=section_key, original_filename=safe_name, content_type=content_type,
        size_bytes=len(clean), sha256=sha256_hex(clean), storage_key=key, status=AttachmentStatus.QUEUED,
        uploaded_by=ctx.user.id,
    ))
    _mark_in_progress(adm)
    ctx.audit("attachment.upload", "attachment", att.id, details={"admission": str(adm.id), "section": section_key})
    return att


def get_attachment(ctx: Ctx, attachment_id: uuid.UUID, *, write: bool = False) -> tuple[Attachment, Admission]:
    att = repo.get_attachment(ctx.db, attachment_id)
    if att is None:
        raise _not_found()
    adm = get_admission(ctx, att.admission_id, write=write)
    return att, adm


def retry_attachment(ctx: Ctx, attachment_id: uuid.UUID) -> Attachment:
    att, adm = get_attachment(ctx, attachment_id, write=True)
    ensure_unlocked(adm)
    att.status, att.error, att.attempts, att.applied_to_section = AttachmentStatus.QUEUED, None, 0, False
    att.updated_at = utcnow()
    ctx.audit("attachment.retry_ocr", "attachment", att.id)
    return att


def delete_attachment(ctx: Ctx, attachment_id: uuid.UUID) -> None:
    att, adm = get_attachment(ctx, attachment_id, write=True)
    ensure_unlocked(adm)
    att.deleted_at = utcnow()
    att.updated_at = utcnow()
    ctx.audit("attachment.delete", "attachment", att.id)


def now() -> datetime:
    return utcnow()
