"""Keep only English text from OCR output.

GLM-OCR reads many languages. HIMS discharge summaries are in English, so any
text in other scripts (Hindi, Telugu, Tamil, Chinese, Arabic, …) is removed,
accented letters are reduced to plain English letters (é → e), and full-width
punctuation the model sometimes produces (：，（）。) becomes normal ASCII.

Medical symbols are kept: ° µ ± × ÷ ≤ ≥ → ← ↑ ↓ • – — ‰ ₹ and the Greek
letters used in drug/lab names (α-blocker, β-HCG, γ-GT, Δ …).
"""
from __future__ import annotations

import re
import unicodedata

# Allowed non-ASCII characters (after NFKC normalisation).
_KEEP_SYMBOLS = set(
    "°µμ±×÷≤≥≠≈→←↑↓↔•·–—‘’“”…‰₹€£√∆Δαβγδεκλω"
)
# Punctuation from CJK / full-width text that NFKC does not convert.
_MAP = str.maketrans({"。": ".", "、": ",", "「": '"', "」": '"', "『": '"', "』": '"', "【": "[", "】": "]",
                      "〈": "<", "〉": ">", "《": '"', "》": '"', "⁄": "/", " ": " ", "\r": None})
_SPACES = re.compile(r"[ \t]{2,}")
_EMPTY_BRACKETS = re.compile(r"\(\s*\)|\[\s*\]|\{\s*\}|\"\s*\"")


def _english_char(ch: str) -> str | None:
    """Return the character to keep (possibly simplified), or None to drop it."""
    if ch == "\n" or ch == "\t" or " " <= ch <= "~":
        return ch
    if ch in _KEEP_SYMBOLS:
        return ch
    # Accented Latin letter → plain letter (é → e, ñ → n). Other scripts → dropped.
    if unicodedata.category(ch).startswith("L") and "LATIN" in unicodedata.name(ch, ""):
        base = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
        return base or None
    if unicodedata.category(ch) in {"Zs"}:
        return " "
    return None


def english_only(text: str) -> tuple[str, int]:
    """Return (english_text, number_of_characters_removed)."""
    if not text:
        return "", 0
    text = unicodedata.normalize("NFKC", text).translate(_MAP)
    out_lines: list[str] = []
    removed = 0
    for line in text.split("\n"):
        kept: list[str] = []
        line_removed = 0
        for ch in line:
            k = _english_char(ch)
            if k is None:
                line_removed += 1
            else:
                kept.append(k)
        removed += line_removed
        new = _SPACES.sub(" ", _EMPTY_BRACKETS.sub("", "".join(kept))).strip()
        # A line that was (mostly) another language leaves only punctuation behind: drop it.
        if line_removed and not any(c.isalnum() for c in new):
            continue
        out_lines.append(new if line_removed else "".join(kept).rstrip())
    result = re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()
    return result, removed


def is_english_word(word: str) -> bool:
    cleaned, removed = english_only(word)
    return removed == 0 and bool(cleaned)
