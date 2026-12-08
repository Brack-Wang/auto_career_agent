import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apply_core.forms import fingerprint, template_fingerprint, route_fields, validate_readback
from apply_core.templates import can_reuse, validate_template


def form():
    return {"origin": "https://example.invalid", "role_key": "demo|research-2027",
            "account": "candidate@example.invalid", "all_steps_observed": True,
            "fields": [{"id": "first", "label": "First Name", "kind": "text",
                        "required": True, "value": "Demo"}]}


class FormTests(unittest.TestCase):
    def setUp(self):
        self.profile = {"identity": {"first_name": "Demo"}}
        self.bank = {"answers": [{"id": "first_name", "answer": "Demo",
                     "status": "ready_when_question_matches",
                     "source_refs": ["applicant.json#/identity/first_name"]}]}

    def route(self, f):
        return route_fields(f, self.profile, self.bank)["actions"][0]

    def check(self, actual, expected=None, **kwargs):
        return validate_readback(expected or form(), actual, {"first": "Demo"},
                                 kwargs.get("expected_upload"), kwargs.get("actual_upload"))

    def test_exact_known_field_has_fact_source(self):
        self.assertEqual(self.route(form())["route"], "script_fill_plan")

    def test_conflicting_answer_not_filled(self):
        self.bank["answers"][0]["answer"] = "Invented"
        self.assertEqual(self.route(form())["route"], "gpt_review")

    def test_wrong_source_reference_not_filled(self):
        self.bank["answers"][0]["source_refs"] = ["untrusted-site#/name"]
        self.assertEqual(self.route(form())["route"], "gpt_review")

    def test_emergency_contact_section_not_candidate(self):
        f = form(); f["fields"][0]["section"] = "Emergency contact"
        self.assertEqual(self.route(f)["route"], "gpt_review")

    def test_help_text_requires_context(self):
        f = form(); f["fields"][0]["help"] = "Name of referral contact"
        self.assertEqual(self.route(f)["route"], "gpt_review")

    def test_sponsorship_and_graduation_not_fuzzy_matched(self):
        for label in ["Currently authorized to work?", "Sponsorship now or in future?",
                      "Expected graduation", "Highest completed degree", "Current GPA"]:
            f = form(); f["fields"][0]["label"] = label
            self.assertEqual(self.route(f)["route"], "gpt_review")

    def test_new_conditional_question_invalidates(self):
        f = form(); f["fields"].append({"id": "visa", "label": "Visa type",
                       "kind": "text", "required": True, "value": ""})
        failures = self.check(f)["failures"]
        self.assertIn("form_changed_reinspect_all_fields", failures)
        self.assertIn("missing_required:visa", failures)

    def test_autoparsed_incorrect_value_detected(self):
        f = form(); f["fields"][0]["value"] = "ResumeParserMistake"
        self.assertFalse(self.check(f)["pass"])

    def test_login_changed_to_other_account(self):
        f = form(); f["account"] = "different@example.invalid"
        self.assertFalse(self.check(f)["pass"])

    def test_errors_or_unseen_steps_block(self):
        f = form(); f["all_steps_observed"] = False
        self.assertFalse(self.check(f)["pass"])
        f = form(); f["validation_errors"] = ["Session expired"]
        self.assertFalse(self.check(f)["pass"])

    def test_false_boolean_is_present(self):
        f = form(); f["fields"][0]["value"] = False
        self.assertNotIn("missing_required:first", self.check(f)["failures"])

    def test_unchecked_required_consent_blocks(self):
        f = form(); f["fields"][0].update(kind="consent", value=False)
        self.assertIn("required_checkbox_not_checked:first", self.check(f)["failures"])

    def test_string_false_does_not_claim_all_steps_observed(self):
        f = form(); f["all_steps_observed"] = "false"
        self.assertIn("unobserved_form_steps", self.check(f)["failures"])

    def test_empty_upload_evidence_never_passes(self):
        self.assertFalse(self.check(form(), expected_upload={}, actual_upload={"accepted": True})["pass"])

    def test_same_filename_different_file_changes_readback_digest(self):
        wanted = {"filename": "CV.pdf", "local_sha256": "a" * 64, "selection_evidence_id": "trace-1"}
        good = {**wanted, "accepted": True}
        bad = {**good, "local_sha256": "b" * 64}
        x = self.check(form(), expected_upload=wanted, actual_upload=good)
        y = self.check(form(), expected_upload=wanted, actual_upload=bad)
        self.assertNotEqual(x["readback_sha256"], y["readback_sha256"])
        self.assertFalse(y["pass"])

    def test_upload_filename_alone_not_proof(self):
        wanted = {"filename": "CV.pdf", "local_sha256": "a" * 64, "selection_evidence_id": "trace-1"}
        got = {"filename": "CV.pdf", "accepted": True}
        self.assertFalse(self.check(form(), expected_upload=wanted, actual_upload=got)["pass"])
        self.assertTrue(self.check(form(), expected_upload=wanted, actual_upload={**wanted, "accepted": True})["pass"])

    def test_duplicate_ids_rejected(self):
        f = form(); f["fields"].append(copy.deepcopy(f["fields"][0]))
        with self.assertRaises(ValueError): fingerprint(f)

    def test_exact_readback_passes_only_deterministic_scope(self):
        self.assertTrue(self.check(form())["pass"])
        self.assertIn("semantic audit still required", self.check(form())["scope"])


class TemplateTests(unittest.TestCase):
    def template(self):
        return {"id": "demo", "version": 1, "status": "draft", "origin": form()["origin"],
                "form_fingerprint": template_fingerprint(form()), "steps": [], "fixture_ids": [],
                "reviewer": None, "live_validation_evidence_ids": []}

    def test_draft_never_reused(self):
        self.assertFalse(can_reuse(self.template(), form()))

    def test_live_status_not_evidence(self):
        t = self.template(); t["status"] = "live_verified"
        self.assertTrue(validate_template(t))

    def test_template_no_values_or_submit(self):
        t = self.template(); t["steps"] = [{"action": "submit", "value": "private"}]
        self.assertEqual(len(validate_template(t)), 2)

    def test_modified_question_rejects_template(self):
        t = self.template(); t.update(status="live_verified", fixture_ids=["fixture1"],
                                       reviewer="independent-reviewer", live_validation_evidence_ids=["live1"])
        self.assertTrue(can_reuse(t, form()))
        f = form(); f["fields"][0]["help"] = "New question meaning"
        self.assertFalse(can_reuse(t, f))

    def test_structural_template_can_cross_role_but_plan_cannot(self):
        f = form(); other = copy.deepcopy(f); other["role_key"] = "demo|another-role"
        self.assertEqual(template_fingerprint(f), template_fingerprint(other))
        self.assertNotEqual(fingerprint(f), fingerprint(other))


if __name__ == "__main__": unittest.main()
