"""Other OCR providers: GLM-OCR via Hugging Face transformers, Tesseract, Mock."""
from __future__ import annotations

import threading

from PIL import Image

from app.core.config import get_settings
from app.ocr.base import OCRProvider, OCRResultData, OCRUnavailable
from app.ocr.glm_ollama import TEXT_PROMPT, clean_output


class GLMTransformersProvider(OCRProvider):
    """Runs GLM-OCR directly with PyTorch (no Ollama). Needs:
    pip install torch transformers accelerate  (GPU strongly recommended)."""

    name = "glm-transformers"
    _lock = threading.Lock()
    _model = None
    _processor = None

    def _load(self):
        if GLMTransformersProvider._model is not None:
            return
        with self._lock:
            if GLMTransformersProvider._model is not None:
                return
            try:
                import torch
                from transformers import AutoModelForImageTextToText, AutoProcessor
            except ImportError as e:
                raise OCRUnavailable("Install torch and transformers to use glm-transformers.") from e
            repo = get_settings().glm_ocr_hf_repo
            GLMTransformersProvider._processor = AutoProcessor.from_pretrained(repo)
            GLMTransformersProvider._model = AutoModelForImageTextToText.from_pretrained(
                repo, torch_dtype="auto", device_map="auto" if torch.cuda.is_available() else None
            )

    def is_available(self) -> tuple[bool, str]:
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401
        except ImportError:
            return False, "torch/transformers not installed"
        return True, "ok"

    def extract(self, image: Image.Image) -> OCRResultData:
        self._load()
        proc, model = self._processor, self._model
        messages = [{"role": "user", "content": [{"type": "image", "image": image.convert("RGB")},
                                                  {"type": "text", "text": TEXT_PROMPT}]}]
        inputs = proc.apply_chat_template(messages, tokenize=True, add_generation_prompt=True,
                                          return_dict=True, return_tensors="pt").to(model.device)
        inputs.pop("token_type_ids", None)
        out = model.generate(**inputs, max_new_tokens=4096, do_sample=False)
        text = proc.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)
        return OCRResultData(text=clean_output(text))


class TesseractProvider(OCRProvider):
    """Fallback engine. Needs the Tesseract program and `pip install pytesseract`."""

    name = "tesseract"

    def is_available(self) -> tuple[bool, str]:
        try:
            import pytesseract

            pytesseract.get_tesseract_version()
        except Exception:
            return False, "Tesseract is not installed"
        return True, "ok"

    def extract(self, image: Image.Image) -> OCRResultData:
        try:
            import pytesseract
        except ImportError as e:
            raise OCRUnavailable("pytesseract is not installed") from e
        low = get_settings().ocr_low_confidence * 100
        data = pytesseract.image_to_data(image, lang="eng", output_type=pytesseract.Output.DICT)
        lines: dict[tuple, list[str]] = {}
        confs, low_words = [], []
        for i, word in enumerate(data["text"]):
            if not word.strip():
                continue
            conf = float(data["conf"][i])
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            lines.setdefault(key, []).append(word)
            if conf >= 0:
                confs.append(conf)
                if conf < low:
                    low_words.append(word)
        text = "\n".join(" ".join(ws) for ws in lines.values())
        return OCRResultData(text=text, confidence=round(sum(confs) / len(confs) / 100, 4) if confs else None,
                             low_confidence_words=list(dict.fromkeys(low_words))[:200])


class MockProvider(OCRProvider):
    """For automated tests only."""

    name = "mock"
    text = "MOCK OCR TEXT\nTab. Paracetamol 500 mg PO TDS x 5 days"

    def extract(self, image: Image.Image) -> OCRResultData:
        return OCRResultData(text=self.text, confidence=0.9, low_confidence_words=["Paracetamol"])
