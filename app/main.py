"""NoticeLedger — FastAPI backend. No DB, no login, uploads in-memory only.

Notice text is never logged. The Gemini key (if configured) is read only
from os.environ on the server and never appears in any response.
"""
from __future__ import annotations

import io
import json
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from .conflicts import build_ledger, detect_findings
from .evaluate import load_samples, run_evaluation
from .extract import mock_extract
from .gemini import gemini_extract
from .validate import validate_deadline

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend" / "index.html"

app = FastAPI(title="NoticeLedger", version="1.0.0")


@app.middleware("http")
async def _security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


MAX_BODY_BYTES = 5_000_000
MAX_FILE_BYTES = 2_000_000
MAX_NOTICES = 20
MAX_TEXT_CHARS = 8000

# Only these RuntimeError messages may reach a client verbatim: they
# contain a status code or a generic statement, never a key, a request,
# or model output. Anything else is replaced with a generic message.
_SAFE_ERROR_PREFIXES = (
    "GEMINI_API_KEY is not configured",
    "Gemini API returned status",
    "Gemini API request failed",
    "Gemini response was",
    "Unexpected Gemini response shape",
    "Live extraction failed",
)


def _safe_error(exc: Exception) -> str:
    text = str(exc)
    if any(text.startswith(prefix) for prefix in _SAFE_ERROR_PREFIXES):
        return text
    return "Live extraction failed"


def _dedupe(deadlines: list[dict]) -> list[dict]:
    seen: set[tuple] = set()
    out: list[dict] = []
    for d in deadlines:
        key = (d.get("event"), d.get("due_date"), d.get("due_time"),
               d.get("room_or_link"), d.get("fee"), d.get("source_notice_id"),
               d.get("citation"))
        if key in seen:
            continue
        seen.add(key)
        out.append(d)
    return out


async def _analyse(notices: list[dict], reference_date: str | None, mode: str = "mock") -> dict:
    # Cap input size: at most 20 notices, 8000 chars each. In-memory only.
    # Defensive normalisation: a non-dict notice (or a non-string field)
    # becomes an empty notice instead of crashing the handler.
    normalised_notices: list[dict] = []
    for n in notices[:MAX_NOTICES]:
        if not isinstance(n, dict):
            normalised_notices.append({"id": "notice", "source_type": "text", "text": ""})
            continue
        text = n.get("text")
        text = text if isinstance(text, str) else str(text or "")
        nid = n.get("id")
        nid = nid if isinstance(nid, str) else str(nid or "notice")
        source_type = n.get("source_type")
        source_type = source_type if isinstance(source_type, str) else "text"
        normalised_notices.append({"id": nid, "source_type": source_type, "text": text[:MAX_TEXT_CHARS]})
    notices = normalised_notices

    if mode == "live":
        try:
            raw = await gemini_extract(notices)
        except RuntimeError as exc:
            raise RuntimeError(_safe_error(exc)) from exc
        except Exception as exc:
            # No live-extraction failure may surface as a 500 or leak
            # the key, the request, or the model response.
            log.warning("live extraction failed: %s", type(exc).__name__)
            raise RuntimeError("Live extraction failed") from exc
        by_id = {n["id"]: n["text"] for n in notices}
        deadlines, rejected = [], []
        for item in raw:
            if not isinstance(item, dict):
                rejected.append({"notice_id": "", "reasons": ["Gemini item is not an object"]})
                continue
            try:
                ok, norm, reasons = validate_deadline(
                    item, by_id.get(str(item.get("source_notice_id") or ""), ""))
            except Exception:
                rejected.append({"notice_id": str(item.get("source_notice_id") or ""),
                                 "reasons": ["validation failed"]})
                continue
            if ok and norm:
                deadlines.append(norm)
            else:
                rejected.append({"notice_id": str(item.get("source_notice_id") or ""), "reasons": reasons})
        deadlines = _dedupe(deadlines)
        unverifiable = [
            {"notice_id": n["id"], "reason": "No validated deadline was returned for this notice; no deadline was invented."}
            for n in notices if not any(d["source_notice_id"] == n["id"] for d in deadlines)
        ]
    else:
        deadlines, rejected, unverifiable = mock_extract(notices)
        deadlines = _dedupe(deadlines)

    findings = detect_findings(deadlines)
    ledger = build_ledger(deadlines, reference_date)
    log.info("analyse mode=%s notices=%d deadlines=%d findings=%d", mode, len(notices), len(deadlines), len(findings))
    return {
        "mode": mode,
        "reference_date": reference_date,
        "counts": {
            "notices": len(notices),
            "deadlines": len(deadlines),
            "conflicts": len([f for f in findings if f["type"] == "CONFLICT"]),
            "changes": len([f for f in findings if f["type"] == "CHANGE"]),
            "unverifiable": len(unverifiable),
            "rejected": len(rejected),
        },
        "ledger": ledger,
        "findings": findings,
        "unverifiable": unverifiable,
        "rejected": rejected,
    }


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
def index():
    return FileResponse(FRONTEND, media_type="text/html")


