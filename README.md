# NoticeLedger

Messy university notices in. One auditable deadline ledger out.

Paste or upload notices (text / PDF, English, Bangla, or Banglish) and
NoticeLedger returns a sorted ledger of deadlines, with every deadline
citing its exact source line, plus deterministic conflict/change findings
when notices contradict each other. No chat window, no login, no database.
Uploads are processed in memory and never stored.

## Why it is different

Most "AI notice" tools summarise text and you have to trust the summary.
NoticeLedger does the opposite:

1. **Citation validator (`app/validate.py`).** A deadline is accepted
   only if its citation is an exact substring of the source notice
   (case-insensitive, whitespace-normalised), its date is a real
   calendar date, *and* the date in the citation matches the claimed
   date. Anything else is rejected or flagged unverifiable. **Zero
   invented dates is a hard requirement.**
2. **Deterministic conflict engine (`app/conflicts.py`).** No LLM
   decides conflicts. Pure Python groups deadlines by normalised event
   key (course + type) and emits CONFLICT (different date/room),
   CHANGE (later notice supersedes an earlier one), and DUPLICATE.
3. **Evaluation harness, not adjectives.** `GET /evaluation` and
   `scripts/evaluate.py` run the mock extractor + validator + conflict
   engine over 12 synthetic notices and report real counts.

### Verified evaluation numbers (12 synthetic notices, mock mode)

| Metric | Result |
|---|---|
| Notices processed | 12 |
| Deadlines extracted / expected | 11 / 11 |
| Deadlines matched to ground truth | 11 |
| Conflicts found / expected | 3 / 3 |
| Invented dates | **0** |
| Unverifiable correctly flagged | 1 / 1 (N04, no date in the notice) |

Re-run it any time: `python scripts/evaluate.py` (writes
`evaluation_results.json`, which is git-ignored) or `GET /evaluation`.

The conflict trio in the sample set: CSE 201 Final Exam on
18 December 2026 in Room 301 → moved to 20 December in Room 301 →
room changed to Room 205. All three appear in `GET /demo` with citations.

## Tech stack

Python 3.12, FastAPI, httpx, pypdf, vanilla HTML/CSS/JS frontend served
by the backend (no separate build step). Gemini is used **only** for
extraction in live mode, via REST, and its output goes through the same
validator as mock output. Dates/conflicts are never decided by the LLM.

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 — try "Try sample notices", or paste notices
separated by a line containing only `---`.

Endpoints:

- `GET /health` → `{"status": "ok"}`
- `GET /demo` → cached sample ledger, works with **no API key**
- `GET /evaluation` → evaluation scores
- `GET /samples` → the 12 synthetic sample notices
- `POST /analyze` → JSON `{notices: [{id, source_type, text}]}` or
  multipart file upload (`.txt` / `.pdf`), query `?mode=mock|live`

## Tests

```bash
.venv/bin/python -m pytest -q
.venv/bin/python scripts/security_check.py
```

85 tests pass: date parsing (including Bangla digits/months), validator
(bad citation / bad date / invented date rejected), conflict engine
(date, room, change, duplicate), mock extraction, the API endpoints,
live-mode failure handling (Gemini timeout / bad JSON / 503 retry
return a clean 503, never a 500, and never leak the key), and a brutal
suite (ordinal/MDY date forms, two-date citations, room/lab/month
lookalikes, cross-segment leakage, malformed bodies and uploads,
oversized requests, and a 2,000-payload fuzz with zero crashes,
zero 500s and zero invented dates).

## Environment variables / secrets — read this before deploying

The Gemini API key is **never** in this repo, never in frontend code,
never in chat, and never logged. It is read only from `os.environ`
on the server, by `app/gemini.py`.

- Locally: copy `.env.example` to `.env` and put your key there.
  `.env` is in `.gitignore` and must never be committed. `.env.example`
  contains only `GEMINI_API_KEY=replace-me`.
- On Render: Dashboard → Environment → add `GEMINI_API_KEY` yourself.
  `render.yaml` declares the variable with `sync: false` so Render
  prompts for it instead of reading it from the repo.
- If a key ever leaks: delete/rotate it in Google AI Studio immediately.
  Deleting the commit is not enough.
- Only synthetic notices are included in this repo (fake names, courses,
  rooms, dates). Do not upload real notices containing personal data:
  the free Gemini tier should only receive public/synthetic text.

Without a key, the app still works fully in mock/demo mode. Live mode
(`?mode=live`) returns 503 with a clear message when no key is configured.

## AI use disclosure

Built during SourceHacks V1 (11–12 December 2026) as a solo entry by
Md. Ahnaf Sadiq. Fresh code written for this event; no code reused from
any prior project. Gemini (Flash) is used only as an optional extraction
step in live mode; all dates, citations, conflicts, and changes are
validated/computed deterministically in Python. The sample notices and
ground truth are synthetic and were created for this project.

## NEXT STEPS (for the user — not done by the builder)

1. **API key (only if you want live mode):** create a free Gemini key in
   Google AI Studio (standalone project, restricted to the Gemini API,
   no billing). Complete the secure connector link you were sent; never
   paste the key in chat. Then set it yourself in Render Dashboard →
   Environment. The deployed app works in demo/mock mode without it.
2. **GitHub:** create a new public repo, `git init`, add files
   (verify `.env` is absent with `git status` first), commit, push.
   Run `python scripts/security_check.py` before pushing.
3. **Render:** create a Web Service from the repo (Docker, Free plan),
   set `GEMINI_API_KEY` in Environment, deploy, and check
   `GET /health` returns 200 and `GET /demo` shows the conflict trio.
4. **Demo video (2–5 minutes, your own voice):** problem (20s), paste
   the 3 sample notices → ledger + 2 conflicts with citations (60s),
   evaluation numbers + citation validator (40s), what's next (20s).
   Never show the key, `.env`, or Render env page on screen.
5. **Devpost:** submit before the deadline (13 Dec 2026, 04:00 Dhaka /
   12 Dec 2026, 17:00 EST) with the GitHub link, live link, description,
   and video. Verify all links open after submitting.
6. **After judging (19 Dec):** delete the Gemini key/project if you
   created one only for this event.
