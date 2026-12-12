"""Date/time parsing for NoticeLedger.

All dates are interpreted in Asia/Dhaka. Bangla digits and month names are
translated before parsing so Bangla/Banglish notices parse the same way as
English ones. A date that is not a real calendar date is rejected by
``datetime.date`` (e.g. 30 February) — never silently corrected.
"""
from __future__ import annotations

import re
from datetime import date, datetime

BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

BANGLA_MONTHS = {
    "জানুয়ারি": "January",
    "জানুয়ারি": "January",
    "ফেব্রুয়ারি": "February",
    "ফেব্রুয়ারি": "February",
    "মার্চ": "March",
    "এপ্রিল": "April",
    "মে": "May",
    "জুন": "June",
    "জুলাই": "July",
    "আগস্ট": "August",
    "সেপ্টেম্বর": "September",
    "অক্টোবর": "October",
    "নভেম্বর": "November",
    "ডিসেম্বর": "December",
}

BANGLA_WORDS = {
    "সিএসই": "CSE",
    "পরীক্ষা": "exam",
    "ল্যাব": "lab",
    "ক্লাস": "class",
    "ফি": "fee",
    # Suffixed time-of-day forms must precede the bare forms: replacing
    # "দুপুর" inside "দুপুরে" would leave "PMে" and the PM marker would
    # never be recognised. Likewise "রাত" (night) is PM and "ভোর"
    # (dawn) is AM.
    "সকালে": "AM",
    "দুপুরে": "PM",
    "বিকেলে": "PM",
    "বিকালে": "PM",
    "সন্ধ্যায়": "PM",
    "রাতে": "PM",
    "ভোরে": "AM",
    "সকাল": "AM",
    "দুপুর": "PM",
    "বিকাল": "PM",
    "বিকেল": "PM",
    "সন্ধ্যা": "PM",
    "রাত": "PM",
    "ভোর": "AM",
}

MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

_DATE_DMY = re.compile(
    r"(\d{1,2})(?:st|nd|rd|th|ই|এ|তম|লা|রা|ঠা)?\s+(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?\s*,?\s*(\d{4})",
    re.IGNORECASE,
)
_DATE_MDY = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?\s+(\d{1,2})(?:st|nd|rd|th|ই|এ|তম|লা|রা|ঠা)?\s*,?\s*(\d{4})",
    re.IGNORECASE,
)
_DATE_DMY_DASH = re.compile(
    r"(\d{1,2})-(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?-(\d{4})",
    re.IGNORECASE,
)
_DATE_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_DATE_YMD_SLASH = re.compile(r"(\d{4})/(\d{1,2})/(\d{1,2})")
_DATE_NUM = re.compile(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})")
_TIME_RE = re.compile(r"(\d{1,2}):(\d{2})\s*(AM|PM|am|pm)?")


def translate_bangla(text: str) -> str:
    """Translate Bangla digits/months/keywords to English for parsing only.

    The original text is always kept for citations; this is only a
    parsing aid and never replaces the source text.
    """
    out = text.translate(BANGLA_DIGITS)
    for bn, en in BANGLA_MONTHS.items():
        out = out.replace(bn, en)
    for bn, en in BANGLA_WORDS.items():
        out = out.replace(bn, en)
    return out


