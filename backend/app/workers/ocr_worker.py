"""Background OCR worker.

Jobs are rows in the `attachments` table (status QUEUED), so no extra queue
service is needed and jobs survive restarts. Several workers can run at once:
claiming is atomic.

Run standalone:  python -m app.workers.ocr_worker
Or embedded in the API process with HIMS_OCR_WORKER_MODE=embedded (default).
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import timedelta

from sqlalchemy.orm.exc import StaleDataError

from app.core.config import get_settings
from app.core.db import SessionLocal, utcnow
from app.models import (
    MEDICATION_SECTIONS,
    SECTIONS,
    AdmissionStatus,
    Attachment,
    AttachmentStatus,
    Medication,
    OCRResult,
)
from app.ocr.base import OCRUnavailable
from app.ocr.factory import get_fallback, get_provider
from app.ocr.language import english_only, is_english_word
from app.ocr.preprocess import load_pages, prepare
from app.repositories import audit as audit_repo
from app.repositories import clinical as repo
from app.services import medication_parser
from app.services.storage import get_storage

log = logging.getLogger("hims.ocr")
_stop = threading.Event()


def _ocr_block_header(att: Attachment, non_english_removed: bool = False) -> str:
    when = utcnow().strftime("%d %b %Y %H:%M UTC")
    note = " — non-English text removed" if non_english_removed else ""
    return f"[OCR from {att.original_filename} — {when}{note} — please check]"


def process_one() -> bool:
    """Process one queued attachment. Returns True if a job was found."""
    s = get_settings()
    with SessionLocal() as db:
        att = repo.claim_next_attachment(db, s.ocr_max_attempts, timedelta(seconds=s.ocr_timeout_seconds + 60))
        if att is None:
            return False
        att_id = att.id
        log.info("OCR started for attachment %s (attempt %s)", att_id, att.attempts)
        started = time.monotonic()
        try:
            data = get_storage().get(att.storage_key)
            pages = load_pages(data, att.content_type)
            provider = get_provider()
            texts, confs, low = [], [], []
            removed_total = 0
            for i, page in enumerate(pages):
                img = prepare(page)
                try:
                    res = provider.extract(img)
                except OCRUnavailable:
                    fb = get_fallback()
                    if fb is None:
                        raise
                    log.warning("Primary OCR unavailable, using fallback %s", fb.name)
                    provider = fb
                    res = provider.extract(img)
                if s.ocr_english_only:
                    res.text, removed = english_only(res.text)
                    removed_total += removed
                    res.low_confidence_words = [w for w in res.low_confidence_words if is_english_word(w)]
                texts.append(res.text if len(pages) == 1 else f"--- Page {i + 1} ---\n{res.text}")
                if res.confidence is not None:
                    confs.append(res.confidence)
                low.extend(res.low_confidence_words)
            full_text = "\n\n".join(t for t in texts if t.strip()).strip()
            ocr = repo.add_ocr_result(db, OCRResult(
                attachment_id=att.id, provider=provider.name, raw_text=full_text,
                confidence=round(sum(confs) / len(confs), 4) if confs else None,
                low_confidence_words=list(dict.fromkeys(low))[:200], page_count=len(pages),
                duration_ms=int((time.monotonic() - started) * 1000),
            ))
            _apply_to_section(db, att, full_text, non_english_removed=removed_total > 0)
            att.status, att.error, att.updated_at = AttachmentStatus.DONE, None, utcnow()
            audit_repo.append(db, action="ocr.done", target_type="attachment", target_id=str(att.id),
                              details={"provider": provider.name, "pages": len(pages),
                                       "ms": ocr.duration_ms, "non_english_chars_removed": removed_total})
            db.commit()
            log.info("OCR finished for attachment %s in %d ms", att_id, ocr.duration_ms)
        except Exception as e:  # noqa: BLE001 - record any failure on the job
            db.rollback()
            att = db.get(Attachment, att_id)
            if isinstance(e, StaleDataError):
                # The doctor saved the section at the same moment; just redo the job.
                att.status, att.attempts, att.updated_at = AttachmentStatus.QUEUED, max(0, att.attempts - 1), utcnow()
                db.commit()
                return True
            retry = isinstance(e, OCRUnavailable) and att.attempts < s.ocr_max_attempts
            att.status = AttachmentStatus.QUEUED if retry else AttachmentStatus.FAILED
            # Never store exception text that might include patient data; keep it generic.
            att.error = str(e)[:300] if isinstance(e, OCRUnavailable) else "Could not read this file. Try a clearer photo."
            att.updated_at = utcnow()
            audit_repo.append(db, action="ocr.failed", target_type="attachment", target_id=str(att.id),
                              success=False, details={"error_type": type(e).__name__, "will_retry": retry})
            db.commit()
            log.warning("OCR failed for attachment %s: %s", att_id, type(e).__name__)
            if retry:
                time.sleep(min(30, 5 * att.attempts))
        return True


def _apply_to_section(db, att: Attachment, text: str, non_english_removed: bool = False) -> None:
    """Append OCR text to the section (never overwrite what the doctor typed)."""
    adm = repo.get_admission(db, att.admission_id)
    if adm is None or adm.status in {AdmissionStatus.FINALISED, AdmissionStatus.DISCHARGED}:
        return
    if att.section_key not in SECTIONS or not text.strip():
        att.applied_to_section = True
        return
    sec = repo.get_section(db, att.admission_id, att.section_key)
    if sec is None:
        return
    block = f"{_ocr_block_header(att, non_english_removed)}\n{text.strip()}"
    sec.text = f"{sec.text.rstrip()}\n\n{block}" if sec.text.strip() else block
    sec.reviewed = False
    sec.updated_at = utcnow()
    att.applied_to_section = True
    if adm.status == AdmissionStatus.DRAFT:
        adm.status = AdmissionStatus.IN_PROGRESS

    list_type = MEDICATION_SECTIONS.get(att.section_key)
    if list_type is not None:
        existing = repo.list_medications(db, att.admission_id, list_type)
        start = len(existing)
        meds = [
            Medication(admission_id=att.admission_id, list_type=list_type, drug=m.drug, dose=m.dose, route=m.route,
                       frequency=m.frequency, duration=m.duration, notes=m.notes, confirmed=False, source="OCR",
                       source_attachment_id=att.id, sort_order=start + i)
            for i, m in enumerate(medication_parser.parse(text))
        ]
        repo.add_medications(db, meds)


def run_forever() -> None:
    s = get_settings()
    log.info("OCR worker started (provider=%s)", s.ocr_provider)
    while not _stop.is_set():
        try:
            found = process_one()
        except Exception:  # noqa: BLE001 - keep the worker alive
            log.exception("OCR worker loop error")
            found = False
        if not found:
            _stop.wait(s.ocr_poll_seconds)


def start_embedded() -> threading.Thread:
    _stop.clear()
    t = threading.Thread(target=run_forever, name="hims-ocr-worker", daemon=True)
    t.start()
    return t


def stop_embedded() -> None:
    _stop.set()


if __name__ == "__main__":
    from app.core.logging import setup_logging

    setup_logging()
    try:
        run_forever()
    except KeyboardInterrupt:
        pass
