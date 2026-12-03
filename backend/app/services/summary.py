"""Discharge summary: checklist, snapshot, finalise/amend, PDF and verification."""
from __future__ import annotations

import base64
import io
import json
import re
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import qrcode
from fastapi import HTTPException, status
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape

from app.core.config import get_settings
from app.core.crypto import sha256_hex
from app.core.db import utcnow
from app.core.deps import Ctx
from app.models import (
    SECTIONS,
    Admission,
    AdmissionStatus,
    AttachmentStatus,
    DischargeSummary,
    MedicationList,
    SummaryStatus,
)
from app.repositories import clinical as repo
from app.repositories import settings as settings_repo
from app.repositories import users as users_repo
from app.services import clinical as clinical_service
from app.services.storage import get_storage

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
_env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]))
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I confusion
# Review markers added above OCR text ("[OCR from x.jpg — ... — please check]").
_OCR_MARKER = re.compile(r"^\[OCR from .*please check\]\s*$", re.M)


def _nl2br(value: str) -> Markup:
    """Keep the doctor's line breaks in the PDF (escaped, so no HTML injection)."""
    return Markup("<br/>".join(str(escape(line)) for line in (value or "").split("\n")))


_env.filters["nl2br"] = _nl2br


_PAGE_MARKER = re.compile(r"^\s*-{2,}\s*Page\s+\d+\s*-{2,}\s*$", re.M | re.I)
_TABLE_SEPARATOR = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _table_to_lines(rows: list[str]) -> list[str]:
    """Markdown table (from OCR) -> readable 'Label: value' lines. Every cell value is kept."""
    header: list[str] = []
    if len(rows) >= 2 and _TABLE_SEPARATOR.match(rows[1].strip()):
        header, rows = _cells(rows[0]), rows[2:]
    out = []
    for row in rows:
        if _TABLE_SEPARATOR.match(row.strip()):
            continue
        cells = _cells(row)
        if not any(cells):
            continue
        first, rest = cells[0], cells[1:]
        if not rest:
            out.append(first)
            continue
        if len(rest) == 1:  # two columns: "Label: value"
            out.append(f"{first}: {rest[0]}" if first else rest[0])
            continue
        # three or more columns: name each value by its column, e.g. "Skin — Right foot: dry; Left foot: cracked"
        named = [f"{header[i + 1]}: {c}" if i + 1 < len(header) and header[i + 1] else c
                 for i, c in enumerate(rest) if c]
        out.append(f"{first} — {'; '.join(named)}" if first else "; ".join(named))
    return out


_MD_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_MD_HEADING = re.compile(r"^#{1,6}\s+", re.M)


def clean_section_text(text: str) -> str:
    """What the summary shows for a section: OCR review markers, page markers and markdown
    bold/headings removed, markdown tables turned into 'Label: value' lines. Every value is kept;
    the stored section text is not changed."""
    text = _PAGE_MARKER.sub("", _OCR_MARKER.sub("", text or ""))
    text = _MD_HEADING.sub("", _MD_BOLD.sub(lambda m: m.group(1) or m.group(2), text))
    lines, table, out = text.split("\n"), [], []
    for line in lines + [""]:
        if line.strip().startswith("|") and line.count("|") >= 2:
            table.append(line)
            continue
        if table:
            out += _table_to_lines(table)
            table = []
        out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def _tz(db) -> tzinfo:
    name = (settings_repo.get(db, "timezone") or "").strip()
    if name:
        try:
            return ZoneInfo(name)
        except ZoneInfoNotFoundError:
            pass
    return datetime.now().astimezone().tzinfo or timezone.utc


