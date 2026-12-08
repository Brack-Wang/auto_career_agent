#!/usr/bin/env python3
"""Read local daily counters; never browse, submit, or modify campaign state.

These counters validate local record structure and evidence-file presence, not
internship eligibility or the truth of a remote submission. Daily company checks
are coordinator-authored observations, not an automatically collected inventory.
"""

import argparse
from contextlib import closing
from datetime import date, datetime
import json
from pathlib import Path
import sqlite3
import sys
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


TIMEZONE = ZoneInfo("UTC")
RECEIPT_TYPES = {"confirmation_page", "portal_application_record", "confirmation_email"}
RESEARCH_TRACKS = {"core_research", "cs_research"}
CLASSIFIED_TRACKS = RESEARCH_TRACKS | {"swe_intern", "non_research", "excluded"}
ATTEMPT_STATES = {"submitted_confirmed", "submitting", "submission_unknown"}
LEDGER_STATES = ATTEMPT_STATES | {"prepared", "filled", "verified", "failed_before_submit", "cancelled"}


class ProgressError(ValueError):
    """Required local progress inputs are missing or inconsistent."""


def _json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ProgressError(f"Cannot read valid JSON from {path}: {exc}") from exc


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ProgressError(f"{label} must be a nonempty string")
    return value.strip()


def _time(value, label):
    try:
        result = datetime.fromisoformat(_text(value, label).replace("Z", "+00:00"))
    except ValueError as exc:
        raise ProgressError(f"{label} must be an ISO timestamp: {value!r}") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise ProgressError(f"{label} must include a timezone")
    return result


def _evidence(workspace, reference, label):
    path = Path(_text(reference, label))
    if not path.is_absolute():
        path = workspace / path
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise ProgressError(f"{label} cannot be read: {path}: {exc}") from exc
    if not content.strip():
        raise ProgressError(f"{label} is empty: {path}")
    if path.suffix.lower() == ".json":
        try:
            json.loads(content)
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ProgressError(f"{label} contains invalid JSON: {path}: {exc}") from exc


def _normal_name(value):
    return " ".join(_text(value, "company").casefold().split())


def _local_json(workspace, reference, directory, label):
    """Only coordinator-owned local records may classify campaign submissions."""
    path = Path(_text(reference, label))
    path = (path if path.is_absolute() else workspace / path).resolve()
    if not path.is_relative_to((workspace / directory).resolve()):
        raise ProgressError(f"{label} must be within {directory}")
    value = _json(path)
    if not isinstance(value, dict):
        raise ProgressError(f"{label} must be an object")
    return value


def _campaign(config, target_config, workspace, target):
    window = target_config.get("target_window", "daily")
    research_only = target_config.get("research_only", False)
    if type(research_only) is not bool:
        raise ProgressError("daily_application_target.research_only must be a boolean")
    if window == "daily" and not research_only:
        return None
    if window != "active_research_campaign" or research_only is not True:
        raise ProgressError("research_only requires target_window=active_research_campaign")
    campaign = config.get("active_research_campaign")
    if not isinstance(campaign, dict):
        raise ProgressError("Missing active_research_campaign configuration")
    campaign_id = _text(campaign.get("id"), "campaign id")
    started = _time(campaign.get("started_at"), "campaign started_at")
    tracks = campaign.get("eligible_tracks")
    if (not isinstance(tracks, list) or not tracks
            or any(not isinstance(track, str) or track not in RESEARCH_TRACKS for track in tracks)):
        raise ProgressError("campaign eligible_tracks must contain only explicit research tracks")
    if (target_config.get("campaign_id") != campaign_id
            or _time(target_config.get("campaign_started_at"), "target campaign_started_at") != started
            or type(campaign.get("target_confirmed_roles")) is not int
            or campaign["target_confirmed_roles"] != target):
        raise ProgressError("campaign configuration identity/start/target mismatch")
    state = _local_json(workspace, campaign.get("state_path"), "job_list/discovery/campaigns", "campaign state")
    if (state.get("schema_version") != 1 or type(state.get("schema_version")) is not int
            or state.get("campaign_id") != campaign_id
            or _time(state.get("started_at"), "campaign state started_at") != started
            or type(state.get("target")) is not int or state["target"] != target):
        raise ProgressError("campaign state identity/start/target mismatch")
    for source in (campaign, state):
        if not isinstance(source.get("status"), str) or source["status"] not in {"active", "complete"}:
            raise ProgressError("campaign status must be active or complete")
    if not isinstance(state.get("role_outcomes"), list):
        raise ProgressError("campaign state requires a role_outcomes array")
    return {"id": campaign_id, "started_at": started, "tracks": set(tracks),
            "outcomes": state["role_outcomes"],
            "declared_complete": campaign["status"] == "complete" or state["status"] == "complete"}


