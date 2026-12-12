from app.dates import find_date, parse_date_value, parse_time_value, translate_bangla
from datetime import date


def test_bangla_digits_and_month():
    assert translate_bangla("১৫ ডিসেম্বর ২০২৬") == "15 December 2026"


def test_find_date_english():
    assert find_date("held on 18 December 2026") == date(2026, 12, 18)


def test_find_date_bangla():
    assert find_date("১৫ ডিসেম্বর ২০২৬ তারিখে") == date(2026, 12, 15)


def test_invalid_calendar_date_rejected():
    assert find_date("30 February 2026") is None
    assert parse_date_value("30 February 2026") is None


def test_iso_date():
    assert parse_date_value("2026-12-20") == date(2026, 12, 20)


def test_time_pm():
    assert parse_time_value("2:00 PM") == "14:00"
    assert parse_time_value("11:59 PM") == "23:59"
    assert parse_time_value("10:00 AM") == "10:00"
