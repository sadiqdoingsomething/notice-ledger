from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_demo_shows_conflict_trio():
    data = client.get("/demo").json()
    assert data["counts"]["conflicts"] >= 3
    ledger = {(d["source_notice_id"], d["due_date"], d["room_or_link"]) for d in data["ledger"]}
    assert ("N01", "2026-12-18", "Room 301") in ledger
    assert ("N02", "2026-12-20", "Room 301") in ledger
    assert ("N03", "2026-12-20", "Room 205") in ledger


def test_analyze_trio_json():
    notices = [
        {"id": "A", "source_type": "text", "text": "The CSE 201 final exam will be held on 18 December 2026 at 10:00 AM in Room 301."},
        {"id": "B", "source_type": "text", "text": "The CSE 201 final exam has been moved to 20 December 2026 at 10:00 AM in Room 301."},
    ]
    data = client.post("/analyze?mode=mock&reference_date=2026-12-12", json={"notices": notices}).json()
    assert data["counts"]["deadlines"] == 2
    assert data["counts"]["conflicts"] == 1


def test_evaluation_endpoint():
    data = client.get("/evaluation").json()
    assert data["invented_dates"] == 0
    assert data["conflicts_found"] == 3
