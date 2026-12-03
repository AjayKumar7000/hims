"""GLM-OCR served locally by Ollama (`ollama pull glm-ocr`).

Patient images never leave this machine: the default URL is 127.0.0.1.
"""
from __future__ import annotations

import base64
import io
import math
import re

import httpx
from PIL import Image

from app.core.config import get_settings
from app.ocr.base import OCRProvider, OCRResultData, OCRUnavailable

# GLM-OCR task prompt for plain document text (see the zai-org/GLM-OCR model card).
TEXT_PROMPT = "Text Recognition:"


class GLMOllamaProvider(OCRProvider):
    name = "glm-ollama"

    def __init__(self) -> None:
        s = get_settings()
        self.url = s.ollama_url.rstrip("/")
        self.model = s.glm_ocr_model
        self.timeout = s.ocr_timeout_seconds
        self.low = s.ocr_low_confidence

    def is_available(self) -> tuple[bool, str]:
        try:
            r = httpx.get(f"{self.url}/api/tags", timeout=5)
            r.raise_for_status()
        except httpx.HTTPError:
            return False, f"Ollama is not running at {self.url}. Start Ollama, then retry."
        names = {m.get("name", "").split(":")[0] for m in r.json().get("models", [])}
        if self.model.split(":")[0] not in names:
            return False, f"Model '{self.model}' is not installed. Run: python scripts/setup_ocr.py"
        return True, "ok"

    def extract(self, image: Image.Image) -> OCRResultData:
        buf = io.BytesIO()
        image.convert("RGB").save(buf, format="PNG")
        payload = {
            "model": self.model,
            "prompt": TEXT_PROMPT,
            "images": [base64.b64encode(buf.getvalue()).decode()],
            "stream": False,
            "options": {"temperature": 0},
            "logprobs": True,  # newer Ollama versions return per-token confidence
            "keep_alive": "10m",
        }
        try:
            r = httpx.post(f"{self.url}/api/generate", json=payload, timeout=self.timeout)
        except httpx.ConnectError as e:
            raise OCRUnavailable(f"Ollama is not running at {self.url}.") from e
        except httpx.TimeoutException as e:
            raise OCRUnavailable("OCR timed out. The server may be busy; it will retry.") from e
        if r.status_code == 404:
            raise OCRUnavailable(f"Model '{self.model}' is not installed. Run: python scripts/setup_ocr.py")
        r.raise_for_status()
        data = r.json()
        text = clean_output(data.get("response", ""))
        confidence, low_words = _confidence_from_logprobs(data.get("logprobs"), self.low)
        return OCRResultData(text=text, confidence=confidence, low_confidence_words=low_words)


def clean_output(text: str) -> str:
    # Strip markdown code fences the model sometimes wraps output in.
    text = re.sub(r"^```[a-zA-Z]*\n?", "", text.strip())
    text = re.sub(r"\n?```$", "", text)
    return text.strip()


def _confidence_from_logprobs(logprobs, threshold: float) -> tuple[float | None, list[str]]:
    """Turn token log-probabilities into an overall score and a list of
    words the model was unsure about. Returns (None, []) if not provided."""
    if not logprobs or not isinstance(logprobs, list):
        return None, []
    probs: list[float] = []
    words: list[str] = []
    current, current_min = "", 1.0
    for item in logprobs:
        if not isinstance(item, dict) or "logprob" not in item:
            continue
        tok = str(item.get("token", ""))
        p = math.exp(float(item["logprob"]))
        probs.append(p)
        if tok[:1].isspace() or tok == "\n":
            if current.strip() and current_min < threshold:
                words.append(current.strip())
            current, current_min = tok, p
        else:
            current += tok
            current_min = min(current_min, p)
    if current.strip() and current_min < threshold:
        words.append(current.strip())
    if not probs:
        return None, []
    seen, unique = set(), []
    for w in words:
        if w not in seen and any(c.isalnum() for c in w):
            seen.add(w)
            unique.append(w)
    return round(sum(probs) / len(probs), 4), unique[:200]
