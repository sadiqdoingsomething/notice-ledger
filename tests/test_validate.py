from app.validate import citation_is_substring, validate_deadline

SRC = "The CSE 201 final exam will be held on 18 December 2026 at 10:00 AM in Room 301."


def test_good_citation_accepted():
    ok, norm, _ = validate_deadline({
        "event": "CSE 201 Final Exam", "due_date": "2026-12-18", "due_time": "10:00",
        "room_or_link": "Room 301", "source_notice_id": "N01", "citation": SRC,
    }, SRC)
    assert ok and norm["due_date"] == "2026-12-18"


def test_bad_citation_rejected():
    ok, _, reasons = validate_deadline({
        "event": "CSE 201 Final Exam", "due_date": "2026-12-18",
        "source_notice_id": "N01", "citation": "The exam is on 19 December 2026.",
    }, SRC)
    assert not ok and any("citation" in r for r in reasons)


def test_invented_date_rejected():
    # Citation is real, but the claimed date is not the date in the citation.
    ok, _, reasons = validate_deadline({
        "event": "CSE 201 Final Exam", "due_date": "2026-12-25",
        "source_notice_id": "N01", "citation": SRC,
    }, SRC)
    assert not ok and any("citation" in r for r in reasons)


def test_bad_date_rejected():
    ok, _, reasons = validate_deadline({
        "event": "Exam", "due_date": "30 February 2026",
        "source_notice_id": "N01", "citation": SRC,
    }, SRC)
    assert not ok and any("date" in r for r in reasons)


def test_citation_case_and_whitespace_insensitive():
    assert citation_is_substring("  the  CSE 201 FINAL exam ", "The CSE 201 final exam will be held.")
