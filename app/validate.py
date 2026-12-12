"""Citation + date validation. Zero invented dates is a hard requirement.

A deadline is accepted ONLY if:
  * it has a non-empty event name,
  * its citation is an exact substring (case-insensitive, whitespace
    normalised) of the source notice text, and
  * its due_date parses to a real calendar date.

Anything else is rejected (live/LLM output) or flagged unverifiable
(no parseable date in the source) — never invented.
"""
from __future__ import annotations

import re

from .dates import find_dates, parse_date_value, parse_time_string


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def citation_is_substring(citation: object, source_text: object) -> bool:
    if not isinstance(citation, str) or not isinstance(source_text, str):
        return False
    if not citation or not citation.strip():
        return False
    return _norm(citation) in _norm(source_text)


def validate_deadline(deadline: dict, source_text: str) -> tuple[bool, dict | None, list[str]]:
    """Validate one raw deadline dict against its source text.

    Returns (is_valid, normalised_deadline_or_None, reasons).
    The normalised deadline always uses ISO due_date (YYYY-MM-DD).
    """
    reasons: list[str] = []
    if not isinstance(deadline, dict):
        return False, None, ["deadline is not an object"]
    if not isinstance(source_text, str):
        return False, None, ["source text is not a string"]

    # Strict types: coercing an int/dict/list to str would let a model
    # (or caller) smuggle "123" / "{...}" in as an event or citation.
    event_raw = deadline.get("event")
    if event_raw is not None and not isinstance(event_raw, str):
        reasons.append("event must be a string")
    event = str(event_raw or "").strip()
    if not event:
        reasons.append("missing event")

    citation_raw = deadline.get("citation")
    if citation_raw is not None and not isinstance(citation_raw, str):
        reasons.append("citation must be a string")
    citation = str(citation_raw or "").strip()
    if not citation_is_substring(citation, source_text):
        reasons.append("citation is not an exact substring of the source notice")

    parsed = parse_date_value(deadline.get("due_date"))
    if parsed is None:
        reasons.append("due_date is not a real calendar date")
    else:
        # The citation must itself contain the claimed date: a real date
        # copied from elsewhere in the notice is still an invented deadline.
        # Any date in the citation may match (a citation can legitimately
        # mention two dates, e.g. "moved from 18 December to 20 December").
        cited_dates = find_dates(citation)
        if not cited_dates:
            reasons.append("citation contains no parseable date")
        elif parsed not in cited_dates:
            reasons.append("due_date does not match the date in the citation")

    due_time = deadline.get("due_time")
    normalised_time = None
    if due_time not in (None, ""):
        if not isinstance(due_time, str):
            reasons.append("due_time is not a valid time")
        else:
            normalised_time = parse_time_string(due_time)
            if normalised_time is None:
                reasons.append("due_time is not a valid time")

    for field in ("actor", "room_or_link", "fee", "source_notice_id"):
        value = deadline.get(field)
        if value is not None and not isinstance(value, str):
            reasons.append(f"{field} must be a string")

    if reasons:
        return False, None, reasons

    if parsed is None:
        return False, None, ["due_date is not a real calendar date"]
    normalised = {
        "event": event,
        "actor": str(deadline.get("actor") or "All students").strip() or "All students",
        "due_date": parsed.isoformat(),
        "due_time": normalised_time,
        "room_or_link": (str(deadline.get("room_or_link")).strip() if deadline.get("room_or_link") else None),
        "fee": (str(deadline.get("fee")).strip() if deadline.get("fee") else None),
        "source_notice_id": str(deadline.get("source_notice_id") or "").strip(),
        "citation": citation,
    }
    return True, normalised, []
