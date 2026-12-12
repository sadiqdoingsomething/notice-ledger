"""Deterministic mock extraction (default, no key needed) + orchestration.

The mock extractor is a rule-based parser over the notice text itself: it
only emits a deadline when a segment of the *actual* text contains a real
date, and the citation is that exact segment. It never invents a date.
Live extraction (Gemini) is a separate path in app/gemini.py and its
output goes through the same validator.
"""
from __future__ import annotations

import re

from .dates import find_date, parse_time_value, translate_bangla
from .validate import validate_deadline

_COURSE_RE = re.compile(r"\b([A-Za-z]{2,4})\s*(\d{3})\b")
_ROOM_RE = re.compile(r"\b(Room\s*\d+|Lab-?\s*\d+|Auditorium)\b", re.IGNORECASE)
_FEE_RE = re.compile(r"(?:Tk|BDT|৳)\s*([\d,]+)", re.IGNORECASE)


def _segments(text: str) -> list[str]:
    parts: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        for seg in re.split(r"(?<=[.!?।])\s+", line):
            seg = seg.strip()
            if seg:
                parts.append(seg)
    return parts


def _course(translated: str) -> str | None:
    m = _COURSE_RE.search(translated)
    if m:
        return f"{m.group(1).upper()} {m.group(2)}"
    return None


def _infer_event(translated: str, segment: str) -> str:
    low = translated.lower()
    course = _course(translated)
    if "fee" in low:
        return f"{course} Semester Fee" if course else "Semester Fee"
    if "lab" in low:
        return f"{course} Lab Class" if course else "Lab Class"
    if "assignment" in low:
        num = re.search(r"assignment\s*(\d+)", low)
        label = f"Assignment {num.group(1)}" if num else "Assignment"
        return f"{course} {label}" if course else label
    if "quiz" in low:
        return f"{course} Quiz" if course else "Quiz"
    if "viva" in low:
        return f"{course} Project Viva" if course else "Project Viva"
    if "exam" in low:
        return f"{course} Final Exam" if course else "Final Exam"
    if "guest lecture" in low or "lecture" in low:
        return "Guest Lecture"
    if "no classes" in low or "holiday" in low:
        return "No Classes (Holiday)"
    if course:
        words = [w for w in re.findall(r"[A-Za-z]+", segment) if w.lower() not in {"notice", "update", "issued"}]
        return f"{course} {' '.join(words[:3]).title()}" if words else f"{course} Notice"
    return " ".join(segment.split()[:5]).strip(" .")


def _infer_actor(translated: str) -> str:
    m = re.search(r"all students of\s+([A-Za-z]+\s*\d+)", translated, re.IGNORECASE)
    if m:
        return f"All students of {m.group(1).upper()}"
    if "all students" in translated.lower():
        return "All students"
    course = _course(translated)
    return f"All students of {course}" if course else "All students"


def _find_room(translated: str) -> str | None:
    m = _ROOM_RE.search(translated)
    if not m:
        return None
    room = re.sub(r"\s+", " ", m.group(1).strip())
    room = re.sub(r"Lab-?\s*(\d+)", r"Lab-\1", room, flags=re.IGNORECASE)
    room = re.sub(r"Room\s*(\d+)", r"Room \1", room, flags=re.IGNORECASE)
    return room[0].upper() + room[1:] if room else room


def mock_extract_notice(notice: dict) -> tuple[list[dict], list[dict]]:
    """Returns (validated_deadlines, rejected)."""
    text = str(notice.get("text") or "")
    notice_id = str(notice.get("id") or "")
    deadlines: list[dict] = []
    rejected: list[dict] = []
    whole_translated = translate_bangla(text)
    fallback_time = parse_time_value(whole_translated, text)
    fallback_room = _find_room(whole_translated)

    for seg in _segments(text):
        translated = translate_bangla(seg)
        if translated.strip().lower().startswith("issued:"):
            continue
        found = find_date(translated)
        if found is None:
            continue
        due_time = parse_time_value(translated, seg) or fallback_time
        room = _find_room(translated) or fallback_room
        # A room mentioned only in a *different* segment of a multi-deadline
        # notice could be wrong; only fall back when the notice has one date.
        if _find_room(translated) is None and len([s for s in _segments(text) if find_date(translate_bangla(s))]) > 1:
            room = _find_room(translated)
        fee_m = _FEE_RE.search(seg) or _FEE_RE.search(text)
        fee = f"Tk {fee_m.group(1)}" if fee_m else None
        raw = {
            "event": _infer_event(translated, seg),
            "actor": _infer_actor(translated),
            "due_date": found.isoformat(),
            "due_time": due_time,
            "room_or_link": room,
            "fee": fee,
            "source_notice_id": notice_id,
            "citation": seg,
        }
        ok, normalised, reasons = validate_deadline(raw, text)
        if ok and normalised:
            deadlines.append(normalised)
        else:
            rejected.append({"notice_id": notice_id, "raw": raw, "reasons": reasons})
    return deadlines, rejected


def mock_extract(notices: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Returns (deadlines, rejected, unverifiable)."""
    all_deadlines: list[dict] = []
    all_rejected: list[dict] = []
    unverifiable: list[dict] = []
    for notice in notices:
        deadlines, rejected = mock_extract_notice(notice)
        all_deadlines.extend(deadlines)
        all_rejected.extend(rejected)
        if not deadlines:
            unverifiable.append({
                "notice_id": str(notice.get("id") or ""),
                "reason": "No parseable date with an exact citation was found; no deadline was invented.",
            })
    return all_deadlines, all_rejected, unverifiable
