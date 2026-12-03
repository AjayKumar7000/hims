"""Local AI discharge-summary agent (Llama 3.1 on this server's Ollama).

Reads ALL clinical sections of one admission together and returns:
  * a suggested, cleaned-up text for each section,
  * what a discharge summary still needs ("missing"),
  * contradictions between sections ("conflicts").

Safety design
-------------
* OFF by default. An administrator must turn it on in Admin > Settings.
* Local only: the model runs in Ollama on this server (`ollama pull llama3.1:8b`).
  A non-local model URL is refused unless HIMS_AI_ALLOW_REMOTE=true.
* De-identified anyway: the patient's name, UHID and contact number are replaced
  before the notes reach the model; the doctor's identity is never included.
* Suggest-only: nothing is saved here. The doctor reviews each section and
  accepts it through the normal section save (with version checks).
* Numbers check: any number in a suggestion that does not appear in the notes is
  flagged, because an invented dose or value is the most dangerous AI mistake.
  A small local model makes this mistake more often, so the check matters.
* Audited: every run is written to the audit log (model, token counts — no text).
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException, status

from app.core.config import get_settings
from app.core.deps import Ctx
from app.models import SECTIONS, Admission, MedicationList
from app.repositories import clinical as repo
from app.services import clinical as clinical_service
from app.services.ai import _LOCAL_HOSTS
from app.services.summary import clean_section_text

log = logging.getLogger("hims.summary_agent")

SYSTEM_PROMPT = """You help a hospital doctor prepare a patient's discharge summary. The doctor will review every \
suggestion you make before anything is saved, and is responsible for the final document.

You receive the patient's admission details, the medicine tables, and the notes for each section of the summary. \
Notes may contain text read from photos by OCR, so expect spelling mistakes, broken lines and repeated text.

For each section, rewrite the notes as the finished text of a discharge summary that a doctor would sign:
- Write complete, grammatical sentences in formal clinical English, grouped into short paragraphs. Do not copy \
the notes line by line.
- Do NOT summarise or shorten. Every finding, every measurement with its number and unit, every drug and every \
plan step in the notes must appear in your text. Your text is usually about as long as the notes.
- Turn "Label: value" lines, table rows and note fragments into sentences. Example: "Pulse: 86 /min, regular \
(Normal range: 60-100 /min)" and "BP: 150/96 mmHg" become "Pulse was 86/min and regular, and blood pressure was \
150/96 mmHg."
- Use "- " bullet lines only for medicine lists (one medicine per line with dose and frequency), lists of test \
results, and numbered plan steps.
- Remove things that are not clinical facts: document titles and numbered headings (for example \
"1. Patient Details"), page markers, form labels with no value, and notices such as "All names and numbers are \
illustrative".
- Use only facts written in the notes. Do not add diagnoses, drugs, doses, test results, dates or advice that are \
not in the notes, even when they would be clinically typical.
- Keep every number, unit, drug name, dose, frequency and date exactly as written. If a value looks wrong, keep it \
and mention it under "conflicts" instead of correcting it.
- Fix obvious OCR spelling errors; when the same text appears more than once, keep it only once.
- Keep each section's content in that section. Do not move facts between sections.
- Refer to the patient as "the patient". Placeholders such as [PATIENT], [UHID] and [CONTACT] stand for removed \
identifiers; never try to fill them in.
- If a section's notes are empty, return an empty string for it.
- Plain text only: no markdown headings, tables or bold.

