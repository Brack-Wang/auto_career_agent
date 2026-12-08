"""Freeze per-job CV inputs and validate independent review bindings.

No model calls, keyword generation, browser actions or probability estimates.
Semantic truth and rendered layout still require the independent reviewer.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path

CHECKS = ("factual_fidelity", "critical_content", "role_identity", "constants",
          "extractability", "layout")
PROFESSIONAL_KEYS = ("identity", "education", "experience", "skills", "links")
REQUIRED_CV_PAGES = 2


def required_cv_pages(workspace):
    config_path = Path(workspace) / "auto_apply/config/cv_modes.json"
    count = read(config_path).get("required_pdf_pages", REQUIRED_CV_PAGES) if config_path.exists() else REQUIRED_CV_PAGES
    if count is None:
        return pdf_page_count(Path(workspace) / "resume/CV.pdf")
    if type(count) is not int or count < 1:
        raise ValueError("required_pdf_pages must be null (preserve master length) or a positive integer")
    return count


def pdf_page_count(path):
    """Read the real PDF page tree with Poppler; never trust writer metadata."""
    executable = shutil.which("pdfinfo")
    if not executable:
        raise ValueError("PDF page count unavailable: install or expose Poppler pdfinfo before review")
    task_pdf_env = dict(os.environ, LC_ALL="C")
    try:
        result = subprocess.run([executable, str(Path(path).resolve())],
                                capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=15, env=task_pdf_env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Could not inspect actual PDF page count") from exc
    match = re.search(r"^Pages:\s*(\d+)\s*$", result.stdout, re.MULTILINE)
    if result.returncode != 0 or not match or int(match.group(1)) < 1:
        raise ValueError("Actual PDF is unreadable or has no valid page count")
    return int(match.group(1))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def private_write(path, value, *, frozen=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    content = value if isinstance(value, bytes) else (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(content)
    if frozen:
        path.chmod(0o400)


def professional_facts(workspace):
    profile = read(workspace / "profile/applicant.json")
    return {"schema_version": 1,
            "applicant": {key: profile[key] for key in PROFESSIONAL_KEYS if key in profile},
            "research": read(workspace / "profile/research.json"),
            "scope": "Professional evidence only; interests are not demonstrated experience. LaTeX comments are not approved active CV claims."}


def professional_sources(workspace):
    """Resolve referenced provenance without copying mixed private statements."""
    ids = set()

    def visit(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "source_ids":
                    ids.update(child)
                else:
                    visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(professional_facts(workspace))
    registry = read(workspace / "profile/sources.json") if ids else {"sources": []}
    records = [s for s in registry["sources"] if s.get("id") in ids]
    if len(records) != len(ids) or len({s["id"] for s in records}) != len(ids):
        raise ValueError("Professional source references are missing or duplicated")
    # Free-text descriptions/quotes and 'facts' may mix GPA with visa or demographic
    # answers. Expose provenance metadata only, not entire conversation records.
    keys = {"id", "kind", "date", "recorded_at", "confirmed_at", "retrieved_on",
            "reviewed_at", "updated_at", "status", "path", "rendered_pdf", "url",
            "sha256", "historical_snapshot_path"}
    return {"schema_version": 1, "sources": [
        {k: v for k, v in s.items() if k in keys} for s in records],
        "scope": "Referenced professional-source metadata only. Claims are in professional_facts.json; mixed conversation text is omitted. If direct source text is necessary, request a minimal professional excerpt from the orchestrator, not the entire private registry."}


def prepare_variant(workspace, job_id, jd_text):
    workspace = Path(workspace).resolve()
    if not re.fullmatch(r"RI-[a-f0-9]{12}", job_id):
        raise ValueError("Invalid canonical job ID")
    matches = [job for job in read(workspace / "job_list/confirmed_jobs.json") if job["id"] == job_id]
    if len(matches) != 1:
        raise ValueError("CV preparation requires exactly one canonical main-list job")
    job = matches[0]
    jd_path = Path(jd_text).resolve()
    if not jd_path.is_relative_to(workspace / "job_list") or not jd_path.is_file():
        raise ValueError("Use the specific locally captured official JD inside job_list")
    referenced = job.get("evidence_files", []) + job.get("audit", {}).get("evidence_files", [])
    linked_paths = set()
    for reference in referenced:
        path = Path(reference)
        linked_paths.add((path if path.is_absolute() else workspace / path).resolve())
        if not path.is_absolute():
            linked_paths.add((workspace / "job_list" / path).resolve())
    if jd_path not in linked_paths:
        raise ValueError("JD file is not referenced by this canonical job; verify and record its provenance first")
    jd_bytes = jd_path.read_bytes()
    if len(jd_bytes.strip()) < 100:
        raise ValueError("JD evidence is empty or insufficient")
    jd_bytes.decode("utf-8")
    source_packet = professional_sources(workspace)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    variant = workspace / "auto_apply/cv_variants" / job_id / stamp
    variant.mkdir(parents=True, mode=0o700)
    variant.parent.chmod(0o700)
    variant.parent.parent.chmod(0o700)
    inputs = {}
    for extension, key in (("tex", "original_tex"), ("pdf", "original_pdf")):
        source = workspace / "resume" / ("CV." + extension)
        target = variant / "original" / source.name
        private_write(target, source.read_bytes(), frozen=True)
        inputs[key] = {"path": str(target.relative_to(variant)), "sha256": digest(target),
                       "source": str(source.relative_to(workspace))}
    private_write(variant / "tailored/CV.tex", (variant / inputs["original_tex"]["path"]).read_bytes())
    private_write(variant / "evidence/job.json", job, frozen=True)
    private_write(variant / "evidence/job-description.txt", jd_bytes, frozen=True)
    private_write(variant / "evidence/professional_facts.json", professional_facts(workspace), frozen=True)
    private_write(variant / "evidence/sources.json", source_packet, frozen=True)
    facts_manifest = {
        "schema_version": 1,
        "files": [{"path": "evidence/" + name, "sha256": digest(variant / "evidence" / name)}
                  for name in ("professional_facts.json", "job-description.txt", "sources.json")],
        "source_registry": "evidence/sources.json",
        "jd_source": str(jd_path.relative_to(workspace)),
        "jd_link": job["url"],
        "jd_note": "Operator must check that the captured full JD belongs to this exact requisition. Local preparation does not reverify opening/season/eligibility.",
    }
    private_write(variant / "evidence/facts_manifest.json", facts_manifest, frozen=True)
    for key, name in (("job", "job.json"), ("facts_manifest", "facts_manifest.json")):
        target = variant / "evidence" / name
        inputs[key] = {"path": str(target.relative_to(variant)), "sha256": digest(target)}
    manifest = {
        "schema_version": 1, "job_id": job_id, "company": job["company"],
        "title": job["title"], "url": job["url"], "workspace": str(workspace),
        "created_at": datetime.now(timezone.utc).isoformat(), "inputs": inputs,
        "output_paths": {"tailored_tex": "tailored/CV.tex", "tailored_pdf": "tailored/CV.pdf"},
        "constraints": {"required_pdf_pages": required_cv_pages(workspace)},
        "stage": "prepared_for_tailoring", "submission_ready": False,
        "note": "Writer makes tailoring.json. A distinct fresh-context reviewer inspects original/actual candidate PDFs and writes review.json. Both are required; no preparation or local review grants application permission.",
    }
    private_write(variant / "manifest.json", manifest, frozen=True)
    return variant


def local_path(variant, relative):
    path = (variant / relative).resolve()
    if not path.is_relative_to(variant) or not path.is_file():
        raise ValueError("Missing or escaping variant artifact: " + str(relative))
    return path


def validate_review(variant, *, workspace=None):
    variant = Path(variant).resolve()
    errors = []
    page_validation = {"required_pages": REQUIRED_CV_PAGES, "actual_pages": None, "tool": "pdfinfo"}
    try:
        manifest = read(variant / "manifest.json")
        workspace = Path(workspace or manifest["workspace"]).resolve()
        if manifest.get("schema_version") != 1:
            raise ValueError("Invalid manifest schema")
        expected = {}
        for key in ("original_tex", "original_pdf", "job", "facts_manifest"):
            item = manifest["inputs"][key]
            actual = digest(local_path(variant, item["path"]))
            if actual != item["sha256"]:
                errors.append("Frozen input changed: " + key)
            expected[key] = actual
            if key.startswith("original_") and digest(workspace / item["source"]) != item["sha256"]:
                errors.append("Master CV changed after snapshot: " + key)
        facts_manifest = read(local_path(variant, manifest["inputs"]["facts_manifest"]["path"]))
        for entry in facts_manifest["files"]:
            if digest(local_path(variant, entry["path"])) != entry["sha256"]:
                errors.append("Frozen evidence changed: " + entry["path"])
        jd_source = (workspace / facts_manifest["jd_source"]).resolve()
        if (not jd_source.is_relative_to(workspace / "job_list") or
                digest(jd_source) != digest(variant / "evidence/job-description.txt")):
            errors.append("Stored job description changed after snapshot")
        if read(variant / "evidence/professional_facts.json") != professional_facts(workspace):
            errors.append("Current professional facts differ from frozen snapshot")
        if facts_manifest.get("source_registry"):
            if read(local_path(variant, facts_manifest["source_registry"])) != professional_sources(workspace):
                errors.append("Professional source metadata changed after snapshot")
        current_jobs = [j for j in read(workspace / "job_list/confirmed_jobs.json") if j["id"] == manifest["job_id"]]
        if len(current_jobs) != 1 or current_jobs[0] != read(variant / "evidence/job.json"):
            errors.append("Canonical job changed or left the main list after snapshot")
        for key, relative in manifest["output_paths"].items():
            expected[key] = digest(local_path(variant, relative))
        # Bind the configured page count to the frozen review inputs.
        required_pages = required_cv_pages(workspace)
        page_validation["required_pages"] = required_pages
        if manifest.get("constraints", {}).get("required_pdf_pages") != required_pages:
            errors.append("CV page requirement changed after preparation")
        final_pdf = local_path(variant, manifest["output_paths"]["tailored_pdf"])
        page_validation["actual_pages"] = pdf_page_count(final_pdf)
        if page_validation["actual_pages"] != required_pages:
            errors.append(f"Final CV must contain exactly {required_pages} pages; found {page_validation['actual_pages']}")
        plan = read(variant / "tailoring.json")
        review = read(variant / "review.json")
        expected["tailoring"] = digest(variant / "tailoring.json")
        for label, document in (("tailoring", plan), ("review", review)):
            if document.get("schema_version") != 1 or document.get("job_id") != manifest["job_id"]:
                errors.append(label + " belongs to another job or schema")
        plan_input_keys = {"original_tex_sha256": "original_tex", "original_pdf_sha256": "original_pdf",
                           "job_sha256": "job", "facts_manifest_sha256": "facts_manifest"}
        for key, expected_key in plan_input_keys.items():
            if plan.get("inputs", {}).get(key) != expected[expected_key]:
                errors.append("Tailoring input mismatch: " + key)
        if review.get("input_hashes") != expected:
            errors.append("Review does not bind every current input and candidate output")
        reviewer = review.get("reviewer", {})
        writer = plan.get("writer_agent_id")
        if (not isinstance(writer, str) or not writer.strip() or
                not isinstance(reviewer.get("agent_id"), str) or not reviewer["agent_id"].strip() or
                reviewer["agent_id"] == writer or reviewer.get("context") != "fresh" or
                reviewer.get("independent") is not True):
            errors.append("Distinct fresh-context reviewer attribution required")
        if review.get("verdict") != "pass":
            errors.append("Independent semantic review has not passed")
        for check in CHECKS:
            if review.get("checks", {}).get(check) is not True:
                errors.append("Review check incomplete: " + check)
        if not isinstance(plan.get("requirements"), list) or not plan["requirements"]:
            errors.append("Missing job requirement evidence map")
        else:
            requirement_ids = [item.get("id") for item in plan["requirements"] if isinstance(item, dict)]
            if (len(requirement_ids) != len(plan["requirements"]) or
                    any(not isinstance(item, str) or not item.strip() for item in requirement_ids) or
                    len(requirement_ids) != len(set(requirement_ids))):
                errors.append("Requirement IDs must be nonempty and unique")
            else:
                coverage = review.get("requirement_coverage")
                coverage_ids = (list(coverage) if isinstance(coverage, dict) else
                                [item.get("id") for item in coverage if isinstance(item, dict)]
                                if isinstance(coverage, list) else [])
                if (len(coverage_ids) != len(requirement_ids) or
                        any(not isinstance(item, str) for item in coverage_ids) or
                        set(coverage_ids) != set(requirement_ids)):
                    errors.append("Review must assess every requirement ID exactly once")
                assessments = list(coverage.values()) if isinstance(coverage, dict) else coverage
                if (not isinstance(assessments, list) or any(
                        not isinstance(item, dict) or item.get("coverage") not in {"direct", "transferable", "unsupported"}
                        or not isinstance(item.get("assessment"), str) or not item["assessment"].strip()
                        for item in assessments)):
                    errors.append("Each requirement needs an evidence coverage classification and assessment")
        if not isinstance(plan.get("changes"), list):
            errors.append("Missing tailoring change log (empty list allowed for justified reuse)")
        if any(f.get("severity") in {"blocking", "correction"} for f in review.get("findings", [])):
            errors.append("Review contains unresolved blocking or correction findings")
        if not review.get("reviewed_at") or not review.get("requirement_coverage"):
            errors.append("Missing review time or requirement coverage assessment")
    except (KeyError, ValueError, TypeError, OSError) as exc:
        errors.append(str(exc))
    return {"review_binding_valid": not errors, "errors": errors, "pdf_validation": page_validation,
            "scope": "Mechanical completeness and digest check only; cannot prove reviewer independence, semantic truth, or employer ATS outcome.",
            "submission_ready": False}
