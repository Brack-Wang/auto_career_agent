#!/usr/bin/env python3
"""Build or verify the explicit public distribution manifest."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRECTORIES = {"career_agent", "auto_apply", "templates", "job_list", "tools", "examples", "docs", "tests", ".agents", ".githooks", ".github"}
FILES = {"README.md", "AGENTS.md", "LICENSE", "PRIVACY.md", "SECURITY.md", "CONTRIBUTING.md",
         "CODE_OF_CONDUCT.md", "CHANGELOG.md", "requirements.txt", "career.py", "bootstrap.py", ".gitignore"}
EXTENSIONS = {".py", ".md", ".txt", ".json", ".css", ".js", ".yaml", ".yml"}


def build(root=ROOT):
    from privacy_check import check_bytes
    files = {}
    for p in sorted(Path(root).rglob("*")):
        relative = p.relative_to(root)
        if not p.is_file() or "__pycache__" in relative.parts:
            continue
        if relative.as_posix() in FILES or (relative.parts[0] in DIRECTORIES and
             (p.suffix in EXTENSIONS or relative.parts[0] == ".githooks")):
            if p.is_symlink() or check_bytes(relative.as_posix(), p.read_bytes()):
                raise ValueError("Review public release file: " + relative.as_posix())
            files[relative.as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return {"schema_version": 1, "files": files}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    result = build()
    path = ROOT / "release_files.json"
    if a.check:
        if not path.exists() or json.loads(path.read_text()) != result:
            raise SystemExit("Public release manifest is stale")
        print("Public release manifest matches")
    else:
        path.write_text(json.dumps(result, indent=2) + "\n")
        print("Public release manifest written:", len(result["files"]), "files")


if __name__ == "__main__":
    main()