def checklist(ctx: Ctx, adm: Admission) -> list[dict]:
    """Things the doctor should look at before finalising. Each item has a
    `level`: 'warning' (can be acknowledged) — nothing blocks finalising."""
    items: list[dict] = []
    for sec in adm.sections:
        title = SECTIONS.get(sec.key, (sec.key, None))[0]
        if not sec.text.strip():
            items.append({"level": "warning", "code": "empty_section", "section": sec.key,
                          "message": f"{title} is empty."})
    atts = repo.list_attachments(ctx.db, adm.id)
    pending = [a for a in atts if a.status in (AttachmentStatus.QUEUED, AttachmentStatus.PROCESSING)]
    failed = [a for a in atts if a.status == AttachmentStatus.FAILED]
    if pending:
        items.append({"level": "warning", "code": "ocr_pending",
                      "message": f"{len(pending)} upload(s) are still being read (OCR)."})
    if failed:
        items.append({"level": "warning", "code": "ocr_failed",
                      "message": f"{len(failed)} upload(s) could not be read. Retry or type the text."})
    unreviewed = [s for s in adm.sections if not s.reviewed and any(
        a.section_key == s.key and a.applied_to_section for a in atts)]
    if unreviewed:
        names = ", ".join(SECTIONS[s.key][0] for s in unreviewed if s.key in SECTIONS)
        items.append({"level": "warning", "code": "ocr_unreviewed",
                      "message": f"OCR text not yet marked as checked in: {names}."})
    meds = repo.list_medications(ctx.db, adm.id)
    unconfirmed = [m for m in meds if not m.confirmed]
    if unconfirmed:
        items.append({"level": "warning", "code": "meds_unconfirmed",
                      "message": f"{len(unconfirmed)} medication row(s) are not confirmed."})
    if not adm.discharged_at:
        items.append({"level": "warning", "code": "no_discharge_date", "message": "Discharge date/time is not set."})
    if not adm.condition_at_discharge:
        items.append({"level": "warning", "code": "no_condition", "message": "Condition at discharge is not set."})
    if not adm.follow_up_date:
        items.append({"level": "warning", "code": "no_follow_up", "message": "Follow-up date is not set."})
    return items


def _b64(data: bytes | None, mime: str = "image/png") -> str | None:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}" if data else None


