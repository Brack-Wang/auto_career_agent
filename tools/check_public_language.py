#!/usr/bin/env python3
"""Catch untranslated CJK text in public source, excluding user data."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
UNTRANSLATED = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3000-\u303f\uff00-\uffef]")

if __name__ == "__main__":
    failures = []
    for p in ROOT.rglob("*"):
        if not p.is_file() or any(part in {".git", "__pycache__", ".career-private", ".venv"} for part in p.relative_to(ROOT).parts):
            continue
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(lines, 1):
            if UNTRANSLATED.search(line):
                failures.append(str(p.relative_to(ROOT)) + ":" + str(number))
    if failures:
        raise SystemExit("Untranslated public text: " + ", ".join(failures))
    print("Public source language check passed")
