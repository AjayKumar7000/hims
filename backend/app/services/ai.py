"""Optional AI "tidy up" of OCR text. OFF by default (admin setting).

Runs only on a LOCAL model (Ollama) unless HIMS_AI_ALLOW_REMOTE=true. The
result is a suggestion: the doctor sees a comparison and must accept it.
"""
from __future__ import annotations

from urllib.parse import urlparse

import httpx
from fastapi import HTTPException, status

from app.core.config import get_settings

PROMPT = """You are helping a doctor clean up text that was read from a scanned hospital document by OCR.
Rewrite the text below as clear, well-formatted clinical notes.
Rules:
- Keep EVERY clinical fact, number, unit, drug name, dose and date exactly as written.
- Fix obvious OCR spelling errors and broken line breaks only.
- Do NOT add, infer, or remove any medical information. Do NOT add a diagnosis or advice.
- If a word is unreadable, keep it and add [?] after it.
- Reply with the cleaned text only.

Section: {section}
Text:
{text}
"""

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def tidy(section_title: str, text: str) -> tuple[str, str]:
    s = get_settings()
    host = urlparse(s.ai_base_url).hostname or ""
    if host not in _LOCAL_HOSTS and not s.ai_allow_remote:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "AI tidy-up is only allowed with a local model.")
    if not text.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "There is no text to tidy.")
    try:
        r = httpx.post(
            f"{s.ai_base_url.rstrip('/')}/api/generate",
            json={"model": s.ai_model, "prompt": PROMPT.format(section=section_title, text=text[:20000]),
                  "stream": False, "options": {"temperature": 0}},
            timeout=300,
        )
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "The local AI model is not available. Check Ollama is running.") from e
    return r.json().get("response", "").strip(), s.ai_model
