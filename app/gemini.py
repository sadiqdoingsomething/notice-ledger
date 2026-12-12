"""Live Gemini extraction via REST. Server-side only.

The API key is read ONLY from the os.environ GEMINI_API_KEY variable, on
the server. It is never read from the frontend, never hardcoded, never
logged, and never included in any response. If no key is configured this
raises — callers must fall back to mock/demo mode explicitly, never
silently substitute invented data.

Every failure from the Gemini call (timeout, connection error, non-200
status, malformed response) is converted to RuntimeError here, so the
API layer can return a clean 503 instead of a 500. The response body is
never logged or returned: it could contain model output, and the key
must never leak through an error message.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os

import httpx

log = logging.getLogger(__name__)

MODEL = "gemini-3.8-flash"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"

PROMPT = """You extract deadlines from university notices. Return ONLY a JSON array.
Each item must have exactly these keys: event, actor, due_date, due_time, room_or_link, fee, source_notice_id, citation.
Rules:
- due_date must be YYYY-MM-DD and a real calendar date found in the notice text.
- citation must be an EXACT substring of the source notice text, copying it word for word.
- If a notice has no parseable date, emit NO item for it. Never invent a date, time, room, or fee.
- due_time is HH:MM 24-hour or null. room_or_link and fee are strings or null.
Notices (JSON): """


def _parse_model_text(text: str) -> list[dict]:
    if not isinstance(text, str):
        raise RuntimeError("Gemini response was not valid JSON")
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()
    parsed = json.loads(text)
    if not isinstance(parsed, list):
        raise RuntimeError("Gemini response was not a JSON array")
    return parsed


async def gemini_extract(notices: list[dict]) -> list[dict]:
    # Strip: a key pasted with a trailing space/newline from the dashboard
    # would otherwise produce an invalid auth header / failed request.
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key or key == "replace-me":
        raise RuntimeError("GEMINI_API_KEY is not configured on the server")
    payload = {
        "contents": [{"parts": [{"text": PROMPT + json.dumps(notices, ensure_ascii=False)}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
    }
    # One retry, only for transient overload (503/429). Timeouts and
    # connection errors are not retried: a second 25s wait would push the
    # request past what a caller should wait for.
    last_status: int | None = None
    for attempt in range(2):
        try:
            async with httpx.AsyncClient(timeout=25) as client:
                resp = await client.post(
                    URL,
                    headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                    json=payload,
                )
        except httpx.HTTPError as exc:
            raise RuntimeError("Gemini API request failed") from exc
        log.info("gemini extract: status=%s notices=%d attempt=%d", resp.status_code, len(notices), attempt + 1)
        if resp.status_code in (503, 429) and attempt == 0:
            last_status = resp.status_code
            await asyncio.sleep(2)
            continue
        if resp.status_code != 200:
            raise RuntimeError(f"Gemini API returned status {resp.status_code}")
        try:
            # Cap the response before parsing: an unbounded model reply
            # must not be able to exhaust memory via json parsing.
            content = getattr(resp, "content", None)
            if isinstance(content, (bytes, bytearray)) and len(content) > 1_000_000:
                raise RuntimeError("Gemini response was too large")
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise RuntimeError("Unexpected Gemini response shape") from exc
        try:
            return _parse_model_text(text)
        except (ValueError, TypeError) as exc:
            raise RuntimeError("Gemini response was not valid JSON") from exc
    raise RuntimeError(f"Gemini API returned status {last_status}")
