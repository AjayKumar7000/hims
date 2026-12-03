"""Patients, admissions, sections, medications, attachments, OCR results, summaries."""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.crypto import blind_index
from app.core.db import utcnow
from app.models import (
    SECTIONS,
    Admission,
    AdmissionStatus,
    Attachment,
    AttachmentStatus,
    ClinicalSection,
    DischargeSummary,
    Medication,
    MedicationList,
    OCRResult,
    Patient,
)

# --- Patients ----------------------------------------------------------------


def add_patient(db: Session, patient: Patient) -> Patient:
    db.add(patient)
    db.flush()
    return patient


def get_patient(db: Session, patient_id: uuid.UUID) -> Patient | None:
    p = db.get(Patient, patient_id)
    return p if p and p.deleted_at is None else None


def find_patients_by_uhid(db: Session, uhid: str) -> list[Patient]:
    idx = blind_index(uhid)
    if not idx:
        return []
    return list(db.scalars(select(Patient).where(Patient.uhid_index == idx, Patient.deleted_at.is_(None))))


# --- Admissions ----------------------------------------------------------------


def add_admission(db: Session, admission: Admission) -> Admission:
    db.add(admission)
    db.flush()
    for key in SECTIONS:
        db.add(ClinicalSection(admission_id=admission.id, key=key, text=""))
    db.flush()
    db.refresh(admission)
    return admission


def get_admission(db: Session, admission_id: uuid.UUID) -> Admission | None:
    a = db.get(Admission, admission_id)
    return a if a and a.deleted_at is None else None


def list_admissions(
    db: Session,
    *,
    doctor_ids: Iterable[uuid.UUID] | None,
    admission_type: str | None = None,
    severity: str | None = None,
    status: AdmissionStatus | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    bed_no: str | None = None,
    uhid_index: str | None = None,
    name_index: str | None = None,
) -> list[Admission]:
    """Filters that can run in the database. Name substring search on the
    encrypted name happens in the service layer after decryption."""
    q = select(Admission).join(Patient).where(Admission.deleted_at.is_(None), Patient.deleted_at.is_(None))
    if doctor_ids is not None:
        q = q.where(Admission.doctor_user_id.in_(list(doctor_ids)))
    if admission_type:
        q = q.where(Admission.admission_type == admission_type)
    if severity:
        q = q.where(Admission.severity == severity)
    if status:
        q = q.where(Admission.status == status)
    if date_from:
        q = q.where(Admission.admitted_at >= date_from)
    if date_to:
        q = q.where(Admission.admitted_at <= date_to)
    if bed_no:
        q = q.where(func.lower(Admission.bed_no) == bed_no.strip().lower())
    if uhid_index or name_index:
        conds = []
        if uhid_index:
            conds.append(Patient.uhid_index == uhid_index)
        if name_index:
            conds.append(Patient.name_index == name_index)
        q = q.where(or_(*conds))
    return list(db.scalars(q.order_by(Admission.admitted_at.desc())).unique())


def admissions_for_patient(db: Session, patient_id: uuid.UUID) -> list[Admission]:
    return list(
        db.scalars(
            select(Admission)
            .where(Admission.patient_id == patient_id, Admission.deleted_at.is_(None))
            .order_by(Admission.admitted_at.desc())
        ).unique()
    )


def change_marker(db: Session, admission_id: uuid.UUID) -> str:
    """A cheap fingerprint that changes whenever anything on the admission changes.
    Used for live updates (works across processes, any database)."""
    a = db.scalar(select(func.max(Admission.updated_at)).where(Admission.id == admission_id))
    s = db.scalar(select(func.max(ClinicalSection.updated_at)).where(ClinicalSection.admission_id == admission_id))
    t = db.scalar(select(func.max(Attachment.updated_at)).where(Attachment.admission_id == admission_id))
    m = db.scalar(select(func.count(Medication.id)).where(Medication.admission_id == admission_id))
    d = db.scalar(select(func.count(DischargeSummary.id)).where(DischargeSummary.admission_id == admission_id))
    return f"{a}|{s}|{t}|{m}|{d}"


# --- Sections ------------------------------------------------------------------


def get_section(db: Session, admission_id: uuid.UUID, key: str) -> ClinicalSection | None:
    return db.scalar(
        select(ClinicalSection).where(ClinicalSection.admission_id == admission_id, ClinicalSection.key == key)
    )


# --- Medications -----------------------------------------------------------------


def list_medications(db: Session, admission_id: uuid.UUID, list_type: MedicationList | None = None) -> list[Medication]:
    q = select(Medication).where(Medication.admission_id == admission_id)
    if list_type:
        q = q.where(Medication.list_type == list_type)
    return list(db.scalars(q.order_by(Medication.list_type, Medication.sort_order, Medication.created_at)))


