"""Petits utilitaires de parsing, tolérants aux données inattendues."""
from __future__ import annotations

import html
import re
import unicodedata

_TAG_RE = re.compile(r"<[^>]*>")
_SUFFIX_RE = re.compile(r"\s*\[\s*(\d+):(\d{2})(?::(\d{2}))?\s*\]\s*$")
_INT_RE = re.compile(r"^\d+$")
_TIME_RE = re.compile(r"^-?\d+(:\d+){0,2}(\.\d+)?$")
_LAPS_RE = re.compile(r"^\+?\s*(\d+)\s*(tours?|laps?|t|l)\.?$", re.I)


def clean_text(value: str | None) -> str:
    """Retire les balises HTML, décode les entités, normalise les espaces."""
    if value is None:
        return ""
    if "<" in value:
        value = _TAG_RE.sub(" ", value)
    value = html.unescape(value)
    return " ".join(value.split())


def split_member(text: str) -> tuple[str, int | None]:
    """'Nom [M:SS]' -> ('Nom', secondes). Sans suffixe : ('Nom', None)."""
    text = clean_text(text)
    m = _SUFFIX_RE.search(text)
    if not m:
        return text, None
    a, b, c = m.group(1), m.group(2), m.group(3)
    if c is None:
        elapsed = int(a) * 60 + int(b)
    else:
        elapsed = int(a) * 3600 + int(b) * 60 + int(c)
    return text[: m.start()].strip(), elapsed


def strip_suffix(text: str) -> str:
    return split_member(text)[0]


def parse_int(text: str | None) -> int | None:
    """Entier strict ('12' oui, 'Tour 12' ou '1:02' non)."""
    if text is None:
        return None
    text = text.strip()
    return int(text) if _INT_RE.match(text) else None


def parse_time_s(text: str | None) -> float | None:
    """'1:05.123', '65.123', '+1.234', '-0.5' -> secondes. Sinon None."""
    if text is None:
        return None
    s = text.strip().replace(",", ".").lstrip("+").strip()
    if not s or not _TIME_RE.match(s):
        return None
    neg = s.startswith("-")
    s = s.lstrip("-")
    secs = 0.0
    for part in s.split(":"):
        secs = secs * 60 + float(part)
    return -secs if neg else secs


def parse_gap(text: str | None) -> tuple[float | None, int | None]:
    """Écart affiché -> (secondes, tours). '1.234' -> (1.234, None) ; '2 Tours' -> (None, 2)."""
    if not text:
        return None, None
    s = text.strip()
    m = _LAPS_RE.match(s)
    if m:
        return None, int(m.group(1))
    return parse_time_s(s), None


def norm_name(text: str | None) -> str:
    """Nom normalisé pour comparaison : sans accents, minuscules, alphanumérique."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def fmt_ms(ms: float | int | None) -> str:
    if ms is None:
        return "-"
    total = ms / 1000.0
    m = int(total // 60)
    return f"{m}:{total - 60 * m:06.3f}"
