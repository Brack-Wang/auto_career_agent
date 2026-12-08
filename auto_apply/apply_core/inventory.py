"""Read the existing job/profile files without changing candidate or board data."""
import collections
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit


SENSITIVITY_PRIORITY = {
    "hold_sensitive_review": 1,
    "hold_export_review": 2,
    "blocked_military_government": 3,
}


def resolve_sensitivity_statuses(statuses):
    """Combine semantic classifications; no keyword or eligibility inference."""
    if not isinstance(statuses, (list, tuple)) or not statuses:
        raise ValueError("Sensitivity statuses must be a nonempty list")
    for status in statuses:
        if not isinstance(status, str) or status not in SENSITIVITY_PRIORITY:
            raise ValueError("Unknown sensitivity status: " + repr(status))
    return max(statuses, key=SENSITIVITY_PRIORITY.__getitem__)


def sensitivity_reviews(document):
    """Validate the final, one-record-per-job review list before planning."""
    if (not isinstance(document, dict) or
            type(document.get("schema_version")) is not int or
            document["schema_version"] != 1 or
            not isinstance(document.get("records"), list)):
        raise ValueError("Invalid sensitivity review schema")
    reviews = {}
    for review in document["records"]:
        if not isinstance(review, dict):
            raise ValueError("Sensitivity review must be an object")
        job_id = review.get("job_id")
        if (not isinstance(job_id, str) or not job_id.strip() or
                job_id != job_id.strip() or job_id in reviews):
            raise ValueError("Invalid or duplicate sensitivity job_id: " + repr(job_id))
        resolve_sensitivity_statuses([review.get("sensitivity_status")])
        reviews[job_id] = review
    return reviews


def export_review_overrides(document):
    """Read explicit employer-scoped user exceptions, never general approval."""
    if (not isinstance(document, dict) or type(document.get("schema_version")) is not int or
            document["schema_version"] != 1 or not isinstance(document.get("records"), list)):
        raise ValueError("Invalid export review override schema")
    overrides = {}
    for record in document["records"]:
        if not isinstance(record, dict):
            raise ValueError("Export override must be an object")
        company = record.get("company")
        if (not isinstance(company, str) or not company.strip() or company != company.strip() or
                company.casefold() in overrides or record.get("scope") != "export_review_only" or
                record.get("user_approved") is not True or
                not isinstance(record.get("source_id"), str) or not record["source_id"].strip() or
                not isinstance(record.get("confirmed_at"), str) or not record["confirmed_at"].strip()):
            raise ValueError("Invalid or duplicate export review override: " + repr(company))
        overrides[company.casefold()] = record
    return overrides


def partition_sensitivity_reviews(document, overrides):
    """Re-evaluate archived releases; any non-export classification still vetoes."""
    approved_records = document.get("approved_export_reviews", []) if isinstance(document, dict) else []
    if not isinstance(approved_records, list):
        raise ValueError("Approved export reviews must be a list")
    active_records = list(sensitivity_reviews(document).values())
    combined = sensitivity_reviews({"schema_version": 1, "records": active_records + approved_records})
    active, approved = {}, {}
    for job_id, original in combined.items():
        review = dict(original)
        previous_override = review.pop("export_review_override", None)
        company = review.get("company")
        override = overrides.get(company.casefold()) if isinstance(company, str) else None
        categories = review.get("categories")
        statuses = review.get("review_statuses")
        export_only = (review["sensitivity_status"] == "hold_export_review" and
                       isinstance(categories, list) and categories and
                       all(category == "export_control" for category in categories) and
                       isinstance(statuses, list) and statuses and
                       all(status == "hold_export_review" for status in statuses))
        if override and export_only:
            review["export_review_override"] = dict(override)
            approved[job_id] = review
        else:
            if previous_override:
                review["previous_export_review_override"] = previous_override
            active[job_id] = review
    return active, approved


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def host_hint(url):
    """A routing hint only. A company's public job page may redirect to another ATS."""
    host = (urlsplit(url).hostname or "").lower()
    for token, name in [("myworkdayjobs.com", "Workday"), ("greenhouse.io", "Greenhouse"),
                        ("ashbyhq.com", "Ashby"), ("lever.co", "Lever"),
                        ("icims.com", "iCIMS"), ("oraclecloud.com", "Oracle")]:
        if host == token or host.endswith("." + token):
            return name
    if host == "google.com" or host.endswith(".google.com"):
        return "Google Careers"
    if host == "nvidia.com" or host.endswith((".nvidia.com", ".eightfold.ai")):
        return "Public listing; inspect actual application destination"
    return "Inspect actual application form"


