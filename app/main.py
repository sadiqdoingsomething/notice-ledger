"""NoticeLedger — FastAPI backend. No DB, no login, uploads in-memory only.

Notice text is never logged. The Gemini key (if configured) is read only
from os.environ on the server and never appears in any response.
"""
from __future__ import annotations

import io
import json
import logging
from pathlib import Path

from fastapi import FastAPI, File, Request, UploadFile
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


async def _analyse(notices: list[dict], reference_date: str | None, mode: str = "mock") -> dict:
    # Cap input size: at most 20 notices, 8000 chars each. In-memory only.
    notices = notices[:20]
    for n in notices:
        n["text"] = str(n.get("text") or "")[:8000]
        n["id"] = str(n.get("id") or "notice")
        n["source_type"] = str(n.get("source_type") or "text")

    if mode == "live":
        try:
            raw = await gemini_extract(notices)
        except RuntimeError:
            raise
        except Exception as exc:
            # No live-extraction failure may surface as a 500: the key,
            # the request, and the model response stay out of the reply.
            log.warning("live extraction failed: %s", type(exc).__name__)
            raise RuntimeError("Live extraction failed") from exc
        by_id = {n["id"]: n["text"] for n in notices}
        deadlines, rejected = [], []
        for item in raw:
            ok, norm, reasons = validate_deadline(item, by_id.get(str(item.get("source_notice_id") or ""), ""))
            if ok and norm:
                deadlines.append(norm)
            else:
                rejected.append({"notice_id": str(item.get("source_notice_id") or ""), "reasons": reasons})
        unverifiable = [
            {"notice_id": n["id"], "reason": "No validated deadline was returned for this notice; no deadline was invented."}
            for n in notices if not any(d["source_notice_id"] == n["id"] for d in deadlines)
        ]
    else:
        deadlines, rejected, unverifiable = mock_extract(notices)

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
    result["cached"] = True
    result["note"] = "Cached sample ledger (mock mode, no API key needed). Reference date defaults to 2026-12-12 for the demo."
    return result


@app.get("/evaluation")
def evaluation():
    return run_evaluation()


@app.post("/analyze")
async def analyze(request: Request, mode: str = "mock", reference_date: str | None = None):
    content_type = request.headers.get("content-type", "")
    notices: list[dict] = []
    if "multipart/form-data" in content_type:
        form = await request.form()
        if "mode" in form:
            mode = str(form["mode"])
        if "reference_date" in form:
            reference_date = str(form["reference_date"])
        # Duck-type file parts: Starlette's form parser returns a different
        # UploadFile class than fastapi.UploadFile, so isinstance() is False.
        files = [v for _k, v in form.multi_items() if hasattr(v, "filename")]
        for idx, item in enumerate(files):
            if hasattr(item, "read"):
                data = await item.read()  # in-memory only; never written to disk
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
                notices.append({"id": Path(filename).stem or f"upload-{idx}", "source_type": "file", "text": text})
        if not notices and "notices" in form:
            try:
                notices = json.loads(str(form["notices"]))
            except (ValueError, TypeError):
                return JSONResponse({"detail": "Field 'notices' must be valid JSON."}, status_code=400)
            if not isinstance(notices, list):
                return JSONResponse({"detail": "Field 'notices' must be a list."}, status_code=400)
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

    if not notices:
        return JSONResponse({"detail": "No notices provided."}, status_code=400)
    if mode not in ("mock", "live"):
        return JSONResponse({"detail": "mode must be 'mock' or 'live'."}, status_code=400)
    try:
        return await _analyse(notices, reference_date, mode=mode)
    except RuntimeError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=503)
