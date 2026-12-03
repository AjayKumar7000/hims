from enum import Enum


class UserStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    SUSPENDED = "SUSPENDED"


class AdmissionStatus(str, Enum):
    DRAFT = "DRAFT"
    IN_PROGRESS = "IN_PROGRESS"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    FINALISED = "FINALISED"
    DISCHARGED = "DISCHARGED"


class AttachmentStatus(str, Enum):
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    DONE = "DONE"
    FAILED = "FAILED"


class MedicationList(str, Enum):
    HISTORY = "HISTORY"      # Drug history (before / during admission)
    DISCHARGE = "DISCHARGE"  # Medicines to take after discharge


class SummaryStatus(str, Enum):
    FINAL = "FINAL"
    SUPERSEDED = "SUPERSEDED"


# Clinical sections, in the order they appear on the discharge summary.
# key -> (title, group heading or None)
SECTIONS: dict[str, tuple[str, str | None]] = {
    "discharge_diagnosis": ("Discharge Diagnosis", None),
    "comorbidities": ("Co-morbidities", None),
    "current_issue": ("Current Issue", "Brief History and Examination Findings on Admission"),
    "clinical_examination": ("Clinical Examination", "Brief History and Examination Findings on Admission"),
    "lab_reports": ("Laboratory Reports", "Brief History and Examination Findings on Admission"),
    "course_in_hospital": ("Course in Hospital", None),
    "new_issues": ("Any New Issue During Hospital Stay", None),
    "drug_history": ("Drug History", None),
    "post_discharge_instructions": ("Post-Discharge Instructions", None),
}

# Sections whose OCR text is also parsed into the medication table.
MEDICATION_SECTIONS = {
    "drug_history": MedicationList.HISTORY,
    "post_discharge_instructions": MedicationList.DISCHARGE,
}
