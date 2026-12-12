"""Deterministic conflict / change / duplicate engine. No LLM involved.

Deadlines are grouped by a normalised event key (course + type). Within a
group, sorted by the order the notices were supplied:
  * CONFLICT — same event, two different dates, or two different rooms.
  * CHANGE   — a later notice supersedes an earlier one on date or room.
  * DUPLICATE — same event, date and room already seen.
"""
from __future__ import annotations

import re
from datetime import date as _date

from .dates import translate_bangla

_TYPE_KEYWORDS = [
    ("fee", "fee"),
    ("lab", "lab"),
    ("assignment", "assignment"),
    ("quiz", "quiz"),
    ("viva", "viva"),
    ("exam", "exam"),
    ("lecture", "lecture"),
    ("no classes", "holiday"),
    ("holiday", "holiday"),
]


_BLOCKED_COURSE_WORDS = {
    "ROOM", "LAB", "JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL",
    "AUG", "SEP", "SEPT", "OCT", "NOV", "DEC",
}


def _course_code(event: str) -> str | None:
    """First course code in *event*, skipping room/lab/month lookalikes."""
    t = translate_bangla(event)
    for m in re.finditer(r"\b([A-Za-z]{2,4})\s*(\d{3,4})([A-Za-z])?\b", t):
        if m.group(1).upper() in _BLOCKED_COURSE_WORDS:
            continue
        return f"{m.group(1).lower()}{m.group(2)}{(m.group(3) or '').lower()}"
    return None


def _type_token(event: str) -> str:
    t = translate_bangla(event).lower()
    for keyword, token in _TYPE_KEYWORDS:
        if keyword in t:
            return token
    # Fallback: a generic token, never the course code itself ("cse").
    if _course_code(event):
        return "general"
    words = re.findall(r"[a-z]+", t)
    return words[0] if words else "event"


def normalize_event_key(event: str) -> str:
    token = _type_token(event)
    code = _course_code(event)
    if code:
        return f"{code}_{token}"
    return token


def _norm_room(room: str | None) -> str | None:
    if not room:
        return None
    # "Room 301", "Room301", "room  301" and "Lab-1"/"Lab 1"/"Lab1"
    # are the same room; normalise away case, spaces and hyphens, and
    # leading zeros in numbers ("Lab-01" is "Lab-1").
    r = re.sub(r"[\s\-]+", "", room.strip().upper())
    r = re.sub(r"\d+", lambda m: str(int(m.group(0))), r)
    r = r.strip(".,;")
    return r or None


def detect_findings(deadlines: list[dict]) -> list[dict]:
    """deadlines: validated deadline dicts in input order. Returns findings."""
    groups: dict[str, list[dict]] = {}
    for d in deadlines:
        if not isinstance(d, dict) or not d.get("event") or not d.get("due_date"):
            continue
        groups.setdefault(normalize_event_key(d["event"]), []).append(d)

    findings: list[dict] = []
    for key, group in groups.items():
        event = group[0]["event"]
        notice_ids = [d.get("source_notice_id", "") for d in group]

        dates = sorted({d["due_date"] for d in group})
        if len(dates) > 1:
            findings.append({
                "type": "CONFLICT", "event_key": key, "event": event,
                "field": "due_date", "values": dates, "notice_ids": notice_ids,
                "message": f"{event}: conflicting dates {', '.join(dates)}.",
            })
        rooms = sorted({_norm_room(d.get("room_or_link")) for d in group if d.get("room_or_link")})
        if len(rooms) > 1:
            # Display values in original casing, sorted by normalised form.
            display = sorted({d["room_or_link"] for d in group if d.get("room_or_link")},
                             key=lambda r: _norm_room(r) or "")
            findings.append({
                "type": "CONFLICT", "event_key": key, "event": event,
                "field": "room_or_link", "values": display, "notice_ids": notice_ids,
                "message": f"{event}: conflicting rooms {', '.join(display)}.",
            })

        seen: list[dict] = []
        for d in group:
            if seen:
                prev = seen[-1]
                changed: list[str] = []
                values: list = []
                if d["due_date"] != prev["due_date"]:
                    changed.append("due_date")
                    values += [prev["due_date"], d["due_date"]]
                if _norm_room(d.get("room_or_link")) != _norm_room(prev.get("room_or_link")) and (d.get("room_or_link") or prev.get("room_or_link")):
                    changed.append("room_or_link")
                    values += [prev.get("room_or_link"), d.get("room_or_link")]
                if d.get("due_time") != prev.get("due_time"):
                    changed.append("due_time")
                    values += [prev.get("due_time"), d.get("due_time")]
                if d.get("fee") != prev.get("fee"):
                    changed.append("fee")
                    values += [prev.get("fee"), d.get("fee")]
                if changed:
                    findings.append({
                        "type": "CHANGE", "event_key": key, "event": event,
                        "field": ",".join(changed),
                        "values": values,
                        "notice_ids": [prev.get("source_notice_id", ""), d.get("source_notice_id", "")],
                        "message": f"{event}: {d.get('source_notice_id','')} supersedes {prev.get('source_notice_id','')} ({', '.join(changed)} changed).",
                    })
                elif d["due_date"] == prev["due_date"] and _norm_room(d.get("room_or_link")) == _norm_room(prev.get("room_or_link")):
                    findings.append({
                        "type": "DUPLICATE", "event_key": key, "event": event,
                        "field": "due_date,room_or_link", "values": [d["due_date"]],
                        "notice_ids": [prev.get("source_notice_id", ""), d.get("source_notice_id", "")],
                        "message": f"{event}: duplicate of {prev.get('source_notice_id','')}.",
                    })
            seen.append(d)
    return findings


def build_ledger(deadlines: list[dict], reference_date: str | None = None) -> list[dict]:
    """Sort by date/time and annotate 48-hour urgency vs reference_date."""
    ref = None
    if reference_date:
        try:
            ref = _date.fromisoformat(reference_date)
        except (ValueError, TypeError, AttributeError):
            ref = None
    if ref is None:
        ref = _date.today()

    out = []
    for d in sorted(deadlines, key=lambda x: (str(x.get("due_date") or ""), str(x.get("due_time") or ""))):
        if not isinstance(d, dict):
            continue
        try:
            due = _date.fromisoformat(str(d.get("due_date") or ""))
            delta: int | None = (due - ref).days
        except (ValueError, TypeError, AttributeError):
            # An unparseable date is never "due soon": report no
            # distance rather than inventing one (previously delta=0
            # made garbage dates look due today).
            delta = None
        item = dict(d)
        item["event_key"] = normalize_event_key(str(d.get("event") or ""))
        item["due_soon"] = delta is not None and 0 <= delta <= 2
        item["days_until_due"] = delta
        out.append(item)
    return out