Also return:
- "missing": things a complete discharge summary needs but the notes do not contain (for example an empty \
section, no discharge medicines, no follow-up advice). One short sentence each.
- "conflicts": contradictions or inconsistencies between sections or with the medicine tables (for example a drug \
in the discharge plan that is not in the drug history, or two different doses of the same drug). One short \
sentence each, naming the sections involved.
Return empty lists when there is nothing to report."""

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "sections": {
            "type": "object",
            "properties": {key: {"type": "string"} for key in SECTIONS},
            "required": list(SECTIONS),
            "additionalProperties": False,
        },
        "missing": {"type": "array", "items": {"type": "string"}},
        "conflicts": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["sections", "missing", "conflicts"],
    "additionalProperties": False,
}

NOT_RUNNING = "The local AI model is not running. Ask the administrator to start Ollama on the server."


# --- De-identification --------------------------------------------------------------

def _identifiers(adm: Admission) -> list[tuple[str, str]]:
    """(text to remove, placeholder) pairs, longest first."""
    p = adm.patient
    pairs: list[tuple[str, str]] = []
    if p.name:
        pairs.append((p.name.strip(), "[PATIENT]"))
        pairs += [(part, "[PATIENT]") for part in re.split(r"\s+", p.name.strip()) if len(part) >= 3]
    if p.uhid:
        pairs.append((p.uhid.strip(), "[UHID]"))
    if p.contact:
        pairs.append((p.contact.strip(), "[CONTACT]"))
        digits = re.sub(r"\D", "", p.contact)
        if len(digits) >= 6:
            pairs.append((digits, "[CONTACT]"))
    return sorted({(t, ph) for t, ph in pairs if t}, key=lambda x: -len(x[0]))


def deidentify(text: str, identifiers: list[tuple[str, str]]) -> str:
    for value, placeholder in identifiers:
        text = re.sub(rf"(?<!\w){re.escape(value)}(?!\w)", placeholder, text, flags=re.IGNORECASE)
    return text


# --- Prompt ---------------------------------------------------------------------------

def _fmt(value) -> str:
    return value.isoformat(timespec="minutes") if hasattr(value, "isoformat") else (str(value) if value else "")


def build_prompt(adm: Admission, meds: list) -> str:
    ids = _identifiers(adm)
    p = adm.patient
    lines = [
        "<admission>",
        f"Age: {p.age}  Gender: {p.gender}",
        f"Admission type: {adm.admission_type}  Severity on admission: {adm.severity}",
        f"Admitted: {_fmt(adm.admitted_at) or 'not set'}  Discharged: {_fmt(adm.discharged_at) or 'not set'}",
        f"Condition at discharge: {adm.condition_at_discharge or 'not set'}",
        f"Follow-up: {_fmt(adm.follow_up_date) or 'not set'} {adm.follow_up_with or ''}".rstrip(),
        "</admission>",
    ]
    for list_type, title in ((MedicationList.HISTORY, "drug_history_table"),
                             (MedicationList.DISCHARGE, "discharge_medicines_table")):
        rows = [m for m in meds if m.list_type == list_type]
        lines.append(f"<{title}>")
        lines += [" | ".join(x or "" for x in (m.drug, m.dose, m.route, m.frequency, m.duration, m.notes))
                  for m in rows] or ["(none)"]
        lines.append(f"</{title}>")
    order = list(SECTIONS)
    for sec in sorted(adm.sections, key=lambda s: order.index(s.key) if s.key in order else 99):
        if sec.key not in SECTIONS:
            continue
        title, group = SECTIONS[sec.key]
        label = f"{group} > {title}" if group else title
        text = clean_section_text(sec.text or "").strip()
        lines.append(f'<section key="{sec.key}" title="{label}">\n{text or "(empty)"}\n</section>')
    lines.append("Rewrite each section and report missing items and conflicts.")
    return deidentify("\n".join(lines), ids)


# --- Numbers check ---------------------------------------------------------------------

_NUMBER = re.compile(r"\d+(?:[.,:]\d+)*(?:\s*/\s*\d+(?:[.,]\d+)*)?")


def _numbers(text: str) -> set[str]:
    return {re.sub(r"\s+", "", n) for n in _NUMBER.findall(text or "")}


def unsupported_numbers(source: str, suggestion: str) -> list[str]:
    """Numbers in the suggestion that never appear in the source notes."""
    known = _numbers(source)
    return sorted(n for n in _numbers(suggestion) if n not in known)


_LIST_INDEX = re.compile(r"^\s*\d{1,2}[.)]\s+", re.M)  # "1. Glucose control" — numbering, not a value
_WORD_WITH_DIGIT = re.compile(r"\b[A-Za-z]+\d[A-Za-z\d]*\b")  # SpO2, HbA1c, B12 — names, not values


def omitted_numbers(section_source: str, suggestion: str) -> list[str]:
    """Numbers in this section's notes that the suggestion left out (a small model tends to shorten).
    List numbering such as "1." and digits inside names such as "SpO2" are ignored."""
    kept = _numbers(suggestion)
    source = _WORD_WITH_DIGIT.sub(" ", _LIST_INDEX.sub("", section_source))
    return sorted(n for n in _numbers(source) if n not in kept)


# --- Local model call (Ollama) ------------------------------------------------------------

def _call_llm(prompt: str) -> dict:
    """Send the prompt to the local model. Returns Ollama's /api/chat reply (a dict)."""
    s = get_settings()
    base = s.ai_base_url.rstrip("/")
    if (urlparse(base).hostname or "") not in _LOCAL_HOSTS and not s.ai_allow_remote:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The AI summary agent is only allowed with a local model.")
    payload = {
        "model": s.summary_agent_model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
        "format": OUTPUT_SCHEMA,  # Ollama constrains the reply to this JSON schema
        "stream": False,
        "options": {"temperature": 0, "num_ctx": s.summary_agent_num_ctx,
                    "num_predict": s.summary_agent_max_output_tokens},
        "keep_alive": "10m",
    }
    try:
        r = httpx.post(f"{base}/api/chat", json=payload, timeout=s.summary_agent_timeout_seconds)
    except httpx.ConnectError as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NOT_RUNNING) from e
    except httpx.TimeoutException as e:
        raise HTTPException(status.HTTP_504_GATEWAY_TIMEOUT,
                            "The local AI model took too long. The server may be busy; please try again.") from e
    except httpx.HTTPError as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NOT_RUNNING) from e
    if r.status_code == 404:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            f"The AI model '{s.summary_agent_model}' is not installed on the server. "
                            f"Ask the administrator to run: ollama pull {s.summary_agent_model}")
    if r.status_code >= 400:
        log.warning("Ollama error %s: %s", r.status_code, r.text[:300])
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The local AI model could not prepare a draft. Please try again.")
    return r.json()


