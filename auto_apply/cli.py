#!/usr/bin/env python3
"""Local-only CLI. Intentionally exposes no live submission command."""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from apply_core.inventory import build_inventory, read_json
from apply_core.forms import route_fields, validate_readback
from apply_core.templates import validate_template
from apply_core.auth import choose_next_action
from apply_core.cv_variants import prepare_variant, validate_review
from apply_core.cv_routing import MODES, resolve_cv_route

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from career_agent.workspace import default_workspace, write
PRIVATE = default_workspace()


def private_json(path, data):
    write(path, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    inv = sub.add_parser("inventory", help="Index current local jobs; does not browse or fill")
    inv.add_argument("--workspace", type=Path, default=PRIVATE)
    inv.add_argument("--output", type=Path, default=None)
    route = sub.add_parser("plan-form", help="Produce fill/GPT routes from an observed form JSON")
    route.add_argument("form", type=Path)
    route.add_argument("--profile-dir", type=Path, default=PRIVATE / "profile")
    route.add_argument("--output", type=Path, required=True)
    check = sub.add_parser("check-readback", help="Validate an actual readback evidence bundle")
    check.add_argument("bundle", type=Path)
    template = sub.add_parser("check-template")
    template.add_argument("template", type=Path)
    auth = sub.add_parser("account-plan", help="Decide next account step from observations; no login or email call")
    auth.add_argument("observation", type=Path)
    auth.add_argument("--expected-email", required=True, help="The receiving user's explicitly configured account")
    auth.add_argument("--now", default=None, help="Aware ISO8601 evaluation time; defaults to now")
    cv = sub.add_parser("prepare-cv", help="Freeze a per-job CV copy and professional evidence; no upload")
    cv.add_argument("job_id")
    cv.add_argument("--jd-text", type=Path, required=True, help="Exact stored official role description")
    cv.add_argument("--workspace", type=Path, default=PRIVATE)
    cv_check = sub.add_parser("check-cv-review", help="Validate independent CV review hashes/completeness; not ATS prediction")
    cv_check.add_argument("variant", type=Path)
    cv_route = sub.add_parser("cv-route", help="Resolve optional CV branch; no agents, upload or submission")
    cv_route.add_argument("--company", required=True)
    cv_route.add_argument("--mode", choices=MODES)
    cv_route.add_argument("--config", type=Path, default=PRIVATE / "auto_apply/config/cv_modes.json")
    args = parser.parse_args()
    if args.command == "cv-route":
        result = resolve_cv_route(args.company, read_json(args.config), args.mode)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if result["blocked_company"] else 0
    elif args.command == "inventory":
        result = build_inventory(args.workspace)
        args.output = args.output or args.workspace / "auto_apply/reports/inventory.json"
        private_json(args.output, result)
        print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
        print("Saved:", args.output)
    elif args.command == "plan-form":
        result = route_fields(read_json(args.form), read_json(args.profile_dir / "applicant.json"),
                              read_json(args.profile_dir / "answers.json"))
        private_json(args.output, result)
        print("Saved local plan:", args.output, "(no form filled)")
    elif args.command == "check-readback":
        result = validate_readback(**read_json(args.bundle))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["pass"] else 1
    elif args.command == "check-template":
        errors = validate_template(read_json(args.template))
        print(json.dumps({"pass": not errors, "errors": errors}, ensure_ascii=False, indent=2))
        return 1 if errors else 0
    elif args.command == "prepare-cv":
        print(prepare_variant(args.workspace, args.job_id, args.jd_text))
    elif args.command == "check-cv-review":
        result = validate_review(args.variant)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["review_binding_valid"] else 1
    else:
        result = choose_next_action(read_json(args.observation), expected_email=args.expected_email, now=args.now or datetime.now(timezone.utc).isoformat())
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
