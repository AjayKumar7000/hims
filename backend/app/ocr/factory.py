from __future__ import annotations

from app.core.config import get_settings
from app.ocr.base import OCRProvider
from app.ocr.glm_ollama import GLMOllamaProvider
from app.ocr.providers import GLMTransformersProvider, MockProvider, TesseractProvider

PROVIDERS: dict[str, type[OCRProvider]] = {
    GLMOllamaProvider.name: GLMOllamaProvider,
    GLMTransformersProvider.name: GLMTransformersProvider,
    TesseractProvider.name: TesseractProvider,
    MockProvider.name: MockProvider,
}


def get_provider(name: str | None = None) -> OCRProvider:
    name = name or get_settings().ocr_provider
    try:
        return PROVIDERS[name]()
    except KeyError as e:
        raise ValueError(f"Unknown OCR provider '{name}'. Options: {', '.join(PROVIDERS)}") from e


def get_fallback() -> OCRProvider | None:
    name = get_settings().ocr_fallback_provider
    if not name or name == get_settings().ocr_provider:
        return None
    provider = get_provider(name)
    ok, _ = provider.is_available()
    return provider if ok else None
