"""Upload checks: real file type (magic bytes), size, and metadata stripping."""
from __future__ import annotations

import io

from fastapi import HTTPException, status
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import get_settings

try:  # HEIC/HEIF photos from iPhones
    from pillow_heif import register_heif_opener

    register_heif_opener()
except Exception:  # pragma: no cover - optional
    pass

Image.MAX_IMAGE_PIXELS = 60_000_000  # guard against decompression bombs


def sniff(data: bytes) -> str | None:
    """Detect file type from content, never from the file name."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:5] == b"%PDF-":
        return "application/pdf"
    if data[4:8] == b"ftyp" and data[8:12] in {b"heic", b"heix", b"hevc", b"heif", b"mif1", b"msf1"}:
        return "image/heic"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _too_big() -> HTTPException:
    return HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                         f"File is larger than {get_settings().max_upload_mb} MB.")


def _clean_image(data: bytes) -> tuple[bytes, str]:
    """Re-encode the image: applies EXIF rotation, then drops ALL metadata
    (GPS location, device info, etc.)."""
    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The image could not be read.") from e
    out = io.BytesIO()
    if img.mode in ("RGBA", "LA", "P"):
        img.convert("RGBA").save(out, format="PNG", optimize=True)
        return out.getvalue(), "image/png"
    img.convert("RGB").save(out, format="JPEG", quality=92)
    return out.getvalue(), "image/jpeg"


def validate_clinical_upload(data: bytes) -> tuple[bytes, str]:
    if len(data) > get_settings().max_upload_mb * 1024 * 1024:
        raise _too_big()
    if not data:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The file is empty.")
    kind = sniff(data)
    if kind is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                            "Only JPG, PNG, HEIC, WEBP images and PDF files are allowed.")
    if kind == "application/pdf":
        if b"/JavaScript" in data or b"/JS " in data or b"/Launch" in data:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "This PDF contains active content and was refused.")
        return data, kind
    return _clean_image(data)


def validate_image_only(data: bytes) -> tuple[bytes, str]:
    if len(data) > get_settings().max_upload_mb * 1024 * 1024:
        raise _too_big()
    kind = sniff(data)
    if kind is None or kind == "application/pdf":
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Please upload a JPG or PNG image.")
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)
    img.thumbnail((1200, 1200))
    out = io.BytesIO()
    img.convert("RGBA").save(out, format="PNG", optimize=True)
    return out.getvalue(), "image/png"
