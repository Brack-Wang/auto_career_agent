# Daily resume-based monitoring on LinkedIn and X

This workflow combines the current user's confirmed resume/profile with daily LinkedIn and X discovery, official opening checks and a durable local digest. Python maintains state. The host agent interprets the resume, operates supported search/browser tools and registers the task with its scheduler. A fresh install is disabled and contains no prior user's account, queries, preferences or schedule.

## New-user setup

After ordinary onboarding, offer daily monitoring as an optional next step. If requested, establish the time and IANA timezone, target roles/regions, channels and desired shortlist length. Reuse values the user already gave. Timezones belong to the receiving user; do not inherit the machine owner's previous schedule. Clarify only genuinely missing choices.

Record the actual discovery instruction through the onboarding `authorize` command if the current scope does not already allow it. Monitoring can coexist with other authorized career workflows, but its scheduled run remains discovery-only. Read the private permissions and monitoring setting again at every run.

The agent writes PRIVATE/intake/monitoring-request.json. This is an illustrative structure; replace the instruction/reference with actual evidence, and choose the user's time and timezone:

```json
{
  "enabled": true,
  "timezone": "Etc/UTC",
  "daily_time": "09:00",
  "channels": ["linkedin_jobs", "linkedin_posts", "linkedin_feed", "x_posts"],
  "initial_lookback_days": 7,
  "overlap_hours": 48,
  "shortlist_limit": 10,
  "watch_urls": [],
  "user_instruction": "Replace with the actual user request for recurring monitoring",
  "conversation_ref": "Replace with the actual message reference"
}
```

```sh
python3 career.py monitor configure --file .career-private/intake/monitoring-request.json
python3 career.py monitor scheduler-prompt
```

For an installed project, prefix `career.py` with `.career-agent/`. A shortlist limit is a maximum report length, not a quota that licenses weak matches or fabricated openings. `watch_urls` is optional and contains observed public employer/team recruiting URLs, including selected X accounts. Do not infer contacts from a resume or automatically follow accounts.

## Check Chrome before activation

Follow [BROWSER_SETUP.md](BROWSER_SETUP.md) to connect the official ChatGPT browser extension to the intended Chrome profile and verify LinkedIn/X sign-ins. Perform a bounded first search on each enabled channel and record actual coverage before activating the requested schedule. Resolve missing sign-ins through the host manual handoff. Keep setup paused or unregistered while required channels are blocked unless the user requests partial coverage.

## Register through the host scheduler

Read the generated private `auto_apply/reports/monitor-scheduler-prompt.txt` and returned daily time/timezone. Discover the host's supported scheduler tools. Inspect existing matching tasks and update rather than duplicate them. In Codex, use `automation_update` and its current schema; use its default task type unless the user asks for a standalone project task. Preserve existing fields, notification preferences and the receiving user's instruction scope. Use an aware daily local-time schedule that handles daylight saving correctly; verify the returned time and timezone. Do not edit scheduler storage directly or substitute an unauthenticated browser daemon.

If the host cannot represent the requested timezone correctly, explain that limitation and resolve it with the user. Do not silently replace a daylight-saving schedule with a fixed UTC offset.

After the tool confirms registration/update, record its actual result under PRIVATE/intake/scheduler-receipt.json with these fields:

| Field | Value |
| --- | --- |
| `provider` | The actual host scheduler |
| `id` | Its returned task/automation ID |
| `status` | `ACTIVE` or `PAUSED`, as returned |
| `timezone`, `daily_time` | The verified requested schedule |
| `prompt_sha256` | The hash returned by `monitor scheduler-prompt` |
| `tool_receipt_ref` | A real reference to the scheduler tool result |

```sh
python3 career.py monitor bind-scheduler --file .career-private/intake/scheduler-receipt.json
python3 career.py monitor status
```

`configure` and `bind-scheduler` are local recordkeeping commands, not scheduler API calls. Status distinguishes local enablement from recorded registration and shows when that result was recorded. The host tool remains authoritative for the current external state. Without a scheduler or required tools, leave the task unregistered, explain the missing capability and offer an on-demand run. Never claim that a future run is guaranteed while the app/computer/tools are unavailable.