def replace_medications(db: Session, admission_id: uuid.UUID, list_type: MedicationList, rows: list[Medication]) -> None:
    db.execute(delete(Medication).where(Medication.admission_id == admission_id, Medication.list_type == list_type))
    for i, row in enumerate(rows):
        row.admission_id = admission_id
        row.list_type = list_type
        row.sort_order = i
        db.add(row)
    db.flush()


def add_medications(db: Session, rows: list[Medication]) -> None:
    for r in rows:
        db.add(r)
    db.flush()


# --- Attachments --------------------------------------------------------------------


def add_attachment(db: Session, att: Attachment) -> Attachment:
    db.add(att)
    db.flush()
    return att


def get_attachment(db: Session, attachment_id: uuid.UUID) -> Attachment | None:
    a = db.get(Attachment, attachment_id)
    return a if a and a.deleted_at is None else None


def list_attachments(db: Session, admission_id: uuid.UUID) -> list[Attachment]:
    return list(
        db.scalars(
            select(Attachment)
            .where(Attachment.admission_id == admission_id, Attachment.deleted_at.is_(None))
            .order_by(Attachment.created_at)
        )
    )


def claim_next_attachment(db: Session, max_attempts: int, stale_after: timedelta) -> Attachment | None:
    """Atomically claim one queued job (or a stale one whose worker died).

    The conditional UPDATE means two workers can never claim the same job,
    on any database.
    """
    now = utcnow()
    candidates = db.scalars(
        select(Attachment.id)
        .where(
            Attachment.deleted_at.is_(None),
            Attachment.attempts < max_attempts,
            or_(
                Attachment.status == AttachmentStatus.QUEUED,
                and_(
                    Attachment.status == AttachmentStatus.PROCESSING,
                    Attachment.processing_started_at < now - stale_after,
                ),
            ),
        )
        .order_by(Attachment.created_at)
        .limit(5)
    ).all()
    for att_id in candidates:
        res = db.execute(
            update(Attachment)
            .where(
                Attachment.id == att_id,
                or_(
                    Attachment.status == AttachmentStatus.QUEUED,
                    and_(
                        Attachment.status == AttachmentStatus.PROCESSING,
                        Attachment.processing_started_at < now - stale_after,
                    ),
                ),
            )
            .values(
                status=AttachmentStatus.PROCESSING,
                processing_started_at=now,
                attempts=Attachment.attempts + 1,
                updated_at=now,
            )
        )
        if res.rowcount == 1:
            db.commit()
            return db.get(Attachment, att_id)
    db.rollback()
    return None


def add_ocr_result(db: Session, result: OCRResult) -> OCRResult:
    db.add(result)
    db.flush()
    return result


def latest_ocr(db: Session, attachment_id: uuid.UUID) -> OCRResult | None:
    return db.scalar(
        select(OCRResult).where(OCRResult.attachment_id == attachment_id).order_by(OCRResult.created_at.desc()).limit(1)
    )


def count_unreviewed_ocr(db: Session, admission_id: uuid.UUID) -> int:
    """Sections that received OCR text and have not been marked reviewed."""
    return db.scalar(
        select(func.count(func.distinct(ClinicalSection.id)))
        .select_from(ClinicalSection)
        .join(
            Attachment,
            and_(Attachment.admission_id == ClinicalSection.admission_id, Attachment.section_key == ClinicalSection.key),
        )
        .where(
            ClinicalSection.admission_id == admission_id,
            ClinicalSection.reviewed.is_(False),
            Attachment.applied_to_section.is_(True),
            Attachment.deleted_at.is_(None),
        )
    ) or 0


# --- Summaries ---------------------------------------------------------------------


def list_summaries(db: Session, admission_id: uuid.UUID) -> list[DischargeSummary]:
    return list(
        db.scalars(
            select(DischargeSummary)
            .where(DischargeSummary.admission_id == admission_id)
            .order_by(DischargeSummary.version_no.desc())
        )
    )


def get_summary(db: Session, summary_id: uuid.UUID) -> DischargeSummary | None:
    return db.get(DischargeSummary, summary_id)


def get_summary_by_code(db: Session, code: str) -> DischargeSummary | None:
    return db.scalar(select(DischargeSummary).where(DischargeSummary.verification_code == code))


def next_summary_version(db: Session, admission_id: uuid.UUID) -> int:
    current = db.scalar(
        select(func.max(DischargeSummary.version_no)).where(DischargeSummary.admission_id == admission_id)
    )
    return (current or 0) + 1


def add_summary(db: Session, summary: DischargeSummary) -> DischargeSummary:
    db.add(summary)
    db.flush()
    return summary
