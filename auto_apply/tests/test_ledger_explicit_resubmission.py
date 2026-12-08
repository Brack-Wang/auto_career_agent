from contextlib import closing
"""Synthetic tests: explicit user requests never reconcile uncertain outcomes."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import multiprocessing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apply_core.ledger import CHECKS, InvalidTransition, Ledger, LedgerError, QuotaExceeded


NOW = datetime(2026, 10, 1, 12, tzinfo=timezone.utc)
LATER = NOW + timedelta(minutes=5)
HASHES = {"profile": "1" * 64, "cv": "2" * 64, "jd": "3" * 64, "form": "4" * 64}
FRESH_HASHES = {**HASHES, "form": "5" * 64}
COMPANY = {"group": "example", "limit": 5, "window_days": 60}
BATCH = {"group": "pilot2-example", "limit": 3, "season": "summer-2027-pilot2"}


def explicit_race_worker(path, application_id, kwargs, barrier, queue):
    try:
        ledger = Ledger(path)
        barrier.wait(timeout=15)
        ledger.begin_explicit_user_resubmission(application_id, **kwargs)
        queue.put("ok")
    except Exception as exc:
        queue.put(type(exc).__name__)


class ExplicitResubmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "test.sqlite3"
        self.ledger = Ledger(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def prepare(self, req="req-1", caps=(), now=NOW):
        return self.ledger.prepare(candidate_id="test-person", employer="Example",
            requisition_id=req, account="test@example.invalid", inputs=HASHES,
            now=now, caps=caps)

    def unknown(self, req="req-1", caps=()):
        row = self.prepare(req, caps)
        self.ledger.mark_filled(row["id"], inputs=HASHES, now=NOW)
        self.ledger.verify(row["id"], inputs=HASHES, now=NOW,
            audit={"reviewer": "first-reviewer", "reviewed_at": NOW,
                   "evidence_ref": "fixtures/original-audit", "checks": dict.fromkeys(CHECKS, True)})
        self.ledger.begin_submission(row["id"], inputs=HASHES, now=NOW)
        return self.ledger.mark_unknown(row["id"], reason="Awaiting validation", now=NOW)

    def kwargs(self, row, when=LATER, batch=False):
        authorization = {"role_key": row["role_key"], "account": row["account"],
            "prior_attempt_id": row["attempt_id"], "prior_outcome": "submission_unknown",
            "additional_attempts": 1, "user_quote": "I know it is uncertain; submit this role one more time.",
            "authorized_at": when - timedelta(seconds=2), "evidence_ref": "fixtures/user-instruction-1"}
        result = {"prior_attempt_id": row["attempt_id"], "inputs": FRESH_HASHES,
            "filled_at": when - timedelta(seconds=1), "now": when, "authorization": authorization,
            "audit": {"reviewer": "independent-reviewer", "executor": "form-executor",
                      "reviewed_at": when, "evidence_ref": "fixtures/new-audit-1",
                      "inputs": FRESH_HASHES, "checks": dict.fromkeys(CHECKS, True)}}
        if batch:
            result["batch_allowance_review"] = {"role_key": row["role_key"], "account": row["account"],
                "prior_attempt_id": row["attempt_id"], "authorization_ref": authorization["evidence_ref"],
                "cap_kind": "user_batch", "additional_attempts": 1, "cap": BATCH,
                "reviewer": "independent-reviewer", "reviewed_at": when,
                "evidence_ref": "fixtures/batch-review"}
        return result

    @staticmethod
    def receipt(row, when=LATER, failure=False):
        result = {"role_key": row["role_key"], "account": row["account"],
                  "observed_at": when, "evidence_ref": "fixtures/current-attempt-outcome",
                  "evidence_type": "explicit_submission_failure" if failure else "confirmation_page"}
        if failure:
            result["outcome"] = "not_submitted"
        return result

    def stored(self, table):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute("SELECT * FROM " + table)]

    def test_preserves_entire_unknown_attempt_and_commits_new_attempt_before_click(self):
        row = self.unknown(caps=[COMPANY])
        before_reservations = self.stored("reservations")
        before_events = self.ledger.events(row["id"])
        new = self.ledger.begin_explicit_user_resubmission(row["id"], **self.kwargs(row))
        self.assertEqual(new, Ledger(self.path).get(row["id"]))
        self.assertEqual("submitting", new["state"])
        self.assertEqual(row["role_key"], new["role_key"])
        self.assertNotEqual(row["attempt_id"], new["attempt_id"])
        self.assertEqual(FRESH_HASHES, new["inputs"])
        self.assertEqual(FRESH_HASHES, new["audit"]["inputs"])
        events = self.ledger.events(row["id"])
        self.assertEqual(before_events, events[:-1])
        payload = events[-1]["payload"]
        self.assertEqual("explicit_user_resubmission", events[-1]["event"])
        self.assertEqual(row, payload["prior_application"])
        self.assertEqual(row["audit"], payload["prior_application"]["audit"])
        old_hold = self.stored("uncertain_attempt_reservations")[0]
        self.assertEqual(row["attempt_id"], old_hold["attempt_id"])
        self.assertEqual(before_reservations[0]["counted_at"], old_hold["counted_at"])
        self.assertEqual(1, len(self.stored("applications")))
        self.assertIsNone(new["receipt"])

    def test_existing_unknown_protection_and_confirmed_refusal(self):
        row = self.unknown()
        with self.assertRaises(InvalidTransition):
            self.ledger.retry(row["id"], reason="Uncertain", now=LATER)
        with self.assertRaises(InvalidTransition):
            self.ledger.begin_submission(row["id"], inputs=HASHES, now=LATER)
        self.ledger.confirm(row["id"], receipt=self.receipt(row), now=LATER)
        with self.assertRaises(InvalidTransition):
            self.ledger.begin_explicit_user_resubmission(row["id"], **self.kwargs(row))
        self.assertEqual([], self.stored("uncertain_attempt_reservations"))

    def test_only_exact_unknown_state_and_prior_attempt_are_accepted(self):
        row = self.unknown()
        kwargs = self.kwargs(row)
        kwargs["prior_attempt_id"] = "some-other-attempt"
        with self.assertRaises(InvalidTransition):
            self.ledger.begin_explicit_user_resubmission(row["id"], **kwargs)
        new = self.ledger.begin_explicit_user_resubmission(row["id"], **self.kwargs(row))
        with self.assertRaises(InvalidTransition):
            self.ledger.begin_explicit_user_resubmission(new["id"], **self.kwargs(new))

    def test_old_and_new_holds_count_against_company_caps(self):
        cap = {**COMPANY, "limit": 2}
        row = self.unknown(caps=[cap])
        self.ledger.begin_explicit_user_resubmission(row["id"], **self.kwargs(row))
        with self.assertRaises(QuotaExceeded):
            self.prepare("req-2", caps=[cap], now=LATER)

    def test_quota_failure_rolls_back_snapshot_authorization_and_all_reservations(self):
        # The first cap has space; the second fails after the first old hold was copied.
        row = self.unknown(caps=[BATCH, {**COMPANY, "limit": 1}])
        events = self.ledger.events(row["id"])
        reservations = self.stored("reservations")
        with self.assertRaises(QuotaExceeded):
            self.ledger.begin_explicit_user_resubmission(row["id"], **self.kwargs(row, batch=True))
        self.assertEqual(row, self.ledger.get(row["id"]))
        self.assertEqual(events, self.ledger.events(row["id"]))
        self.assertEqual(reservations, self.stored("reservations"))
        self.assertEqual([], self.stored("uncertain_attempt_reservations"))
        self.assertEqual([], self.stored("used_resubmission_authorizations"))

    def test_new_confirmation_does_not_expire_old_unknown_hold(self):
        cap = {**COMPANY, "limit": 2}
        row = self.unknown(caps=[cap])
        new = self.ledger.begin_explicit_user_resubmission(row["id"], **self.kwargs(row))
        self.ledger.confirm(new["id"], receipt=self.receipt(new), now=LATER)
        much_later = NOW + timedelta(days=1000)
        self.prepare("req-2", caps=[cap], now=much_later)
        with self.assertRaises(QuotaExceeded):
            self.prepare("req-3", caps=[cap], now=much_later)
        self.assertEqual(1, len(self.stored("uncertain_attempt_reservations")))

    def test_new_failure_and_cancel_do_not_release_old_unknown_hold(self):
        cap = {**COMPANY, "limit": 2}
        row = self.unknown(caps=[cap])
        new = self.ledger.begin_explicit_user_resubmission(row["id"], **self.kwargs(row))
        self.ledger.reconcile_not_submitted(new["id"], evidence=self.receipt(new, failure=True), now=LATER)
        self.ledger.retry(new["id"], reason="New attempt explicitly failed", now=LATER)
        self.ledger.cancel(new["id"], reason="Stop current preparation", now=LATER)
        self.prepare("req-2", caps=[cap], now=LATER)
        with self.assertRaises(QuotaExceeded):
            self.prepare("req-3", caps=[cap], now=LATER)
        with self.assertRaises(QuotaExceeded):
            self.ledger.retry(new["id"], reason="Old unknown must still count", now=LATER)

    def test_full_batch_requires_bound_one_attempt_allowance_without_growing_limit(self):
        self.prepare("req-2", caps=[BATCH])
        self.prepare("req-3", caps=[BATCH])
        row = self.unknown(caps=[COMPANY, BATCH])
        with self.assertRaises(QuotaExceeded):
            self.ledger.begin_explicit_user_resubmission(row["id"], **self.kwargs(row))
        new = self.ledger.begin_explicit_user_resubmission(row["id"], **self.kwargs(row, batch=True))
        batch_rule = next(c for c in self.stored("cap_rules") if c["group_name"] == BATCH["group"])
        self.assertEqual(3, batch_rule["cap_limit"])
        with self.assertRaises(QuotaExceeded):
            self.prepare("req-4", caps=[BATCH], now=LATER)
        self.ledger.mark_unknown(new["id"], reason="Still unconfirmed", now=LATER)
        kwargs = self.kwargs(new, when=LATER + timedelta(minutes=5), batch=True)
        kwargs["audit"]["evidence_ref"] = "fixtures/new-audit-2"
        kwargs["authorization"]["evidence_ref"] = "fixtures/user-instruction-2"
        kwargs["batch_allowance_review"]["authorization_ref"] = "fixtures/user-instruction-2"
        with self.assertRaises(QuotaExceeded):
            self.ledger.begin_explicit_user_resubmission(new["id"], **kwargs)

    def test_wrong_stale_or_unbounded_authorization_is_rejected_without_changes(self):
        row = self.unknown()
        mutations = [{"role_key": "wrong"}, {"account": "wrong@example.invalid"},
            {"prior_attempt_id": "wrong"}, {"prior_outcome": "not_submitted"},
            {"additional_attempts": 2}, {"additional_attempts": True}, {"user_quote": ""},
            {"evidence_ref": " "}, {"authorized_at": NOW - timedelta(seconds=1)},
            {"authorized_at": LATER + timedelta(seconds=1)}]
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                kwargs = self.kwargs(row)
                kwargs["authorization"].update(mutation)
                with self.assertRaises(LedgerError):
                    self.ledger.begin_explicit_user_resubmission(row["id"], **kwargs)
                self.assertEqual(row, self.ledger.get(row["id"]))

    def test_audit_requires_fresh_independent_review_of_all_current_hashes(self):
        row = self.unknown()
        mutations = [{"executor": "INDEPENDENT-REVIEWER"}, {"executor": ""},
            {"evidence_ref": "fixtures/original-audit"}, {"reviewed_at": NOW},
            {"reviewed_at": LATER + timedelta(seconds=1)}, {"inputs": None},
            {"checks": dict.fromkeys(CHECKS, 1)}]
        mutations += [{"inputs": {**FRESH_HASHES, key: "f" * 64}} for key in HASHES]
        mutations += [{"checks": {**dict.fromkeys(CHECKS, True), key: False}} for key in CHECKS]
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                kwargs = self.kwargs(row)
                kwargs["audit"].update(mutation)
                with self.assertRaises(LedgerError):
                    self.ledger.begin_explicit_user_resubmission(row["id"], **kwargs)
                self.assertEqual(row, self.ledger.get(row["id"]))

    def test_stale_readback_is_rejected_even_with_fresh_audit(self):
        row = self.unknown()
        for filled in (NOW, LATER + timedelta(seconds=1)):
            kwargs = self.kwargs(row)
            kwargs["filled_at"] = filled
            with self.assertRaises(LedgerError):
                self.ledger.begin_explicit_user_resubmission(row["id"], **kwargs)

    def test_batch_allowance_cannot_exempt_employer_caps_or_change_batch_policy(self):
        row = self.unknown(caps=[COMPANY, BATCH])
        mutations = [{"cap": COMPANY}, {"cap": {**BATCH, "group": "employer-season"}},
            {"cap": {**BATCH, "limit": 4}}, {"cap": {**BATCH, "season": "different"}},
            {"additional_attempts": 2}, {"additional_attempts": True}, {"cap_kind": "company"},
            {"authorization_ref": "another-instruction"}, {"reviewer": "form-executor"},
            {"reviewed_at": NOW}, {"reviewed_at": LATER + timedelta(seconds=1)},
            {"role_key": "wrong"}, {"account": "wrong"}, {"prior_attempt_id": "wrong"},
            {"evidence_ref": ""}]
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                kwargs = self.kwargs(row, batch=True)
                kwargs["batch_allowance_review"].update(mutation)
                with self.assertRaises(LedgerError):
                    self.ledger.begin_explicit_user_resubmission(row["id"], **kwargs)
                self.assertEqual(row, self.ledger.get(row["id"]))
        self.assertEqual([], self.stored("uncertain_attempt_reservations"))

    def test_authorization_cannot_be_reused_for_new_unknown_attempt_or_other_role(self):
        row = self.unknown()
        new = self.ledger.begin_explicit_user_resubmission(row["id"], **self.kwargs(row))
        new = self.ledger.mark_unknown(new["id"], reason="No final receipt", now=LATER)
        for target in (new, self.unknown("req-2")):
            kwargs = self.kwargs(target, when=LATER + timedelta(minutes=5))
            kwargs["audit"]["evidence_ref"] = "fixtures/new-audit-2"
            with self.assertRaisesRegex(LedgerError, "already used"):
                self.ledger.begin_explicit_user_resubmission(target["id"], **kwargs)
        self.assertEqual(1, len(self.stored("used_resubmission_authorizations")))

    def test_old_holds_and_used_authorizations_are_immutable(self):
        row = self.unknown(caps=[COMPANY])
        self.ledger.begin_explicit_user_resubmission(row["id"], **self.kwargs(row))
        with closing(sqlite3.connect(self.path)) as db, db:
            for table, column in (("uncertain_attempt_reservations", "attempt_id"),
                                  ("used_resubmission_authorizations", "evidence_ref")):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("DELETE FROM " + table)
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute("UPDATE " + table + " SET " + column + "='changed'")

    def test_concurrent_explicit_requests_create_only_one_new_attempt(self):
        row = self.unknown(caps=[COMPANY])
        context = multiprocessing.get_context("spawn")
        barrier, queue = context.Barrier(2), context.Queue()
        processes = [context.Process(target=explicit_race_worker,
            args=(str(self.path), row["id"], deepcopy(self.kwargs(row)), barrier, queue)) for _ in range(2)]
        try:
            for process in processes:
                process.start()
            outcomes = sorted(queue.get(timeout=25) for _ in processes)
            for process in processes:
                process.join(timeout=10)
                self.assertEqual(0, process.exitcode)
            self.assertEqual(["InvalidTransition", "ok"], outcomes)
            self.assertEqual(1, len(self.stored("uncertain_attempt_reservations")))
            self.assertEqual(1, len(self.stored("used_resubmission_authorizations")))
            self.assertEqual(1, sum(event["event"] == "explicit_user_resubmission"
                for event in self.ledger.events(row["id"])))
        finally:
            for process in processes:
                if process.is_alive():
                    process.terminate()
                    process.join()
            queue.close()


if __name__ == "__main__":
    unittest.main()