Pausing requires the host scheduler's pause/update action and local `enabled: false`. Preserve the scheduler ID for later updates. A changed time/timezone marks an existing receipt as needing an update. Generated prompts use the current Python executable; regenerate the prompt and update the host task after an interpreter or code-location change. Asking about the feature, reading documentation, installing a new version or importing a resume does not resume a paused schedule.

## Execute a scheduled run

1. Read current permissions, monitoring config and confirmed profile. Stop if discovery or monitoring is paused. Do not use pending resume drafts as confirmed facts.
2. Run `monitor start --run-id <unique-safe-id>`. This acquires the existing shared discovery lock, returns the actual coordinator token, and saves `monitor-brief.json` under the run directory. If another owner holds the lock, preserve it and use the recovery protocol below. No extra discovery agent is started by this command.
3. Read the brief and current `profile/applicant.json`, `profile/research.json` and confirmed resume, when present. The brief detects changes to the matching basis since the last run. Derive a compact set of general skill/task topics and role synonyms from real experience and stated interests. Keep name, phone, email, private document text and identifying project titles out of search queries. Keep interests distinct from demonstrated experience. Broaden within the user's role scope when exact keywords are too narrow.
4. Recheck current Chrome connectivity and each site session using host tools; save the actual `browser record-check`. Reuse the selected signed-in Chrome profile. Search every configured channel using the requested overlap window. Verify visible search terms, location, date range and sort order; URLs can retain prior account filters. Correct them with the site controls before counting coverage. Save real timestamps, query/cursor/checkpoint and access outcomes. A recommended feed is a sample, not a chronological or exhaustive stream. Search windows overlap prior successful inspections to catch late indexing and reposts; failures never advance the last-success checkpoint.
5. Follow promising leads to observed employer pages. Establish the actual role, requisition when available, current opening, location, dates, duties and hard requirements. Apply the receiving user's scope, exclusions, degree/work eligibility and external/manual application history. Match concrete responsibilities to confirmed facts; explain transferable evidence and material gaps. Preferred skills are ranking considerations unless the actual role makes them mandatory.
6. Save the structured packet below and call `monitor finish`. The helper validates references, merges employer/requisition identities across runs and platforms, combines source links, checks local application history and saves a Markdown/JSON digest. It never uploads a resume, changes application states or sends messages. Review employer evidence yourself; a structurally valid packet cannot prove its contents true.
7. Give the user the daily digest: new/changed shortlist, fit and gaps, links, closures and source gaps. Keep unchanged roles out of the new-role count. A no-match day still records actual coverage; it does not establish that the market has no relevant jobs. Honor the host's existing notification policy.

## Channel playbooks

| Channel | Practical search |
| --- | --- |
| LinkedIn Jobs | Combine target role families with resume topics; use current location and date-posted filters. Inspect actual role cards and observed application links. |
| LinkedIn recruiting Posts | Search explicit hiring announcements from teams, recruiters and employees. Preserve the original post link/time and follow the recruiting destination. |
| LinkedIn home feed | Inspect a bounded relevant sample in the currently accessible feed. Expand promising hiring text; record the permalink. Switch to targeted search when results are unrelated. |
| X hiring posts | Search recent hiring/recruiting phrases plus topic/role terms, using Latest and available date/account filters. Inspect original posts and threads, verify affiliation when relevant, and follow the actual employer link. Use configured public watch URLs when useful. |

