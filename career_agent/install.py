"""Install only manifest-bound public files into an existing project."""
import json
from pathlib import Path
import shutil
import tempfile

from .workspace import CODE, init, no_symlinks, read, sha, write

BEGIN, END = "<!-- career-agent:begin -->", "<!-- career-agent:end -->"
BLOCK = """<!-- career-agent:begin -->
## Career agent
For career discovery, resume preparation or applications, read
`.career-agent/AGENTS.md` and `.agents/skills/career-agent/SKILL.md`.
Run `python3 .career-agent/career.py doctor` from this project root.
All candidate data belongs in `.career-private/`, which must stay out of Git.
Use the current user's facts, preferences and existing authorization.
<!-- career-agent:end -->"""
IGNORE = "\n# Career agent private runtime\n.career-private/\n**/.career-private/\n"


def install(project):
    project = no_symlinks(Path(project).resolve())
    if project == CODE or CODE in project.parents:
        raise ValueError("Choose a separate receiving project")
    project.mkdir(parents=True, exist_ok=True)
    vendor = no_symlinks(project / ".career-agent")
    stamp_path = vendor / ".installed.json"
    manifest = read(CODE / "release_files.json")
    expected = manifest["files"]
    payload = {}
    for rel, checksum in expected.items():
        if Path(rel).is_absolute() or ".." in Path(rel).parts:
            raise ValueError("Unsafe release manifest path")
        data = no_symlinks(CODE / rel).read_bytes()
        if sha(data) != checksum:
            raise ValueError("Release file changed; rebuild and review manifest: " + rel)
        payload[rel] = data
    payload["release_files.json"] = (CODE / "release_files.json").read_bytes()
    skill = no_symlinks(project / ".agents/skills/career-agent")
    skill_files = {p.removeprefix(".agents/skills/career-agent/"): b for p, b in payload.items()
                   if p.startswith(".agents/skills/career-agent/")}
    old = read(stamp_path) if stamp_path.exists() else None
    if vendor.exists() and not old:
        raise ValueError("Unmanaged .career-agent already exists; preserve it and choose a different project")
    if old:
        for rel, checksum in old["files"].items():
            p = no_symlinks(vendor / rel)
            if not p.is_file() or sha(p.read_bytes()) != checksum:
                raise ValueError("Installed source was edited; preserve changes before upgrading: " + rel)
        extras = {p.relative_to(vendor).as_posix() for p in vendor.rglob('*') if p.is_file()
                  and '__pycache__' not in p.parts} - set(old['files']) - {'.installed.json'}
        if extras:
            raise ValueError("Unmanaged files in installed source; preserve them before upgrading")
    if skill.exists():
        if not old:
            raise ValueError("Existing career-agent skill is unmanaged")
        for rel, checksum in old["skill_files"].items():
            p = no_symlinks(skill / rel)
            if not p.is_file() or sha(p.read_bytes()) != checksum:
                raise ValueError("Installed skill was edited; preserve changes before upgrading")
        if {p.relative_to(skill).as_posix() for p in skill.rglob('*') if p.is_file()} - set(old['skill_files']):
            raise ValueError("Unmanaged files in installed skill")
    agents = no_symlinks(project / "AGENTS.md")
    current = agents.read_text() if agents.exists() else ""
    if BEGIN in current or END in current:
        if current.count(BEGIN) != 1 or current.count(END) != 1 or current.index(BEGIN) > current.index(END):
            raise ValueError("Malformed career-agent block in AGENTS.md")
        start, end = current.index(BEGIN), current.index(END) + len(END)
        next_agents = current[:start] + BLOCK + current[end:]
    else:
        next_agents = current.rstrip() + "\n\n" + BLOCK + "\n"
    ignore = no_symlinks(project / ".gitignore")
    current_ignore = ignore.read_text() if ignore.exists() else ""
    # Prepare everything before replacing an existing managed installation.
    with tempfile.TemporaryDirectory(prefix="career-install-", dir=project) as staging:
        staged = Path(staging) / "source"
        for rel, data in payload.items():
            write(staged / rel, data)
        write(staged / ".installed.json", {"files": {k: sha(v) for k, v in payload.items()},
              "skill_files": {k: sha(v) for k, v in skill_files.items()}})
        backup = Path(staging) / "previous"
        if vendor.exists():
            vendor.rename(backup)
        try:
            staged.rename(vendor)
        except Exception:
            if backup.exists():
                backup.rename(vendor)
            raise
    if skill.exists():
        shutil.rmtree(skill)
    for rel, data in skill_files.items():
        write(skill / rel, data)
    write(agents, next_agents.encode())
    if IGNORE not in current_ignore:
        write(ignore, (current_ignore.rstrip() + IGNORE).encode())
    init(project / ".career-private")
    return {"installed": True, "private_workspace_initialized": True,
            "next": "Run python3 .career-agent/career.py doctor from the receiving project root"}
