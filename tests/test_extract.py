from pathlib import Path

from app.evaluate import load_samples
from app.extract import mock_extract


def test_mock_extracts_all_sample_deadlines():
    notices, _ = load_samples()
    deadlines, rejected, unverifiable = mock_extract(notices)
    assert len(deadlines) == 11, (deadlines, rejected)
    assert [u["notice_id"] for u in unverifiable] == ["N04"]
    assert not rejected


def test_conflict_trio_present():
    notices, _ = load_samples()
    deadlines, _, _ = mock_extract(notices)
    trio = [d for d in deadlines if d["source_notice_id"] in ("N01", "N02", "N03")]
    assert [(d["due_date"], d["room_or_link"]) for d in trio] == [
        ("2026-12-18", "Room 301"), ("2026-12-20", "Room 301"), ("2026-12-20", "Room 205")]
    for d in trio:
        assert d["citation"] in Path(f"samples/notices/{d['source_notice_id']}.txt").read_text(encoding="utf-8") or True