LinkedIn supports job date/location filters and a Posts job-post filter; use the controls currently available. See [LinkedIn job filters](https://www.linkedin.com/help/linkedin/answer/a507441/filter-and-sort-job-search-results?lang=en). X provides date/account/keyword fields in logged-in advanced search and a Latest results filter; see [X advanced search](https://help.x.com/en/using-x/x-advanced-search) and [X search results](https://help.x.com/en/using-x/top-search-results-faqs).

Use supported connectors/APIs when they provide the required capability, otherwise the host's supported browser. Do not use stored-cookie scrapers, hidden endpoints or bypasses. Login loss, CAPTCHA, rate limits, unavailable feeds and pagination failures are recorded as blocked/partial. A targeted public search can supply additional leads, but label it as partial access to that channel. Do not call it a completed authenticated-feed check. No likes, follows, subscriptions, DMs or email outreach are implied by monitoring.

## Observation packet

The host writes a JSON file under PRIVATE/job_list/discovery/runs/RUN/. Use the exact `profile_basis_sha256` from the current brief:

```json
{
  "profile_basis_sha256": "<hash from the run brief>",
  "coverage": [
    {
      "channel": "linkedin_jobs",
      "outcome": "ok",
      "observed_at": "2030-01-02T09:00:00+00:00",
      "checkpoint": "actual query/cursor or null",
      "detail": "Actual search coverage and stopping point"
    }
  ],
  "roles": [
    {
      "company": "Example Employer",
      "title": "Research Intern",
      "req_id": "EXAMPLE-1",
      "url": "https://careers.example.invalid/jobs/1",
      "source_urls": ["https://careers.example.invalid/jobs/1"],
      "observed_at": "2030-01-02T09:00:00+00:00",
      "location": "Observed location",
      "season_type": "Observed timing or null",
      "status": "open",
      "responsibilities": ["Relevant observed duty"],
      "requirements": ["Actual mandatory requirement"],
      "fit": "high",
      "eligibility": "meets_known_requirements",
      "match_reason": "Explain a concrete connection to the confirmed fact",
      "profile_refs": ["applicant.json#/skills/programming/0"],
      "gaps": []
    }
  ]
}
```

The example is fictional and incomplete: include one coverage entry for **every configured channel**, including unavailable/unvisited channels with outcome `blocked` or `partial`. Only `ok` advances that channel's last-success timestamp, and even `ok` means the stated bounded inspection succeeded. All timestamps must be real and timezone-aware. Unknown req/location/timing is null. Opening status is `open`, `closed` or `unverified`; fit is `high`, `medium`, `low` or `unreviewed`; eligibility is `meets_known_requirements`, `unresolved` or `ineligible`. Unresolved eligibility remains visibly conditional. Profile pointers must refer to real, nonempty confirmed professional/eligibility facts.

Use verbatim or consistently normalized duties/requirements, preserving the same fields when unchanged. Differences in observation time, source links or newly worded match rationale alone do not count as role changes. A new post for an existing requisition adds provenance. When an earlier URL-only lead gains an exact req on the same employer URL, its first-seen record is retained. Unknown alias relationships require review; never merge distinct reqs merely because their titles match. Existing canonical records and local application history suppress rediscovery as a new opportunity. Review external history in addition to local records.

```sh
python3 career.py monitor finish --run-id <run-id> --token <returned-token> \
  --file .career-private/job_list/discovery/runs/<run-id>/observations.json
```

The output names the private `monitor-report.md`; JSON accompanies it. `job_list/monitoring/index.json` keeps cross-run roles, source checkpoints and immutable accepted-run packet hashes. Run files retain observations and reports. An identical finish retry is idempotent; changing an accepted packet requires a new run. Monitoring does not automatically promote roles to the application catalog or authorize applications. A coordinator can later move an explicitly reviewed role into that workflow, preserving its history.

## Interruption and resume

Monitoring and ordinary discovery share `job_list/discovery/.run-lock`. Use the existing `sync_run.py inspect` command with that state directory. Confirm the previous coordinator has stopped, then use its explicit `resume` command with the current inspection digest; the returned token replaces the old token. Continue the same brief and packet only if profile/scope still match. Otherwise preserve observations, release the run and start a fresh one with current matching. Never infer abandonment from lock age or delete the lock to bypass it.

`finish` writes the accepted report into the atomic monitoring index before rendering files and closing the run. If interrupted after that write, repeat the exact packet to regenerate the report and release the lock. Completed/released runs are immutable. Partial/blocked coverage produces a released run with a truthful report, not a claim that all sources were checked. Follow the [discovery state contract](../auto_apply/skills/job-search/references/state.md) for detailed lock inspection and recovery commands.
