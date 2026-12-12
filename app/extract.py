"""Deterministic mock extraction (default, no key needed) + orchestration.

The mock extractor is a rule-based parser over the notice text itself: it
only emits a deadline when a segment of the *actual* text contains a real
date, and the citation is that exact segment. It never invents a date.
Live extraction (Gemini) is a separate path in app/gemini.py and its
output goes through the same validator.
"""
from __future__ import annotations

import re

from .dates import find_date_spans, parse_time_value, translate_bangla
from .validate import validate_deadline

_COURSE_RE = re.compile(r"\b([A-Za-z]{2,4})\s*(\d{3,4})([A-Za-z])?\b")
# Lab codes may carry a suffix letter ("Lab 12B") and galleries may be
# hyphenated ("Gallery-2"); the trailing word boundary in the original
# pattern prevented "Lab 12B" from matching at all.
_ROOM_RE = re.compile(r"\b(Room\s*\d+[A-Za-z]?|Lab-?\s*\d+[A-Za-z]?|Auditorium|Gallery-?\s*\d+)\b", re.IGNORECASE)
_FEE_RE = re.compile(r"(?:Tk|BDT|৳)\.?\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
# Words that look like course codes but are not: room/lab labels and
# month abbreviations ("Room 301", "Lab 301", "Dec 201") must never
# become a course, an event prefix, or an actor.
_BLOCKED_COURSE_WORDS = {
    "ROOM", "LAB", "JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL",
    "AUG", "SEP", "SEPT", "OCT", "NOV", "DEC",
}
_ISSUED_PREFIX_RE = re.compile(
    r"^issued:?\s*(?:\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+\s+\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})[.,\s]*",
    re.IGNORECASE,
)
_MONTH_AFTER_ROOM_RE = re.compile(
    r"\s*(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\b",
    re.IGNORECASE,
)


def _segments(text: str) -> list[str]:
    parts: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        # Protect abbreviation periods ("Tk. 5000") from sentence
        # splitting: the period is restored verbatim afterwards, so
        # citations remain exact substrings of the source text.
        protected = line
        for abbr in ("Tk.", "BDT.", "Rs.", "Mr.", "Mrs.", "Dr.", "Prof.", "St.", "No.", "etc."):
            protected = protected.replace(abbr + " ", abbr[:-1] + "\x00 ")
        for seg in re.split(r"(?<=[.!?।])\s+", protected):
            seg = seg.strip().replace("\x00", ".")
            if seg:
                parts.append(seg)
    return parts


def _course(translated: str) -> str | None:
    for m in _COURSE_RE.finditer(translated):
        word = m.group(1).upper()
        if word in _BLOCKED_COURSE_WORDS:
            continue
        suffix = (m.group(3) or "").upper()
        return f"{word} {m.group(2)}{suffix}"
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
        words = [w for w in re.findall(r"[A-Za-z]+", segment)
                 if w.lower() not in {"notice", "update", "issued", "room", "lab"}]
        return f"{course} {' '.join(words[:3]).title()}" if words else f"{course} Notice"
    words = [w for w in re.findall(r"[A-Za-z]+", segment)
             if w.lower() not in {"notice", "update", "issued", "room", "lab", "the", "a", "an", "on", "in", "at", "am", "pm",
                                  "january", "february", "march", "april", "may", "june", "july", "august",
                                  "september", "october", "november", "december",
                                  "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec"}
             and not w.isdigit()]
    return " ".join(words[:4]).title().strip(" .") or "Notice"


def _infer_actor(translated: str) -> str:
    m = re.search(r"all students of\s+([A-Za-z]+\s*\d+)", translated, re.IGNORECASE)
    if m and m.group(1).strip().split()[0].upper() not in _BLOCKED_COURSE_WORDS:
        return f"All students of {m.group(1).upper()}"
    if "all students" in translated.lower():
        return "All students"
    course = _course(translated)
    return f"All students of {course}" if course else "All students"


def _find_room(translated: str) -> str | None:
    for m in _ROOM_RE.finditer(translated):
        # A number that is really a day ("lab 15 December", "Room 15
        # December") is a date, not a room: skip a match whose digits
        # are immediately followed by a month name.
        if _MONTH_AFTER_ROOM_RE.match(translated[m.end():]):
            continue
        room = re.sub(r"\s+", " ", m.group(1).strip())
        room = re.sub(r"Lab-?\s*(\d+[A-Za-z]?)", r"Lab-\1", room, flags=re.IGNORECASE)
        room = re.sub(r"Room\s*(\d+[A-Za-z]?)", r"Room \1", room, flags=re.IGNORECASE)
        room = re.sub(r"Gallery-?\s*(\d+)", r"Gallery \1", room, flags=re.IGNORECASE)
        return room[0].upper() + room[1:] if room else room
    return None


def mock_extract_notice(notice: dict) -> tuple[list[dict], list[dict]]:
    """Returns (validated_deadlines, rejected)."""
    if not isinstance(notice, dict):
        return [], []
    text = notice.get("text")
    text = text if isinstance(text, str) else str(text or "")
    notice_id = notice.get("id")
    notice_id = notice_id if isinstance(notice_id, str) else str(notice_id or "")
    deadlines: list[dict] = []
    rejected: list[dict] = []
    seen: set[tuple] = set()

    segments = _segments(text)
    translated_segments = [translate_bangla(s) for s in segments]
    # Strip an "Issued: <date>" prefix so a header glued to the first
    # sentence ("Issued: 10 December 2026 The exam...") does not swallow
    # the deadline in that segment.
    usable: list[tuple[str, str]] = []
    for seg, trans in zip(segments, translated_segments):
        stripped = _ISSUED_PREFIX_RE.sub("", trans, count=1) if trans.strip().lower().startswith("issued") else trans
        if stripped.strip():
            usable.append((seg, stripped))
    # One pass over dates. Time/room stated in a dateless sentence are
    # attributed afterwards to the nearest deadline that lacks that
    # field (preceding deadline first), never broadcast to all. A fee
    # in a dateless sentence is NOT attributed: with no date of its own
    # it belongs to no identifiable deadline, and attaching it to a
    # neighbouring exam would invent an association.
    spans_per_segment = [find_date_spans(trans) for _seg, trans in usable]
    clarifications: list[tuple[int, str | None, str | None]] = []
    for seg_idx, ((_seg, translated), spans) in enumerate(zip(usable, spans_per_segment)):
        if not spans:
            clarifications.append((seg_idx, parse_time_value(translated, _seg),
                                   _find_room(translated)))
    # Deadlines are emitted in segment order; record each one's
    # segment so clarifications can be attributed by proximity.
    deadline_seg: list[int] = []
    for seg_idx, ((seg, translated), spans) in enumerate(zip(usable, spans_per_segment)):
        if not spans:
            continue
        for idx, (found, _start, _end) in enumerate(spans):
            # Clause around this date only: text between neighbouring
            # dates, with leading/trailing connectors trimmed, so a
            # second date's event keyword cannot steal the first date.
            # For a later date, start after the LAST connector before
            # it: otherwise the previous date's room ("... Room 301
            # and quiz on 20 December ...") is attributed to this date.
            lo = spans[idx - 1][2] if idx > 0 else 0
            if idx > 0:
                conns = list(re.finditer(r"\b(and|or|then|also)\b", translated[lo:_start],
                                         flags=re.IGNORECASE))
                if conns:
                    lo = lo + conns[-1].end()
            hi = spans[idx + 1][1] if idx + 1 < len(spans) else len(translated)
            clause = translated[lo:hi]
            if idx > 0:
                clause = re.sub(r"^[\s,;]+(and|or|then|also)\b", "", clause, flags=re.IGNORECASE)
            if idx + 1 < len(spans):
                # Cut at the first connector after this date, so the
                # next date's event keyword ("quiz") cannot steal it.
                rel_end = _end - lo
                conn = re.search(r"\b(and|or|then|also)\b", clause[rel_end:], flags=re.IGNORECASE)
                if conn:
                    clause = clause[: rel_end + conn.start()].rstrip(" ,;")
            due_time = parse_time_value(clause, seg)
            room = _find_room(clause)
            fee_m = _FEE_RE.search(clause)
            fee = f"Tk {fee_m.group(1)}" if fee_m else None
            seg_course = _course(translated)
            clause_for_event = clause
            if seg_course and not _course(clause):
                clause_for_event = f"{seg_course} {clause}"
            raw = {
                "event": _infer_event(clause_for_event, seg),
                "actor": _infer_actor(clause_for_event),
                "due_date": found.isoformat(),
                "due_time": due_time,
                "room_or_link": room,
                "fee": fee,
                "source_notice_id": notice_id,
                "citation": seg,
            }
            ok, normalised, reasons = validate_deadline(raw, text)
            if ok and normalised:
                key = (normalised["event"], normalised["due_date"], normalised["due_time"],
                       normalised["room_or_link"], normalised["fee"], normalised["citation"])
                if key in seen:
                    continue
                seen.add(key)
                deadlines.append(normalised)
                deadline_seg.append(seg_idx)
            else:
                rejected.append({"notice_id": notice_id, "raw": raw, "reasons": reasons})
    # Merge duplicate restatements of the same date in the same
    # segment ("18 December 2026 (2026-12-18)"): keep the first
    # deadline, filling any missing time/room/fee from the duplicate.
    merged: list[dict] = []
    merged_seg: list[int] = []
    for d, s in zip(deadlines, deadline_seg):
        key = (d["source_notice_id"], d["citation"], d["due_date"])
        existing = next((m for m in merged if (m["source_notice_id"], m["citation"], m["due_date"]) == key), None)
        if existing is None:
            merged.append(d)
            merged_seg.append(s)
        else:
            for field in ("due_time", "room_or_link", "fee"):
                if existing.get(field) in (None, "") and d.get(field):
                    existing[field] = d[field]
    deadlines, deadline_seg = merged, merged_seg
    # Attribute each dateless clarification to the nearest deadline
    # that lacks that field: preceding deadlines first (nearest back),
    # then following deadlines. Never overwrite a field already set.
    for seg_idx, clar_time, clar_room in clarifications:
        if clar_time is None and clar_room is None:
            continue
        ordered = [i for i, s in enumerate(deadline_seg) if s < seg_idx]
        ordered = ordered[::-1] + [i for i, s in enumerate(deadline_seg) if s > seg_idx]
        for field, value in (("due_time", clar_time), ("room_or_link", clar_room)):
            if value is None:
                continue
            for i in ordered:
                if deadlines[i].get(field) in (None, ""):
                    deadlines[i][field] = value
                    break
    return deadlines, rejected


def mock_extract(notices: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Returns (deadlines, rejected, unverifiable)."""
    all_deadlines: list[dict] = []
    all_rejected: list[dict] = []
    unverifiable: list[dict] = []
    for notice in notices:
        if not isinstance(notice, dict):
            unverifiable.append({
                "notice_id": "",
                "reason": "Notice is not an object; no deadline was invented.",
            })
            continue
        deadlines, rejected = mock_extract_notice(notice)
        all_deadlines.extend(deadlines)
        all_rejected.extend(rejected)
        if not deadlines:
            unverifiable.append({
                "notice_id": str(notice.get("id") or ""),
                "reason": "No parseable date with an exact citation was found; no deadline was invented.",
            })
    return all_deadlines, all_rejected, unverifiable
