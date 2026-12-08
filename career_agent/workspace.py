"""Private workspace creation and atomic, restrictive local writes."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import uuid

CODE = Path(__file__).resolve().parents[1]
TEMPLATES = CODE / "templates/workspace"


def default_workspace():
    return Path(os.environ.get("CAREER_WORKSPACE", str(Path.cwd() / ".career-private"))).absolute()


def no_symlinks(path):
    path = Path(path).absolute()
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("Private workspace paths must not contain symbolic links")
    return path


def write(path, value):
    path = no_symlinks(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = value if isinstance(value, bytes) else (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    fd, tmp = tempfile.mkstemp(prefix=".write-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def read(path):
    return json.loads(no_symlinks(path).read_text(encoding="utf-8"))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(value):
    return sha(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())


def init(root):
    root = no_symlinks(root)
    # Require the distinctive name even for an external workspace so Git rules apply.
    if root.name != ".career-private":
        raise ValueError("Workspace directory must be named .career-private")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    root.chmod(0o700)
    for name in ["profile", "documents", "intake", "resume", "applied_list",
                 "auto_apply/state", "auto_apply/reports", "auto_apply/cv_variants",
                 "job_list/discovery", "job_list/evidence"]:
        p = no_symlinks(root / name)
        p.mkdir(parents=True, exist_ok=True, mode=0o700)
        p.chmod(0o700)
    for template in TEMPLATES.rglob("*.json"):
        target = no_symlinks(root / template.relative_to(TEMPLATES))
        if not target.exists():
            write(target, read(template))
    applicant = read(root / "profile/applicant.json")
    if not applicant.get("candidate_id"):
        applicant["candidate_id"] = "candidate-" + uuid.uuid4().hex
        write(root / "profile/applicant.json", applicant)
    bank = read(root / "profile/answers.json")
    if not bank.get("candidate_id"):
        bank["candidate_id"] = applicant["candidate_id"]
        write(root / "profile/answers.json", bank)
    # The inner rule protects even an accidentally initialized nested repository.
    write(root / ".gitignore", b"*\n")
    if not (root / "permissions.json").exists():
        write(root / "permissions.json", {"mode": "paused", "fill": False, "upload": False,
              "submit": False, "outreach": False, "history": []})
    return root
