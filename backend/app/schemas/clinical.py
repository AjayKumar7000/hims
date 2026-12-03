from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import AdmissionStatus, AttachmentStatus, MedicationList


def _clean(v: str | None) -> str | None:
    if v is None:
        return None
    return " ".join(v.split())


class PatientFields(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    age: int = Field(ge=0, le=130)
    gender: str = Field(min_length=1, max_length=16)
    uhid: str | None = Field(default=None, max_length=64)
    contact: str | None = Field(default=None, max_length=32)

    @field_validator("name", "gender", mode="before")
    @classmethod
    def _required(cls, v):
        return _clean(v) if isinstance(v, str) else v

    @field_validator("uhid", "contact", mode="before")
    @classmethod
    def _optional(cls, v):
        return (_clean(v) or None) if isinstance(v, str) else v


class AdmissionFields(BaseModel):
    admission_type: str = Field(min_length=1, max_length=32)
    bed_no: str = Field(default="", max_length=32)
    severity: str = Field(min_length=1, max_length=32)
    admitted_at: datetime | None = None


class AdmissionCreate(BaseModel):
    patient_id: uuid.UUID | None = None  # set to add a new admission for an existing patient
    patient: PatientFields | None = None
    admission: AdmissionFields


class AdmissionUpdate(BaseModel):
    version: int
    patient: PatientFields | None = None
    patient_version: int | None = None
    admission_type: str | None = Field(default=None, max_length=32)
    bed_no: str | None = Field(default=None, max_length=32)
    severity: str | None = Field(default=None, max_length=32)
    admitted_at: datetime | None = None
    discharged_at: datetime | None = None
    status: AdmissionStatus | None = None
    condition_at_discharge: str | None = Field(default=None, max_length=32)
    follow_up_date: date | None = None
    follow_up_with: str | None = Field(default=None, max_length=200)


class UhidCheckIn(BaseModel):
    uhid: str = Field(min_length=1, max_length=64)


class SearchIn(BaseModel):
    q: str | None = Field(default=None, max_length=128)  # name, UHID or bed no
    admission_type: str | None = None
    severity: str | None = None
    status: AdmissionStatus | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class PatientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    age: int
    gender: str
    uhid: str | None
    contact: str | None
    version: int


class AdmissionListItem(BaseModel):
    id: uuid.UUID
    patient: PatientOut
    admission_type: str
    bed_no: str
    severity: str
    status: AdmissionStatus
    admitted_at: datetime
    discharged_at: datetime | None
    doctor_name: str
    updated_at: datetime


class SectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    key: str
    title: str = ""
    group: str | None = None
    text: str
    reviewed: bool
    version: int
    updated_at: datetime


class SectionUpdate(BaseModel):
    text: str = Field(max_length=200_000)
    version: int
    reviewed: bool | None = None


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    section_key: str
    original_filename: str
    content_type: str
    size_bytes: int
    status: AttachmentStatus
    error: str | None
    attempts: int
    applied_to_section: bool
    created_at: datetime
    updated_at: datetime


class OCROut(BaseModel):
    attachment_id: uuid.UUID
    provider: str
    raw_text: str
    confidence: float | None
    low_confidence_words: list[str]
    page_count: int
    duration_ms: int
    created_at: datetime


class MedicationRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID | None = None
    drug: str = Field(min_length=1, max_length=200)
    dose: str = Field(default="", max_length=100)
    route: str = Field(default="", max_length=50)
    frequency: str = Field(default="", max_length=100)
    duration: str = Field(default="", max_length=100)
    notes: str = Field(default="", max_length=500)
    confirmed: bool = False
    source: str = "MANUAL"


class MedicationListIn(BaseModel):
    list_type: MedicationList
    rows: list[MedicationRow] = Field(max_length=100)


class SummaryVersionOut(BaseModel):
    id: uuid.UUID
    version_no: int
    status: str
    verification_code: str
    finalised_at: datetime
    finalised_by_name: str
    content_hash: str


class AdmissionDetail(BaseModel):
    id: uuid.UUID
    patient: PatientOut
    admission_type: str
    bed_no: str
    severity: str
    department: str
    status: AdmissionStatus
    admitted_at: datetime
    discharged_at: datetime | None
    condition_at_discharge: str | None
    follow_up_date: date | None
    follow_up_with: str | None
    doctor_name: str
    doctor_id: str
    version: int
    locked: bool
    sections: list[SectionOut]
    attachments: list[AttachmentOut]
    medications: dict[str, list[MedicationRow]]
    summaries: list[SummaryVersionOut]
    other_admissions: list[uuid.UUID] = []


class FinaliseIn(BaseModel):
    version: int
    acknowledge_incomplete: bool = False


class TidyOut(BaseModel):
    original: str
    suggestion: str
    model: str
