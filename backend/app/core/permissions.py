"""Permission codes and the default roles.

To add a role (e.g. NURSE), add it to DEFAULT_ROLES and run `python -m app.cli seed`.
No other code changes are needed: endpoints check permissions, not role names.
"""

USERS_MANAGE = "users.manage"
AUDIT_READ = "audit.read"
SETTINGS_MANAGE = "settings.manage"
PATIENTS_CREATE = "patients.create"
PATIENTS_EDIT = "patients.edit"
PATIENTS_READ_OWN = "patients.read_own"
PATIENTS_READ_ALL = "patients.read_all"
PATIENTS_DELETE = "patients.delete"
SUMMARY_FINALISE = "summary.finalise"

DEFAULT_ROLES: dict[str, tuple[str, list[str]]] = {
    "ADMIN": (
        "System administrator: approves doctors, manages settings, reads audit logs.",
        [USERS_MANAGE, AUDIT_READ, SETTINGS_MANAGE, PATIENTS_DELETE],
    ),
    "DOCTOR": (
        "Doctor: manages own patients and discharge summaries.",
        [PATIENTS_CREATE, PATIENTS_EDIT, PATIENTS_READ_OWN, SUMMARY_FINALISE],
    ),
}