@app.get("/samples")
def samples():
    notices, _ = load_samples()
    return {"notices": notices}


@app.get("/demo")
async def demo(reference_date: str | None = "2026-12-12"):
    notices, _ = load_samples()
    result = await _analyse(notices, reference_date, mode="mock")
    result["note"] = "Sample ledger (mock mode, no API key needed). Reference date defaults to 2026-12-12 for the demo."
    return result


@app.get("/evaluation")
def evaluation():
    return run_evaluation()


@app.post("/analyze")
async def analyze(request: Request, mode: str = "mock", reference_date: str | None = None):
    # Reject oversized bodies before parsing them into memory.
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > MAX_BODY_BYTES:
                return JSONResponse({"detail": "Request body too large."}, status_code=400)
        except ValueError:
            return JSONResponse({"detail": "Invalid Content-Length."}, status_code=400)
    content_type = request.headers.get("content-type", "")
    notices: list[dict] = []
    if "multipart/form-data" in content_type:
        try:
            form = await request.form()
        except Exception:
            return JSONResponse({"detail": "Invalid multipart data."}, status_code=400)
        if "mode" in form:
            mode = str(form["mode"])
        if "reference_date" in form:
            reference_date = str(form["reference_date"])
        # Duck-type file parts: Starlette's form parser returns a different
        # UploadFile class than fastapi.UploadFile, so isinstance() is False.
        files = [v for _k, v in form.multi_items() if hasattr(v, "filename")]
        for idx, item in enumerate(files[:MAX_NOTICES]):
            if hasattr(item, "read"):
                data = await item.read()  # in-memory only; never written to disk
                if len(data) > MAX_FILE_BYTES:
                    return JSONResponse({"detail": "Uploaded file is too large."}, status_code=400)
                filename = item.filename or f"upload-{idx}"
                if filename.lower().endswith(".pdf"):
                    try:
                        from pypdf import PdfReader

                        reader = PdfReader(io.BytesIO(data))
                        text = "\n".join((page.extract_text() or "") for page in reader.pages)
                    except Exception:
                        return JSONResponse({"detail": "Could not extract text from PDF."}, status_code=400)
                else:
                    text = data.decode("utf-8", errors="ignore")
                stem = Path(filename).stem[:100] or f"upload-{idx}"
                notices.append({"id": stem, "source_type": "file", "text": text})
        # A "notices" JSON field is honoured alongside files (never
        # silently dropped, never silently overriding the files).
        if "notices" in form:
            try:
                field_notices = json.loads(str(form["notices"]))
            except (ValueError, TypeError):
                return JSONResponse({"detail": "Field 'notices' must be valid JSON."}, status_code=400)
            if not isinstance(field_notices, list):
                return JSONResponse({"detail": "Field 'notices' must be a list."}, status_code=400)
            if any(not isinstance(item, dict) for item in field_notices):
                return JSONResponse({"detail": "Field 'notices' must be a list of objects."}, status_code=400)
            notices.extend(field_notices)
    else:
        # A chunked body has no Content-Length, so the header check
        # above cannot cap it: stream it with an explicit cap instead
        # of letting request.json() load an unbounded body into memory.
        if content_length is None:
            chunks: list[bytes] = []
            total = 0
            oversized = False
            async for chunk in request.stream():
                total += len(chunk)
                if total > MAX_BODY_BYTES:
                    oversized = True
                    break
                chunks.append(chunk)
            if oversized:
                return JSONResponse({"detail": "Request body too large."}, status_code=400)
            try:
                body = json.loads(b"".join(chunks).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return JSONResponse({"detail": "Request body must be valid JSON."}, status_code=400)
        else:
            try:
                body = await request.json()
            except ValueError:
                return JSONResponse({"detail": "Request body must be valid JSON."}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"detail": "Request body must be a JSON object with a 'notices' list."}, status_code=400)
        notices = body.get("notices", [])
        mode = body.get("mode", mode)
        reference_date = body.get("reference_date", reference_date)

    if not isinstance(notices, list):
        return JSONResponse({"detail": "Field 'notices' must be a list."}, status_code=400)
    if any(not isinstance(item, dict) for item in notices):
        return JSONResponse({"detail": "Field 'notices' must be a list of objects."}, status_code=400)
    if not notices:
        return JSONResponse({"detail": "No notices provided."}, status_code=400)
    if not isinstance(mode, str) or mode not in ("mock", "live"):
        return JSONResponse({"detail": "mode must be 'mock' or 'live'."}, status_code=400)
    if reference_date is not None and not isinstance(reference_date, str):
        return JSONResponse({"detail": "reference_date must be a string."}, status_code=400)
    try:
        return await _analyse(notices, reference_date, mode=mode)
    except RuntimeError as exc:
        return JSONResponse({"detail": _safe_error(exc)}, status_code=503)
    except Exception as exc:
        # No input may surface as a 500; log only the exception type,
        # never the notice text or any secret.
        log.warning("analysis failed: %s", type(exc).__name__)
        return JSONResponse({"detail": "Analysis failed."}, status_code=503)