def build_content(ctx: Ctx, adm: Admission) -> dict:
    """Snapshot of everything that is printed. Stored encrypted on finalise."""
    settings = settings_repo.get_all(ctx.db)
    storage = get_storage()
    logo = storage.get(settings["logo_storage_key"]) if settings.get("logo_storage_key") else None
    doctor = adm.doctor
    signature = storage.get(doctor.signature_storage_key) if doctor.signature_storage_key else None
    order = list(SECTIONS)
    sections = sorted(adm.sections, key=lambda s: order.index(s.key) if s.key in order else 99)
    meds = repo.list_medications(ctx.db, adm.id)

    def med(m):
        return {"drug": m.drug, "dose": m.dose, "route": m.route, "frequency": m.frequency,
                "duration": m.duration, "notes": m.notes, "confirmed": m.confirmed}

    return {
        "schema": 1,
        "hospital": {k: settings.get(f"hospital_{k}") or "" for k in ("name", "address", "phone", "email")}
        | {"logo": _b64(logo)},
        "patient": {"name": adm.patient.name, "age": adm.patient.age, "gender": adm.patient.gender,
                    "uhid": adm.patient.uhid or "", "contact": adm.patient.contact or ""},
        "admission": {
            "id": str(adm.id), "type": adm.admission_type, "bed_no": adm.bed_no, "severity": adm.severity,
            "department": adm.department,
            "admitted_at": adm.admitted_at.isoformat() if adm.admitted_at else None,
            "discharged_at": adm.discharged_at.isoformat() if adm.discharged_at else None,
            "condition_at_discharge": adm.condition_at_discharge or "",
            "follow_up_date": adm.follow_up_date.isoformat() if adm.follow_up_date else None,
            "follow_up_with": adm.follow_up_with or "",
        },
        "sections": [
            {"key": s.key, "title": SECTIONS.get(s.key, (s.key, None))[0],
             "group": SECTIONS.get(s.key, (s.key, None))[1], "text": clean_section_text(s.text)}
            for s in sections
        ],
        # Printed times use the hospital's time zone (Admin > Settings; blank = server's).
        "timezone": (settings_repo.get(ctx.db, "timezone") or "").strip(),
        "tz_offset_minutes": int((_tz(ctx.db).utcoffset(utcnow()) or timedelta(0)).total_seconds() // 60),
        "medications": {
            "history": [med(m) for m in meds if m.list_type == MedicationList.HISTORY],
            "discharge": [med(m) for m in meds if m.list_type == MedicationList.DISCHARGE],
        },
        "doctor": {"name": doctor.full_name, "doctor_id": doctor.doctor_id, "department": doctor.department,
                   "signature": _b64(signature)},
    }


def _hash(content: dict) -> str:
    return sha256_hex(json.dumps(content, sort_keys=True, ensure_ascii=False, default=str))


def finalise(ctx: Ctx, admission_id: uuid.UUID, version: int, acknowledge: bool) -> DischargeSummary:
    adm = clinical_service.get_admission(ctx, admission_id, write=True)
    if not ctx.user.has_permission("summary.finalise"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to finalise summaries.")
    clinical_service.ensure_unlocked(adm)
    if version != adm.version:
        raise HTTPException(status.HTTP_409_CONFLICT, {"message": "This admission changed on another device. "
                                                                   "Reload and review before finalising."})
    issues = checklist(ctx, adm)
    if issues and not acknowledge:
        raise HTTPException(status.HTTP_409_CONFLICT, {"message": "Please review the checklist first.",
                                                       "code": "checklist", "checklist": issues})
    content = build_content(ctx, adm)
    for old in repo.list_summaries(ctx.db, adm.id):
        if old.status == SummaryStatus.FINAL:
            old.status = SummaryStatus.SUPERSEDED
    summary = repo.add_summary(ctx.db, DischargeSummary(
        admission_id=adm.id, version_no=repo.next_summary_version(ctx.db, adm.id), status=SummaryStatus.FINAL,
        content=content, content_hash=_hash(content),
        verification_code="".join(secrets.choice(_CODE_ALPHABET) for _ in range(12)),
        incomplete_acknowledged=[i["code"] for i in issues] or None,
        finalised_by=ctx.user.id, finalised_at=utcnow(),
    ))
    adm.status = AdmissionStatus.FINALISED
    ctx.audit("summary.finalise", "summary", summary.id,
              details={"admission": str(adm.id), "version": summary.version_no,
                       "acknowledged": [i["code"] for i in issues]})
    return summary


def amend(ctx: Ctx, admission_id: uuid.UUID) -> Admission:
    adm = clinical_service.get_admission(ctx, admission_id, write=True)
    if adm.status not in clinical_service.LOCKED_STATUSES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Only a finalised summary can be amended.")
    adm.status = AdmissionStatus.IN_PROGRESS
    ctx.audit("summary.amend", "admission", adm.id)
    return adm


def mark_discharged(ctx: Ctx, admission_id: uuid.UUID) -> Admission:
    adm = clinical_service.get_admission(ctx, admission_id, write=True)
    if adm.status != AdmissionStatus.FINALISED:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Finalise the discharge summary first.")
    adm.status = AdmissionStatus.DISCHARGED
    if not adm.discharged_at:
        adm.discharged_at = utcnow()
    ctx.audit("admission.discharge", "admission", adm.id)
    return adm


# --- PDF ---------------------------------------------------------------------------

def _fmt_dt(value: str | datetime | None, tz: tzinfo | None = None) -> str:
    if not value:
        return "—"
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz or timezone.utc).strftime("%d %b %Y, %H:%M")


def _fmt_d(value: str | None) -> str:
    if not value:
        return "—"
    return date.fromisoformat(value[:10]).strftime("%d %b %Y")


def _qr(data: str) -> str:
    img = qrcode.make(data, box_size=4, border=1)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return _b64(buf.getvalue())


def render_html(content: dict, *, summary: DischargeSummary | None, finalised_by_name: str = "",
                tz: tzinfo | None = None) -> str:
    s = get_settings()
    if tz is None:
        try:
            tz = ZoneInfo(content["timezone"]) if content.get("timezone") else None
        except (ZoneInfoNotFoundError, ValueError):
            tz = None
        tz = tz or timezone(timedelta(minutes=int(content.get("tz_offset_minutes") or 0)))
    verify_url = f"{s.public_base_url.rstrip('/')}/verify/{summary.verification_code}" if summary else None
    groups = []  # [(group_title or None, [sections])]
    for sec in content["sections"]:
        if groups and sec["group"] and groups[-1][0] == sec["group"]:
            groups[-1][1].append(sec)
        else:
            groups.append((sec["group"], [sec]))
    return _env.get_template("discharge_summary.html").render(
        c=content, groups=groups, summary=summary, draft=summary is None, verify_url=verify_url,
        qr=_qr(verify_url) if verify_url else None, finalised_by_name=finalised_by_name,
        fmt_dt=lambda v: _fmt_dt(v, tz), fmt_d=_fmt_d,
        finalised_at=_fmt_dt(summary.finalised_at, tz) if summary else None,
        printed_at=_fmt_dt(utcnow(), tz),
    )


def html_to_pdf(html: str) -> bytes:
    if get_settings().pdf_engine == "weasyprint":
        from weasyprint import HTML  # optional, needs system libraries

        return HTML(string=html).write_pdf()
    from xhtml2pdf import pisa

    out = io.BytesIO()
    result = pisa.CreatePDF(html, dest=out, encoding="utf-8")
    if result.err:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Could not create the PDF.")
    return out.getvalue()


def summary_pdf(ctx: Ctx, summary_id: uuid.UUID) -> tuple[bytes, DischargeSummary]:
    summary = repo.get_summary(ctx.db, summary_id)
    if summary is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    clinical_service.get_admission(ctx, summary.admission_id)  # access check
    by = users_repo.get(ctx.db, summary.finalised_by)
    pdf = html_to_pdf(render_html(summary.content, summary=summary, finalised_by_name=by.full_name if by else ""))
    ctx.audit("summary.pdf", "summary", summary.id)
    return pdf, summary


def draft_pdf(ctx: Ctx, admission_id: uuid.UUID) -> bytes:
    adm = clinical_service.get_admission(ctx, admission_id)
    pdf = html_to_pdf(render_html(build_content(ctx, adm), summary=None, tz=_tz(ctx.db)))
    ctx.audit("summary.draft_pdf", "admission", adm.id)
    return pdf


def preview(ctx: Ctx, admission_id: uuid.UUID) -> dict:
    adm = clinical_service.get_admission(ctx, admission_id)
    content = build_content(ctx, adm)
    content["hospital"].pop("logo", None)
    content["doctor"].pop("signature", None)
    ctx.audit("summary.preview", "admission", adm.id)
    return {"content": content, "checklist": checklist(ctx, adm), "version": adm.version,
            "status": adm.status.value}


def verify(db, code: str) -> dict:
    """Public check that a printed summary is genuine. Shows NO clinical data."""
    code = "".join(ch for ch in code.upper() if ch.isalnum())[:32]
    summary = repo.get_summary_by_code(db, code)
    if summary is None:
        return {"valid": False, "message": "No discharge summary with this verification code exists."}
    by = users_repo.get(db, summary.finalised_by)
    settings = settings_repo.get_all(db)
    patient_name = summary.content.get("patient", {}).get("name", "")
    initials = "".join(part[0].upper() for part in patient_name.split() if part)[:4]
    return {
        "valid": True,
        "status": summary.status.value,
        "superseded": summary.status == SummaryStatus.SUPERSEDED,
        "version": summary.version_no,
        "finalised_at": summary.finalised_at,
        "doctor_name": by.full_name if by else "",
        "doctor_id": by.doctor_id if by else "",
        "hospital": settings.get("hospital_name"),
        "patient_initials": initials,
        "content_hash": summary.content_hash,
    }
