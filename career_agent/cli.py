import argparse
import json
from pathlib import Path
import shutil
import sys

from .workspace import CODE, default_workspace, init, read
from .onboarding import authorize, confirm, import_resume, propose, questions


def main(argv=None):
    parser = argparse.ArgumentParser(description="Local career workspace and onboarding. No website actions.")
    parser.add_argument("--workspace", type=Path, default=default_workspace(), help="Private directory named .career-private; defaults to current project")
    sub = parser.add_subparsers(dest="command", required=True)
    onboard = sub.add_parser("onboard", aliases=["init"])
    onboard.add_argument("--resume", type=Path)
    sub.add_parser("doctor")
    imp = sub.add_parser("import-resume")
    imp.add_argument("file", type=Path)
    profile = sub.add_parser("profile")
    psub = profile.add_subparsers(dest="operation", required=True)
    prop = psub.add_parser("propose")
    prop.add_argument("--file", type=Path, required=True)
    conf = psub.add_parser("confirm")
    conf.add_argument("--draft-sha256", required=True)
    conf.add_argument("--evidence", type=Path, required=True)
    conf.add_argument("--activate-resume", action="store_true")
    q = sub.add_parser("questions")
    q.add_argument("--stage", choices=["discover", "apply"], default="discover")
    perm = sub.add_parser("authorize")
    perm.add_argument("--file", type=Path, required=True)
    ins = sub.add_parser("install")
    ins.add_argument("--project", type=Path, required=True)
    sub.add_parser("inventory")
    sub.add_parser("tracker")
    args = parser.parse_args(argv)
    try:
        root = args.workspace
        if args.command in {"onboard", "init"}:
            init(root)
            result = import_resume(root, args.resume) if args.resume else {"initialized": True, "next": "questions --stage discover"}
        elif args.command == "doctor":
            init(root)
            result = {"python_supported": sys.version_info >= (3, 10), "platform": sys.platform,
                      "discovery_locking_supported": sys.platform != "win32",
                      "pdftotext_available": bool(shutil.which("pdftotext")), "pdfinfo_available": bool(shutil.which("pdfinfo")),
                      "discovery": questions(root, "discover"), "application": questions(root, "apply"),
                      "browser_adapter": "Provided by host agent; not probed by offline doctor",
                      "schedule_enabled": read(root / "auto_apply/config/job_search.json")["schedule"]["enabled"]}
        elif args.command == "import-resume":
            result = import_resume(root, args.file)
        elif args.command == "profile":
            result = propose(root, args.file) if args.operation == "propose" else confirm(root, args.draft_sha256, args.evidence, args.activate_resume)
        elif args.command == "questions":
            result = questions(root, args.stage)
        elif args.command == "authorize":
            result = authorize(root, args.file)
        elif args.command == "install":
            from .install import install
            result = install(args.project)
        elif args.command == "inventory":
            init(root)
            sys.path.insert(0, str(CODE / "auto_apply"))
            from apply_core.inventory import build_inventory
            from .workspace import write
            data = build_inventory(root)
            write(root / "auto_apply/reports/inventory.json", data)
            result = data["summary"]
        elif args.command == "tracker":
            import subprocess
            init(root)
            return subprocess.call([sys.executable, str(CODE / "tools/update_tracker.py"),
                                    "--jobs", str(root / "job_list/confirmed_jobs.json"),
                                    "--output", str(root / "applied_list")])
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        # Avoid echoing raw data, private filenames or parser excerpts to logs.
        if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError):
            message = str(exc)
        else:
            message = "Invalid or inaccessible local input; check private files and JSON schema"
        print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
        return 2