def _campaign_classifications(campaign, workspace, ledger_rows, company):
    """role_key is the EXACT applications.role_key (normally a SHA-256), not employer|req.

    A coordinator campaign outcome supplies track, or references an applied_list
    manifest supplying scope_track/track. These local assertions classify research;
    neither their status nor submitted_at can replace the ledger/receipt checks.
    When a manifest is supplied, its identity and all supplied tracks must agree.
    """
    tracks = {}
    rows = {row["role_key"]: row for row in ledger_rows}
    for index, outcome in enumerate(campaign["outcomes"]):
        label = f"campaign role_outcomes[{index}]"
        if not isinstance(outcome, dict):
            raise ProgressError(f"{label} must be an object")
        key = _text(outcome.get("role_key"), f"{label} role_key")
        values = [outcome[name] for name in ("track", "scope_track") if name in outcome]
        row = rows.get(key)
        if row is None and isinstance(outcome.get("status"), str) and outcome["status"] in ATTEMPT_STATES:
            raise ProgressError(f"{label} claims an attempt absent from the ledger")
        if "manifest" in outcome:
            manifest = _local_json(workspace, outcome["manifest"], "applied_list", f"{label} manifest")
            if "role_key" in manifest and manifest["role_key"] != key:
                raise ProgressError(f"{label} manifest role_key mismatch")
            if "campaign_id" in manifest and manifest["campaign_id"] != campaign["id"]:
                raise ProgressError(f"{label} manifest campaign_id mismatch")
            if row is not None and (company(manifest.get("company")) != company(row["employer"])
                    or _text(manifest.get("requisition_id"), f"{label} manifest requisition_id").casefold()
                    != _text(row["requisition_id"], f"{label} ledger requisition_id").casefold()):
                raise ProgressError(f"{label} manifest identity mismatch")
            values.extend(manifest[name] for name in ("track", "scope_track") if name in manifest)
        if any(not isinstance(track, str) or track not in CLASSIFIED_TRACKS for track in values):
            raise ProgressError(f"{label} has an unknown research classification")
        if len(set(values)) > 1 or (key in tracks and values and tracks[key] != values[0]):
            raise ProgressError(f"{label} has conflicting research classifications")
        if values:
            tracks[key] = values[0]
    # Reconcile classifications across the same aliases/req identity used by
    # ledger deduplication. Contradictory aliases cannot select a favorable track.
    identity_tracks, identities = {}, {}
    for row in ledger_rows:
        if row["state"] not in ATTEMPT_STATES:
            continue
        key = row["role_key"]
        identity = (row["candidate_id"].casefold(), company(row["employer"]), row["requisition_id"].casefold())
        identities[key] = identity
        if key in tracks:
            if identity in identity_tracks and identity_tracks[identity] != tracks[key]:
                raise ProgressError(f"{key} has conflicting research classifications across ledger aliases")
            identity_tracks[identity] = tracks[key]
    for key, identity in identities.items():
        if identity in identity_tracks:
            tracks[key] = identity_tracks[identity]
    return tracks


