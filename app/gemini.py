"""Live Gemini extraction via REST. Server-side only.

The API key is read ONLY from the os.environ GEMINI_API_KEY variable, on
the server. It is never read from the frontend, never hardcoded, never
logged, and never included in any response. If no key is configured this
raises — callers must fall back to mock/demo mode explicitly, never
silently substitute invented data.
"""
from __future__ import annotations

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


async def gemini_extract(notices: list[dict]) -> list[dict]:
    key = os.environ.get("GEMINI_API_KEY")
    if not key or key == "replace-me":
        raise RuntimeError("GEMINI_API_KEY is not configured on the server")
    payload = {
        "contents": [{"parts": [{"text": PROMPT + json.dumps(notices, ensure_ascii=False)}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
    }
    async with httpx.AsyncClient(timeout=25) as client:
        resp = await client.post(
            URL,
            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
            json=payload,
        )
    log.info("gemini extract: status=%s notices=%d", resp.status_code, len(notices))
    if resp.status_code != 200:
        raise RuntimeError(f"Gemini API returned status {resp.status_code}")
    data = resp.json()
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("Unexpected Gemini response shape") from exc
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()
    parsed = json.loads(text)
    if not isinstance(parsed, list):
        raise RuntimeError("Gemini response was not a JSON array")
    return parsed
