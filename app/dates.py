"""Date/time parsing for NoticeLedger.

All dates are interpreted in Asia/Dhaka. Bangla digits and month names are
translated before parsing so Bangla/Banglish notices parse the same way as
English ones. A date that is not a real calendar date is rejected by
``datetime.date`` (e.g. 30 February) — never silently corrected.
"""
from __future__ import annotations

import re
from datetime import date, time as dtime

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
    "সকাল": "AM",
    "দুপুর": "PM",
    "বিকাল": "PM",
    "বিকেল": "PM",
    "সন্ধ্যা": "PM",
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
    r"(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+(\d{4})",
    re.IGNORECASE,
)
_DATE_MDY = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+(\d{1,2}),\s+(\d{4})",
    re.IGNORECASE,
)
_DATE_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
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


def find_date(text: str) -> date | None:
    """Return the first real calendar date found in *text*, or None."""
    t = translate_bangla(text)
    m = _DATE_DMY.search(t)
    if m:
        day, mon, year = int(m.group(1)), MONTHS[m.group(2).lower()], int(m.group(3))
        try:
            return date(year, mon, day)
        except ValueError:
            return None
    m = _DATE_MDY.search(t)
    if m:
        mon, day, year = MONTHS[m.group(1).lower()], int(m.group(2)), int(m.group(3))
        try:
            return date(year, mon, day)
        except ValueError:
            return None
    m = _DATE_ISO.search(t)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = _DATE_NUM.search(t)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    return None


def parse_date_value(value: object) -> date | None:
    """Parse a deadline's due_date value (date, ISO string, or prose date)."""
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        s = value.strip()
        try:
            return date.fromisoformat(s)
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
    m = _TIME_RE.search(translate_bangla(combined))
    if not m:
        return None
    hour, minute, marker = int(m.group(1)), int(m.group(2)), m.group(3)
    if minute > 59 or hour > 23:
        return None
    if marker:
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
