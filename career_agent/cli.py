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
    browser = sub.add_parser("browser", help="Chrome setup and last host-observed readiness; no browser actions")
    bsub = browser.add_subparsers(dest="browser_operation", required=True)
    bsub.add_parser("status")
    bcheck = bsub.add_parser("record-check")
    bcheck.add_argument("--file", type=Path, required=True)
    monitor = sub.add_parser("monitor", help="Daily LinkedIn/X monitoring state; host agent supplies browsing and scheduling")
    msub = monitor.add_subparsers(dest="monitor_operation", required=True)
    msub.add_parser("status")
    msub.add_parser("scheduler-prompt")
    for name in ("configure", "bind-scheduler"):
        command = msub.add_parser(name)
        command.add_argument("--file", type=Path, required=True)
    start = msub.add_parser("start")
    start.add_argument("--run-id", required=True)
    finish = msub.add_parser("finish")
    finish.add_argument("--run-id", required=True)
    finish.add_argument("--token", required=True)
    finish.add_argument("--file", type=Path, required=True)
    args = parser.parse_args(argv)
    if sys.version_info < (3, 10):
        print(json.dumps({"error": "Python 3.10 or newer is required. Select a supported Python interpreter and use it for every command."}), file=sys.stderr)
        return 2
    try:
        root = args.workspace
        if args.command in {"onboard", "init"}:
            init(root)
            result = import_resume(root, args.resume) if args.resume else {"initialized": True, "next": "questions --stage discover"}
        elif args.command == "doctor":
            from . import browser
            init(root)
            monitoring = read(root / "auto_apply/config/monitoring.json")
            result = {"python_supported": sys.version_info >= (3, 10), "platform": sys.platform,
                      "discovery_locking_supported": sys.platform != "win32",
                      "pdftotext_available": bool(shutil.which("pdftotext")), "pdfinfo_available": bool(shutil.which("pdfinfo")),
                      "discovery": questions(root, "discover"), "application": questions(root, "apply"),
                      "python_executable": sys.executable,
                      "browser": browser.status(root),
                      "legacy_schedule_enabled": read(root / "auto_apply/config/job_search.json")["schedule"]["enabled"],
                      "monitoring": {"enabled_locally": monitoring["enabled"], "daily_time": monitoring["daily_time"], "timezone": monitoring["timezone"],
                                     "scheduler_last_recorded_status": (monitoring.get("scheduler") or {}).get("status"),
                                     "scheduler_update_needed": (monitoring.get("scheduler") or {}).get("needs_update", False)}}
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
        elif args.command == "browser":
            from . import browser
            result = browser.status(root) if args.browser_operation == "status" else browser.record_check(root, args.file)
        elif args.command == "monitor":
            from . import monitoring
            if args.monitor_operation == "status":
                result = monitoring.status(root)
            elif args.monitor_operation == "scheduler-prompt":
                result = monitoring.scheduler_prompt(root)
            elif args.monitor_operation == "configure":
                result = monitoring.configure(root, args.file)
            elif args.monitor_operation == "bind-scheduler":
                result = monitoring.bind_scheduler(root, args.file)
            elif args.monitor_operation == "start":
                result = monitoring.start(root, args.run_id)
            else:
                result = monitoring.finish(root, args.run_id, args.token, args.file)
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
