"""Offline application ledger. This module performs no browser or network actions.

Every mutating method requires an aware datetime (or aware ISO-8601 string) as
``now``. Callers supply SHA-256 hashes for profile, cv, jd, and form. Verification
records certify an external audit; this module cannot establish that a reviewer
actually inspected a page. ``begin_submission`` must commit BEFORE a submit click.
Remote exactly-once delivery is impossible: an uncertain click is held for
reconciliation, never retried automatically.

The form hash must cover the actual readback (values, selected options, conditional
fields, and upload identity), not just a form's layout/schema. Employer IDs and cap
groups must be canonicalized by the planner. Quota counts cover this ledger only;
applications made elsewhere must be reconciled before relying on remaining quota.

API: prepare -> mark_filled -> verify -> begin_submission -> confirm.
Use update_inputs when an artifact changes. mark_unknown/recover_inflight hold
uncertain attempts; reconcile_not_submitted requires explicit portal evidence;
retry then reserves quota again. cancel/fail_before_submit release unused quota.
An explicit, separately evidenced user request can authorize one resubmission of
an unknown attempt through begin_explicit_user_resubmission. It preserves the old
attempt and its quota holds; it does not establish that the old attempt failed.

Caps: {"group": "waymo", "limit": 5, "window_days": 60} or
{"group": "example-role-group", "limit": 1, "season": "summer-2030"}.
Groups are candidate scoped and may span multiple employers. Active reservations
always count; completed submissions count until their rolling window expires.
Caps must be resolved by the caller from current, sourced employer policy.
``caps`` must be provided explicitly; an empty list means a completed policy
review found no applicable cap, not that policy is unknown. Calendar-month caps
and same-role cooldowns are not implemented here and must remain blocked in the
planner. Never approximate six calendar months as 180 days.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import uuid


class LedgerError(ValueError):
    pass


class DuplicateApplication(LedgerError):
    pass


class QuotaExceeded(LedgerError):
    pass


class InvalidTransition(LedgerError):
    pass


class InputsChanged(LedgerError):
    pass


ACTIVE = {"prepared", "filled", "verified", "submitting", "submission_unknown"}
PRE_SUBMIT = {"prepared", "filled", "verified"}
HASH_KEYS = {"profile", "cv", "jd", "form"}
CHECKS = {"eligibility", "answers", "form_readback", "materials", "authorization"}


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise LedgerError(f"{field} must be a nonempty string")
    return value.strip()


def _time(value):
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise LedgerError("Timestamp must be ISO-8601") from exc
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise LedgerError("Timestamp must include an explicit timezone")
    value = value.astimezone(timezone.utc)
    return value.isoformat(timespec="microseconds"), value.timestamp()


def _hashes(inputs):
    if not isinstance(inputs, dict) or set(inputs) != HASH_KEYS:
        raise LedgerError("inputs must contain exactly profile, cv, jd, and form hashes")
    if any(not isinstance(v, str) or re.fullmatch(r"[0-9a-f]{64}", v) is None
           for v in inputs.values()):
        raise LedgerError("Each input must be a lowercase SHA-256 digest")
    return dict(inputs)


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def role_key(candidate_id, employer, requisition_id):
    """Stable deduplication identity. Requisition IDs are compared case-insensitively."""
    values = [_text(v, k).casefold() for k, v in (
        ("candidate_id", candidate_id), ("employer", employer),
        ("requisition_id", requisition_id))]
    return hashlib.sha256(_json(values).encode()).hexdigest()


class Ledger:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.path.is_symlink():
            raise LedgerError("Ledger path may not be a symlink")
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            if not self.path.is_file():
                raise LedgerError("Ledger path must be a regular file")
        else:
            os.close(fd)
        self.path.chmod(0o600)
        with self._connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS applications (
                    id TEXT PRIMARY KEY, role_key TEXT UNIQUE NOT NULL,
                    candidate_id TEXT NOT NULL, employer TEXT NOT NULL,
                    requisition_id TEXT NOT NULL, account TEXT NOT NULL,
                    state TEXT NOT NULL, inputs TEXT NOT NULL, audit TEXT,
                    attempt_id TEXT, receipt TEXT, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL, filled_at TEXT, submitting_at TEXT
                );
                CREATE TABLE IF NOT EXISTS cap_rules (
                    candidate_id TEXT NOT NULL, group_name TEXT NOT NULL,
                    period TEXT NOT NULL, cap_limit INTEGER NOT NULL,
                    window_seconds REAL,
                    PRIMARY KEY (candidate_id, group_name, period)
                );
                CREATE TABLE IF NOT EXISTS reservations (
                    application_id TEXT NOT NULL REFERENCES applications(id),
                    candidate_id TEXT NOT NULL, group_name TEXT NOT NULL,
                    period TEXT NOT NULL, counted_at REAL NOT NULL,
                    active INTEGER NOT NULL,
                    PRIMARY KEY(application_id, group_name, period),
                    FOREIGN KEY(candidate_id, group_name, period)
                        REFERENCES cap_rules(candidate_id, group_name, period)
                );
                CREATE TABLE IF NOT EXISTS events (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    application_id TEXT NOT NULL REFERENCES applications(id),
                    event TEXT NOT NULL, at TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
                    BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
                CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
                    BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
                CREATE TABLE IF NOT EXISTS uncertain_attempt_reservations (
                    application_id TEXT NOT NULL REFERENCES applications(id),
                    attempt_id TEXT NOT NULL, candidate_id TEXT NOT NULL,
                    group_name TEXT NOT NULL, period TEXT NOT NULL,
                    counted_at REAL NOT NULL,
                    PRIMARY KEY(application_id, attempt_id, group_name, period),
                    FOREIGN KEY(candidate_id, group_name, period)
                        REFERENCES cap_rules(candidate_id, group_name, period)
                );
                CREATE TABLE IF NOT EXISTS used_resubmission_authorizations (
                    evidence_ref TEXT PRIMARY KEY,
                    application_id TEXT NOT NULL REFERENCES applications(id),
                    prior_attempt_id TEXT NOT NULL, attempt_id TEXT NOT NULL,
                    used_at TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS uncertain_reservations_no_update
                    BEFORE UPDATE ON uncertain_attempt_reservations
                    BEGIN SELECT RAISE(ABORT, 'uncertain attempt holds are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS uncertain_reservations_no_delete
                    BEFORE DELETE ON uncertain_attempt_reservations
                    BEGIN SELECT RAISE(ABORT, 'uncertain attempt holds are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS authorizations_no_update
                    BEFORE UPDATE ON used_resubmission_authorizations
                    BEGIN SELECT RAISE(ABORT, 'authorization uses are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS authorizations_no_delete
                    BEFORE DELETE ON used_resubmission_authorizations
                    BEGIN SELECT RAISE(ABORT, 'authorization uses are immutable'); END;
            """)

    @contextmanager
    def _connection(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def _transaction(self):
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    @staticmethod
    def _row(db, application_id):
        row = db.execute("SELECT * FROM applications WHERE id=?", (application_id,)).fetchone()
        if row is None:
            raise LedgerError("Unknown application")
        result = dict(row)
        for key in ("inputs", "audit", "receipt"):
            if result[key] is not None:
                result[key] = json.loads(result[key])
        return result

    @staticmethod
    def _event(db, application_id, event, at, payload=None):
        db.execute("INSERT INTO events(application_id,event,at,payload) VALUES(?,?,?,?)",
                   (application_id, event, at, _json(payload or {})))

    @staticmethod
    def _chronology(row, stamp):
        if stamp < row["updated_at"]:
            raise LedgerError("now may not precede the latest application event")

    @staticmethod
    def _check_cap(db, candidate, group, period, limit, window, seconds, exclude=None):
        # In-flight reservations count even after a nominal rolling window. A
        # completed attempt's window starts at begin_submission, not preparation.
        count = db.execute("""
            SELECT count(*) FROM reservations r JOIN applications a ON a.id=r.application_id
            WHERE r.candidate_id=? AND r.group_name=? AND r.period=? AND r.active=1
            AND (? IS NULL OR r.application_id != ?)
            AND (a.state != 'submitted_confirmed' OR ? IS NULL OR r.counted_at > ?)
        """, (candidate, group, period, exclude, exclude, window,
                seconds - window if window is not None else 0)).fetchone()[0]
        # A later attempt's confirmation/release must never resolve an earlier
        # uncertain click. These holds deliberately neither expire nor honor
        # exclude: exclude refers only to the canonical application's current hold.
        count += db.execute("""SELECT count(*) FROM uncertain_attempt_reservations
            WHERE candidate_id=? AND group_name=? AND period=?""",
            (candidate, group, period)).fetchone()[0]
        if count >= limit:
            raise QuotaExceeded(f"Application cap reached for {group} ({limit})")

    @staticmethod
    def _cap(cap):
        if not isinstance(cap, dict) or set(cap) not in (
            {"group", "limit", "window_days"}, {"group", "limit", "season"}
        ):
            raise LedgerError("Cap requires group, limit and exactly one of window_days/season")
        group = _text(cap["group"], "cap group").casefold()
        limit = cap["limit"]
        if type(limit) is not int or limit < 1:
            raise LedgerError("Cap limit must be a positive integer")
        if "season" in cap:
            return group, "season:" + _text(cap["season"], "season"), limit, None
        days = cap["window_days"]
        if type(days) not in (int, float) or not math.isfinite(days) or days <= 0:
            raise LedgerError("window_days must be a finite positive number")
        return group, "rolling", limit, days * 86400

    def prepare(self, *, candidate_id, employer, requisition_id, account, inputs, now, caps=None):
        """Create a unique application and reserve all cap groups atomically."""
        stamp, seconds = _time(now)
        inputs = _hashes(inputs)
        candidate = _text(candidate_id, "candidate_id").casefold()
        key = role_key(candidate, employer, requisition_id)
        account = _text(account, "account").casefold()
        if caps is None:
            raise LedgerError("Provide reviewed caps explicitly; unknown policy must not imply no cap")
        caps = tuple(caps)
        parsed = [self._cap(cap) for cap in caps]
        if len({(c[0], c[1]) for c in parsed}) != len(parsed):
            raise LedgerError("Duplicate cap group/period")
        application_id = str(uuid.uuid4())
        with self._transaction() as db:
            if db.execute("SELECT id FROM applications WHERE role_key=?", (key,)).fetchone():
                raise DuplicateApplication("Application exists; inspect its state and use controlled retry")
            for group, period, limit, window in parsed:
                existing = db.execute("""SELECT cap_limit,window_seconds FROM cap_rules
                    WHERE candidate_id=? AND group_name=? AND period=?""",
                    (candidate, group, period)).fetchone()
                if existing and tuple(existing) != (limit, window):
                    raise LedgerError("Cap configuration changed; reconcile policy before reserving")
                db.execute("INSERT OR IGNORE INTO cap_rules VALUES(?,?,?,?,?)",
                           (candidate, group, period, limit, window))
                self._check_cap(db, candidate, group, period, limit, window, seconds)
            db.execute("""INSERT INTO applications
                (id,role_key,candidate_id,employer,requisition_id,account,state,inputs,created_at,updated_at)
                VALUES(?,?,?,?,?,?,'prepared',?,?,?)""",
                (application_id, key, candidate, employer.strip(), requisition_id.strip(), account,
                 _json(inputs), stamp, stamp))
            for group, period, limit, window in parsed:
                db.execute("INSERT INTO reservations VALUES(?,?,?,?,?,1)",
                           (application_id, candidate, group, period, seconds))
            self._event(db, application_id, "prepared", stamp, {"inputs": inputs, "caps": list(caps)})
            result = self._row(db, application_id)
        return result

    def get(self, application_id):
        with self._connection() as db:
            return self._row(db, application_id)

    def events(self, application_id):
        with self._connection() as db:
            self._row(db, application_id)
            return [{**dict(row), "payload": json.loads(row["payload"])} for row in db.execute(
                "SELECT * FROM events WHERE application_id=? ORDER BY sequence", (application_id,))]

    def update_inputs(self, application_id, *, inputs, now):
        """Changes revoke verification and require a fresh fill/readback/audit."""
        stamp, _ = _time(now)
        inputs = _hashes(inputs)
        with self._transaction() as db:
            row = self._row(db, application_id)
            self._chronology(row, stamp)
            if row["state"] not in PRE_SUBMIT:
                raise InvalidTransition("Cannot change artifacts after submission began or while inactive")
            if row["inputs"] != inputs:
                db.execute("""UPDATE applications SET inputs=?,audit=NULL,state='prepared',
                    filled_at=NULL,updated_at=? WHERE id=?""", (_json(inputs), stamp, application_id))
                self._event(db, application_id, "verification_revoked", stamp, {"inputs": inputs})
            return self._row(db, application_id)

    def _invalidate_mismatch(self, db, row, inputs, stamp):
        if row["inputs"] == inputs:
            return False
        db.execute("""UPDATE applications SET audit=NULL,state='prepared',filled_at=NULL,updated_at=?
            WHERE id=?""", (stamp, row["id"]))
        self._event(db, row["id"], "verification_revoked", stamp,
                    {"reason": "observed inputs changed", "observed_inputs": inputs})
        return True

    def mark_filled(self, application_id, *, inputs, now):
        stamp, _ = _time(now)
        inputs = _hashes(inputs)
        with self._transaction() as db:
            row = self._row(db, application_id)
            self._chronology(row, stamp)
            if row["state"] not in PRE_SUBMIT:
                raise InvalidTransition("Only active preparations can be filled")
            changed = self._invalidate_mismatch(db, row, inputs, stamp)
            if not changed:
                db.execute("UPDATE applications SET state='filled',audit=NULL,filled_at=?,updated_at=? WHERE id=?",
                           (stamp, stamp, application_id))
                self._event(db, application_id, "filled", stamp, {"inputs": inputs})
            result = self._row(db, application_id)
        if changed:
            raise InputsChanged("Inputs changed; update_inputs and repeat fill/readback")
        return result

    def verify(self, application_id, *, inputs, audit, now):
        """Persist external audit evidence; all critical checks must be literal True."""
        stamp, _ = _time(now)
        inputs = _hashes(inputs)
        if not isinstance(audit, dict):
            raise LedgerError("audit must be a mapping")
        reviewer = _text(audit.get("reviewer"), "reviewer")
        evidence = _text(audit.get("evidence_ref"), "audit evidence_ref")
        reviewed, _ = _time(audit.get("reviewed_at"))
        if reviewed > stamp:
            raise LedgerError("Audit timestamp cannot be in the future")
        checks = audit.get("checks")
        if not isinstance(checks, dict) or not CHECKS.issubset(checks) or any(checks[k] is not True for k in CHECKS):
            raise LedgerError("Every required audit check must pass")
        record = {"reviewer": reviewer, "reviewed_at": reviewed, "evidence_ref": evidence,
                  "checks": checks, "inputs": inputs, "audit_id": str(uuid.uuid4())}
        with self._transaction() as db:
            row = self._row(db, application_id)
            self._chronology(row, stamp)
            if row["state"] != "filled":
                raise InvalidTransition("A current form readback is required before verification")
            changed = self._invalidate_mismatch(db, row, inputs, stamp)
            if not changed:
                if reviewed < row["filled_at"]:
                    raise LedgerError("Audit must inspect the latest filled form")
                db.execute("UPDATE applications SET state='verified',audit=?,updated_at=? WHERE id=?",
                           (_json(record), stamp, application_id))
                self._event(db, application_id, "verified", stamp, record)
            result = self._row(db, application_id)
        if changed:
            raise InputsChanged("Audit input hashes changed; verification revoked")
        return result

    def begin_submission(self, application_id, *, inputs, now):
        """Commit an attempt ID before the caller clicks Submit. Never performs a click."""
        stamp, seconds = _time(now)
        inputs = _hashes(inputs)
        with self._transaction() as db:
            row = self._row(db, application_id)
            self._chronology(row, stamp)
            if row["state"] != "verified":
                raise InvalidTransition("Submission requires current verified state; no uncertain retries")
            changed = self._invalidate_mismatch(db, row, inputs, stamp)
            if not changed:
                if not row["audit"] or row["audit"]["inputs"] != inputs:
                    raise LedgerError("Verification is missing or bound to different inputs")
                attempt = str(uuid.uuid4())
                db.execute("""UPDATE applications SET state='submitting',attempt_id=?,submitting_at=?,
                    updated_at=? WHERE id=?""", (attempt, stamp, stamp, application_id))
                db.execute("UPDATE reservations SET counted_at=? WHERE application_id=? AND active=1",
                           (seconds, application_id))
                self._event(db, application_id, "submitting", stamp, {"attempt_id": attempt})
            result = self._row(db, application_id)
        if changed:
            raise InputsChanged("Inputs changed immediately before submission; verification revoked")
        return result

    def begin_explicit_user_resubmission(self, application_id, *, prior_attempt_id,
                                        inputs, filled_at, audit, authorization, now,
                                        batch_allowance_review=None):
        """Atomically reserve ONE explicitly requested repeat of an unknown attempt.

        This is not automatic retry or failure reconciliation. The caller must
        supply a fresh actual readback and independent, hash-bound audit, plus a
        new user instruction acknowledging the exact unknown attempt. The return
        value is already ``submitting`` and must commit before the one final click.

        ``authorization`` requires role_key, account, prior_attempt_id,
        prior_outcome='submission_unknown', additional_attempts=1, user_quote,
        authorized_at, and a globally unused evidence_ref. ``audit`` uses verify's
        fields plus exact inputs and distinct executor/reviewer identities.

        Optional ``batch_allowance_review`` requires role_key, account,
        prior_attempt_id, authorization_ref, cap_kind='user_batch', additional_attempts=1,
        cap (the unchanged current seasonal cap), reviewer, reviewed_at, evidence_ref.
        Only explicitly named pilot<N>-... or batch:... seasonal groups qualify.
        The allowance applies to this transaction only; shared limits do not grow.
        Employer caps, including all rolling caps, remain enforced without exemption.

        Old unknown holds are immutable and conservative even after a new receipt
        or failure. No old-attempt reconciliation is implied or implemented here.
        As with verify, evidence contents and genuine reviewer independence must
        be established by the caller; this module checks structure and binding.
        """
        stamp, seconds = _time(now)
        filled, _ = _time(filled_at)
        prior_attempt_id = _text(prior_attempt_id, "prior_attempt_id")
        inputs = _hashes(inputs)
        if not isinstance(audit, dict) or not isinstance(authorization, dict):
            raise LedgerError("Fresh audit and explicit user authorization are required")
        reviewer = _text(audit.get("reviewer"), "reviewer")
        executor = _text(audit.get("executor"), "executor")
        if reviewer.casefold() == executor.casefold():
            raise LedgerError("Resubmission requires an independent reviewer")
        reviewed, _ = _time(audit.get("reviewed_at"))
        audit_ref = _text(audit.get("evidence_ref"), "audit evidence_ref")
        if _hashes(audit.get("inputs")) != inputs:
            raise InputsChanged("Resubmission audit must bind the current input hashes")
        checks = audit.get("checks")
        if (not isinstance(checks, dict) or not CHECKS.issubset(checks)
                or any(checks[key] is not True for key in CHECKS)):
            raise LedgerError("Every required audit check must pass")
        if not filled <= reviewed <= stamp:
            raise LedgerError("Audit must follow the fresh readback and cannot be in the future")
        authorized, _ = _time(authorization.get("authorized_at"))
        auth_ref = _text(authorization.get("evidence_ref"), "authorization evidence_ref")
        user_quote = _text(authorization.get("user_quote"), "user_quote")
        if (authorization.get("prior_outcome") != "submission_unknown"
                or type(authorization.get("additional_attempts")) is not int
                or authorization["additional_attempts"] != 1):
            raise LedgerError("User authorization must acknowledge uncertainty and request exactly one attempt")
        record = {"reviewer": reviewer, "executor": executor, "reviewed_at": reviewed,
                  "evidence_ref": audit_ref, "checks": checks, "inputs": inputs,
                  "audit_id": str(uuid.uuid4())}
        with self._transaction() as db:
            row = self._row(db, application_id)
            self._chronology(row, stamp)
            if (row["state"] != "submission_unknown" or row["attempt_id"] != prior_attempt_id
                    or row["receipt"] is not None):
                raise InvalidTransition("Only the exact still-unknown, unconfirmed attempt may be resubmitted")
            if db.execute("SELECT 1 FROM events WHERE application_id=? AND event='submitted_confirmed'",
                          (application_id,)).fetchone():
                raise InvalidTransition("An application with confirmation history cannot be resubmitted")
            if not row["updated_at"] <= authorized <= filled <= stamp or filled <= row["submitting_at"]:
                raise LedgerError("Authorization and readback must be fresh after the recorded unknown attempt")
            for evidence in (authorization, batch_allowance_review):
                if evidence is None:
                    continue
                if (not isinstance(evidence, dict) or evidence.get("role_key") != row["role_key"]
                        or evidence.get("prior_attempt_id") != prior_attempt_id
                        or _text(evidence.get("account"), "evidence account").casefold() != row["account"]):
                    raise LedgerError("Resubmission evidence must identify this role, account, and prior attempt")
            if db.execute("SELECT 1 FROM used_resubmission_authorizations WHERE evidence_ref=?",
                          (auth_ref,)).fetchone():
                raise LedgerError("This explicit user authorization was already used")
            for event in db.execute("SELECT event,payload FROM events WHERE application_id=?",
                                    (application_id,)):
                payload = json.loads(event["payload"])
                prior_audit = payload if event["event"] == "verified" else payload.get("audit", {})
                if prior_audit.get("evidence_ref") == audit_ref:
                    raise LedgerError("Resubmission requires new audit evidence")
            authorization_record = {
                "role_key": row["role_key"], "account": row["account"],
                "prior_attempt_id": prior_attempt_id, "prior_outcome": "submission_unknown",
                "additional_attempts": 1, "user_quote": user_quote,
                "authorized_at": authorized, "evidence_ref": auth_ref,
            }
            allowance = None
            if batch_allowance_review is not None:
                review = batch_allowance_review
                cap = self._cap(review.get("cap"))
                cap_reviewer = _text(review.get("reviewer"), "batch reviewer")
                cap_reviewed, _ = _time(review.get("reviewed_at"))
                if (review.get("cap_kind") != "user_batch" or cap[3] is not None
                        or re.match(r"^(pilot[0-9]+-|batch:)", cap[0]) is None
                        or type(review.get("additional_attempts")) is not int
                        or review["additional_attempts"] != 1
                        or review.get("authorization_ref") != auth_ref
                        or cap_reviewer.casefold() == executor.casefold()
                        or not authorized <= cap_reviewed <= stamp):
                    raise LedgerError("Batch allowance must independently review exactly one user-authorized extra attempt")
                allowance = {**review, "reviewer": cap_reviewer, "reviewed_at": cap_reviewed,
                             "evidence_ref": _text(review.get("evidence_ref"), "batch evidence_ref")}
            reservations = [dict(item) for item in db.execute("""
                SELECT r.*,c.cap_limit,c.window_seconds FROM reservations r JOIN cap_rules c
                ON r.candidate_id=c.candidate_id AND r.group_name=c.group_name AND r.period=c.period
                WHERE r.application_id=?""", (application_id,))]
            if any(item["active"] != 1 for item in reservations):
                raise LedgerError("Unknown attempt must retain all of its active cap reservations")
            if allowance is not None and not any(
                    (item["group_name"], item["period"], item["cap_limit"], item["window_seconds"]) == cap
                    for item in reservations):
                raise LedgerError("Batch allowance does not match an unchanged current reservation cap")
            for item in reservations:
                db.execute("INSERT INTO uncertain_attempt_reservations VALUES(?,?,?,?,?,?)",
                           (application_id, prior_attempt_id, item["candidate_id"], item["group_name"],
                            item["period"], item["counted_at"]))
                limit = item["cap_limit"]
                if allowance is not None and (item["group_name"], item["period"]) == cap[:2]:
                    limit += 1
                self._check_cap(db, row["candidate_id"], item["group_name"], item["period"],
                                limit, item["window_seconds"], seconds, application_id)
            attempt = str(uuid.uuid4())
            db.execute("INSERT INTO used_resubmission_authorizations VALUES(?,?,?,?,?)",
                       (auth_ref, application_id, prior_attempt_id, attempt, stamp))
            self._event(db, application_id, "explicit_user_resubmission", stamp,
                        {"prior_application": row, "prior_reservations": reservations,
                         "authorization": authorization_record, "audit": record,
                         "batch_allowance_review": allowance, "attempt_id": attempt,
                         "filled_at": filled})
            db.execute("""UPDATE applications SET state='submitting',inputs=?,audit=?,filled_at=?,
                attempt_id=?,submitting_at=?,receipt=NULL,updated_at=? WHERE id=?""",
                (_json(inputs), _json(record), filled, attempt, stamp, stamp, application_id))
            db.execute("UPDATE reservations SET counted_at=? WHERE application_id=? AND active=1",
                       (seconds, application_id))
            return self._row(db, application_id)

    def mark_unknown(self, application_id, *, reason, now):
        stamp, _ = _time(now)
        reason = _text(reason, "reason")
        with self._transaction() as db:
            row = self._row(db, application_id)
            self._chronology(row, stamp)
            if row["state"] not in {"submitting", "submission_unknown"}:
                raise InvalidTransition("Only an attempted submission can have an unknown outcome")
            db.execute("UPDATE applications SET state='submission_unknown',updated_at=? WHERE id=?",
                       (stamp, application_id))
            self._event(db, application_id, "submission_unknown", stamp, {"reason": reason})
            return self._row(db, application_id)

    @staticmethod
    def _evidence(row, evidence, now, kinds):
        if not isinstance(evidence, dict):
            raise LedgerError("Evidence must be a mapping")
        if evidence.get("role_key") != row["role_key"]:
            raise LedgerError("Evidence must identify this candidate/employer/requisition")
        if _text(evidence.get("account"), "evidence account").casefold() != row["account"]:
            raise LedgerError("Evidence account does not match")
        observed, _ = _time(evidence.get("observed_at"))
        if not row["submitting_at"] or not row["submitting_at"] <= observed <= now:
            raise LedgerError("Evidence timestamp must be at/after the attempt and no later than now")
        if evidence.get("evidence_type") not in kinds:
            raise LedgerError("Unrecognized evidence type")
        _text(evidence.get("evidence_ref"), "evidence_ref")
        return {**evidence, "observed_at": observed}

    def confirm(self, application_id, *, receipt, now):
        """Require role/account/time-linked confirmation evidence, not a clicked-button report."""
        stamp, _ = _time(now)
        with self._transaction() as db:
            row = self._row(db, application_id)
            self._chronology(row, stamp)
            if row["state"] not in {"submitting", "submission_unknown"}:
                raise InvalidTransition("Confirmation requires a recorded attempt")
            evidence = self._evidence(row, receipt, stamp,
                {"confirmation_page", "portal_application_record", "confirmation_email"})
            db.execute("UPDATE applications SET state='submitted_confirmed',receipt=?,updated_at=? WHERE id=?",
                       (_json(evidence), stamp, application_id))
            self._event(db, application_id, "submitted_confirmed", stamp, evidence)
            return self._row(db, application_id)

    def reconcile_not_submitted(self, application_id, *, evidence, now):
        """Release an uncertain attempt only with explicit failure or employer confirmation.

        Missing email, timeout, or absence from a possibly delayed portal is not proof.
        A subsequent retry still requires a fresh fill/readback and audit.
        """
        stamp, _ = _time(now)
        with self._transaction() as db:
            row = self._row(db, application_id)
            self._chronology(row, stamp)
            if row["state"] not in {"submitting", "submission_unknown"}:
                raise InvalidTransition("Only an uncertain attempt needs reconciliation")
            proof = self._evidence(row, evidence, stamp,
                                  {"explicit_submission_failure", "employer_confirms_not_received"})
            if evidence.get("outcome") != "not_submitted":
                raise LedgerError("Reconciliation must explicitly establish not_submitted")
            db.execute("""UPDATE applications SET state='failed_before_submit',audit=NULL,
                filled_at=NULL,updated_at=? WHERE id=?""", (stamp, application_id))
            db.execute("UPDATE reservations SET active=0 WHERE application_id=?", (application_id,))
            self._event(db, application_id, "reconciled_not_submitted", stamp, proof)
            return self._row(db, application_id)

    def _release(self, application_id, state, reason, now):
        stamp, _ = _time(now)
        reason = _text(reason, "reason")
        with self._transaction() as db:
            row = self._row(db, application_id)
            self._chronology(row, stamp)
            if row["state"] not in PRE_SUBMIT:
                raise InvalidTransition("An attempted submission cannot be released without reconciliation")
            db.execute("UPDATE applications SET state=?,audit=NULL,filled_at=NULL,updated_at=? WHERE id=?",
                       (state, stamp, application_id))
            db.execute("UPDATE reservations SET active=0 WHERE application_id=?", (application_id,))
            self._event(db, application_id, state, stamp, {"reason": reason})
            return self._row(db, application_id)

    def fail_before_submit(self, application_id, *, reason, now):
        return self._release(application_id, "failed_before_submit", reason, now)

    def cancel(self, application_id, *, reason, now):
        return self._release(application_id, "cancelled", reason, now)

    def retry(self, application_id, *, reason, now):
        """Explicitly reactivate a safely failed/cancelled application with quota checks."""
        stamp, seconds = _time(now)
        reason = _text(reason, "reason")
        with self._transaction() as db:
            row = self._row(db, application_id)
            self._chronology(row, stamp)
            if row["state"] not in {"failed_before_submit", "cancelled"}:
                raise InvalidTransition("Cannot retry pending, uncertain, or confirmed applications")
            caps = db.execute("""SELECT r.group_name,r.period,c.cap_limit,c.window_seconds
                FROM reservations r JOIN cap_rules c ON r.candidate_id=c.candidate_id
                AND r.group_name=c.group_name AND r.period=c.period WHERE r.application_id=?""",
                (application_id,)).fetchall()
            for cap in caps:
                self._check_cap(db, row["candidate_id"], cap["group_name"], cap["period"],
                                cap["cap_limit"], cap["window_seconds"], seconds, application_id)
            db.execute("UPDATE reservations SET active=1,counted_at=? WHERE application_id=?",
                       (seconds, application_id))
            db.execute("""UPDATE applications SET state='prepared',audit=NULL,filled_at=NULL,
                attempt_id=NULL,submitting_at=NULL,receipt=NULL,updated_at=? WHERE id=?""",
                (stamp, application_id))
            self._event(db, application_id, "retry_prepared", stamp, {"reason": reason})
            return self._row(db, application_id)

    def recover_inflight(self, *, now, started_before):
        """Mark abandoned submitting attempts unknown. Call only after worker ownership ends.

        started_before is an aware cutoff chosen by the caller. This is not a lease
        timeout: a live browser worker must be stopped/reconciled before recovery.
        """
        stamp, _ = _time(now)
        cutoff, _ = _time(started_before)
        if cutoff > stamp:
            raise LedgerError("Recovery cutoff cannot be in the future")
        recovered = []
        with self._transaction() as db:
            rows = db.execute("SELECT * FROM applications WHERE state='submitting' AND submitting_at<=?",
                              (cutoff,)).fetchall()
            for row in rows:
                self._chronology(row, stamp)
                db.execute("UPDATE applications SET state='submission_unknown',updated_at=? WHERE id=?",
                           (stamp, row["id"]))
                self._event(db, row["id"], "submission_unknown", stamp,
                            {"reason": "abandoned in-flight attempt recovered; no automatic retry"})
                recovered.append(row["id"])
        return recovered
