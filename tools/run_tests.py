#!/usr/bin/env python3
"""Run independent suites without test module name collisions."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    for folder in ("auto_apply/tests", "auto_apply/skills/job-search/tests", "tests"):
        result = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", folder], cwd=ROOT)
        if result.returncode:
            raise SystemExit(result.returncode)
