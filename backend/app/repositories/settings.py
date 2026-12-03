"""Admin-editable settings stored in the database, with safe defaults."""
from __future__ import annotations

import copy
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Setting

DEFAULTS: dict = {
    "hospital_name": "Your Hospital Name",
    "hospital_address": "",
    "hospital_phone": "",
    "hospital_email": "",
    "logo_storage_key": None,
    "admission_types": ["Ward", "ER", "ICU"],
    "severities": ["Stable", "Moderate", "Severe"],
    "genders": ["Male", "Female", "Other"],
    "discharge_conditions": ["Stable", "Improved", "Referred", "LAMA", "Expired"],
    "mfa_required": True,  # two-step sign-in for administrator accounts
    "mfa_required_doctors": False,  # two-step sign-in for doctors (off: ID + password only)
    "idle_timeout_minutes": 15,
    "share_within_department": False,
    "ai_tidy_enabled": False,
    # AI summary agent: local Llama 3.1 (Ollama) on this server. Off until an admin turns it on.
    "ai_summary_agent_enabled": False,
    "password_min_length": 12,
    "timezone": "",  # IANA name e.g. "Asia/Kolkata"; blank = the server's time zone
}

# Settings any logged-in user may read (no secrets here).
PUBLIC_KEYS = {
    "hospital_name", "admission_types", "severities", "genders", "discharge_conditions",
    "idle_timeout_minutes", "ai_tidy_enabled", "password_min_length", "mfa_required",
    "mfa_required_doctors", "ai_summary_agent_enabled",
}


def get_all(db: Session) -> dict:
    values = copy.deepcopy(DEFAULTS)
    for row in db.scalars(select(Setting)):
        values[row.key] = row.value
    return values


def get(db: Session, key: str):
    row = db.get(Setting, key)
    return row.value if row is not None else copy.deepcopy(DEFAULTS.get(key))


def set_many(db: Session, values: dict, user_id: uuid.UUID | None) -> None:
    for key, value in values.items():
        row = db.get(Setting, key)
        if row is None:
            db.add(Setting(key=key, value=value, updated_by=user_id))
        else:
            row.value = value
            row.updated_by = user_id
    db.flush()
