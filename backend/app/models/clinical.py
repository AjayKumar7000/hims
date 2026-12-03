from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.crypto import EncryptedJSON, EncryptedText
from app.core.db import Base, UTCDateTime, utcnow
from app.models.enums import AdmissionStatus, AttachmentStatus, MedicationList, SummaryStatus


class Patient(Base):
    __tablename__ = "patients"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(EncryptedText)
    name_index: Mapped[str] = mapped_column(String(64), index=True)  # exact-match lookup
    uhid: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)
    uhid_index: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    age: Mapped[int] = mapped_column(Integer)
    gender: Mapped[str] = mapped_column(String(16))
    contact: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)

    admissions: Mapped[list[Admission]] = relationship(back_populates="patient")

    __mapper_args__ = {"version_id_col": version}


class Admission(Base):
    """One hospital stay. A patient can have many admissions."""

    __tablename__ = "admissions"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("patients.id"), index=True)
    doctor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    department: Mapped[str] = mapped_column(String(128), default="")
    admission_type: Mapped[str] = mapped_column(String(32))  # Ward / ER / ICU (configurable)
    bed_no: Mapped[str] = mapped_column(String(32), default="")
    severity: Mapped[str] = mapped_column(String(32))  # Stable / Moderate / Severe (configurable)
    admitted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    discharged_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    status: Mapped[AdmissionStatus] = mapped_column(
        Enum(AdmissionStatus, native_enum=False, length=24), default=AdmissionStatus.DRAFT, index=True
    )
    condition_at_discharge: Mapped[str | None] = mapped_column(String(32), nullable=True)
    follow_up_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    follow_up_with: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)

    patient: Mapped[Patient] = relationship(back_populates="admissions", lazy="joined")
    doctor = relationship("User", lazy="joined")
    sections: Mapped[list[ClinicalSection]] = relationship(
        back_populates="admission", cascade="all, delete-orphan", lazy="selectin"
    )

    __mapper_args__ = {"version_id_col": version}


class ClinicalSection(Base):
    __tablename__ = "clinical_sections"
    __table_args__ = (UniqueConstraint("admission_id", "key"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    admission_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("admissions.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(48))
    text: Mapped[str] = mapped_column(EncryptedText, default="")
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)

    admission: Mapped[Admission] = relationship(back_populates="sections")

    __mapper_args__ = {"version_id_col": version}


class Attachment(Base):
    """An uploaded image/PDF. The file itself is encrypted in storage."""

    __tablename__ = "attachments"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    admission_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("admissions.id", ondelete="CASCADE"), index=True)
    section_key: Mapped[str] = mapped_column(String(48))
    original_filename: Mapped[str] = mapped_column(EncryptedText)
    content_type: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(255))
    status: Mapped[AttachmentStatus] = mapped_column(
        Enum(AttachmentStatus, native_enum=False, length=16), default=AttachmentStatus.QUEUED, index=True
    )
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    processing_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    applied_to_section: Mapped[bool] = mapped_column(Boolean, default=False)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class OCRResult(Base):
    """Raw OCR output, kept separately from the doctor-edited section text."""

    __tablename__ = "ocr_results"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    attachment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("attachments.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(64))
    raw_text: Mapped[str] = mapped_column(EncryptedText)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    low_confidence_words: Mapped[list | None] = mapped_column(EncryptedJSON, nullable=True)
    page_count: Mapped[int] = mapped_column(Integer, default=1)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Medication(Base):
    __tablename__ = "medications"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    admission_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("admissions.id", ondelete="CASCADE"), index=True)
    list_type: Mapped[MedicationList] = mapped_column(Enum(MedicationList, native_enum=False, length=16))
    drug: Mapped[str] = mapped_column(EncryptedText)
    dose: Mapped[str] = mapped_column(EncryptedText, default="")
    route: Mapped[str] = mapped_column(EncryptedText, default="")
    frequency: Mapped[str] = mapped_column(EncryptedText, default="")
    duration: Mapped[str] = mapped_column(EncryptedText, default="")
    notes: Mapped[str] = mapped_column(EncryptedText, default="")
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(16), default="MANUAL")  # MANUAL / OCR
    source_attachment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DischargeSummary(Base):
    """A finalised, locked version of a discharge summary.

    `content` is a full snapshot of everything printed, so the PDF of an old
    version can always be regenerated exactly, even after later edits.
    """

    __tablename__ = "discharge_summaries"
    __table_args__ = (UniqueConstraint("admission_id", "version_no"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    admission_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("admissions.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[SummaryStatus] = mapped_column(
        Enum(SummaryStatus, native_enum=False, length=16), default=SummaryStatus.FINAL
    )
    content: Mapped[dict] = mapped_column(EncryptedJSON)
    content_hash: Mapped[str] = mapped_column(String(64))
    verification_code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    incomplete_acknowledged: Mapped[list | None] = mapped_column(EncryptedJSON, nullable=True)
    finalised_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    finalised_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
