"""Daily monitoring state and reports; the host agent browses and schedules."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import importlib.util
import html
import re
import shlex
import sqlite3
import sys
from types import SimpleNamespace
from urllib.parse import quote
from zoneinfo import ZoneInfo

from .onboarding import reject_secrets
from .workspace import CODE, digest, init, no_symlinks, read, sha, write

CONFIG = "auto_apply/config/monitoring.json"
INDEX = "job_list/monitoring/index.json"
CHANNELS = {"linkedin_jobs", "linkedin_posts", "linkedin_feed", "x_posts"}
MATCH_FIELDS = ("company", "title", "req_id", "location", "season_type", "status",
                "responsibilities", "requirements", "fit", "eligibility", "gaps")
SPEC = importlib.util.spec_from_file_location("career_discovery_sync", CODE / "auto_apply/skills/job-search/scripts/sync_run.py")
SYNC = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SYNC)


def utcnow():
    return datetime.now(timezone.utc)


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Observation timestamps must be ISO-8601 strings")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("Observation timestamps require an explicit timezone")
    return result


def config(root):
    return read(root / CONFIG)


def index(root):
    return read(root / INDEX) if (root / INDEX).exists() else {"schema_version": 1, "roles": {}, "channels": {}, "runs": {}}


def basis(root):
    search = read(root / "auto_apply/config/job_search.json")
    cv = no_symlinks(root / "resume/CV.pdf")
    data = {"applicant": read(root / "profile/applicant.json"), "research": read(root / "profile/research.json"),
            "search": {k: search[k] for k in ["target", "excluded_companies", "save_only_companies", "excluded_role_domains"]},
            "resume_sha256": sha(cv.read_bytes()) if cv.exists() else None}
    return digest(data)


def allowed(root):
    if not config(root)["enabled"]:
        raise ValueError("Monitoring is disabled")
    permissions = read(root / "permissions.json")
    search = read(root / "auto_apply/config/job_search.json")
    if permissions.get("mode") not in {"discover", "prepare", "apply"} or search.get("discovery_paused", True):
        raise ValueError("Current user permission pauses discovery")
    if not search["target"]["countries"] or not search["target"]["role_families"]:
        raise ValueError("Confirm target roles and regions before monitoring")


def status(root):
    from . import browser
    root = init(root)
    settings = config(root)
    stored = settings.get("scheduler")
    result = {"enabled_locally": settings["enabled"], "daily_time": settings["daily_time"],
              "timezone": settings["timezone"], "channels": settings["channels"],
              "scheduler": stored, "registration": "recorded" if stored else "not_registered",
              "discovery_permission": read(root / "permissions.json").get("mode"),
              "browser": browser.status(root),
              "runs_saved": len(index(root)["runs"]), "tracked_roles": len(index(root)["roles"]),
              "note": "Scheduler status is the last recorded tool result. Verify it through the host scheduler; this CLI does not run in the background."}
    return result


def configure(root, file):
    root = init(root)
    value = read(file)
    reject_secrets(value)
    fields = {"enabled", "timezone", "daily_time", "channels", "initial_lookback_days", "overlap_hours", "shortlist_limit", "watch_urls"}
    if not isinstance(value, dict) or set(value) - fields - {"user_instruction", "conversation_ref"}:
        raise ValueError("Unsupported monitoring configuration field")
    for key in ["user_instruction", "conversation_ref"]:
        if not isinstance(value.get(key), str) or not value[key].strip():
            raise ValueError("Monitoring configuration needs the actual user instruction and conversation reference")
    previous = config(root)
    result = {**previous, **{k: v for k, v in value.items() if k in fields}}
    if type(result["enabled"]) is not bool:
        raise ValueError("enabled must be a boolean")
    if result["enabled"]:
        ZoneInfo(result["timezone"] or "")
        if not isinstance(result["daily_time"], str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", result["daily_time"]):
            raise ValueError("Specify daily_time as HH:MM and an IANA timezone")
    if not isinstance(result["channels"], list) or not result["channels"] or set(result["channels"]) - CHANNELS or len(set(result["channels"])) != len(result["channels"]):
        raise ValueError("Choose distinct supported monitoring channels")
    for key, lower, upper in [("initial_lookback_days", 1, 90), ("overlap_hours", 1, 168), ("shortlist_limit", 1, 100)]:
        if type(result[key]) is not int or not lower <= result[key] <= upper:
            raise ValueError("Invalid monitoring limit: " + key)
    if not isinstance(result["watch_urls"], list):
        raise ValueError("watch_urls must be a list of observed public recruiting URLs")
    result["watch_urls"] = [SYNC.url(v) for v in result["watch_urls"]]
    if result.get("scheduler") and any(previous[k] != result[k] for k in ["enabled", "timezone", "daily_time"]):
        result["scheduler"] = {**result["scheduler"], "needs_update": True}
    result["authorization_history"].append({k: value[k] for k in ["user_instruction", "conversation_ref"]} | {"recorded_at": utcnow().isoformat()})
    write(root / CONFIG, result)
    return {"configured": True, "enabled_locally": result["enabled"], "scheduler_registration_required": result["scheduler"] is None or result["scheduler"].get("needs_update", False),
            "note": "Use the host scheduler to create/update/pause the actual task. This command only stores local settings."}


def scheduler_prompt(root):
    root = init(root)
    settings = config(root)
    if not settings["enabled"]:
        raise ValueError("Configure an explicitly requested monitoring schedule first")
    command = shlex.quote(sys.executable) + " " + shlex.quote(str(CODE / "career.py")) + " --workspace " + shlex.quote(str(root))
    prompt = f"""Run daily career monitoring in project {root.parent}. Read {CODE / 'AGENTS.md'},
{CODE / 'docs/MONITORING.md'} and the private monitoring config at {root / CONFIG}.
Use private workspace {root}. Before browsing, check current permissions and monitoring.enabled;
stop if either pauses discovery. Monitoring is discovery-only, even if other application work is authorized.
Run {command} monitor start --run-id <a-new-safe-unique-id>.
Read {CODE / 'docs/BROWSER_SETUP.md'}. Use the official ChatGPT browser extension and
the user's previously selected, signed-in Chrome profile. Re-discover the live browser handle;
do not reuse an expired tab ID or silently switch to an isolated browser/profile.
Check LinkedIn and X session readiness with current host browser tools, then record the actual
observation with browser record-check. A saved readiness record is not a live check.
If a source requires sign-in, record it as blocked and preserve its last-success checkpoint.
Use the host's manual sign-in handoff when needed; never ask for passwords in chat or store cookies.
Read its private brief and the latest confirmed profile/research/resume. Build queries from relevant
skills, experience and stated interests; keep identity/contact details out of search queries.
Use the configured LinkedIn Jobs, recruiting Posts, accessible home feed and X hiring-post sources.
Inspect recent observed posts and any configured public recruiting watch URLs using current supported
tools. Follow observed employer links for exact role identity, opening status, duties and requirements.
Verify visible search terms, location, date range and sort order; URL parameters may be ignored
or replaced by previous account filters. Correct filters with the site's visible controls before
counting coverage. Use Latest for X when available and record any unavailable filters as a limitation.
Record source timestamps and access failures honestly. A blocked source is not an empty result set.
Apply current locations, role scope, eligibility, exclusions and existing/uncertain application history.
Match actual responsibilities to specific confirmed resume facts; distinguish interests from experience.
Save observations in the documented run packet and call monitor finish with the actual run ID and token.
The private report contains new/changed roles, resume fit, gaps, links and per-channel coverage. Give
the user that daily digest, and surface tool-required input. Do not repeat unchanged roles as new.
Do not fill forms, upload resumes, submit, like/follow, send messages or email. Never bypass login,
CAPTCHA, rate limits or tool restrictions. If interrupted, use the documented lock inspection/recovery;
never delete an existing lock based on age. Do not claim exhaustive LinkedIn/X coverage.
""".strip()
    target = root / "auto_apply/reports/monitor-scheduler-prompt.txt"
    write(target, prompt.encode())
    return {"prompt_file": "auto_apply/reports/monitor-scheduler-prompt.txt", "prompt_sha256": sha(prompt.encode()),
            "frequency": "daily", "daily_time": settings["daily_time"], "timezone": settings["timezone"],
            "schedule_created": False}


def bind_scheduler(root, file):
    root = init(root)
    receipt = read(file)
    fields = {"provider", "id", "status", "timezone", "daily_time", "prompt_sha256", "tool_receipt_ref"}
    if not isinstance(receipt, dict) or set(receipt) != fields or any(not isinstance(v, str) or not v.strip() for v in receipt.values()):
        raise ValueError("Scheduler receipt must contain provider, id, status, timezone, daily_time, prompt_sha256 and tool_receipt_ref")
    settings = config(root)
    prompt = root / "auto_apply/reports/monitor-scheduler-prompt.txt"
    if receipt["status"] not in {"ACTIVE", "PAUSED"} or receipt["timezone"] != settings["timezone"] or receipt["daily_time"] != settings["daily_time"] or not prompt.exists() or receipt["prompt_sha256"] != sha(prompt.read_bytes()):
        raise ValueError("Scheduler receipt does not match the current prompt or requested schedule")
    settings["scheduler"] = {**receipt, "recorded_at": utcnow().isoformat()}
    write(root / CONFIG, settings)
    return {"scheduler_receipt_recorded": True, "reported_status": receipt["status"], "schedule_created_by_this_command": False}


def start(root, run_id, at=None):
    root = init(root)
    allowed(root)
    settings, previous = config(root), index(root)
    at = at or utcnow()
    if at.tzinfo is None:
        raise ValueError("Run time requires a timezone")
    windows = {}
    for channel in settings["channels"]:
        checkpoint = previous["channels"].get(channel, {})
        last = checkpoint.get("last_success_at")
        since = timestamp(last) - timedelta(hours=settings["overlap_hours"]) if last else at - timedelta(days=settings["initial_lookback_days"])
        windows[channel] = {"from": since.isoformat(), "to": at.isoformat(), "previous_checkpoint": checkpoint.get("checkpoint"),
                            "last_attempt_checkpoint": checkpoint.get("last_attempt_checkpoint"),
                            "note": "Requested observation window, not a claim of exhaustive feed/search coverage"}
    basis_hash = basis(root)
    owner = SYNC.execute(SimpleNamespace(command="init-run", state_dir=root / "job_list/discovery", run_id=run_id,
                                         owner="monitor-coordinator", allowed_agent=[]))
    brief = {"run_id": run_id, "profile_basis_sha256": basis_hash, "created_at": at.isoformat(),
             "browser_preflight_required": True, "browser_setup_guide": "docs/BROWSER_SETUP.md",
             "profile_changed_since_last_run": previous.get("profile_basis_sha256") != basis_hash,
             "read_current_files": ["profile/applicant.json", "profile/research.json", "resume/active.json", "resume/CV.pdf", "permissions.json", "auto_apply/config/job_search.json"],
             "search_windows": windows, "watch_urls": settings["watch_urls"], "shortlist_limit": settings["shortlist_limit"],
             "search_instruction": "Derive broad technical topics from confirmed resume facts and stated interests, combine with target roles/regions, then inspect configured LinkedIn/X channels. Missing optional resume files do not block a confirmed conversational profile.",
             "mode": "discovery_only"}
    write(root / f"job_list/discovery/runs/{run_id}/monitor-brief.json", brief)
    return {"run_id": run_id, "token": owner["token"], "brief_file": f"job_list/discovery/runs/{run_id}/monitor-brief.json"}


def role_key(company, req_id, url):
    return digest([company.strip().casefold(), "req" if req_id else "url", req_id.strip().casefold() if req_id else SYNC.url(url)])


def profile_ref(root, ref):
    if not isinstance(ref, str) or "#/" not in ref:
        raise ValueError("Match evidence needs JSON-pointer profile_refs")
    file, pointer = ref.split("#", 1)
    if file not in {"applicant.json", "research.json"}:
        raise ValueError("Match evidence must point to the confirmed profile")
    if file == "applicant.json" and pointer.split("/")[1] not in {"education", "experience", "skills", "academic_summary", "availability", "work_authorization"}:
        raise ValueError("Match evidence must reference professional facts or role eligibility")
    value = read(root / "profile" / file)
    try:
        for part in pointer.lstrip("/").split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            value = value[int(part)] if isinstance(value, list) else value[part]
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise ValueError("Match evidence points to a missing profile fact") from exc
    if value in (None, "", [], {}):
        raise ValueError("Match evidence points to an empty profile fact")


def validate_role(root, role):
    fields = set(MATCH_FIELDS) | {"url", "source_urls", "observed_at", "match_reason", "profile_refs"}
    if not isinstance(role, dict) or set(role) != fields:
        raise ValueError("Role fields must match the documented monitoring packet")
    for key in ["company", "title", "url", "match_reason", "observed_at"]:
        if not isinstance(role[key], str) or not role[key].strip():
            raise ValueError("Missing role text: " + key)
    if role["req_id"] is not None and not isinstance(role["req_id"], str):
        raise ValueError("req_id must be an observed string or null")
    for key in ["location", "season_type"]:
        if role[key] is not None and not isinstance(role[key], str):
            raise ValueError("Location/timing must be observed text or null")
    for key in ["responsibilities", "requirements", "gaps", "source_urls", "profile_refs"]:
        if not isinstance(role[key], list) or not all(isinstance(v, str) and v.strip() for v in role[key]):
            raise ValueError("Role list field is invalid: " + key)
    if role["fit"] not in {"high", "medium", "low", "unreviewed"} or role["status"] not in {"open", "closed", "unverified"} or role["eligibility"] not in {"meets_known_requirements", "unresolved", "ineligible"}:
        raise ValueError("Invalid role review status")
    if not role["source_urls"]:
        raise ValueError("Every role needs observed source URLs")
    if role["fit"] in {"high", "medium"} and not role["profile_refs"]:
        raise ValueError("A relevant role needs concrete confirmed profile references")
    for ref in role["profile_refs"]:
        profile_ref(root, ref)
    timestamp(role["observed_at"])
    role = dict(role)
    role["url"] = SYNC.url(role["url"])
    role["source_urls"] = sorted({SYNC.url(v) for v in role["source_urls"]} | {role["url"]})
    return role


def application_history(root, aliases):
    rows = list(read(root / "profile/applicant.json").get("application_history", {}).get("applications", []))
    rows += read(root / "profile/applicant.json").get("application_history", {}).get("external_application_history", [])
    ledger = no_symlinks(root / "auto_apply/state/applications.sqlite")
    if ledger.exists():
        with closing(sqlite3.connect(ledger.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            rows += [dict(r) for r in db.execute("SELECT employer, requisition_id, state FROM applications")]
    result = set()
    for r in rows:
        if not isinstance(r, dict):
            raise ValueError("Application history records must be objects")
        company, req = r.get("company", r.get("employer")), r.get("req_id", r.get("requisition_id"))
        if company and req:
            company = aliases.get(str(company).casefold(), str(company))
            result.add(role_key(company, str(req), ""))
    return result


def finish(root, run_id, token, file):
    root = init(root)
    SYNC.identifier(run_id, "run_id")
    packet = read(file)
    reject_secrets(packet)
    if not isinstance(packet, dict) or set(packet) != {"profile_basis_sha256", "coverage", "roles"} or not isinstance(packet["roles"], list) or not isinstance(packet["coverage"], list):
        raise ValueError("Packet requires profile_basis_sha256, coverage and roles")
    folder = root / f"job_list/discovery/runs/{run_id}"
    packet_hash = digest(packet)
    state_root = root / "job_list/discovery"
    with SYNC.mutation_guard(state_root):
        current = index(root)
        saved = current["runs"].get(run_id)
        if saved and saved["packet_sha256"] != packet_hash:
            raise ValueError("A finished run cannot accept a different packet")
        if (folder / "closed-lock/owner.json").exists():
            owner = read(folder / "closed-lock/owner.json")
            if not saved or owner["token"] != token:
                raise ValueError("Cannot change a closed monitoring run")
            return {"idempotent": True, "report_file": f"job_list/discovery/runs/{run_id}/monitor-report.md", "counts": saved["counts"]}
        SYNC.check_owner(state_root, run_id, token)
        brief = read(folder / "monitor-brief.json")
        allowed(root)
        if packet["profile_basis_sha256"] != brief["profile_basis_sha256"] or basis(root) != brief["profile_basis_sha256"]:
            raise ValueError("Profile or search scope changed; preserve observations and re-evaluate in a fresh run")
        settings = config(root)
        coverage = {}
        for item in packet["coverage"]:
            if not isinstance(item, dict) or set(item) != {"channel", "outcome", "observed_at", "checkpoint", "detail"} or item["channel"] not in settings["channels"] or item["channel"] in coverage or item["outcome"] not in {"ok", "partial", "blocked"}:
                raise ValueError("Invalid or duplicate channel coverage record")
            timestamp(item["observed_at"])
            if not isinstance(item["detail"], str) or not item["detail"].strip() or not isinstance(item["checkpoint"], (str, type(None))):
                raise ValueError("Coverage needs a concrete detail and optional checkpoint")
            coverage[item["channel"]] = item
        if set(coverage) != set(settings["channels"]):
            raise ValueError("Record every configured channel, including blocked/unvisited sources")
        search = read(root / "auto_apply/config/job_search.json")
        aliases = {k.casefold(): v for k, v in search.get("company_aliases", {}).items()}
        history = application_history(root, aliases)
        excluded = {c.casefold() for c in search["excluded_companies"]}
        canonical = read(root / "job_list/confirmed_jobs.json")
        previously_saved = {role_key(aliases.get(j["company"].casefold(), j["company"]), str(j["req_id"]), j.get("url", "")): j for j in canonical if j.get("company") and j.get("req_id")}
        events, duplicates, seen, event_positions = [], 0, set(), {}
        for raw in packet["roles"]:
            role = validate_role(root, raw)
            role["company"] = aliases.get(role["company"].casefold(), role["company"])
            key = role_key(role["company"], role["req_id"], role["url"])
            old = current["roles"].get(key)
            if old is None:
                candidates_by_url = [(k, r) for k, r in current["roles"].items() if r["url"] == role["url"] and r["company"].casefold() == role["company"].casefold()
                                     and (not r["req_id"] or not role["req_id"])]
                if len(candidates_by_url) == 1:
                    previous_key, old = candidates_by_url[0]
                    if role["req_id"]:
                        del current["roles"][previous_key]
                    else:
                        key, role["req_id"] = previous_key, old["req_id"]
            change_fields = {k: role[k] for k in MATCH_FIELDS}
            change_fields["company"] = role["company"].strip().casefold()
            change_fields["req_id"] = role["req_id"].strip().casefold() if role["req_id"] else None
            change_hash = digest(change_fields)
            if old is None and key in previously_saved:
                known = previously_saved[key]
                old = {"id": known["id"], "first_seen_at": known.get("checked_at") or role["observed_at"],
                       "source_urls": [known["url"]] if known.get("url") else [], "content_sha256": change_hash}
            if key in seen and old["content_sha256"] != change_hash:
                raise ValueError("Conflicting observations for one role; reconcile the packet first")
            seen.add(key)
            event = "new" if old is None else "updated" if old["content_sha256"] != change_hash else "unchanged"
            role.update({"id": old["id"] if old else "RI-" + key[:12], "first_seen_at": old["first_seen_at"] if old else role["observed_at"],
                         "last_seen_at": role["observed_at"], "content_sha256": change_hash,
                         "existing_application_history": key in history, "excluded_company": role["company"].casefold() in excluded})
            if old:
                role["source_urls"] = sorted(set(role["source_urls"] + old["source_urls"]))
            current["roles"][key] = role
            if event == "unchanged":
                duplicates += 1
                if key in event_positions:
                    events[event_positions[key]]["role"] = role
            else:
                event_positions[key] = len(events)
                events.append({"change": event, "role": role, "event_key": key + ":" + change_hash})
        for channel, item in coverage.items():
            old = current["channels"].get(channel, {})
            current["channels"][channel] = {**old, **item, "last_attempt_at": item["observed_at"], "last_attempt_checkpoint": item["checkpoint"]}
            if item["outcome"] == "ok":
                current["channels"][channel]["last_success_at"] = item["observed_at"]
            else:
                current["channels"][channel]["checkpoint"] = old.get("checkpoint")
        candidates = [e for e in events if e["role"]["status"] == "open" and e["role"]["fit"] in {"high", "medium"}
                      and e["role"]["eligibility"] != "ineligible" and not e["role"]["existing_application_history"] and not e["role"]["excluded_company"]]
        candidates.sort(key=lambda e: (e["role"]["fit"] != "high", e["role"]["eligibility"] != "meets_known_requirements", e["role"]["company"]))
        shortlist = candidates[:settings["shortlist_limit"]]
        counts = {"new": sum(e["change"] == "new" for e in events), "updated": sum(e["change"] == "updated" for e in events),
                  "unchanged_observations": duplicates, "shortlisted": len(shortlist), "incomplete_channels": sum(i["outcome"] != "ok" for i in coverage.values())}
        report = {"run_id": run_id, "profile_basis_sha256": brief["profile_basis_sha256"], "counts": counts,
                  "coverage": list(coverage.values()), "shortlist": shortlist, "all_changes": events}
        if saved:
            report = saved["report"]
            counts = saved["counts"]
        else:
            current["runs"][run_id] = {"packet_sha256": packet_hash, "counts": counts, "report": report}
            current["profile_basis_sha256"] = brief["profile_basis_sha256"]
            write(folder / "monitor-observations.json", packet)
            write(root / INDEX, current)
        write(folder / "monitor-report.json", report)
        write(folder / "monitor-report.md", render_report(report).encode())
    command = "release" if counts["incomplete_channels"] else "complete"
    SYNC.execute(SimpleNamespace(command=command, state_dir=state_root, run_id=run_id, token=token))
    return {"idempotent": bool(saved), "counts": counts, "report_file": f"job_list/discovery/runs/{run_id}/monitor-report.md", "website_actions_performed": 0}


def md_text(value):
    value = html.escape(str(value), quote=False).replace("\n", " ").replace("\r", " ")
    return re.sub(r"([\\`*_[\]])", r"\\\1", value)


def md_link(label, url):
    return "[" + md_text(label) + "](" + quote(url, safe=":/?&=%#@+;,_~.-") + ")"


def render_report(report):
    lines = ["# Daily career monitoring", "", "New and changed roles, matched against the current confirmed profile.", "",
             "## Source coverage", ""]
    for item in report["coverage"]:
        lines.append(f"- {item['channel']}: {item['outcome']} - {md_text(item['detail'])}")
    lines += ["", "## Shortlist", ""]
    for event in report["shortlist"]:
        role = event["role"]
        lines += [f"### {md_text(role['company'])} - {md_text(role['title'])}", "", md_link("Open posting", role['url']), "",
                  f"Change: {event['change']}. Fit: {role['fit']}. Eligibility: {role['eligibility']}.",
                  f"Location: {md_text(role['location'] or 'Unknown')}. Timing: {md_text(role['season_type'] or 'Unknown')}.", "",
                  md_text(role["match_reason"]), "", "Gaps: " + (md_text("; ".join(role["gaps"])) or "No additional gaps recorded"), "",
                  "Profile evidence: " + md_text(", ".join(role["profile_refs"])), ""]
    if not report["shortlist"]:
        lines += ["No new or changed roles qualified for this shortlist within the recorded coverage.", ""]
    lines += ["## Other changes", ""]
    shown = {e["event_key"] for e in report["shortlist"]}
    for event in report["all_changes"]:
        if event["event_key"] not in shown:
            role = event["role"]
            link = md_link(role['company'] + " - " + role['title'], role['url'])
            lines.append(f"- {link}: {event['change']}; {role['status']}; fit {role['fit']}; existing history {role['existing_application_history']}; excluded {role['excluded_company']}.")
    lines += ["", "An access failure is not evidence that no roles exist. No applications or outreach were performed.", ""]
    return "\n".join(lines)
