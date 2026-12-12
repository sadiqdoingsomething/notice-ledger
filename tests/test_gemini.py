import os

import httpx
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

os.environ["GEMINI_API_KEY"] = "FAKE-KEY-FOR-TESTS-ONLY"

from app.main import app  # noqa: E402

client = TestClient(app, raise_server_exceptions=False)
NOTICES = [{"id": "N01", "text": "The CSE 201 final exam will be held on 18 December 2026 at 10:00 AM in Room 301."}]


def _client_cls(handler):
    class C:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

        async def post(self, *a, **k):
            return await handler(*a, **k)

    return C


def test_live_timeout_returns_503_not_500():
    async def boom(*a, **k):
        raise httpx.TimeoutException("timed out", request=httpx.Request("POST", "http://x"))

    with patch("app.gemini.httpx.AsyncClient", _client_cls(boom)):
        r = client.post("/analyze?mode=live", json={"notices": NOTICES})
    assert r.status_code == 503
    assert "GEMINI_API_KEY" not in r.text
    assert "FAKE-KEY" not in r.text


def test_live_bad_json_returns_503_not_500():
    class Resp:
        status_code = 200

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "not json"}]}}]}

    async def bad(*a, **k):
        return Resp()

    with patch("app.gemini.httpx.AsyncClient", _client_cls(bad)):
        r = client.post("/analyze?mode=live", json={"notices": NOTICES})
    assert r.status_code == 503


def test_live_503_retries_once_then_succeeds():
    calls = {"n": 0}

    class Resp503:
        status_code = 503

    class Resp200:
        status_code = 200

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": '[{"event": "CSE 201 Final Exam", "actor": "All students", "due_date": "2026-12-18", "due_time": "10:00", "room_or_link": "Room 301", "fee": null, "source_notice_id": "N01", "citation": "The CSE 201 final exam will be held on 18 December 2026 at 10:00 AM in Room 301."}]'}]}}]}

    async def flaky(*a, **k):
        calls["n"] += 1
        return Resp503() if calls["n"] == 1 else Resp200()

    with patch("app.gemini.httpx.AsyncClient", _client_cls(flaky)):
        r = client.post("/analyze?mode=live", json={"notices": NOTICES})
    assert r.status_code == 200
    assert r.json()["counts"]["deadlines"] == 1
    assert calls["n"] == 2


def test_live_key_whitespace_is_stripped():
    seen = {}

    class Resp:
        status_code = 200

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "[]"}]}}]}

    async def capture(*a, **k):
        seen["headers"] = k.get("headers", {})
        return Resp()

    with patch.dict(os.environ, {"GEMINI_API_KEY": "  FAKE-KEY-FOR-TESTS-ONLY\n"}):
        with patch("app.gemini.httpx.AsyncClient", _client_cls(capture)):
            r = client.post("/analyze?mode=live", json={"notices": NOTICES})
    assert r.status_code == 200
    assert seen["headers"]["x-goog-api-key"] == "FAKE-KEY-FOR-TESTS-ONLY"


def test_malformed_body_returns_400_not_500():
    r = client.post(
        "/analyze?mode=mock",
        content="[1,2,3]",
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 400
    r = client.post(
        "/analyze?mode=mock",
        content="{not json",
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 400
