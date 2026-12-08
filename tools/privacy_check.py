#!/usr/bin/env python3
"""Inspect staged/tracked bytes; report locations and categories, never values."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

PRIVATE_PARTS = {".career-private", ".env", "node_modules", ".venv"}
PRIVATE_PREFIXES = ("profile/", "resume/", "applied_list/", "auto_apply/state/", "auto_apply/reports/",
                    "auto_apply/cv_variants/", "job_list/discovery/", "job_list/evidence/")
FORBIDDEN_EXTENSIONS = {".pdf", ".doc", ".docx", ".sqlite", ".db", ".xlsx", ".zip", ".pem", ".key"}
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PATTERNS = {
    "personal_home_path": re.compile(r"/(?:Users|home)/[A-Za-z0-9._-]+/"),
    "windows_home_path": re.compile(r"[A-Za-z]:\\Users\\[^\\\s]+\\"),
    "credential": re.compile(r"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{25,}|sk-(?:proj-)?[A-Za-z0-9_-]{25,}|AKIA[A-Z0-9]{16})"),
    "private_key": re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----"),
    "credential_url": re.compile(r"https?://[^\s/:]+:[^\s/@]+@"),
}


def check_bytes(name, data, deny=()):
    path = Path(name)
    # A vendored copy is public source, with the same internal path contract.
    normalized = name.split(".career-agent/", 1)[-1]
    findings = []
    if (any(part in PRIVATE_PARTS or part.startswith(".env.") for part in path.parts)
            or normalized.startswith(PRIVATE_PREFIXES)
            or (normalized.startswith("job_list/") and path.suffix == ".json")
            or path.suffix.lower() in FORBIDDEN_EXTENSIONS
            or ".sqlite-" in path.name):
        findings.append({"path": name, "category": "private_artifact"})
    try:
        content = data.decode("utf-8")
    except UnicodeDecodeError:
        return findings + [{"path": name, "category": "unreviewed_binary"}]
    for number, line in enumerate(content.splitlines(), 1):
        categories = [k for k, pattern in PATTERNS.items() if pattern.search(line)]
        if any(not (m.group().rsplit("@", 1)[-1].lower() == "example.invalid" or m.group().rsplit("@", 1)[-1].lower().endswith(".example.invalid")) for m in EMAIL.finditer(line)):
            categories.append("non_fixture_email")
        if any(str(term).casefold() in line.casefold() for term in deny if str(term).strip()):
            categories.append("private_deny_term")
        findings.extend({"path": name, "line": number, "category": c} for c in categories)
    return findings


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.PIPE)


def scan(repo, mode, deny=()):
    repo = Path(repo).resolve()
    if mode == "staged":
        # Inspect the complete index, not only the changed paths. Catch force-adds
        # and a sensitive staged snapshot even if worktree content was cleaned.
        names = git(repo, "ls-files", "--stage", "-z").split(b"\0")
        entries = []
        for entry in names:
            if not entry:
                continue
            meta, name = entry.split(b"\t", 1)
            permissions, object_id, stage = meta.split()
            if stage != b"0":
                raise ValueError("Resolve merge conflicts before privacy scanning")
            entries.append((name.decode(), permissions, object_id.decode()))
    elif mode == "tracked":
        entries = []
        for entry in git(repo, "ls-tree", "-r", "-z", "HEAD").split(b"\0"):
            if entry:
                meta, name = entry.split(b"\t", 1)
                permissions, kind, object_id = meta.split()
                entries.append((name.decode(), permissions, object_id.decode()))
    else:
        entries = [(p.relative_to(repo).as_posix(), b"100644", None) for p in repo.rglob("*")
                   if p.is_file() and not any(part in {".git", "__pycache__", ".venv", ".career-private"}
                                             for part in p.relative_to(repo).parts)]
    findings = []
    for name, mode_bits, object_id in entries:
        if mode_bits in {b"120000", b"160000"} or (mode == "worktree" and (repo / name).is_symlink()):
            findings.append({"path": name, "category": "symlink_or_submodule_requires_review"})
            continue
        data = git(repo, "cat-file", "blob", object_id) if object_id else (repo / name).read_bytes()
        findings.extend(check_bytes(name, data, deny))
    return {"mode": mode, "files_scanned": len(entries), "pass": not findings, "findings": findings}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    for name in ("staged", "tracked", "worktree"):
        mode.add_argument("--" + name, action="store_true")
    p.add_argument("--repo", type=Path, default=Path.cwd())
    p.add_argument("--deny-file", type=Path, help="Private JSON list of forbidden strings; never publish this file")
    a = p.parse_args()
    try:
        deny = json.loads(a.deny_file.read_text()) if a.deny_file else []
        if not isinstance(deny, list) or not all(isinstance(t, str) for t in deny):
            raise ValueError("deny-file must be a JSON list of strings")
        result = scan(a.repo, next(n for n in ("staged", "tracked", "worktree") if getattr(a, n)), deny)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["pass"] else 1
    except (ValueError, OSError, subprocess.CalledProcessError):
        print("Privacy check could not read the repository or input; publication is blocked.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
