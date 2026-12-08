from contextlib import closing
"""Isolated daily accounting tests; no canonical data, browser, or application writes."""

from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest


SPEC = importlib.util.spec_from_file_location(
    "daily_progress", Path(__file__).resolve().parents[1] / "scripts/daily_progress.py")
PROGRESS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROGRESS)


class DailyProgressTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.config = self.root / "auto_apply/config/job_search.json"
        self.config.parent.mkdir(parents=True)
        self.config.write_text(json.dumps({
            "daily_application_target": {"confirmed_unique_roles": 30, "max_unique_companies": 150},
            "company_aliases": {"example search research": "Example Search", "example social platforms": "Example Social"},
            "schedule": {"timezone": "America/Chicago"},
        }))
        self.ledger = self.root / "auto_apply/state/applications.sqlite"
        self.ledger.parent.mkdir()
        with closing(sqlite3.connect(self.ledger)) as connection, connection:
            connection.execute("CREATE TABLE applications (role_key TEXT, candidate_id TEXT, employer TEXT, "
                               "requisition_id TEXT, account TEXT, state TEXT, submitting_at TEXT, receipt TEXT)")
        self.evidence = self.root / "evidence.json"
        self.evidence.write_text('{"observation":"fixture"}')
        self.daily = self.root / "job_list/discovery/daily/2026-10-02.json"

    def row(self, key, company="Example", req="REQ-1", state="submitted_confirmed",
            at="2026-10-02T13:00:00+00:00", observed="2026-10-03T14:00:00+00:00", **receipt_changes):
        receipt = {"role_key": key, "account": "test@example.invalid", "observed_at": observed,
                   "evidence_type": "confirmation_page", "evidence_ref": "evidence.json"}
        receipt.update(receipt_changes)
        with closing(sqlite3.connect(self.ledger)) as connection, connection:
            connection.execute("INSERT INTO applications VALUES (?,?,?,?,?,?,?,?)", (
                key, "test-person", company, req, "test@example.invalid", state, at,
                json.dumps(receipt) if state == "submitted_confirmed" else None))

    def checks(self, observations):
        self.daily.parent.mkdir(parents=True, exist_ok=True)
        self.daily.write_text(json.dumps({"date": "2026-10-02", "company_checks": [{
            "company": name, "outcome": outcome, "observed_at": "2026-10-02T10:00:00-05:00",
            "evidence_refs": ["evidence.json"], "urls": ["https://example.invalid/careers"],
        } for name, outcome in observations]}))

    def progress(self):
        return PROGRESS.calculate_progress(self.root, "2026-10-02")

    def campaign(self, outcomes=None, target=30):
        config = json.loads(self.config.read_text())
        config["daily_application_target"].update({
            "confirmed_unique_roles": target, "max_unique_companies": None,
            "company_limit_enabled": False, "research_only": True,
            "target_window": "active_research_campaign", "campaign_id": "research-test",
            "campaign_started_at": "2026-10-02T13:00:00+00:00",
        })
        config["active_research_campaign"] = {
            "id": "research-test", "started_at": "2026-10-02T13:00:00+00:00",
            "target_confirmed_roles": target, "eligible_tracks": ["core_research", "cs_research"],
            "state_path": "job_list/discovery/campaigns/research-test.json", "status": "active",
        }
        self.config.write_text(json.dumps(config))
        state = self.root / config["active_research_campaign"]["state_path"]
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps({
            "schema_version": 1, "campaign_id": "research-test", "started_at": "2026-10-02T13:00:00+00:00",
            "target": target, "role_outcomes": outcomes or [], "status": "active",
        }))
        return state

    def manifest(self, **changes):
        path = self.root / "applied_list/role/manifest.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        value = {"company": "Example", "requisition_id": "REQ-1", "scope_track": "core_research"}
        value.update(changes)
        path.write_text(json.dumps(value))
        return str(path)

    def test_missing_daily_is_not_started_and_does_not_create_state(self):
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = self.progress()
        after = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(result["company_check_status"], "not_started")
        self.assertEqual(result["remaining_submission_slots"], 30)

    def test_submission_date_not_receipt_date_and_chicago_midnight(self):
        self.row("yesterday", at="2026-10-02T04:59:59+00:00")
        self.row("today", req="REQ-2", at="2026-10-02T05:00:00+00:00")
        result = self.progress()
        self.assertEqual(result["confirmed_role_keys"], ["today"])

    def test_alias_and_req_case_dedup_but_example_mobility_and_other_reqs_are_distinct(self):
        self.row("example_search1", company="Example Search", req="JR1")
        self.row("example_search_alias", company="Example Search Research", req="jr1")
        self.row("example_search2", company="Example Search", req="JR2")
        self.row("example_mobility", company="Example Mobility", req="JR1")
        self.assertEqual(self.progress()["confirmed_unique_roles"], 3)

    def test_unknowns_reserve_slots_and_old_attempts_do_not_count_today(self):
        for number in range(29):
            self.row(f"success-{number}", req=str(number))
        self.row("unknown", req="unknown", state="submission_unknown")
        self.row("old", req="old", state="submitting", at="2026-10-01T13:00:00+00:00")
        result = self.progress()
        self.assertEqual(result["confirmed_unique_roles"], 29)
        self.assertEqual(result["uncertain_unique_roles"], 1)
        self.assertEqual(result["remaining_confirmed_roles"], 1)
        self.assertFalse(result["can_add_submission"])
        self.assertIn("uncertain", result["stop_reason"])

    def test_company_limit_and_aliases_with_failures_are_counted_honestly(self):
        self.checks([("Example Search Research", "access_failed"), ("Example Search", "completed"),
                     ("Example Mobility", "completed")] + [(f"Company {i}", "completed") for i in range(148)])
        result = self.progress()
        self.assertEqual(result["distinct_companies_attempted"], 150)
        self.assertEqual(result["distinct_companies_completed"], 150)
        self.assertEqual(result["distinct_companies_access_failed"], 1)
        self.assertEqual(result["distinct_companies_unresolved_access_failed"], 0)
        self.assertFalse(result["notify_shortfall"])
        self.assertFalse(result["can_expand_new_company"])
        self.assertTrue(result["can_add_submission"])
        self.assertTrue(result["company_limit_reached"])
        self.assertTrue(result["requires_queue_finalization"])
        self.assertIsNone(result["stop_reason"])

    def test_150_companies_stop_only_after_actionable_queue_exhausted(self):
        self.checks([(f"Company {i}", "completed") for i in range(150)])
        daily = json.loads(self.daily.read_text())
        daily["ready_queue_exhausted"] = True
        self.daily.write_text(json.dumps(daily))
        result = self.progress()
        self.assertTrue(result["notify_shortfall"])
        self.assertFalse(result["requires_queue_finalization"])
        self.assertFalse(result["can_add_submission"])
        self.assertEqual(result["stop_reason"], "company_limit_reached")

    def test_same_day_resume_ignores_run_counters_and_repeated_company_checks(self):
        self.row("confirmed")
        self.checks([("Company", "completed"), ("COMPANY", "completed")])
        daily = json.loads(self.daily.read_text())
        daily.update({"run_ids": ["morning", "resumed"], "confirmed_unique_roles": 200})
        self.daily.write_text(json.dumps(daily))
        first, resumed = self.progress(), self.progress()
        self.assertEqual(first, resumed)
        self.assertEqual(resumed["confirmed_unique_roles"], 1)
        self.assertEqual(resumed["distinct_companies_attempted"], 1)

    def test_four_save_only_company_roles_are_not_submission_receipts(self):
        companies = ["Example Devices", "Example Social", "Example Compute", "Example Search"]
        self.checks([(name, "completed") for name in companies])
        daily = json.loads(self.daily.read_text())
        daily["role_outcomes"] = [{"company": name, "role_key": name + "|123",
                                   "status": "saved_for_user", "application_owner": "user"}
                                  for name in companies]
        self.daily.write_text(json.dumps(daily))
        result = self.progress()
        self.assertEqual(result["confirmed_unique_roles"], 0)
        self.assertEqual(result["remaining_submission_slots"], 30)
        self.assertEqual(result["distinct_companies_attempted"], 4)

    def test_target_reached_stops_without_false_shortfall(self):
        for number in range(30):
            self.row(str(number), req=str(number))
        result = self.progress()
        self.assertEqual(result["stop_reason"], "target_reached")
        self.assertFalse(result["notify_shortfall"])

    def test_missing_or_corrupt_receipt_evidence_is_error_not_zero(self):
        self.row("success")
        self.evidence.unlink()
        with self.assertRaisesRegex(PROGRESS.ProgressError, "cannot be read"):
            self.progress()
        self.evidence.write_text("invalid JSON")
        with self.assertRaisesRegex(PROGRESS.ProgressError, "invalid JSON"):
            self.progress()

    def test_receipt_identity_binding_is_required(self):
        self.row("success", role_key="another-role")
        with self.assertRaisesRegex(PROGRESS.ProgressError, "not bound"):
            self.progress()

    def test_missing_required_inputs_fail_without_creating_ledger(self):
        self.ledger.unlink()
        with self.assertRaisesRegex(PROGRESS.ProgressError, "Missing application ledger"):
            self.progress()
        self.assertFalse(self.ledger.exists())
        self.config.unlink()
        with self.assertRaisesRegex(PROGRESS.ProgressError, "Cannot read valid JSON"):
            self.progress()

    def test_bad_daily_timestamp_or_evidence_does_not_inflate_company_count(self):
        self.checks([("Company", "completed")])
        content = json.loads(self.daily.read_text())
        content["company_checks"][0]["observed_at"] = "2026-10-01T10:00:00-05:00"
        self.daily.write_text(json.dumps(content))
        with self.assertRaisesRegex(PROGRESS.ProgressError, "outside"):
            self.progress()

    def test_cli_failure_is_nonzero_without_success_json(self):
        self.config.write_text("{}")
        output, error = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            status = PROGRESS.main([str(self.root), "--date", "2026-10-02"])
        self.assertEqual(status, 1)
        self.assertFalse(output.getvalue())
        self.assertIn("daily_application_target", error.getvalue())

    def test_cli_workspace_option_and_legacy_positional_form_agree(self):
        results = []
        for arguments in (["--workspace", str(self.root)], [str(self.root)]):
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(PROGRESS.main(arguments + ["--date", "2026-10-02"]), 0)
            results.append(json.loads(output.getvalue()))
        self.assertEqual(results[0], results[1])

    def test_disabled_company_limit_preserves_more_than_150_checks_without_stopping(self):
        self.campaign()
        self.checks([(f"Company {i}", "completed") for i in range(150)] + [("Unreachable", "access_failed")])
        daily = json.loads(self.daily.read_text())
        daily["ready_queue_exhausted"] = True
        self.daily.write_text(json.dumps(daily))
        result = self.progress()
        self.assertEqual(result["distinct_companies_attempted"], 151)
        self.assertEqual(result["distinct_companies_access_failed"], 1)
        self.assertIsNone(result["remaining_unique_companies"])
        self.assertFalse(result["company_limit_reached"])
        self.assertFalse(result["notify_shortfall"])
        self.assertTrue(result["can_expand_new_company"])
        self.assertTrue(result["can_add_submission"])

    def test_unlimited_requires_explicit_boolean_false_and_positive_target(self):
        original = json.loads(self.config.read_text())
        for changes in ({"max_unique_companies": None},
                        {"max_unique_companies": None, "company_limit_enabled": "false"},
                        {"max_unique_companies": None, "company_limit_enabled": 0},
                        {"max_unique_companies": None, "company_limit_enabled": True},
                        {"max_unique_companies": 0, "company_limit_enabled": False},
                        {"confirmed_unique_roles": True}):
            with self.subTest(changes=changes):
                config = json.loads(json.dumps(original))
                config["daily_application_target"].update(changes)
                self.config.write_text(json.dumps(config))
                with self.assertRaises(PROGRESS.ProgressError):
                    self.progress()

    def test_research_campaign_excludes_prior_swe_and_continues_across_days_read_only(self):
        for number in range(9):
            self.row(f"swe-{number}", req=f"SWE-{number}", at="2026-10-02T12:00:00+00:00")
        self.row("research-1", req="R1", at="2026-10-02T14:00:00+00:00")
        self.row("research-2", req="R2", at="2026-10-03T13:00:00+00:00")
        self.campaign([
            {"role_key": "research-1", "track": "core_research"},
            {"role_key": "research-2", "track": "cs_research"},
            # Neither a claimed time nor a stale research label moves an old submission into the campaign.
            {"role_key": "swe-0", "track": "core_research", "submitted_at": "2026-10-02T14:00:00+00:00"},
        ])
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        today, tomorrow = self.progress(), PROGRESS.calculate_progress(self.root, "2026-10-03")
        after = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(today["confirmed_unique_roles"], 1)
        self.assertEqual(today["daily_all_submissions"]["confirmed_unique_roles"], 10)
        self.assertEqual(today["remaining_confirmed_roles"], 29)
        self.assertEqual(tomorrow["confirmed_unique_roles"], 2)
        self.assertEqual(tomorrow["daily_all_submissions"]["confirmed_unique_roles"], 1)
        self.assertEqual(tomorrow["remaining_confirmed_roles"], 28)

    def test_campaign_claims_cannot_replace_ledger_or_real_receipt(self):
        state = self.campaign([{"role_key": "fiction", "track": "core_research"}])
        self.assertEqual(self.progress()["confirmed_unique_roles"], 0)
        value = json.loads(state.read_text())
        value["role_outcomes"][0]["status"] = "submitted_confirmed"
        state.write_text(json.dumps(value))
        with self.assertRaisesRegex(PROGRESS.ProgressError, "absent from the ledger"):
            self.progress()
        self.row("fiction", evidence_ref="missing.json")
        with self.assertRaisesRegex(PROGRESS.ProgressError, "cannot be read"):
            self.progress()

    def test_manifest_track_requires_identity_and_agreement_with_outcome(self):
        self.row("ledger-key")
        path = self.manifest(role_key="ledger-key")
        self.campaign([{"role_key": "ledger-key", "manifest": path}])
        self.assertEqual(self.progress()["confirmed_role_keys"], ["ledger-key"])
        self.manifest(requisition_id="another-req")
        with self.assertRaisesRegex(PROGRESS.ProgressError, "identity mismatch"):
            self.progress()
        self.manifest(scope_track="swe_intern")
        self.campaign([{"role_key": "ledger-key", "manifest": path, "track": "core_research"}])
        with self.assertRaisesRegex(PROGRESS.ProgressError, "conflicting"):
            self.progress()

    def test_unknown_and_unclassified_confirmed_campaign_attempts_reserve_across_days(self):
        self.row("unclassified")
        self.row("unknown", req="R2", state="submission_unknown")
        self.campaign(target=2)
        result = PROGRESS.calculate_progress(self.root, "2026-10-03")
        self.assertEqual(result["confirmed_unique_roles"], 0)
        self.assertEqual(result["uncertain_unique_roles"], 1)
        self.assertEqual(result["research_campaign"]["unclassified_confirmed_reserved_roles"], 1)
        self.assertEqual(result["remaining_confirmed_roles"], 2)
        self.assertEqual(result["remaining_submission_slots"], 0)
        self.assertFalse(result["can_add_submission"])
        self.assertFalse(result["can_expand_new_company"])

    def test_classified_swe_does_not_count_as_research_and_research_unknown_is_not_success(self):
        self.row("swe")
        self.row("research-unknown", req="R2", state="submitting")
        self.campaign([{"role_key": "swe", "track": "swe_intern"},
                       {"role_key": "research-unknown", "track": "core_research", "status": "submitted_confirmed"}])
        result = self.progress()
        self.assertEqual(result["confirmed_unique_roles"], 0)
        self.assertEqual(result["uncertain_unique_roles"], 1)
        self.assertEqual(result["remaining_submission_slots"], 29)

    def test_campaign_invalid_flags_status_tracks_and_identity_fail_closed(self):
        for config_section, name, value in (
            ("daily_application_target", "research_only", False),
            ("daily_application_target", "research_only", "true"),
            ("daily_application_target", "campaign_id", "another"),
            ("active_research_campaign", "status", False),
            ("active_research_campaign", "eligible_tracks", ["swe_intern"]),
            ("active_research_campaign", "started_at", "2026-10-01T13:00:00+00:00"),
        ):
            with self.subTest(name=name, value=value):
                self.campaign()
                config = json.loads(self.config.read_text())
                config[config_section][name] = value
                self.config.write_text(json.dumps(config))
                with self.assertRaises(PROGRESS.ProgressError):
                    self.progress()
        state = self.campaign()
        value = json.loads(state.read_text())
        value["status"] = "complete"
        state.write_text(json.dumps(value))
        with self.assertRaisesRegex(PROGRESS.ProgressError, "without enough"):
            self.progress()

    def test_unknown_ledger_state_does_not_silently_free_capacity(self):
        self.row("bad", state="submitted_unknown")
        with self.assertRaisesRegex(PROGRESS.ProgressError, "Unknown ledger state"):
            self.progress()

    def test_campaign_target_stops_using_confirmed_research_and_preserves_alias_dedup(self):
        self.row("research", company="Example Search", req="JR1")
        self.row("alias", company="Example Search Research", req="jr1")
        self.campaign([{"role_key": "alias", "track": "core_research"}], target=1)
        result = self.progress()
        self.assertEqual(result["confirmed_unique_roles"], 1)
        self.assertEqual(result["stop_reason"], "target_reached")
        self.assertFalse(result["can_add_submission"])
        self.campaign([{"role_key": "research", "track": "swe_intern"},
                       {"role_key": "alias", "track": "core_research"}])
        with self.assertRaisesRegex(PROGRESS.ProgressError, "across ledger aliases"):
            self.progress()


if __name__ == "__main__":
    unittest.main()
