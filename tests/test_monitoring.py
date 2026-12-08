"""Synthetic daily-run and scheduler-record tests; no network or real schedule."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

from career_agent import monitoring as monitor
from career_agent.onboarding import authorize
from career_agent.workspace import CODE, init, read, write

AT = datetime(2030, 1, 2, 9, tzinfo=timezone.utc)


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = init(Path(self.temp.name).resolve() / ".career-private")
        self.settings = self.root / "intake/monitoring-request.json"
        write(self.settings, {"enabled": True, "timezone": "Etc/UTC", "daily_time": "09:00",
                             "user_instruction": "Synthetic test user requests a daily report.", "conversation_ref": "test-message"})
        app = read(self.root / "profile/applicant.json")
        app["skills"] = {"programming": ["Python"]}
        write(self.root / "profile/applicant.json", app)
        search = read(self.root / "auto_apply/config/job_search.json")
        search["target"].update(countries=["Example region"], role_families=["Research intern"])
        write(self.root / "auto_apply/config/job_search.json", search)
        auth = self.root / "intake/authorization.json"
        write(auth, {"mode": "discover", "scope": "Synthetic monitoring only", "user_instruction": "Fictional discovery authorization", "conversation_ref": "test-message"})
        authorize(self.root, auth)

    def tearDown(self):
        self.temp.cleanup()

    def start(self, name="run-1", at=AT):
        monitor.configure(self.root, self.settings)
        return monitor.start(self.root, name, at)

    def role(self, **changes):
        role = {"company": "Example Employer", "title": "Research Intern", "req_id": "EXAMPLE-1",
                "url": "https://careers.example.invalid/jobs/1", "source_urls": ["https://www.linkedin.com/jobs/view/100/"],
                "observed_at": AT.isoformat(), "location": "Example region", "season_type": "rolling",
                "status": "open", "responsibilities": ["Develop and evaluate a learning method"], "requirements": ["Python"],
                "fit": "high", "eligibility": "meets_known_requirements", "match_reason": "The role uses the confirmed programming skill.",
                "profile_refs": ["applicant.json#/skills/programming/0"], "gaps": []}
        role.update(changes)
        return role

    def packet(self, run, roles=None, blocked=None, at=AT):
        brief = read(self.root / run["brief_file"])
        packet = {"profile_basis_sha256": brief["profile_basis_sha256"], "roles": [self.role()] if roles is None else roles,
                  "coverage": [{"channel": c, "outcome": "blocked" if c == blocked else "ok", "observed_at": at.isoformat(),
                                "checkpoint": None, "detail": "Synthetic bounded source inspection"} for c in monitor.config(self.root)["channels"]]}
        path = self.root / f"job_list/discovery/runs/{run['run_id']}/packet.json"
        write(path, packet)
        return path

    def finish(self, run, packet):
        return monitor.finish(self.root, run["run_id"], run["token"], packet)

    def test_default_is_disabled_and_not_registered(self):
        status = monitor.status(self.root)
        self.assertFalse(status["enabled_locally"])
        self.assertEqual(status["registration"], "not_registered")
        with self.assertRaises(ValueError):
            monitor.start(self.root, "disabled", AT)

    def test_configuration_is_not_scheduler_activation(self):
        monitor.configure(self.root, self.settings)
        self.assertEqual(monitor.status(self.root)["registration"], "not_registered")
        prompt = monitor.scheduler_prompt(self.root)
        self.assertFalse(prompt["schedule_created"])
        text = (self.root / prompt["prompt_file"]).read_text()
        self.assertIn("X hiring", text)
        self.assertIn("latest confirmed profile", text)
        self.assertIn("Do not fill forms", text)

    def test_scheduler_receipt_matches_prompt_and_keeps_id_for_update(self):
        monitor.configure(self.root, self.settings)
        result = monitor.scheduler_prompt(self.root)
        file = self.root / "intake/scheduler-receipt.json"
        receipt = {"provider": "test-scheduler", "id": "fictional-task", "status": "ACTIVE", "timezone": "Etc/UTC", "daily_time": "09:00",
                   "prompt_sha256": "wrong", "tool_receipt_ref": "test-tool-result"}
        write(file, receipt)
        with self.assertRaises(ValueError):
            monitor.bind_scheduler(self.root, file)
        receipt["prompt_sha256"] = result["prompt_sha256"]
        write(file, receipt)
        monitor.bind_scheduler(self.root, file)
        changed = read(self.settings)
        changed["daily_time"] = "11:00"
        write(self.settings, changed)
        monitor.configure(self.root, self.settings)
        stored = monitor.status(self.root)["scheduler"]
        self.assertEqual(stored["id"], "fictional-task")
        self.assertTrue(stored["needs_update"])

    def test_configure_cannot_supply_a_fake_scheduler_record(self):
        data = read(self.settings)
        data["scheduler"] = {"status": "ACTIVE"}
        write(self.settings, data)
        with self.assertRaises(ValueError):
            monitor.configure(self.root, self.settings)

    def test_paused_discovery_blocks_a_configured_monitor(self):
        monitor.configure(self.root, self.settings)
        permission = read(self.root / "permissions.json")
        permission["mode"] = "paused"
        write(self.root / "permissions.json", permission)
        with self.assertRaises(ValueError):
            monitor.start(self.root, "paused", AT)

    def test_overlapping_monitor_and_discovery_runs_share_lock(self):
        self.start()
        with self.assertRaises(ValueError):
            monitor.start(self.root, "second", AT)
        with self.assertRaises(ValueError):
            monitor.SYNC.execute(SimpleNamespace(command="init-run", state_dir=self.root / "job_list/discovery", run_id="ordinary-discovery", owner="other", allowed_agent=[]))

    def test_cross_platform_duplicates_are_one_role_with_both_links(self):
        run = self.start()
        second = self.role(company="example employer", req_id="example-1", source_urls=["https://x.com/example/status/100"])
        result = self.finish(run, self.packet(run, [self.role(), second]))
        self.assertEqual(result["counts"]["new"], 1)
        report = read(self.root / f"job_list/discovery/runs/{run['run_id']}/monitor-report.json")
        self.assertEqual(len(report["shortlist"]), 1)
        self.assertIn("https://x.com/example/status/100", report["shortlist"][0]["role"]["source_urls"])
        self.assertEqual(len(monitor.index(self.root)["roles"]), 1)

    def test_new_observation_time_and_wording_do_not_repeat_alert(self):
        first = self.start()
        self.finish(first, self.packet(first))
        next_run = self.start("run-2", AT + timedelta(days=1))
        same = self.role(observed_at=(AT + timedelta(days=1)).isoformat(), match_reason="Different wording of the same skill match")
        result = self.finish(next_run, self.packet(next_run, [same], at=AT + timedelta(days=1)))
        self.assertEqual(result["counts"]["new"], 0)
        self.assertEqual(result["counts"]["updated"], 0)
        self.assertEqual(result["counts"]["shortlisted"], 0)

    def test_meaningful_change_is_reported_once(self):
        first = self.start()
        self.finish(first, self.packet(first))
        second = self.start("run-2", AT + timedelta(days=1))
        result = self.finish(second, self.packet(second, [self.role(status="closed")]))
        self.assertEqual(result["counts"]["updated"], 1)
        self.assertEqual(result["counts"]["shortlisted"], 0)
        self.assertIn("closed", (self.root / result["report_file"]).read_text())

    def test_url_lead_promotes_to_req_without_duplicate_record(self):
        first = self.start()
        self.finish(first, self.packet(first, [self.role(req_id=None, status="unverified", fit="unreviewed")]))
        original = next(iter(monitor.index(self.root)["roles"].values()))
        second = self.start("run-2", AT + timedelta(days=1))
        result = self.finish(second, self.packet(second))
        records = monitor.index(self.root)["roles"]
        self.assertEqual(len(records), 1)
        self.assertEqual(next(iter(records.values()))["id"], original["id"])
        self.assertEqual(result["counts"]["new"], 0)
        self.assertEqual(result["counts"]["updated"], 1)

    def test_existing_catalog_and_application_history_are_not_new_shortlist(self):
        known = {"id": "RI-123456789abc", "company": "Example Employer", "req_id": "EXAMPLE-1", "url": self.role()["url"]}
        write(self.root / "job_list/confirmed_jobs.json", [known])
        app = read(self.root / "profile/applicant.json")
        app["application_history"]["external_application_history"] = [{"company": "Example Employer", "req_id": "EXAMPLE-2"}]
        write(self.root / "profile/applicant.json", app)
        run = self.start()
        result = self.finish(run, self.packet(run, [self.role(), self.role(req_id="EXAMPLE-2", url="https://careers.example.invalid/jobs/2")]))
        self.assertEqual(result["counts"]["shortlisted"], 0)
        self.assertEqual(read(self.root / "job_list/confirmed_jobs.json"), [known])

    def test_blocked_channel_does_not_advance_success_checkpoint(self):
        first = self.start()
        first_packet = self.packet(first)
        data = read(first_packet)
        next(item for item in data["coverage"] if item["channel"] == "x_posts")["checkpoint"] = "first-search-cursor"
        write(first_packet, data)
        self.finish(first, first_packet)
        second = self.start("run-2", AT + timedelta(days=1))
        result = self.finish(second, self.packet(second, [], blocked="x_posts", at=AT + timedelta(days=1)))
        self.assertEqual(result["counts"]["incomplete_channels"], 1)
        self.assertEqual(monitor.index(self.root)["channels"]["x_posts"]["last_success_at"], AT.isoformat())
        self.assertEqual(read(self.root / "job_list/discovery/runs/run-2/manifest.json")["status"], "released")
        third = self.start("run-3", AT + timedelta(days=2))
        brief = read(self.root / third["brief_file"])
        self.assertEqual(brief["search_windows"]["x_posts"]["from"], (AT - timedelta(hours=48)).isoformat())
        self.assertEqual(brief["search_windows"]["x_posts"]["previous_checkpoint"], "first-search-cursor")

    def test_report_escapes_post_markup_and_link_delimiters(self):
        run = self.start()
        role = self.role(title="<img src=x> [outside]", url="https://careers.example.invalid/jobs/(1)")
        result = self.finish(run, self.packet(run, [role]))
        report = (self.root / result["report_file"]).read_text()
        self.assertNotIn("<img", report)
        self.assertIn("%281%29", report)
        self.assertIn("\\[outside\\]", report)

    def test_confirmed_resume_change_refreshes_the_next_brief(self):
        first = self.start()
        self.finish(first, self.packet(first))
        write(self.root / "resume/CV.pdf", b"synthetic changed confirmed resume bytes")
        second = self.start("run-2", AT + timedelta(days=1))
        self.assertTrue(read(self.root / second["brief_file"])["profile_changed_since_last_run"])

    def test_profile_change_requires_fresh_matching(self):
        run = self.start()
        packet = self.packet(run)
        app = read(self.root / "profile/applicant.json")
        app["skills"]["programming"] = ["Rust"]
        write(self.root / "profile/applicant.json", app)
        with self.assertRaises(ValueError):
            self.finish(run, packet)
        self.assertEqual(len(monitor.index(self.root)["runs"]), 0)

    def test_missing_channel_and_empty_evidence_rejected_without_partial_write(self):
        run = self.start()
        file = self.packet(run)
        data = read(file)
        data["coverage"].pop()
        write(file, data)
        with self.assertRaises(ValueError):
            self.finish(run, file)
        file = self.packet(run, [self.role(profile_refs=["applicant.json#/education/0"])])
        with self.assertRaises(ValueError):
            self.finish(run, file)
        self.assertFalse((self.root / monitor.INDEX).exists())

    def test_finish_retry_is_idempotent_and_changed_packet_is_rejected(self):
        run = self.start()
        packet = self.packet(run)
        self.finish(run, packet)
        before = (self.root / monitor.INDEX).read_bytes()
        self.assertTrue(self.finish(run, packet)["idempotent"])
        self.assertEqual(before, (self.root / monitor.INDEX).read_bytes())
        data = read(packet)
        data["roles"][0]["title"] = "Changed title"
        write(packet, data)
        with self.assertRaises(ValueError):
            self.finish(run, packet)

    def test_cli_status_exposes_registration_without_private_facts(self):
        result = subprocess.run([sys.executable, str(CODE / "career.py"), "--workspace", str(self.root), "monitor", "status"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["registration"], "not_registered")
        self.assertNotIn("Python", result.stdout)


if __name__ == "__main__":
    unittest.main()
