"""Application deadline parsing, normalization, and expiration checks."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

# Matches explicit deadline phrases such as:
# "Application deadline: 2026-12-31", "Apply by December 31, 2026", "Closes on 31 Dec 2026"
_DEADLINE_PATTERNS = [
    re.compile(
        r"(?:application\s+deadline|apply\s+by|closing\s+date|closes\s+on|deadline)\s*[:\-]?\s*"
        r"(\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)?)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:application\s+deadline|apply\s+by|closing\s+date|closes\s+on|deadline)\s*[:\-]?\s*"
        r"([A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:application\s+deadline|apply\s+by|closing\s+date|closes\s+on|deadline)\s*[:\-]?\s*"
        r"(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})",
        re.IGNORECASE,
    ),
]

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%B %d, %Y",
    "%B %d %Y",
    "%b %d, %Y",
    "%b %d %Y",
    "%d %B %Y",
    "%d %b %Y",
)


def parse_datetime_utc(raw: Any) -> datetime | None:
    """Parse an epoch timestamp, ISO-8601 string, RFC-2822 date, or common date string to UTC."""
    if raw is None or raw == "":
        return None

    if isinstance(raw, (int, float)):
        try:
            # Handle millisecond epochs if > 1e12
            ts = float(raw) / 1000.0 if float(raw) > 1e12 else float(raw)
            if ts <= 0:
                return None
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        except (OSError, OverflowError, ValueError):
            return None

    text = str(raw).strip()
    if not text:
        return None

    # Numeric string epoch
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return parse_datetime_utc(float(text))

    # ISO-8601
    iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            # Date-only strings default to end of day UTC if used as a deadline?
            # Keep midnight UTC here; callers can treat date-only deadlines inclusively.
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass

    # RFC-2822 (RSS pubDate)
    try:
        dt = parsedate_to_datetime(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        pass

    cleaned = re.sub(r"\s+", " ", text.replace(",", ", ")).strip()
    cleaned = re.sub(r"\s+,", ",", cleaned)
    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(cleaned, fmt)
            return dt.replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
        except ValueError:
            continue

    return None


def normalize_deadline(raw: Any) -> str | None:
    """Normalize a raw deadline value into a UTC ISO-8601 string with Z suffix."""
    if raw is None or raw == "":
        return None
    text = str(raw).strip()
    dt = parse_datetime_utc(raw)
    if dt is None:
        return None
    # If the input was a bare YYYY-MM-DD date, treat it as valid through end-of-day UTC.
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        dt = dt.replace(hour=23, minute=59, second=59)
    return dt.isoformat().replace("+00:00", "Z")


def extract_deadline_from_text(text: str) -> str | None:
    """Best-effort extraction of an application deadline from job description text."""
    if not text:
        return None
    plain = re.sub(r"<[^>]+>", " ", text)
    for pattern in _DEADLINE_PATTERNS:
        match = pattern.search(plain)
        if match:
            normalized = normalize_deadline(match.group(1))
            if normalized:
                return normalized
    return None


def is_deadline_expired(
    application_deadline: str | None,
    now: datetime | None = None,
) -> bool:
    """Return True only when a known deadline is strictly in the past.

    Listings with unknown deadlines (None) return False so they are retained
    and flagged with deadline_status='unknown'.
    """
    if not application_deadline:
        return False
    dt = parse_datetime_utc(application_deadline)
    if dt is None:
        return False
    reference = now or datetime.now(timezone.utc)
    return dt < reference
