"""Resume intake, explicit confirmation and phase-specific missing questions.

Extraction never invents structured facts or grants website permissions.
The host agent performs semantic parsing, dialogue and live website work.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import zipfile
import xml.etree.ElementTree as ET

from .workspace import TEMPLATES, digest, init, no_symlinks, read, sha, write

PROFILE_KEYS = {"identity", "contact", "links", "education", "academic_summary",
                "work_authorization", "availability", "experience", "skills"}
SEARCH_KEYS = {"target", "excluded_companies", "save_only_companies", "priority_companies",
               "excluded_role_domains", "primary_channels", "secondary_channels", "cv_mode"}
SECRET_KEYS = {"password", "passwd", "api_key", "access_token", "refresh_token", "cookie", "otp", "ssn"}


def now():
    return datetime.now(timezone.utc).isoformat()


def reject_secrets(value):
    if isinstance(value, dict):
        if any(str(k).lower() in SECRET_KEYS for k in value):
            raise ValueError("Credentials and secret identifiers do not belong in profile files")
        for v in value.values():
            reject_secrets(v)
    elif isinstance(value, list):
        for v in value:
            reject_secrets(v)


def extract_resume(source):
    source = Path(source).resolve()
    if source.stat().st_size > 20 * 1024 * 1024:
        raise ValueError("Resume exceeds 20 MiB; supply a smaller document")
    raw = source.read_bytes()
    suffix = source.suffix.lower()
    if suffix not in {".pdf", ".docx", ".txt", ".md"}:
        raise ValueError("Supported resume formats: PDF, DOCX, TXT, MD")
    if suffix in {".txt", ".md"}:
        return raw, suffix, raw.decode("utf-8"), "text"
    if suffix == ".docx":
        with zipfile.ZipFile(source) as z:
            items = [i for i in z.infolist() if re.fullmatch(r"word/(document|header\d*|footer\d*)\.xml", i.filename)]
            if sum(i.file_size for i in items) > 10 * 1024 * 1024:
                raise ValueError("DOCX text is too large")
            chunks = []
            for i in items:
                tree = ET.fromstring(z.read(i))
                ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
                chunks.extend("".join(p.itertext()) for p in tree.findall(".//w:p", ns))
        return raw, suffix, "\n".join(chunks), "docx-xml"
    if not raw.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF header")
    if shutil.which("pdftotext"):
        result = subprocess.run(["pdftotext", "-layout", str(source), "-"], capture_output=True, timeout=30)
        if result.returncode == 0:
            text = result.stdout.decode("utf-8", errors="replace")
            return raw, suffix, text, "pdftotext" if text.strip() else "needs_agent_extraction"
    return raw, suffix, "", "needs_agent_extraction"


def import_resume(root, source):
    root = init(root)
    try:
        raw, suffix, text, method = extract_resume(source)
    except (UnicodeError, ET.ParseError, zipfile.BadZipFile, subprocess.TimeoutExpired) as exc:
        raise ValueError("Resume could not be read locally; let the host agent inspect the attachment") from exc
    resume_id = sha(raw)
    document = "documents/resume-" + resume_id + suffix
    write(root / document, raw)
    write(root / "intake/resume-text.txt", text.encode())
    record = {"sha256": resume_id, "document": document, "format": suffix,
              "extraction": method, "imported_at": now(), "text_sha256": sha(text.encode())}
    # The newest intake is a proposal; confirmed CV and applicant remain unchanged.
    write(root / "intake/resume.json", record)
    return {"resume_sha256": resume_id, "extraction": method,
            "next": "Read private intake text, propose facts, and review them with the user"}


def merge_checked(base, patch, path=""):
    if not isinstance(patch, dict):
        raise ValueError("Expected an object at " + path)
    result = dict(base)
    for key, value in patch.items():
        if key not in base or key == "source_ids":
            raise ValueError("Unknown or managed field: " + path + key)
        old = base[key]
        if path == "" and key == "skills":
            if not isinstance(value, dict):
                raise ValueError("Expected an object at skills")
            # Skill categories are user-defined, including after the first import.
            # Merge categories; an explicit list replaces that category's values.
            result[key] = {**old, **value}
        elif isinstance(old, dict) and old:
            result[key] = merge_checked(old, value, path + key + ".")
        elif isinstance(old, list):
            if not isinstance(value, list):
                raise ValueError("Expected a list at " + path + key)
            result[key] = value
        elif isinstance(old, dict):
            if not isinstance(value, dict):
                raise ValueError("Expected an object at " + path + key)
            result[key] = value
        else:
            if value is not None and not isinstance(value, (str, int, float, bool)):
                raise ValueError("Expected a scalar at " + path + key)
            result[key] = value
    return result


def snapshot(root):
    return {"applicant": read(root / "profile/applicant.json"),
            "research": read(root / "profile/research.json"),
            "search": read(root / "auto_apply/config/job_search.json")}


def validate_values(data):
    app = data["applicant"]
    for group in ("identity", "contact", "links", "academic_summary", "availability", "work_authorization"):
        for key, value in app[group].items():
            if key == "source_ids" or value is None:
                continue
            if key == "future_sponsorship_required":
                if type(value) is not bool:
                    raise ValueError("Sponsorship answer must be true, false or null")
            elif key in {"hours_per_week", "gpa"}:
                if type(value) not in (str, int, float):
                    raise ValueError("Invalid numeric profile value")
            elif not isinstance(value, str):
                raise ValueError("Profile text fields must be strings or null")
    email = app["contact"].get("email")
    if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("Contact email has an invalid format")
    for key in ("education", "experience"):
        if not all(isinstance(v, dict) for v in app[key]):
            raise ValueError("Education and experience entries must be objects")
    search = data["search"]
    for values in [search[k] for k in SEARCH_KEYS if isinstance(search[k], list)] + [
            search["target"][k] for k in ("countries", "locations", "role_families", "research_interests", "seasons")]:
        if not all(isinstance(v, str) and v.strip() for v in values):
            raise ValueError("Search preference lists must contain nonempty strings")
    year = search["target"]["year"]
    if year is not None and (type(year) is not int or year < 1900 or year > 2200):
        raise ValueError("Target year must be an integer year or null")


def propose(root, proposal_file):
    root = init(root)
    patch = read(proposal_file)
    reject_secrets(patch)
    if not isinstance(patch, dict) or set(patch) - {"applicant", "research", "search", "source_notes"}:
        raise ValueError("Proposal supports applicant, research, search, source_notes only")
    base = snapshot(root)
    proposed = json.loads(json.dumps(base))
    app_patch = patch.get("applicant", {})
    if not isinstance(app_patch, dict) or set(app_patch) - PROFILE_KEYS:
        raise ValueError("Profile proposal contains non-profile or managed fields")
    proposed["applicant"] = merge_checked(base["applicant"], app_patch)
    if "research" in patch:
        if not isinstance(patch["research"], dict) or set(patch["research"]) - {"publications", "projects", "research_interests"}:
            raise ValueError("Unsupported research profile field")
        proposed["research"] = merge_checked(base["research"], patch["research"])
    search_patch = patch.get("search", {})
    if not isinstance(search_patch, dict) or set(search_patch) - SEARCH_KEYS:
        raise ValueError("Search proposal cannot change permissions, schedules or quotas")
    proposed["search"] = merge_checked(base["search"], search_patch)
    if proposed["search"]["cv_mode"] not in {"original", "selective", "tailored"}:
        raise ValueError("Invalid CV mode")
    validate_values(proposed)
    intake = read(root / "intake/resume.json") if (root / "intake/resume.json").exists() else None
    draft = {"schema_version": 1, "base_sha256": digest(base), "data": proposed,
             "patch": patch, "resume": intake, "created_at": now()}
    draft_hash = digest(draft)
    write(root / "intake/draft.json", draft)
    return {"draft_sha256": draft_hash, "status": "awaiting_user_confirmation",
            "review": "intake/draft.json", "confirmed_data_changed": False}


def refresh_views(root):
    app = read(root / "profile/applicant.json")
    bank = read(root / "profile/answers.json")
    for answer in bank["answers"]:
        pointer = answer["source_refs"][0].split("#", 1)[1]
        value = app
        for part in pointer.strip("/").split("/"):
            value = value.get(part) if isinstance(value, dict) else None
        answer["answer"] = value
        answer["status"] = "ready_when_question_matches" if value not in (None, "") else "unprovided"
    write(root / "profile/answers.json", bank)
    view = ("# Private career profile\n\nGenerated from confirmed JSON. Edit through a proposal; this view is overwritten.\n\n"
            "```json\n" + json.dumps(snapshot(root), ensure_ascii=False, indent=2) + "\n```\n")
    write(root / "PROFILE.md", view.encode())


def confirm(root, draft_hash, evidence_file, activate_resume=False):
    root = init(root)
    draft = read(root / "intake/draft.json")
    if digest(draft) != draft_hash:
        raise ValueError("Draft changed; review the current draft before confirming")
    if digest(snapshot(root)) != draft["base_sha256"]:
        raise ValueError("Confirmed profile/config changed; create a fresh proposal")
    evidence = read(evidence_file)
    reject_secrets(evidence)
    if not isinstance(evidence, dict) or not all(isinstance(evidence.get(k), str) and evidence[k].strip()
                                               for k in ["user_confirmation", "conversation_ref"]):
        raise ValueError("Evidence needs actual user_confirmation and conversation_ref strings")
    resume = draft.get("resume")
    raw = None
    if activate_resume:
        if not resume or resume["format"] != ".pdf":
            raise ValueError("An imported PDF is required to activate a submission CV")
        raw = no_symlinks(root / resume["document"]).read_bytes()
        if sha(raw) != resume["sha256"]:
            raise ValueError("Imported resume bytes changed")
    event_id = "confirmation-" + draft_hash
    # Persist the exact reviewed packet before changing active files; this also
    # provides a recoverable record if a process is interrupted between writes.
    write(root / ("profile/confirmations/" + event_id + ".json"),
          {"draft": draft, "evidence": evidence, "confirmed_at": now(), "activate_resume": activate_resume})
    app = draft["data"]["applicant"]
    search = draft["data"]["search"]
    app["preferences"]["countries_allowed"] = search["target"]["countries"]
    app["preferences"]["research_directions"] = search["target"]["research_interests"]
    app["preferences"]["excluded_companies"] = search["excluded_companies"]
    app["identity"]["source_ids"] = [event_id]
    for name, data in [("profile/applicant.json", app), ("profile/research.json", draft["data"]["research"]),
                       ("auto_apply/config/job_search.json", search)]:
        write(root / name, data)
    sources = read(root / "profile/sources.json")
    sources["sources"].append({"id": event_id, "kind": "user_confirmation", "confirmed_at": now()})
    write(root / "profile/sources.json", sources)
    cv_modes = read(root / "auto_apply/config/cv_modes.json")
    cv_modes["default_mode"] = search["cv_mode"]
    cv_modes["excluded_companies"] = search["excluded_companies"]
    write(root / "auto_apply/config/cv_modes.json", cv_modes)
    if raw is not None:
        write(root / "resume/CV.pdf", raw)
        write(root / "resume/active.json", {"sha256": sha(raw), "confirmation_id": event_id})
    refresh_views(root)
    return {"status": "confirmed", "active_resume_changed": raw is not None,
            "website_actions_performed": 0}


def questions(root, stage):
    root = init(root)
    app, search = read(root / "profile/applicant.json"), read(root / "auto_apply/config/job_search.json")
    missing = []
    for key, question in [("role_families", "Which types of roles are you looking for?"), ("countries", "Which countries or regions should the search cover?")]:
        if not search["target"].get(key):
            missing.append({"field": "search.target." + key, "question": question})
    optional = []
    if not any(v is not None for v in app["availability"].values()):
        optional.append({"field": "availability", "question": "Do you have availability dates or weekly-hour requirements? You can leave this open."})
    if not search["target"].get("locations"):
        optional.append({"field": "search.target.locations", "question": "Do you have city, remote-work or relocation preferences?"})
    if stage == "apply":
        for group, key, question in [("identity", "full_name", "What name should be used on applications?"),
                                     ("contact", "email", "Which email address should be used for applications?")]:
            if not app[group].get(key):
                missing.append({"field": "applicant." + group + "." + key, "question": question})
        active = read(root / "resume/active.json") if (root / "resume/active.json").exists() else {}
        pdf = root / "resume/CV.pdf"
        if not pdf.is_file() or active.get("sha256") != sha(pdf.read_bytes()):
            missing.append({"field": "resume", "question": "Please select and confirm the PDF resume to use for applications."})
    return {"stage": stage, "profile_ready_for_stage": not missing, "required_questions": missing,
            "optional_questions": optional, "permission": read(root / "permissions.json")["mode"],
            "note": "Readiness is local setup only. Each role still needs eligibility, history and live form checks. Ask job-specific facts only when needed."}


def authorize(root, evidence_file):
    root = init(root)
    event = read(evidence_file)
    reject_secrets(event)
    if (not isinstance(event, dict) or set(event) - {"mode", "scope", "user_instruction", "conversation_ref"}
            or event.get("mode") not in {"paused", "discover", "prepare", "apply"}
            or any(not isinstance(event.get(k), str) or not event[k].strip()
                   for k in ["scope", "user_instruction", "conversation_ref"])):
        raise ValueError("Provide mode, scope, actual user_instruction and conversation_ref")
    permissions = read(root / "permissions.json")
    mode = event["mode"]
    permissions.update({"mode": mode, "scope": event["scope"], "fill": mode in {"prepare", "apply"},
                        "upload": mode in {"prepare", "apply"}, "submit": mode == "apply", "outreach": False})
    permissions["history"].append({**event, "recorded_at": now()})
    write(root / "permissions.json", permissions)
    config = read(root / "auto_apply/config/job_search.json")
    config.update({"configuration_status": "configured", "default_mode": mode,
                   "discovery_paused": mode == "paused", "applications_paused": mode != "apply"})
    config["authorization"] = {k: permissions[k] for k in ["fill", "upload", "submit", "outreach"]}
    write(root / "auto_apply/config/job_search.json", config)
    return {"mode": mode, "scope_recorded": True, "website_actions_performed": 0}
