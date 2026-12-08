---
name: job-search
description: Discover and deduplicate jobs within the receiving user's configured scope. Use for job discovery or monitoring; no recruiter outreach.
---

# job-search

Code and documentation paths are relative to CODE. All profile, configuration, job, resume, state and output paths are relative to PRIVATE (.career-private/). See CODE/AGENTS.md for both roots.

Read the package START_HERE, target configuration and current user authorization. For discovery-only work, read public job sources and save observations without filling forms. Official careers and LinkedIn Jobs are primary channels; recruiting posts and Indeed supplement them.

For daily resume-based monitoring, read CODE/docs/MONITORING.md. Search configured LinkedIn Jobs, recruiting Posts and the accessible home feed, plus recent X hiring posts. Follow observed employer links and keep canonical requisition identities across channels. Use `career.py monitor start/finish` for the shared run lock, refreshed profile basis, durable deduplication and private digest. These runs never hand off to automatic applications, even when other workflows have application permission.

Capture exact identity, link, company/title, location, season, responsibilities, mandatory requirements and actual verification time. Match the configured role scope from real duties. Separate candidate fit from employer conditions. Missing year does not itself prove a conflict; record actual wording. Never turn a candidate's availability into employer-confirmed dates.

Use one coordinator/browser owner and one shared-state writer. If the user authorizes parallel discovery, workers read public sources and deliver 1–3 roles at a time in private lane files; coordinator alone merges. Change channels or queries after repeated unproductive batches. Save access failures accurately.

Use scripts/sync_run.py for a run lock and immutable shard merge; read references/state.md. Resolve aliases only with exact evidence. Compare with all current and external application history before handoff. Do not retry uncertain submissions or count repeated posts as new requisitions.

If application work is authorized, hand one ready role to the application skill. If it is paused, preserve the candidate for later. Report collected counts honestly and distinguish unverified leads. Monitoring requires a separately configured scheduler.