def build_inventory(workspace):
    workspace = Path(workspace).resolve()
    sources = ["profile/applicant.json", "profile/answers.json", "profile/review.json",
               "profile/sources.json", "resume/CV.pdf",
               "resume/CV.tex", "job_list/confirmed_jobs.json",
               "job_list/decisions.json"]
    profile = read_json(workspace / sources[0])
    answers = read_json(workspace / sources[1])["answers"]
    jobs = read_json(workspace / "job_list/confirmed_jobs.json")
    decisions = read_json(workspace / "job_list/decisions.json").get("decisions", {})
    domain_path = "job_list/domain_exclusions.json"
    domain_reviews = {}
    if (workspace / domain_path).exists():
        sources.append(domain_path)
        for review in read_json(workspace / domain_path)["records"]:
            job_id = review["job_id"]
            if job_id in domain_reviews or review["status"] not in {
                    "excluded", "needs_team_review", "not_excluded"}:
                raise ValueError("Invalid or duplicate domain review: " + repr(job_id))
            domain_reviews[job_id] = review
    sensitivity_path = "job_list/sensitive_jobs.json"
    sensitive_reviews = {}
    approved_export_reviews = {}
    if (workspace / sensitivity_path).exists():
        sources.append(sensitivity_path)
        sensitivity_document = read_json(workspace / sensitivity_path)
        sensitivity_reviews(sensitivity_document)
        override_path = "job_list/sensitivity_overrides.json"
        overrides = {}
        if (workspace / override_path).exists():
            sources.append(override_path)
            overrides = export_review_overrides(read_json(workspace / override_path))
        elif (sensitivity_document.get("approved_export_reviews") or
              profile.get("preferences", {}).get("sensitive_role_policy", {}).get("export_only_override_registry")):
            raise ValueError("Required export review override file is missing: " + override_path)
        sensitive_reviews, approved_export_reviews = partition_sensitivity_reviews(sensitivity_document, overrides)
    elif profile.get("preferences", {}).get("sensitive_role_policy", {}).get("require_sensitive_registry"):
        raise ValueError("Required sensitivity review list is missing: " + sensitivity_path)
    config_file = workspace / "auto_apply/config/job_search.json"
    config = read_json(config_file) if config_file.exists() else {}
    target_seasons = config.get("target", {}).get("seasons", [])
    if config_file.exists():
        sources.append("auto_apply/config/job_search.json")
    rows, keys = [], set()
    for job in jobs:
        req = str(job.get("req_id") or job.get("requisition_id") or "")
        key = (job["company"].casefold().strip(), req.casefold().strip())
        if not req or key in keys:
            raise ValueError("Missing or duplicated employer/requisition: " + repr(key))
        keys.add(key)
        decision = decisions.get(job["id"], {}).get("state", "unreviewed")
        domain_review = domain_reviews.get(job["id"])
        domain_status = domain_review["status"] if domain_review else None
        sensitivity_review = sensitive_reviews.get(job["id"])
        sensitivity_status = sensitivity_review["sensitivity_status"] if sensitivity_review else None
        approved_export_review = approved_export_reviews.get(job["id"])
        if (approved_export_review and
                approved_export_review["company"].casefold() != job["company"].casefold().strip()):
            raise ValueError("Approved export review employer does not match canonical job: " + job["id"])
        conditions = []
        if sensitivity_review:
            conditions.append("sensitivity_review")
        if approved_export_review:
            conditions.append("employer_export_eligibility_review")
        if domain_status == "needs_team_review":
            conditions.append("candidate_domain_team_review")
        if job.get("requires_early_graduation"):
            early_month = profile.get("academic_summary", {}).get("graduation_flexibility", {}).get("exact_alternative_month")
            conditions.append("confirmed_early_graduation_variant_consistency_review" if early_month
                              else "exact_early_graduation_month_if_required")
        if job.get("requires_cpt_confirmation"):
            conditions.append("employer_CPT_wording_review")
        limit = job.get("application_limits") or job.get("application_limit")
        if limit:
            conditions.append("company_limit_and_external_history_review")
        if target_seasons and job.get("season_type") not in target_seasons:
            conditions.append("target_dates_review")
        manual = bool(job.get("manual_submission_required")) or job["company"].casefold() in {str(c).casefold() for c in config.get("save_only_companies", [])}
        excluded = job["company"].casefold() in {str(c).casefold() for c in config.get("excluded_companies", profile.get("preferences", {}).get("excluded_companies", []))}
        # Board preferences are never rewritten by this planner.
        base_status = ("excluded" if decision in {"reject", "skip", "rejected"} or excluded or domain_status == "excluded" else
                  "domain_team_review_required" if domain_status == "needs_team_review" else
                  "applicant_direct_submission" if manual else
                  "conditional_review" if any(c != "sensitivity_review" for c in conditions) else "inspect_form")
        # Semantic sensitivity holds take precedence even over a prior keep.
        # Preserve other vetoes below; removing a sensitive record cannot erase them.
        status = ("sensitive_blocked" if sensitivity_status == "blocked_military_government" else
                  "sensitive_review_required" if sensitivity_status else base_status)
        rows.append({
            "id": job["id"], "company": job["company"], "req_id": req,
            "title": job["title"], "url": job.get("application_url") or job["url"],
            "column": job.get("column"), "fit": job.get("fit"),
            "research_type": job.get("research_type"), "choice": decision,
            "planning_status": status, "conditions": conditions,
            "base_planning_status": base_status,
            "domain_review": domain_review,
            "sensitivity_review": sensitivity_review,
            "approved_export_review": approved_export_review,
            "limits_verbatim": limit, "automation_restriction": job.get("automation_restriction"),
            "last_job_check": job.get("checked_at"), "form_verified": False,
            "live_eligibility_recheck_required": True, "submission_ready": False,
            "ats_hint": host_hint(job.get("application_url") or job["url"]),
            "local_posting": str(workspace / "job_list" / job["local_html"]) if job.get("local_html") else None,
        })
    priority = {str(c).casefold(): i for i, c in enumerate(config.get("priority_companies", []))}
    rows.sort(key=lambda r: (r["planning_status"] == "excluded",
                            priority.get(r["company"].casefold(), len(priority)), r["choice"] != "keep",
                            r["research_type"] == "engineering", r["fit"] != "high",
                            r["company"], r["req_id"]))
    return {
        "schema_version": 1, "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "offline_design", "candidate_id": profile["candidate_id"],
        "scope_note": "Inventory is not current opening verification, ATS detection, or permission to submit.",
        "summary": {"jobs": len(rows), "companies": len({r["company"] for r in rows}),
                    "columns": dict(collections.Counter(r["column"] for r in rows)),
                    "planning_status": dict(collections.Counter(r["planning_status"] for r in rows)),
                    "answer_status": dict(collections.Counter(a["status"] for a in answers)),
                    "early_graduation_flags": sum(bool(j.get("requires_early_graduation")) for j in jobs),
                    "explicit_cpt_flags": sum(bool(j.get("requires_cpt_confirmation")) for j in jobs),
                    "actual_forms_inspected_this_package": 0, "applications_submitted": 0},
        "source_sha256": {p: digest(workspace / p) for p in sources if (workspace / p).is_file()},
        "missing_source_files": [p for p in sources if not (workspace / p).is_file()], "jobs": rows,
    }