def _parse(reply: dict) -> dict:
    if reply.get("done_reason") == "length":
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The notes are too long for one draft. Please try again.")
    text = (reply.get("message") or {}).get("content", "")
    try:
        data = json.loads(text)
        sections = data["sections"]
        assert isinstance(sections, dict)
    except (ValueError, KeyError, TypeError, AssertionError) as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY,
                            "The AI model returned an unexpected answer. Please try again.") from e
    return {
        "sections": {k: str(v) for k, v in sections.items() if k in SECTIONS},
        "missing": [str(x) for x in data.get("missing", []) if str(x).strip()],
        "conflicts": [str(x) for x in data.get("conflicts", []) if str(x).strip()],
    }


# --- Public entry point -----------------------------------------------------------------

def draft(ctx: Ctx, admission_id: uuid.UUID) -> dict:
    adm = clinical_service.get_admission(ctx, admission_id, write=True)
    clinical_service.ensure_unlocked(adm)
    meds = repo.list_medications(ctx.db, adm.id)
    prompt = build_prompt(adm, meds)
    ids = _identifiers(adm)

    reply = _call_llm(prompt)
    result = _parse(reply)
    model = reply.get("model") or get_settings().summary_agent_model

    suggestions = []
    for sec in sorted(adm.sections, key=lambda s: list(SECTIONS).index(s.key) if s.key in SECTIONS else 99):
        new = result["sections"].get(sec.key, "").strip()
        old_clean = clean_section_text(sec.text or "").strip()
        if not new or new == old_clean:
            continue  # never suggest deleting a section, and skip "no change"
        suggestions.append({
            "key": sec.key,
            "title": SECTIONS[sec.key][0],
            "original": sec.text or "",
            "suggestion": new,
            "version": sec.version,
            "unsupported_numbers": unsupported_numbers(prompt, new),
            "omitted_numbers": omitted_numbers(deidentify(old_clean, ids), new),
        })

    ctx.audit("summary.ai_draft", "admission", adm.id, details={
        "model": model,
        "sections_suggested": len(suggestions),
        "input_tokens": reply.get("prompt_eval_count"),
        "output_tokens": reply.get("eval_count"),
    })
    return {
        "model": model,
        "suggestions": suggestions,
        "missing": result["missing"],
        "conflicts": result["conflicts"],
    }
