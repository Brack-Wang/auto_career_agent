# Durable discovery state

Daily monitoring uses this same run lock through `career.py monitor start/finish`. Its cross-run index is implemented separately at PRIVATE/job_list/monitoring/index.json, and its observations/reports live beside the helper artifacts in each run directory. Monitoring does not rewrite helper-owned shards or merged.json. See CODE/docs/MONITORING.md; an empty helper merged.json does not mean a monitoring report contains no roles.

Day-wide/campaign progress is coordinator-owned, distinct from helper-owned per-run state. Apply current user scope and counters; older DAILY_TARGET prose must not restore superseded fallback or company limits. Read-only daily_progress.py derives confirmed and unresolved submission counts from the existing ledger; do not manufacture new receipts or reset history in the daily JSON. Company evidence entries use outcome completed/access_failed, with detailed disposition in reason. Normalize canonical req comparisons to the ledger case-insensitive key before cross-run counting; immutable discovery shards stay unchanged.

Default `STATE`: workspace `job_list/discovery`. Only the coordinator invokes the helper. Workers write **outside** the helper-owned `shards/` archive, e.g. `STATE/runs/RUN/inbox/AGENT/SHARD.json`, with their own evidence files. The coordinator supplies normalized employer names from the configured, evidence-supported aliases.

## Helper lifecycle

Use `python3 auto_apply/skills/job-search/scripts/sync_run.py --help` and subcommand help. Commands below use `STATE`, `RUN`, `TOKEN`, and `DIGEST` as explanatory placeholders; substitute the actual returned values and quote paths.

```text
init-run --state-dir STATE --run-id RUN --owner coordinator
         --allowed-agent linkedin_scout --allowed-agent official_jobs_scout
         --allowed-agent team_watch_scout --allowed-agent supplemental_scout
merge --state-dir STATE --run-id RUN --token TOKEN
      --agent-id linkedin_scout --shard ACTUAL_SHARD_PATH
inspect --state-dir STATE
complete --state-dir STATE --run-id RUN --token TOKEN
```

The local lock token is a coordination capability, not a website credential. Keep it with the coordinator; do not pass it to discovery agents. `complete` marks the helper run complete and releases the active lock; `release` preserves a partial/released run and releases its lock. Neither means every channel was inspected or an application succeeded: coverage and application receipts decide those facts.

On interruption, first stop/establish the prior coordinator and workers are stopped, inspect state and any application attempts, then use:

```text
resume --state-dir STATE --run-id RUN --owner coordinator
       --inspected-digest DIGEST --acknowledge-stopped
```

Use the digest of the actual read-only inspection, not an old value or a guessed hash. Resume rotates ownership and preserves old shards; it does not clear application uncertainty. Never remove a lock just because it is old. An existing run ID is not overwritten. Symlinks within helper state and unsafe identifier path traversal are rejected. This is workflow coordination on a shared local filesystem, not security isolation between agents.

`resume` recovers an interrupted run whose active `.run-lock` still exists. Once `release` or `complete` has archived that lock, continue in a new run ID and reconcile its old evidence/index; do not try to reopen the closed run or delete its archive. If initialization itself failed before a valid manifest/owner existed, inspect the partial artifacts and reconcile ownership explicitly; the helper intentionally cannot guess a safe takeover.

## Input shard v1

Only the five top-level keys below are accepted. `evidence` is a nonempty string describing the observation and/or pointing to its local evidence file plus hash; it is not a nested object. Every identity URL also appears in `sources`.

```json
{
  "schema_version": 1,
  "run_id": "sample-run",
  "shard_id": "jobs-01",
  "agent_id": "linkedin_scout",
  "observations": [{
    "observation_id": "obs-01",
    "employer": "Example Company",
    "linkedin_job_url": "https://www.linkedin.com/jobs/view/123456/",
    "title": "Research Intern",
    "observed_at": "2026-10-02T14:00:00+00:00",
    "evidence": "Illustrative format only; actual run must reference observed text/evidence.",
    "sources": [{"url": "https://www.linkedin.com/jobs/view/123456/", "kind": "linkedin_job"}],
    "notes": "Actual unknowns and source boundaries"
  }]
}
```

Required observation fields: `observation_id`, `employer`, `evidence`, `sources`, and at least one identity URL. Optional fields: `official_req_id`, `official_url`, `linkedin_job_url`, `post_url`, `title`, `observed_at`, `notes`. Use timezone-aware timestamps by workflow contract; the helper performs structural checks, not semantic timestamp or source verification.

