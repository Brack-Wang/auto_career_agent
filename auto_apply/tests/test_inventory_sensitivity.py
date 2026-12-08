import json
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apply_core.inventory import build_inventory, resolve_sensitivity_statuses


class SensitiveInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for folder in ["profile", "resume", "job_list"]:
            (self.root / folder).mkdir()
        self.write("profile/applicant.json", {
            "candidate_id": "fixture",
            "preferences": {"sensitive_role_policy": {"require_sensitive_registry": True}},
        })
        self.write("profile/answers.json", {"answers": []})
        for name in ["review", "sources"]:
            self.write("profile/" + name + ".json", {})
        for ext in ["pdf", "tex"]:
            (self.root / ("resume/CV." + ext)).write_text("fixture")
        self.jobs = [{
            "id": "role-a", "company": "Example", "req_id": "1",
            "title": "Autonomous Driving Research Intern", "season_type": "summer",
            "url": "https://example.invalid/1", "local_html": "1.html",
        }, {
            "id": "role-b", "company": "Example", "req_id": "2",
            "title": "ML Intern", "season_type": "summer",
            "description": "Equal employment opportunity regardless of military or veteran status, "
                           "as required by government regulations.",
            "url": "https://example.invalid/2", "local_html": "2.html",
        }]
        self.write("job_list/confirmed_jobs.json", self.jobs)
        self.write("job_list/decisions.json", {"decisions": {}})
        self.reviews([])

    def write(self, path, value):
        (self.root / path).write_text(json.dumps(value))

    def reviews(self, records):
        self.write("job_list/sensitive_jobs.json", {"schema_version": 1, "records": records})

    def rows(self):
        return {row["id"]: row for row in build_inventory(self.root)["jobs"]}

    def test_keep_cannot_release_military_government_block(self):
        self.write("job_list/decisions.json", {"decisions": {"role-a": {"state": "keep"}}})
        self.reviews([{"job_id": "role-a", "sensitivity_status": "blocked_military_government"}])
        before = (self.root / "job_list/decisions.json").read_bytes()
        row = self.rows()["role-a"]
        self.assertEqual(row["planning_status"], "sensitive_blocked")
        self.assertEqual(row["choice"], "keep")
        self.assertIn("sensitivity_review", row["conditions"])
        self.assertFalse(row["submission_ready"])
        self.assertEqual(before, (self.root / "job_list/decisions.json").read_bytes())

    def test_autonomous_driving_export_review_is_hold_not_ineligible(self):
        review = {"job_id": "role-a", "sensitivity_status": "hold_export_review",
                  "reason": "Export review requires user assessment, not an eligibility finding."}
        self.reviews([review])
        row = self.rows()["role-a"]
        self.assertEqual(row["planning_status"], "sensitive_review_required")
        self.assertEqual(row["base_planning_status"], "inspect_form")
        self.assertEqual(row["sensitivity_review"], review)
        self.assertNotIn("ineligible", row["planning_status"])
        self.assertFalse(row["submission_ready"])

    def test_merged_classifications_use_military_priority(self):
        for statuses in [
            ["hold_export_review", "blocked_military_government"],
            ["blocked_military_government", "hold_sensitive_review", "hold_export_review"],
        ]:
            with self.subTest(statuses=statuses):
                merged = resolve_sensitivity_statuses(statuses)
                self.assertEqual(merged, "blocked_military_government")
                self.reviews([{"job_id": "role-a", "sensitivity_status": merged}])
                self.assertEqual(self.rows()["role-a"]["planning_status"], "sensitive_blocked")
        self.assertEqual(resolve_sensitivity_statuses(["hold_sensitive_review", "hold_export_review"]),
                         "hold_export_review")

    def test_generic_eeo_words_do_not_classify_job(self):
        row = self.rows()["role-b"]
        self.assertEqual(row["planning_status"], "inspect_form")
        self.assertIsNone(row["sensitivity_review"])
        self.assertNotIn("sensitivity_review", row["conditions"])

    def test_domain_exclusion_survives_sensitive_hold_and_removal(self):
        self.write("job_list/domain_exclusions.json", {
            "records": [{"job_id": "role-a", "status": "excluded", "domain": "chemistry"}],
        })
        self.assertEqual(self.rows()["role-a"]["planning_status"], "excluded")
        self.reviews([{"job_id": "role-a", "sensitivity_status": "hold_export_review"}])
        row = self.rows()["role-a"]
        self.assertEqual(row["planning_status"], "sensitive_review_required")
        self.assertEqual(row["base_planning_status"], "excluded")
        self.assertEqual(row["domain_review"]["status"], "excluded")
        self.reviews([])
        self.assertEqual(self.rows()["role-a"]["planning_status"], "excluded")

    def test_sensitive_hold_overrides_domain_review_and_direct_submission(self):
        self.jobs[0]["manual_submission_required"] = True
        self.write("job_list/confirmed_jobs.json", self.jobs)
        self.write("job_list/domain_exclusions.json", {
            "records": [{"job_id": "role-a", "status": "needs_team_review"}],
        })
        self.reviews([{"job_id": "role-a", "sensitivity_status": "hold_sensitive_review"}])
        row = self.rows()["role-a"]
        self.assertEqual(row["planning_status"], "sensitive_review_required")
        self.assertEqual(row["base_planning_status"], "domain_team_review_required")
        self.assertIn("candidate_domain_team_review", row["conditions"])
        self.assertFalse(row["submission_ready"])

    def test_unknown_statuses_and_duplicate_job_records_fail_closed(self):
        cases = [
            [{"job_id": "role-a", "sensitivity_status": value}]
            for value in [None, "clear", "typo", True, ["hold_export_review"]]
        ]
        for second in ["hold_export_review", "blocked_military_government"]:
            cases.append([{"job_id": "role-a", "sensitivity_status": "hold_export_review"},
                          {"job_id": "role-a", "sensitivity_status": second}])
        for records in cases:
            with self.subTest(records=records):
                self.reviews(records)
                with self.assertRaises(ValueError):
                    self.rows()

    def test_malformed_registry_fails_closed(self):
        for document in [[], {"schema_version": True, "records": []},
                         {"schema_version": 2, "records": []},
                         {"schema_version": 1, "records": {}},
                         {"schema_version": 1, "records": [None]},
                         {"schema_version": 1, "records": [
                             {"job_id": " ", "sensitivity_status": "hold_sensitive_review"}]}]:
            with self.subTest(document=document):
                self.write("job_list/sensitive_jobs.json", document)
                with self.assertRaises(ValueError):
                    self.rows()

    def test_required_missing_registry_fails_closed(self):
        (self.root / "job_list/sensitive_jobs.json").unlink()
        with self.assertRaisesRegex(ValueError, "Required sensitivity review list is missing"):
            self.rows()

    def test_merge_rejects_unknown_values_and_empty_inputs(self):
        for statuses in [[], "hold_export_review", ["unknown"], [None]]:
            with self.subTest(statuses=statuses):
                with self.assertRaises(ValueError):
                    resolve_sensitivity_statuses(statuses)

    def test_review_list_is_bound_in_source_hashes(self):
        self.reviews([{"job_id": "role-a", "sensitivity_status": "hold_export_review"}])
        before = build_inventory(self.root)["source_sha256"]["job_list/sensitive_jobs.json"]
        self.reviews([{"job_id": "role-a", "sensitivity_status": "blocked_military_government"}])
        after = build_inventory(self.root)["source_sha256"]["job_list/sensitive_jobs.json"]
        self.assertNotEqual(before, after)

    def permit_example_mobility_exports(self):
        self.jobs[0]["company"] = "Example Mobility"
        self.write("job_list/confirmed_jobs.json", self.jobs)
        self.write("job_list/sensitivity_overrides.json", {"schema_version": 1, "records": [{
            "company": "Example Mobility", "scope": "export_review_only", "user_approved": True,
            "source_id": "explicit-user-fixture", "confirmed_at": "2026-10-01T19:00:00+00:00",
        }]})

    def export_record(self, **updates):
        record = {"job_id": "role-a", "company": "Example Mobility",
                  "sensitivity_status": "hold_export_review", "categories": ["export_control"],
                  "review_statuses": ["hold_export_review"]}
        record.update(updates)
        return record

    def test_explicit_export_only_release_preserves_eligibility_review(self):
        self.permit_example_mobility_exports()
        self.reviews([self.export_record()])
        row = self.rows()["role-a"]
        self.assertIsNone(row["sensitivity_review"])
        self.assertEqual(row["planning_status"], "conditional_review")
        self.assertIn("employer_export_eligibility_review", row["conditions"])
        self.assertEqual(row["approved_export_review"]["sensitivity_status"], "hold_export_review")
        self.assertFalse(row["submission_ready"])

    def test_exception_cannot_release_military_or_uncertain_relations(self):
        self.permit_example_mobility_exports()
        for record in [
            self.export_record(sensitivity_status="blocked_military_government", categories=["military", "export_control"]),
            self.export_record(sensitivity_status="hold_sensitive_review", categories=["uncertain_government"]),
            self.export_record(categories=["export_control", "uncertain_government"]),
            self.export_record(review_statuses=["hold_export_review", "hold_sensitive_review"]),
            self.export_record(categories=["unrecognized_category"]),
        ]:
            with self.subTest(record=record):
                self.reviews([record])
                row = self.rows()["role-a"]
                self.assertIn(row["planning_status"], {"sensitive_blocked", "sensitive_review_required"})
                self.assertIsNone(row["approved_export_review"])
                self.assertFalse(row["submission_ready"])

    def test_exception_does_not_override_domain_cpt_dates_or_caps(self):
        self.permit_example_mobility_exports()
        (self.root / "auto_apply/config").mkdir(parents=True, exist_ok=True)
        self.write("auto_apply/config/job_search.json", {"target": {"seasons": ["summer"]}})
        self.jobs[0].update(requires_cpt_confirmation=True, season_type="year_round",
                            application_limits="5 applications in 60 days")
        self.write("job_list/confirmed_jobs.json", self.jobs)
        self.write("job_list/domain_exclusions.json", {
            "records": [{"job_id": "role-a", "status": "excluded"}],
        })
        self.reviews([self.export_record()])
        row = self.rows()["role-a"]
        self.assertEqual(row["planning_status"], "excluded")
        for condition in ["employer_CPT_wording_review", "company_limit_and_external_history_review",
                          "target_dates_review", "employer_export_eligibility_review"]:
            self.assertIn(condition, row["conditions"])

    def test_other_employer_and_missing_original_classification_stay_held(self):
        self.permit_example_mobility_exports()
        for record in [self.export_record(company="Example Mobility Other Division"),
                       self.export_record(review_statuses=[]), self.export_record(categories=[])]:
            self.reviews([record])
            self.assertEqual(self.rows()["role-a"]["planning_status"], "sensitive_review_required")

    def test_release_cannot_be_assigned_to_different_canonical_employer(self):
        self.permit_example_mobility_exports()
        self.jobs[0]["company"] = "Other Employer"
        self.write("job_list/confirmed_jobs.json", self.jobs)
        self.reviews([self.export_record()])
        with self.assertRaisesRegex(ValueError, "employer does not match canonical job"):
            self.rows()

    def test_archived_release_requires_current_override_and_rechecks_veto(self):
        self.permit_example_mobility_exports()
        self.write("job_list/sensitive_jobs.json", {"schema_version": 1, "records": [],
                   "approved_export_reviews": [self.export_record()]})
        self.assertEqual(self.rows()["role-a"]["planning_status"], "conditional_review")
        (self.root / "job_list/sensitivity_overrides.json").unlink()
        with self.assertRaisesRegex(ValueError, "Required export review override"):
            self.rows()
        self.permit_example_mobility_exports()
        self.write("job_list/sensitive_jobs.json", {"schema_version": 1, "records": [],
                   "approved_export_reviews": [self.export_record(sensitivity_status="blocked_military_government")]})
        self.assertEqual(self.rows()["role-a"]["planning_status"], "sensitive_blocked")

    def test_invalid_override_or_duplicate_archived_job_fails_closed(self):
        self.permit_example_mobility_exports()
        self.reviews([self.export_record()])
        valid = json.loads((self.root / "job_list/sensitivity_overrides.json").read_text())
        for field, value in [("scope", "all_jobs"), ("user_approved", "true"), ("source_id", "")]:
            malformed = json.loads(json.dumps(valid)); malformed["records"][0][field] = value
            self.write("job_list/sensitivity_overrides.json", malformed)
            with self.assertRaises(ValueError): self.rows()
        self.write("job_list/sensitivity_overrides.json", valid)
        self.write("job_list/sensitive_jobs.json", {"schema_version": 1,
                   "records": [self.export_record()], "approved_export_reviews": [self.export_record()]})
        with self.assertRaises(ValueError): self.rows()

    def test_builder_retains_original_evidence_and_source_pool(self):
        self.permit_example_mobility_exports()
        for name in ["open_not_eligible", "pending_season"]:
            self.write("job_list/" + name + ".json", [])
        (self.root / "job_list/sensitivity_reviews").mkdir()
        record = self.export_record(source_list="confirmed_jobs.json", url=self.jobs[0]["url"],
                                    reason="Export review only", evidence=[{
                                        "url": self.jobs[0]["url"], "quote": "Export review question",
                                    }])
        self.write("job_list/sensitivity_reviews/government.json", {"records": []})
        self.write("job_list/sensitivity_reviews/export.json", {"records": [record]})
        originals = {path: path.read_bytes() for path in (self.root / "job_list").glob("*.json")}
        builder_path = Path(__file__).resolve().parents[2] / "job_list/build_sensitive_list.py"
        spec = importlib.util.spec_from_file_location("sensitive_builder_fixture", builder_path)
        builder = importlib.util.module_from_spec(spec); spec.loader.exec_module(builder)
        builder.ROOT = self.root / "job_list"
        result = builder.merge()
        self.assertEqual(result["counts"]["total"], 0)
        self.assertEqual(result["approved_export_counts"]["total"], 1)
        released = result["approved_export_reviews"][0]
        self.assertEqual(released["source_list"], "confirmed_jobs.json")
        self.assertEqual(released["evidence"], record["evidence"])
        self.assertIn("explicit-user-fixture", result["export_override_source"]["source_ids"])
        self.assertIn("Export holds released by explicit user instruction", builder.render(result))
        for path, before in originals.items(): self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
