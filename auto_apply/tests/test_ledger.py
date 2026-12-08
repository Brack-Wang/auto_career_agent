from contextlib import closing
"""No network, no accounts, and no real applicant information are used here."""

from datetime import datetime, timedelta, timezone
import multiprocessing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from apply_core.ledger import (
    CHECKS, DuplicateApplication, InputsChanged, InvalidTransition,
    Ledger, LedgerError, QuotaExceeded,
)


NOW = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
HASHES = {"profile": "1" * 64, "cv": "2" * 64, "jd": "3" * 64, "form": "4" * 64}


def race_worker(path, req, caps, barrier, queue):
    try:
        ledger = Ledger(path)
        barrier.wait(timeout=15)
        ledger.prepare(candidate_id="test-person", employer="Example Employer",
                       requisition_id=req, account="test@example.invalid", inputs=HASHES,
                       now=NOW, caps=caps)
        queue.put("ok")
    except Exception as exc:
        queue.put(type(exc).__name__)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "private" / "test.sqlite3"
        self.ledger = Ledger(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def prepare(self, req="REQ-1", caps=(), now=NOW, employer="Example Employer"):
        return self.ledger.prepare(candidate_id="test-person", employer=employer,
            requisition_id=req, account="test@example.invalid", inputs=HASHES,
            now=now, caps=caps)

    def verified(self, row=None, now=NOW):
        row = row or self.prepare(now=now)
        self.ledger.mark_filled(row["id"], inputs=HASHES, now=now)
        return self.ledger.verify(row["id"], inputs=HASHES,
            audit={"reviewer": "independent-reviewer", "reviewed_at": now,
                   "evidence_ref": "fixtures/review.json",
                   "checks": {key: True for key in CHECKS}}, now=now)

    def submitting(self, row=None, now=NOW):
        row = self.verified(row, now=now)
        return self.ledger.begin_submission(row["id"], inputs=HASHES, now=now)

    @staticmethod
    def receipt(row, now=NOW, kind="confirmation_page"):
        return {"role_key": row["role_key"], "account": row["account"],
                "observed_at": now, "evidence_type": kind,
                "evidence_ref": "fixtures/receipt.txt"}

    def test_happy_path_records_attempt_before_receipt(self):
        row = self.submitting()
        persisted = Ledger(self.path).get(row["id"])
        self.assertEqual("submitting", persisted["state"])
        self.assertTrue(persisted["attempt_id"])
        confirmed = self.ledger.confirm(row["id"], receipt=self.receipt(row), now=NOW)
        self.assertEqual("submitted_confirmed", confirmed["state"])
        self.assertEqual(["prepared", "filled", "verified", "submitting", "submitted_confirmed"],
                         [e["event"] for e in self.ledger.events(row["id"])])

    def test_private_files_and_append_only_events(self):
        row = self.prepare()
        self.assertEqual(0o600, self.path.stat().st_mode & 0o777)
        self.assertEqual(0o700, self.path.parent.stat().st_mode & 0o777)
        with closing(sqlite3.connect(self.path)) as db, db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM events WHERE application_id=?", (row["id"],))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE events SET event='fake'")

    def test_timezone_and_hash_validation(self):
        with self.assertRaises(LedgerError):
            self.prepare(now=datetime(2026, 10, 1))
        with self.assertRaises(LedgerError):
            self.ledger.prepare(candidate_id="p", employer="e", requisition_id="r", account="a",
                                inputs={**HASHES, "cv": "not-a-digest"}, now=NOW)

    def test_deduplication_casefold_and_cross_account(self):
        self.prepare()
        with self.assertRaises(DuplicateApplication):
            self.ledger.prepare(candidate_id="TEST-PERSON", employer="EXAMPLE EMPLOYER",
                requisition_id="req-1", account="different@example.invalid", inputs=HASHES, now=NOW, caps=[])

    def test_missing_and_unsupported_calendar_caps_are_blocked(self):
        with self.assertRaises(LedgerError):
            self.ledger.prepare(candidate_id="p", employer="e", requisition_id="r", account="a",
                                inputs=HASHES, now=NOW)
        with self.assertRaises(LedgerError):
            self.prepare(caps=[{"group": "example", "limit": 3, "calendar_months": 6}])

    def test_no_submit_without_fill_and_audit(self):
        row = self.prepare()
        with self.assertRaises(InvalidTransition):
            self.ledger.begin_submission(row["id"], inputs=HASHES, now=NOW)
        self.ledger.mark_filled(row["id"], inputs=HASHES, now=NOW)
        with self.assertRaises(InvalidTransition):
            self.ledger.begin_submission(row["id"], inputs=HASHES, now=NOW)

    def test_failed_audit_does_not_verify(self):
        row = self.prepare()
        self.ledger.mark_filled(row["id"], inputs=HASHES, now=NOW)
        with self.assertRaises(LedgerError):
            self.ledger.verify(row["id"], inputs=HASHES, now=NOW,
                audit={"reviewer": "reviewer", "reviewed_at": NOW, "evidence_ref": "fixture",
                       "checks": {key: key != "authorization" for key in CHECKS}})
        self.assertEqual("filled", self.ledger.get(row["id"])["state"])

    def test_update_each_artifact_revokes_audit(self):
        for i, key in enumerate(HASHES):
            with self.subTest(key=key):
                row = self.verified(self.prepare(req=f"REQ-{i}"))
                changed = {**HASHES, key: "a" * 64}
                row = self.ledger.update_inputs(row["id"], inputs=changed, now=NOW)
                self.assertEqual("prepared", row["state"])
                self.assertIsNone(row["audit"])
                self.assertIsNone(row["filled_at"])
                with self.assertRaises(InvalidTransition):
                    self.ledger.begin_submission(row["id"], inputs=changed, now=NOW)

    def test_mismatch_immediately_before_submit_commits_invalidation(self):
        row = self.verified()
        with self.assertRaises(InputsChanged):
            self.ledger.begin_submission(row["id"], inputs={**HASHES, "form": "a" * 64}, now=NOW)
        current = self.ledger.get(row["id"])
        self.assertEqual("prepared", current["state"])
        self.assertIsNone(current["audit"])
        self.assertIsNone(current["attempt_id"])
        self.assertEqual("verification_revoked", self.ledger.events(row["id"])[-1]["event"])

    def test_audit_and_clock_cannot_predate_readback(self):
        row = self.prepare()
        later = NOW + timedelta(seconds=5)
        self.ledger.mark_filled(row["id"], inputs=HASHES, now=later)
        with self.assertRaises(LedgerError):
            self.ledger.verify(row["id"], inputs=HASHES, now=later,
                audit={"reviewer": "reviewer", "reviewed_at": NOW, "evidence_ref": "fixture",
                       "checks": {key: True for key in CHECKS}})
        with self.assertRaises(LedgerError):
            self.ledger.cancel(row["id"], reason="test", now=NOW)

    def test_unknown_blocks_retry_and_holds_quota(self):
        caps = [{"group": "example-season", "limit": 1, "season": "summer-2027"}]
        row = self.submitting(self.prepare(caps=caps))
        self.ledger.mark_unknown(row["id"], reason="Browser closed after click", now=NOW)
        for fn, kwargs in (
            (self.ledger.retry, {"reason": "retry"}),
            (self.ledger.cancel, {"reason": "cancel"}),
            (self.ledger.fail_before_submit, {"reason": "timeout"}),
            (self.ledger.begin_submission, {"inputs": HASHES}),
        ):
            with self.assertRaises(InvalidTransition):
                fn(row["id"], now=NOW, **kwargs)
        with self.assertRaises(QuotaExceeded):
            self.prepare(req="REQ-2", caps=caps)

    def test_unknown_can_be_confirmed_but_absence_is_not_retry_proof(self):
        row = self.submitting()
        self.ledger.mark_unknown(row["id"], reason="network timeout", now=NOW)
        proof = {**self.receipt(row, kind="missing_confirmation_email"), "outcome": "not_submitted"}
        with self.assertRaises(LedgerError):
            self.ledger.reconcile_not_submitted(row["id"], evidence=proof, now=NOW)
        row = self.ledger.confirm(row["id"], receipt=self.receipt(row, kind="portal_application_record"), now=NOW)
        self.assertEqual("submitted_confirmed", row["state"])

    def test_explicit_failed_attempt_needs_fresh_readback_and_new_attempt_id(self):
        row = self.submitting()
        first = row["attempt_id"]
        proof = {**self.receipt(row, kind="explicit_submission_failure"), "outcome": "not_submitted"}
        self.ledger.reconcile_not_submitted(row["id"], evidence=proof, now=NOW)
        row = self.ledger.retry(row["id"], reason="Explicit portal rejection corrected", now=NOW)
        self.assertIsNone(row["audit"])
        with self.assertRaises(InvalidTransition):
            self.ledger.begin_submission(row["id"], inputs=HASHES, now=NOW)
        second = self.submitting(row)["attempt_id"]
        self.assertNotEqual(first, second)

    def test_bad_receipts_do_not_confirm(self):
        row = self.submitting()
        mutations = [
            {"role_key": "wrong-role"}, {"account": "other@example.invalid"},
            {"observed_at": NOW - timedelta(seconds=1)},
            {"observed_at": NOW + timedelta(seconds=1)},
            {"evidence_type": "submit_button_clicked"}, {"evidence_ref": ""},
        ]
        for mutation in mutations:
            with self.subTest(mutation=mutation), self.assertRaises(LedgerError):
                self.ledger.confirm(row["id"], receipt={**self.receipt(row), **mutation}, now=NOW)
        self.assertEqual("submitting", self.ledger.get(row["id"])["state"])

    def test_crash_recovery_preserves_attempt_and_blocks_retry(self):
        row = self.submitting()
        self.assertEqual([], self.ledger.recover_inflight(now=NOW, started_before=NOW-timedelta(seconds=1)))
        reopened = Ledger(self.path)
        self.assertEqual([row["id"]], reopened.recover_inflight(now=NOW, started_before=NOW))
        current = reopened.get(row["id"])
        self.assertEqual("submission_unknown", current["state"])
        self.assertEqual(row["attempt_id"], current["attempt_id"])
        with self.assertRaises(InvalidTransition):
            reopened.retry(row["id"], reason="Restart", now=NOW)

    def test_multiple_groups_and_rollback_are_atomic(self):
        cap_a = {"group": "company", "limit": 2, "season": "2027"}
        cap_b = {"group": "affiliate", "limit": 1, "season": "2027"}
        self.prepare(caps=[cap_b])
        with self.assertRaises(QuotaExceeded):
            self.prepare(req="REQ-2", caps=[cap_a, cap_b], employer="Affiliate")
        # Failed reservation must leave neither application nor a partial cap hold.
        self.prepare(req="REQ-2", caps=[cap_a], employer="Affiliate")
        self.prepare(req="REQ-3", caps=[cap_a])

    def test_cancellation_releases_cap_but_retry_rechecks_it(self):
        caps = [{"group": "example", "limit": 1, "season": "2027"}]
        first = self.prepare(caps=caps)
        self.ledger.cancel(first["id"], reason="User skipped", now=NOW)
        self.prepare(req="REQ-2", caps=caps)
        with self.assertRaises(QuotaExceeded):
            self.ledger.retry(first["id"], reason="User selected again", now=NOW)
        self.assertEqual("cancelled", self.ledger.get(first["id"])["state"])

    def test_rolling_window_counts_active_and_begins_at_submission(self):
        caps = [{"group": "example", "limit": 1, "window_days": 60}]
        row = self.prepare(caps=caps)
        day_100 = NOW + timedelta(days=100)
        with self.assertRaises(QuotaExceeded):
            self.prepare(req="REQ-2", caps=caps, now=day_100)
        row = self.submitting(row, now=day_100)
        self.ledger.confirm(row["id"], receipt=self.receipt(row, day_100), now=day_100)
        with self.assertRaises(QuotaExceeded):
            self.prepare(req="REQ-2", caps=caps, now=day_100 + timedelta(days=59))
        self.prepare(req="REQ-2", caps=caps, now=day_100 + timedelta(days=60))

    def test_cap_configuration_cannot_silently_expand(self):
        self.prepare(caps=[{"group": "example", "limit": 1, "window_days": 60}])
        with self.assertRaises(LedgerError):
            self.prepare(req="REQ-2", caps=[{"group": "example", "limit": 2, "window_days": 60}])

    def run_race(self, reqs, caps):
        context = multiprocessing.get_context("spawn")
        barrier, queue = context.Barrier(2), context.Queue()
        processes = [context.Process(target=race_worker,
            args=(str(self.path), req, caps, barrier, queue)) for req in reqs]
        try:
            for process in processes:
                process.start()
            outcomes = [queue.get(timeout=25) for _ in processes]
            for process in processes:
                process.join(timeout=10)
                self.assertEqual(0, process.exitcode)
            return sorted(outcomes)
        finally:
            for process in processes:
                if process.is_alive():
                    process.terminate()
                    process.join()
            queue.close()

    def test_cross_process_duplicate_race(self):
        self.assertEqual(["DuplicateApplication", "ok"], self.run_race(["RACE", "RACE"], []))

    def test_cross_process_company_cap_race(self):
        caps = [{"group": "affiliate", "limit": 1, "season": "2027"}]
        self.assertEqual(["QuotaExceeded", "ok"], self.run_race(["RACE-1", "RACE-2"], caps))


if __name__ == "__main__":
    unittest.main()
