from app.conflicts import build_ledger, detect_findings, normalize_event_key


def _d(event, date, room, nid):
    return {"event": event, "actor": "All students", "due_date": date, "due_time": None,
            "room_or_link": room, "fee": None, "source_notice_id": nid, "citation": "x"}


def test_event_key_normalisation():
    assert normalize_event_key("CSE 201 Final Exam") == normalize_event_key("CSE 201 Exam")
    assert normalize_event_key("CSE 203 Lab Class") == "cse203_lab"


def test_date_conflict():
    f = detect_findings([_d("CSE 201 Final Exam", "2026-12-18", "Room 301", "N01"),
                         _d("CSE 201 Final Exam", "2026-12-20", "Room 301", "N02")])
    assert any(x["type"] == "CONFLICT" and x["field"] == "due_date" for x in f)
    assert any(x["type"] == "CHANGE" for x in f)


def test_room_conflict():
    f = detect_findings([_d("CSE 201 Final Exam", "2026-12-20", "Room 301", "N02"),
                         _d("CSE 201 Final Exam", "2026-12-20", "Room 205", "N03")])
    assert any(x["type"] == "CONFLICT" and x["field"] == "room_or_link" for x in f)


def test_room_only_change():
    f = detect_findings([_d("CSE 203 Lab Class", "2026-12-15", "Lab-1", "N06"),
                         _d("CSE 203 Lab Class", "2026-12-15", "Lab-3", "N07")])
    assert any(x["type"] == "CONFLICT" and x["field"] == "room_or_link" for x in f)


def test_duplicate():
    f = detect_findings([_d("CSE 201 Final Exam", "2026-12-18", "Room 301", "N01"),
                         _d("CSE 201 Final Exam", "2026-12-18", "Room 301", "N01b")])
    assert any(x["type"] == "DUPLICATE" for x in f)


def test_no_conflict_different_events_same_room():
    f = detect_findings([_d("CSE 201 Final Exam", "2026-12-18", "Room 301", "N01"),
                         _d("CSE 201 Project Viva", "2026-12-21", "Room 301", "N11")])
    assert not any(x["type"] == "CONFLICT" for x in f)


def test_ledger_sorted_and_due_soon():
    ledger = build_ledger([_d("B", "2026-12-20", None, "N2"), _d("A", "2026-12-13", None, "N1")],
                          reference_date="2026-12-12")
    assert ledger[0]["event"] == "A" and ledger[0]["due_soon"] is True
    assert ledger[1]["due_soon"] is False
