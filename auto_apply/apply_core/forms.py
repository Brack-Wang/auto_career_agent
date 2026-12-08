"""Conservative deterministic form routing and actual-readback checks.

This module consumes observations supplied by an authorized browser tool. It cannot
observe a browser, assert that supplied observations are truthful, or click submit.
GPT must inspect full question/help text and all conditional steps independently.
"""
import hashlib
import json
import re


# Only literal, low-ambiguity fields are auto-planned. No fuzzy visa/GPA matching.
RULES = {
    "first name": ("first_name", "/identity/first_name"),
    "last name": ("last_name", "/identity/last_name"),
    "full name": ("full_name", "/identity/full_name"),
    "preferred name": ("preferred_name", "/identity/preferred_name"),
    "email": ("email", "/contact/email"),
    "email address": ("email", "/contact/email"),
    "phone": ("phone", "/contact/phone_display"),
    "phone number": ("phone", "/contact/phone_display"),
    "postal code": ("postal_code", "/contact/postal_code"),
    "zip code": ("postal_code", "/contact/postal_code"),
}


def pointer(data, path):
    if not path.startswith("/"):
        raise ValueError("Expected JSON pointer")
    for part in path[1:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        data = data[int(part)] if isinstance(data, list) else data[part]
    return data


def canonical_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode()).hexdigest()


def normalized_label(label):
    return re.sub(r"\s+", " ", label).strip().rstrip(" *:").casefold()


def fingerprint(form):
    """Bind role, origin, account, question text, help, options and required flags."""
    fields = form["fields"]
    ids = [f["id"] for f in fields]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate field IDs")
    keys = ("id", "label", "help", "kind", "required", "options", "section", "conditional")
    return canonical_hash({
        "origin": form["origin"], "role_key": form["role_key"], "account": form["account"],
        "page": form.get("page"), "locale": form.get("locale"),
        "fields": [{k: field.get(k) for k in keys} for field in fields],
    })


def template_fingerprint(form):
    """Reusable shape, with account and requisition bound separately on every run."""
    generic = dict(form, account="TEMPLATE_ACCOUNT", role_key="TEMPLATE_ROLE")
    return fingerprint(generic)


def route_fields(form, profile, answer_bank):
    answers = {a["id"]: a for a in answer_bank["answers"]}
    plan = {"fingerprint": fingerprint(form), "role_key": form["role_key"],
            "account": form["account"], "actions": [], "can_submit": False}
    for field in form["fields"]:
        item = {"field_id": field["id"], "label": field["label"],
                "required": bool(field.get("required")), "route": "gpt_review"}
        rule = RULES.get(normalized_label(field["label"]))
        # Help or contextual section changes meaning; require semantic review first.
        if rule and not field.get("help") and not field.get("section") and field.get("kind") in {"text", "email", "tel"}:
            aid, path = rule
            answer = answers.get(aid, {})
            try:
                value = pointer(profile, path)
            except (KeyError, IndexError, TypeError, ValueError):
                value = None
            if (value is not None and answer.get("status") == "ready_when_question_matches"
                    and answer.get("answer") == value
                    and "applicant.json#" + path in answer.get("source_refs", [])):
                if not field.get("options") or value in field["options"]:
                    item.update(route="script_fill_plan", value=value, answer_id=aid,
                                source_ref="applicant.json#" + path)
                else:
                    item["reason"] = "value_not_in_observed_options"
            else:
                item["reason"] = "source_missing_or_answer_bank_conflict"
        elif field.get("kind") == "file":
            item.update(route="verified_document_selection", reason="check_exact_file_hash_and_site_acceptance")
        else:
            item["reason"] = "question_requires_semantic_review"
        plan["actions"].append(item)
    return plan


def validate_readback(expected_form, actual_form, intended_values, expected_upload, actual_upload):
    """Compare *observed* current form values; never equate a fill call to success.

    Values/attachments must come from a new browser observation. accepted=true is
    evidence the site accepted the selected file, not an assertion of server hash.
    Local CV hash and selection trace are separate from any displayed filename.
    """
    failures = []
    if fingerprint(expected_form) != fingerprint(actual_form):
        failures.append("form_changed_reinspect_all_fields")
    for field in actual_form["fields"]:
        value = field.get("value")
        if field.get("required") and (value is None or value == "" or value == []):
            failures.append("missing_required:" + field["id"])
        if (field.get("required") and field.get("kind") in {"checkbox", "consent"}
                and value is not True):
            failures.append("required_checkbox_not_checked:" + field["id"])
        if field["id"] in intended_values and value != intended_values[field["id"]]:
            failures.append("readback_mismatch:" + field["id"])
        if field.get("options") and value not in (None, "", []) and value not in field["options"]:
            failures.append("invalid_option:" + field["id"])
        if field.get("validation_error"):
            failures.append("site_validation_error:" + field["id"])
    if actual_form.get("validation_errors"):
        failures.append("site_validation_errors")
    if actual_form.get("all_steps_observed") is not True:
        failures.append("unobserved_form_steps")
    if expected_upload is not None:
        keys = ("filename", "local_sha256", "selection_evidence_id")
        if any(not isinstance(expected_upload.get(k), str) or not expected_upload[k].strip() for k in keys):
            failures.append("incomplete_expected_upload_evidence")
        if not re.fullmatch(r"[0-9a-f]{64}", str(expected_upload.get("local_sha256", ""))):
            failures.append("invalid_expected_document_hash")
        if not actual_upload or actual_upload.get("accepted") is not True:
            failures.append("upload_not_accepted")
        if not actual_upload or any(actual_upload.get(k) != expected_upload.get(k)
                                    for k in keys):
            failures.append("wrong_or_unproven_document")
    return {"pass": not failures, "failures": failures,
            "form_fingerprint": fingerprint(actual_form),
            "readback_sha256": canonical_hash({"form": actual_form, "upload": actual_upload}),
            "scope": "deterministic_readback_only; independent semantic audit still required"}
