# Data and state contracts

## Local commands

Run from PROJECT. Commands shown use the standalone layout; prefix source paths with .career-agent/ when installed. All mutable data paths are under PRIVATE:

```sh
python3 career.py inventory
python3 auto_apply/cli.py cv-route --company 'Example Company' --mode original
python3 auto_apply/cli.py plan-form examples/observed-form.json --output .career-private/auto_apply/reports/plan.json
python3 auto_apply/cli.py check-readback examples/readback.json
python3 auto_apply/cli.py account-plan examples/account-observation.json --expected-email candidate@example.invalid
python3 career.py tracker
```

Examples are synthetic and cannot establish real eligibility or receipt evidence. Missing CV paths appear in inventory.missing_source_files. Inventory always has submission_ready=false because it does not inspect a live form.

All further profile/job/resume/state/evidence paths in this document are relative to PRIVATE. Use PRIVATE/auto_apply/state/applications.sqlite for Ledger.

## Form data

Observed fields contain id, label, help, kind, required, section, options and actual value. Keep all dynamic and conditional fields. `fingerprint` binds role/account/form structure; `template_fingerprint` removes the role/account for structural reuse. The readback SHA-256 binds all actual form values and attachment evidence. They are distinct hashes.

An upload carries filename, local_sha256 and selection_evidence_id. Actual upload also carries accepted=true from the current page. A filename alone cannot prove the correct attachment. All steps must have been observed. The final CLI check verifies mechanical consistency; the agent still reads semantic meaning.

## Ledger API

Import `Ledger` from auto_apply/apply_core/ledger.py with auto_apply on the Python module path. `Ledger(path)` initializes a new database when absent.

`prepare(candidate_id, employer, requisition_id, account, inputs, now, caps)` reserves an application. Pass parameters by keyword. `inputs` must contain exactly profile/cv/jd/form as lowercase 64-character SHA-256 values; hash the actual frozen sources, PDF, JD and full readback. `caps=[]` means an actual policy/history check found no applicable caps, never that checks were skipped.

`update_inputs`, `mark_filled`, `verify`, `begin_submission`, `confirm` implement the normal lifecycle. verify requires reviewer, reviewed_at, evidence_ref and all five checks: eligibility, answers, form_readback, materials, authorization. Identify a self-check as such. Code checks structure and binding; external evidence must be real.

`begin_submission` returns a committed attempt before the external final click. A receipt requires role_key, account, observed_at, evidence_type and evidence_ref. Supported types: confirmation_page, portal_application_record, confirmation_email. Preserve the actual evidence.

Use `mark_unknown` for uncertainty and `recover_inflight` after a crash. `reconcile_not_submitted` needs positive portal evidence, then `retry` can reserve anew. `fail_before_submit` and `cancel` release eligible pre-submit reservations. Previously confirmed roles cannot be reset.

`begin_explicit_user_resubmission` is a special path for a user who explicitly requests another attempt after learning the prior result is unknown. It requires the previous attempt, a fresh independent review, newly bound inputs, user authorization evidence and retained uncertain reservations. Consult the full function signature and tests before using it. It is never an automatic retry.

Supported caps use group/limit plus window_days or season. Calendar-month and same-role cooldown logic are not implemented. All timestamps must be timezone-aware. Events are append-only.

## CV variants

prepare-cv requires a canonical ID matching RI-[a-f0-9]{12}, a single confirmed_jobs record, and a full JD file inside job_list referenced in that record's evidence_files. It freezes PDF/TEX, job, professional facts and referenced source metadata. Output lives in auto_apply/cv_variants.

Writer produces tailoring.json: schema_version=1, job_id, writer_agent_id, inputs with original_tex_sha256/original_pdf_sha256/job_sha256/facts_manifest_sha256, requirements with unique IDs and evidence_refs, and changes. Reviewer produces review.json: schema_version=1, job_id, reviewer {agent_id, context: fresh, independent: true}, input_hashes for every original/input/output plus tailoring, checks, verdict, findings, requirement_coverage, reviewed_at.

Checks are factual_fidelity, critical_content, role_identity, constants, extractability, layout. Coverage entries use direct/transferable/unsupported plus a concrete assessment. A pass requires no unresolved blocking/correction finding, distinct writer/reviewer and the actual configured page count from pdfinfo. See test_cv_variants.py for complete synthetic packets. Recompile or source changes invalidate prior bindings.

## Discovery state

See skills/job-search/references/state.md for the exact shard and lock protocol. sync_run.py handles per-run state, provenance and idempotency. The coordinator maintains cross-run index.json, grounded aliases, live history checks and tracker updates. Completed/released runs require a new run ID; interrupted active runs can resume only after inspecting ownership and stopping the previous owner.

daily_progress.py is a read-only counter using schedule.timezone (default UTC). It does not grant application permission or create a schedule. Tests document its expected campaign and receipt formats.
