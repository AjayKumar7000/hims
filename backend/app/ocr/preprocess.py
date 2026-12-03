"""Image clean-up before OCR, and PDF page rendering."""
from __future__ import annotations

import io

from PIL import Image, ImageOps

MAX_SIDE = 2048


def load_pages(data: bytes, content_type: str, max_pages: int = 30) -> list[Image.Image]:
    if content_type == "application/pdf":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(data)
        try:
            pages = []
            for i in range(min(len(pdf), max_pages)):
                page = pdf[i]
                pages.append(page.render(scale=200 / 72).to_pil())  # ~200 dpi
                page.close()
            return pages
        finally:
            pdf.close()
    img = Image.open(io.BytesIO(data))
    return [img]


def _deskew(img: Image.Image) -> Image.Image:
    """Straighten slightly rotated photos. Uses OpenCV if installed, else no-op."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return img
    gray = np.array(img.convert("L"))
    thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) < 100:
        return img
    angle = cv2.minAreaRect(coords)[-1]
    angle = -(90 + angle) if angle < -45 else -angle
    if angle > 45:
        angle -= 90
    if abs(angle) < 0.5 or abs(angle) > 15:
        return img
    return img.rotate(angle, expand=True, fillcolor="white")


def prepare(img: Image.Image) -> Image.Image:
    img = ImageOps.exif_transpose(img)
    img = img.convert("RGB")
    img = _deskew(img)
    w, h = img.size
    scale = MAX_SIDE / max(w, h)
    if scale < 1:
        img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    elif max(w, h) < 1000:  # small photos: upscale a little for better recognition
        img = img.resize((w * 2, h * 2), Image.LANCZOS)
    return ImageOps.autocontrast(img, cutoff=1)