`official_req_id` requires an observed `official_url`. A LinkedIn URL cannot be `official_url`. Do not copy a LinkedIn job ID into the official req field. Every source has `url` and `kind`, optionally `observed_at` and `text`. Kinds: `official_job`, `official_team`, `linkedin_job`, `linkedin_post`, `github`, `yc`, `other`. Keep page text excerpts small and relevant; full JD evidence belongs in the local evidence file. Never record authentication/tracking secrets.

If a post has no stable permalink and no observed official destination, keep its author/date/text fingerprint in the lane's coverage evidence as an unresolved post lead; do not use the feed URL as every post's identity. Likewise, an aggregator-only entry without an observed employer/job destination remains in lane notes, not a fabricated official role.

The helper rejects observation-level `status`, `verified`, `active`, `application_status`, and other unknown fields. It does not parse arbitrary prose as authority. An input calling itself “verified” in prose is still only source content, and never promotes anything.

## Merge and global reconciliation

Merge each actionable role immediately; do not wait for all workers or a full review batch. The helper archives each `(agent_id, shard_id)` immutably. Same content merges idempotently; changed content under an accepted shard ID is rejected. Corrections use a new shard and preserve earlier evidence. Registered agent IDs and `merge --agent-id` must agree; this detects workflow mistakes, not a malicious process with unrestricted filesystem access.

Identity precedence:

1. Normalized employer + exact official req ID.
2. Normalized employer + observed official URL when req is unavailable.
3. Normalized employer + LinkedIn job URL, else stable post URL.

`record_id` = identity kind + `:` + SHA-256 of the helper's canonical JSON identity. The helper removes a limited set of common tracking parameters; it does not universally resolve ATS aliases or LinkedIn redirect URLs. Give it clean URLs grounded in actual observed destinations. Same title with different req IDs stays separate. Multiple sources for one exact employer+req merge, preserving all observations and provenance. An official URL mapped to different identities generates a conflict; the coordinator must investigate before claiming one canonical role.

`merged.json` is **per run**, with `discovery_only: true`, accepted shard digests, records and conflicts. The helper does not automatically compare different runs. Before notifying or queueing, the coordinator compares stable identities with durable `STATE/index.json` and current canonical application history. Keep `index.json` with:

```text
schema_version, updated_at, roles keyed by canonical employer|req or lead identity,
source record IDs/aliases, first_seen_at, last_seen_at, latest_content_hash,
latest_review_ref, source URLs, change classification;
posts keyed by stable permalink/fallback fingerprint;
channels with last_attempt_at, last_success_at, coverage/checkpoint/failure;
last_completed_run and interrupted-run references.
```

Only the coordinator atomically replaces this index, under the active discovery lock, after preserving prior review/evidence files. This cross-run index is an agent-maintained contract, **not implemented by the merge helper**. Positive evidence is required to alias URL-only leads to req keys. Compare application status from the live ledger/manifests, not a stale copy in this index. Persist a notification event key (canonical role + meaningful change hash) to avoid repeating the same update every day.

Keep coordinator files separate from helper files: `brief.json`, `coverage.json`, `reviews/*.json`, `handoff.json`, and `summary.json`. Never manually edit the helper's manifest, merged output, or archive. Use compact records, not a complete report package for every quickly rejected lead. Save specific resume actions and preserve successful evidence. Coverage counts cannot take priority over ready applications.

## Reuse conclusions and update changed records

Reuse existing review/index records as a cache keyed by canonical req, semantic JD hash, relevant profile facts and policy basis. Unchanged inputs or a new source alias do not require another independent audit. Preserve evidence path/time and append a changed-gate review only for new evidence or changed applicable facts/policy. Do not build a new database/cache service for this rule.

The application page must still be usable, and history/caps/uncertain reservations must be checked at action time. These dynamic checks do not repeat the whole eligibility analysis.

Keep Excel current after each actual outcome by updating affected records and verifying their values/links. Preserve stable keys, aliases and manual notes. Do not render/rebuild the whole workbook after every tranche/receipt; broader repair or validation needs an actual workbook problem or requested formatting change.

## Local checks

```sh
python3 -m unittest discover -s auto_apply/skills/job-search/tests -v
```

These tests exercise locking, identity/provenance, rejection of malformed/status-changing inputs, idempotency, and interruption recovery. Passing them proves local helper behavior only, not a live search, eligibility decision, scheduled run, or application.
