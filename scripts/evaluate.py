#!/usr/bin/env python3
"""Run the evaluation harness and write evaluation_results.json (project root)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.evaluate import run_evaluation  # noqa: E402

if __name__ == "__main__":
    result = run_evaluation()
    out = Path(__file__).resolve().parent.parent / "evaluation_results.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: result[k] for k in (
        "notices_processed", "deadlines_extracted", "deadlines_expected",
        "deadlines_matched", "conflicts_found", "conflicts_expected",
        "invented_dates", "unverifiable_flagged", "unverifiable_correct")}, indent=2))
    print(f"Wrote {out}")