def _scan_dates(text: str) -> list[tuple[int, int, date]]:
    """All real dates in *text* as (start, end, date), in text order,
    with overlapping matches kept only once. Shared by find_dates()
    and find_date_spans() so the two can never drift apart."""
    t = translate_bangla(text)
    found: list[tuple[int, int, date]] = []
    patterns = [
        (_DATE_DMY, lambda m: (int(m.group(1)), MONTHS[m.group(2).lower()], int(m.group(3)))),
        (_DATE_MDY, lambda m: (int(m.group(2)), MONTHS[m.group(1).lower()], int(m.group(3)))),
        (_DATE_DMY_DASH, lambda m: (int(m.group(1)), MONTHS[m.group(2).lower()], int(m.group(3)))),
        (_DATE_ISO, lambda m: (int(m.group(3)), int(m.group(2)), int(m.group(1)))),
        (_DATE_YMD_SLASH, lambda m: (int(m.group(3)), int(m.group(2)), int(m.group(1)))),
        (_DATE_NUM, lambda m: (int(m.group(1)), int(m.group(2)), int(m.group(3)))),
    ]
    for regex, build in patterns:
        for m in regex.finditer(t):
            try:
                day, mon, year = build(m)
                found.append((m.start(), m.end(), date(year, mon, day)))
            except (ValueError, KeyError):
                continue
    found.sort(key=lambda item: (item[0], item[1]))
    out: list[tuple[int, int, date]] = []
    seen: list[tuple[int, int]] = []
    for start, end, d in found:
        if any(start < e and s < end for s, e in seen):
            continue
        seen.append((start, end))
        out.append((start, end, d))
    return out


def find_dates(text: str) -> list[date]:
    """Return every real calendar date found in *text*, in text order.

    All patterns are scanned and matches are ordered by their position,
    so the first date *in the text* wins (previously the DMY pattern was
    tried first wherever it appeared, even after an earlier ISO date).
    Matches that fail ``datetime.date`` (e.g. 31 April) are skipped
    instead of aborting the search, and overlapping matches are kept
    only once.
    """
    return [d for _start, _end, d in _scan_dates(text)]


def find_date(text: str) -> date | None:
    """Return the first real calendar date found in *text*, or None."""
    dates = find_dates(text)
    return dates[0] if dates else None


def find_date_spans(text: str) -> list[tuple[date, int, int]]:
    """Like :func:`find_dates`, but with (date, start, end) spans in the
    Bangla-translated text, for splitting a segment around its dates."""
    return [(d, start, end) for start, end, d in _scan_dates(text)]


def parse_date_value(value: object) -> date | None:
    """Parse a deadline's due_date value (date, ISO string, or prose date)."""
    if isinstance(value, datetime):
        # datetime is a subclass of date; normalise to the calendar date
        # so a datetime due_date matches the date in its citation.
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        s = value.strip()
        try:
            parsed = date.fromisoformat(s)
            return parsed.date() if isinstance(parsed, datetime) else parsed
        except ValueError:
            pass
        return find_date(s)
    return None


def parse_time_value(text: str, original: str = "") -> str | None:
    """Parse HH:MM (24h) from text; returns 'HH:MM' or None.

    AM/PM markers win. Bangla 'sokal' (morning) was translated to AM above;
    'dupur/bikal' to PM. A bare time with no marker is returned as-is.
    """
    combined = f"{text} {original}"
    t = translate_bangla(combined)
    m = _TIME_RE.search(t)
    if not m:
        return None
    hour, minute, marker = int(m.group(1)), int(m.group(2)), m.group(3)
    if not marker:
        # A marker that precedes the time ("PM 2:00", Bangla "দুপুর ২:০০"
        # translated to "PM 2:00") applies to that time. Only a marker
        # immediately before the match counts, so a marker belonging to
        # an earlier time in the same text is never borrowed.
        pre = re.search(r"\b(AM|PM)\s*$", t[: m.start()])
        if pre:
            marker = pre.group(1)
    if minute > 59 or hour > 23:
        return None
    if marker:
        # A 12-hour marker with a 24-hour hour (e.g. "13:00 PM") is
        # contradictory; reject it rather than inventing a time.
        if hour > 12:
            return None
        marker = marker.upper()
        if marker == "PM" and hour < 12:
            hour += 12
        if marker == "AM" and hour == 12:
            hour = 0
    return f"{hour:02d}:{minute:02d}"


def parse_time_string(value: object) -> str | None:
    if isinstance(value, str):
        s = value.strip()
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", s)
        if m:
            h, mi = int(m.group(1)), int(m.group(2))
            if 0 <= h <= 23 and 0 <= mi <= 59:
                return f"{h:02d}:{mi:02d}"
        return parse_time_value(s)
    return None
