#!/usr/bin/env python3
"""Fail if a real API-key pattern or a real env value is present in the repo.

Scans every text file except .venv/, __pycache__/, .git/ and this script's
own allow-listed documentation. A GEMINI_API_KEY assignment is allowed ONLY
with the literal value 'replace-me' (in .env.example).
Exit 0 = clean, 1 = secret pattern found.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".venv", "__pycache__", ".git", ".pytest_cache", "venv"}
KEY_RE = re.compile(r"AIza[0-9A-Za-z\-_]{20,}")
ENV_RE = re.compile(r"GEMINI_API_KEY\s*=\s*([^\s#]+)")

failures = []
for path in sorted(ROOT.rglob("*")):
    if path.is_dir() or any(part in SKIP_DIRS for part in path.parts):
        continue
    if path.suffix in {".pyc", ".mp4", ".mp3", ".png", ".jpg", ".jpeg", ".gif"}:
        continue
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        continue
    if KEY_RE.search(text):
        failures.append(f"{path.relative_to(ROOT)}: AIza key pattern found")
    for m in ENV_RE.finditer(text):
        value = m.group(1).strip("'\"`.,;")
        if value != "replace-me":
            failures.append(f"{path.relative_to(ROOT)}: GEMINI_API_KEY has a non-placeholder value")

env_file = ROOT / ".env"
if env_file.exists():
    failures.append(".env file exists in the project directory (must not be committed)")

gitignore = ROOT / ".gitignore"
if not gitignore.exists() or ".env" not in gitignore.read_text(encoding="utf-8"):
    failures.append(".gitignore does not list .env")

if failures:
    print("SECURITY CHECK FAILED:")
    for f in failures:
        print(" -", f)
    sys.exit(1)
print("SECURITY CHECK PASSED: no key pattern, no real env value, .env ignored.")