def calculate_progress(workspace, day=None):
    """Return a read-only snapshot; raising errors never converts corruption to zero."""
    workspace = Path(workspace).resolve()
    config = _json(workspace / "auto_apply/config/job_search.json")
    if not isinstance(config, dict):
        raise ProgressError("job_search.json must be an object")
    try:
        report_timezone = ZoneInfo(config.get("schedule", {}).get("timezone", "UTC"))
    except (KeyError, ValueError, TypeError) as exc:
        raise ProgressError("Invalid schedule.timezone") from exc
    try:
        selected = date.fromisoformat(day) if day else datetime.now(report_timezone).date()
    except (TypeError, ValueError) as exc:
        raise ProgressError("date must be YYYY-MM-DD") from exc
    if day and selected.isoformat() != day:
        raise ProgressError("date must be YYYY-MM-DD")

    config = _json(workspace / "auto_apply/config/job_search.json")
    if not isinstance(config, dict):
        raise ProgressError("job_search.json must be an object")
    target_config = config.get("daily_application_target")
    if not isinstance(target_config, dict):
        raise ProgressError("Missing daily_application_target configuration")
    target = target_config.get("confirmed_unique_roles")
    if type(target) is not int or target < 1:
        raise ProgressError("daily_application_target.confirmed_unique_roles must be a positive integer")
    company_limit_enabled = target_config.get("company_limit_enabled", True)
    if type(company_limit_enabled) is not bool:
        raise ProgressError("daily_application_target.company_limit_enabled must be a boolean")
    maximum = target_config.get("max_unique_companies")
    if not (maximum is None and company_limit_enabled is False):
        if type(maximum) is not int or maximum < 1:
            raise ProgressError("daily_application_target.max_unique_companies must be a positive integer unless company_limit_enabled=false")
    campaign = _campaign(config, target_config, workspace, target)
    aliases = config.get("company_aliases")
    if not isinstance(aliases, dict):
        raise ProgressError("company_aliases must be an object")
    aliases = {_normal_name(key): _normal_name(value) for key, value in aliases.items()}

    def company(value):
        result, visited = _normal_name(value), set()
        while result in aliases and aliases[result] != result:
            if result in visited:
                raise ProgressError(f"Cyclic company alias: {value}")
            visited.add(result)
            result = aliases[result]
        return result

    ledger = workspace / "auto_apply/state/applications.sqlite"
    if not ledger.is_file():
        raise ProgressError(f"Missing application ledger: {ledger}")
    try:
        with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA query_only=ON")
            rows = connection.execute(
                "SELECT role_key,candidate_id,employer,requisition_id,account,state,"
                "submitting_at,receipt FROM applications"
            ).fetchall()
    except sqlite3.Error as exc:
        raise ProgressError(f"Cannot read application ledger {ledger}: {exc}") from exc

    confirmed, uncertain = {}, {}
    for row in rows:
        if not isinstance(row["state"], str) or row["state"] not in LEDGER_STATES:
            raise ProgressError(f"Unknown ledger state: {row['state']!r}")
        if row["state"] not in ATTEMPT_STATES:
            continue
        key = _text(row["role_key"], "ledger role_key")
        identity = (
            _text(row["candidate_id"], f"{key} candidate_id").casefold(),
            company(row["employer"]),
            _text(row["requisition_id"], f"{key} requisition_id").casefold(),
        )
        submitted = _time(row["submitting_at"], f"{key} submitting_at")
        if row["state"] == "submitted_confirmed":
            try:
                receipt = json.loads(row["receipt"])
            except (TypeError, json.JSONDecodeError) as exc:
                raise ProgressError(f"{key} has invalid receipt JSON") from exc
            if not isinstance(receipt, dict) or receipt.get("role_key") != key:
                raise ProgressError(f"{key} receipt is not bound to its role_key")
            account = _text(row["account"], f"{key} account").casefold()
            if _text(receipt.get("account"), f"{key} receipt account").casefold() != account:
                raise ProgressError(f"{key} receipt account does not match")
            if receipt.get("evidence_type") not in RECEIPT_TYPES:
                raise ProgressError(f"{key} has an unsupported receipt evidence_type")
            if _time(receipt.get("observed_at"), f"{key} receipt observed_at") < submitted:
                raise ProgressError(f"{key} receipt predates its submission")
            _evidence(workspace, receipt.get("evidence_ref"), f"{key} receipt evidence")
            destination = confirmed
        else:
            destination = uncertain
        # Evidence-supported company aliases and case-insensitive reqs reconcile
        # duplicate local representations. Multiple reqs at one company stay distinct.
        if identity not in destination or submitted < destination[identity][0]:
            destination[identity] = (submitted, key)

    successful_keys = sorted(value[1] for value in confirmed.values()
                             if value[0].astimezone(report_timezone).date() == selected)
    uncertain_keys = sorted(value[1] for key, value in uncertain.items()
                            if key not in confirmed and value[0].astimezone(report_timezone).date() == selected)

    daily_submissions = {
        "confirmed_unique_roles": len(successful_keys), "uncertain_unique_roles": len(uncertain_keys),
        "confirmed_role_keys": successful_keys, "uncertain_role_keys": uncertain_keys,
    }
    research_progress, unclassified_confirmed = None, []
    if campaign:
        classifications = _campaign_classifications(campaign, workspace, rows, company)
        def within_campaign(value):
            return (value[0] >= campaign["started_at"]
                    and value[0].astimezone(report_timezone).date() <= selected)

        successful_keys = sorted(value[1] for value in confirmed.values()
                                 if within_campaign(value) and classifications.get(value[1]) in campaign["tracks"])
        unclassified_confirmed = sorted(value[1] for value in confirmed.values()
                                        if within_campaign(value) and value[1] not in classifications)
        # All unresolved campaign-era attempts reserve capacity, even if the
        # coordinator has not classified them yet. Never infer success from them.
        uncertain_keys = sorted(value[1] for key, value in uncertain.items()
                                if key not in confirmed and within_campaign(value))
        research_progress = {
            "id": campaign["id"], "started_at": campaign["started_at"].isoformat(),
            "eligible_tracks": sorted(campaign["tracks"]),
            "confirmed_unique_roles": len(successful_keys), "confirmed_role_keys": successful_keys,
            "uncertain_reserved_roles": len(uncertain_keys), "uncertain_role_keys": uncertain_keys,
            "unclassified_confirmed_reserved_roles": len(unclassified_confirmed),
            "unclassified_confirmed_role_keys": unclassified_confirmed,
            "target_confirmed_unique_roles": target,
            "remaining_confirmed_roles": max(0, target - len(successful_keys)),
        }
        if campaign["declared_complete"] and len(successful_keys) < target:
            raise ProgressError("campaign declares complete without enough ledger-confirmed research roles")

    daily_path = workspace / "job_list/discovery/daily" / f"{selected.isoformat()}.json"
    attempted, completed, failed = set(), set(), set()
    ready_queue_exhausted = False
    daily_present = daily_path.exists()
    if daily_present:
        daily = _json(daily_path)
        if not isinstance(daily, dict) or not isinstance(daily.get("company_checks"), list):
            raise ProgressError(f"{daily_path} requires a company_checks array")
        if "date" in daily and daily["date"] != selected.isoformat():
            raise ProgressError(f"{daily_path} date does not match its filename")
        ready_queue_exhausted = daily.get("ready_queue_exhausted", False)
        if type(ready_queue_exhausted) is not bool:
            raise ProgressError(f"{daily_path} ready_queue_exhausted must be a boolean")
        for index, check in enumerate(daily["company_checks"]):
            label = f"company_checks[{index}]"
            if not isinstance(check, dict):
                raise ProgressError(f"{label} must be an object")
            normalized = company(check.get("company"))
            if _time(check.get("observed_at"), f"{label} observed_at").astimezone(report_timezone).date() != selected:
                raise ProgressError(f"{label} observed_at is outside the selected report date")
            outcome = check.get("outcome")
            if outcome not in {"completed", "access_failed"}:
                raise ProgressError(f"{label} outcome must be completed or access_failed")
            references, urls = check.get("evidence_refs"), check.get("urls")
            if not isinstance(references, list) or not references:
                raise ProgressError(f"{label} evidence_refs must be a nonempty array")
            for reference in references:
                _evidence(workspace, reference, f"{label} evidence")
            if not isinstance(urls, list) or not urls:
                raise ProgressError(f"{label} urls must be a nonempty array")
            for url in urls:
                try:
                    parts = urlsplit(_text(url, f"{label} URL"))
                    valid_url = parts.scheme in {"http", "https"} and bool(parts.hostname)
                except ValueError:
                    valid_url = False
                if not valid_url:
                    raise ProgressError(f"{label} contains an invalid HTTP(S) URL")
            attempted.add(normalized)
            (completed if outcome == "completed" else failed).add(normalized)

    success, unknown = len(successful_keys), len(uncertain_keys)
    slots = max(0, target - success - unknown - len(unclassified_confirmed))
    if research_progress is not None:
        research_progress["remaining_submission_slots"] = slots
    room = max(0, maximum - len(attempted)) if company_limit_enabled else None
    company_limit_reached = company_limit_enabled and len(attempted) >= maximum
    final_shortfall = company_limit_reached and ready_queue_exhausted and success < target
    stop_reason = ("target_reached" if success >= target else
                   "unclassified_submissions_occupy_remaining_slots" if not slots and unclassified_confirmed else
                   "uncertain_submissions_occupy_remaining_slots" if not slots else
                   "company_limit_reached" if final_shortfall else None)
    return {
        "schema_version": 1, "date": selected.isoformat(), "timezone": str(report_timezone),
        "read_only": True,
        "target_window": "active_research_campaign" if campaign else "daily",
        "daily_all_submissions": daily_submissions,
        "research_campaign": research_progress,
        "scope_note": "Local record/evidence-file counters only; not remote confirmation, internship eligibility, or permission to submit.",
        "company_check_status": "recorded" if daily_present else "not_started",
        "confirmed_unique_roles": success, "uncertain_unique_roles": unknown,
        "confirmed_role_keys": successful_keys, "uncertain_role_keys": uncertain_keys,
        "distinct_companies_attempted": len(attempted),
        "distinct_companies_completed": len(completed),
        "distinct_companies_access_failed": len(failed),
        "distinct_companies_unresolved_access_failed": len(failed - completed),
        "target_confirmed_unique_roles": target, "max_unique_companies": maximum,
        "company_limit_enabled": company_limit_enabled,
        "remaining_confirmed_roles": max(0, target - success),
        "remaining_submission_slots": slots, "remaining_unique_companies": room,
        "can_expand_new_company": bool(slots and (not company_limit_enabled or room)),
        "can_add_submission": bool(slots and not final_shortfall),
        "submission_permission_scope": "Budget only: only eligible actionable roles at already checked companies; no role eligibility or application authorization is granted.",
        "company_limit_reached": company_limit_reached,
        "ready_queue_exhausted": ready_queue_exhausted,
        "requires_queue_finalization": bool(company_limit_reached and slots and not ready_queue_exhausted),
        "stop_reason": stop_reason,
        "notify_shortfall": final_shortfall,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", nargs="?", type=Path, help="Career application workspace root (legacy positional form)")
    parser.add_argument("--workspace", dest="workspace_option", type=Path, help="Career application workspace root")
    parser.add_argument("--date", help="Configured-timezone calendar date YYYY-MM-DD; default today")
    args = parser.parse_args(argv)
    workspace = args.workspace_option or args.workspace
    if workspace is None:
        parser.error("a workspace is required; use --workspace PATH")
    if args.workspace_option is not None and args.workspace is not None and args.workspace_option.resolve() != args.workspace.resolve():
        parser.error("positional workspace and --workspace disagree")
    try:
        result = calculate_progress(workspace, args.date)
    except ProgressError as exc:
        print(f"daily_progress: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
