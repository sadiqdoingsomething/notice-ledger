"""Evaluation harness: mock extraction + validator + conflicts vs ground truth.

Honest numbers only. Invented dates are counted by checking that every
validated deadline's due_date is a date actually present in its citation.
"""
from __future__ import annotations

import json
from pathlib import Path

from .conflicts import detect_findings, normalize_event_key
from .dates import find_date, translate_bangla
from .extract import mock_extract

ROOT = Path(__file__).resolve().parent.parent


def load_samples() -> tuple[list[dict], dict]:
    notices = []
    for path in sorted((ROOT / "samples" / "notices").glob("*.txt")):
        notices.append({"id": path.stem, "source_type": "text", "text": path.read_text(encoding="utf-8")})
    ground = json.loads((ROOT / "samples" / "ground_truth.json").read_text(encoding="utf-8"))
    return notices, ground


def run_evaluation() -> dict:
    notices, ground = load_samples()
    deadlines, rejected, unverifiable = mock_extract(notices)

    by_notice: dict[str, list[dict]] = {}
    for d in deadlines:
        by_notice.setdefault(d["source_notice_id"], []).append(d)

    matched = 0
    total_expected = int(ground["total_expected_deadlines"])
    for item in ground["notes"]:
        expected = item["expected_deadlines"]
        got = by_notice.get(item["id"], [])
        for exp in expected:
            for g in got:
                room_ok = True
                if exp.get("room_or_link"):
                    room_ok = (g.get("room_or_link") or "").lower().replace(" ", "") == exp["room_or_link"].lower().replace(" ", "")
                if g["due_date"] == exp["due_date"] and normalize_event_key(g["event"]) == normalize_event_key(exp["event"]) and room_ok:
                    matched += 1
                    break

    # Invented dates: due_date must be a date present in the citation.
    invented = 0
    for d in deadlines:
        if find_date(translate_bangla(d["citation"])) is None:
            invented += 1
        else:
            from datetime import date as _date
            if find_date(translate_bangla(d["citation"])) != _date.fromisoformat(d["due_date"]):
                invented += 1

    findings = detect_findings(deadlines)
    conflicts = [f for f in findings if f["type"] == "CONFLICT"]
    found_keys = {(f["event_key"], f["field"]) for f in conflicts}
    expected_keys = {(c["event_key"], c["field"]) for c in ground["expected_conflicts"]}
    conflicts_found = len(found_keys & expected_keys)

    unverifiable_ok = sum(1 for item in ground["notes"] if item["unverifiable"] and any(u["notice_id"] == item["id"] for u in unverifiable))

    return {
        "notices_processed": len(notices),
        "deadlines_extracted": len(deadlines),
        "deadlines_expected": total_expected,
        "deadlines_matched": matched,
        "conflicts_found": conflicts_found,
        "conflicts_expected": int(ground["total_expected_conflicts"]),
        "conflict_findings": conflicts,
        "invented_dates": invented,
        "unverifiable_flagged": len(unverifiable),
        "unverifiable_expected": int(ground["total_expected_unverifiable"]),
        "unverifiable_correct": unverifiable_ok,
        "rejected": rejected,
        "unverifiable": unverifiable,
        "mode": "mock",
    }
