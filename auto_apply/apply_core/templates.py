"""Validate redacted structural memories; never store candidate answers or secrets."""
from .forms import template_fingerprint


def validate_template(template):
    required = {"id", "version", "status", "origin", "form_fingerprint", "steps",
                "fixture_ids", "reviewer", "live_validation_evidence_ids"}
    errors = ["missing:" + k for k in sorted(required - template.keys())]
    allowed = required | {"ats", "locale", "notes", "invalidated_reason"}
    errors += ["unrecognized_top_level_key:" + k for k in template.keys() - allowed]
    if template.get("status") not in {"draft", "fixture_passed", "live_verified", "invalidated"}:
        errors.append("invalid_status")
    if template.get("status") == "live_verified" and (
            not template.get("reviewer") or not template.get("fixture_ids") or
            not template.get("live_validation_evidence_ids")):
        errors.append("live_status_needs_fixture_and_independent_live_evidence")
    for step in template.get("steps", []):
        if set(step) - {"field_id", "label", "kind", "options", "answer_id", "source_pointer", "action"}:
            errors.append("step_contains_unapproved_keys_or_personal_values")
        if step.get("action") not in {"fill", "select", "check", "upload", "observe"}:
            errors.append("unknown_or_submit_action")
    return errors


def can_reuse(template, current_form):
    return (not validate_template(template) and template["status"] == "live_verified"
            and template["origin"] == current_form["origin"]
            and template["form_fingerprint"] == template_fingerprint(current_form))
