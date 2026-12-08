# Changelog

This project is in preview; releases can change interfaces. Review deployment notes and back up your private workspace before upgrading.

## Unreleased

## 0.1.0 - 2026-12-08

Initial public preview, incorporating the first three source publications and the project policy/documentation release.

### Included

- Private resume intake, reviewed proposals, conversational missing information and explicit action scope.
- Manifest-verified installation into existing projects with scoped instructions and a Codex skill.
- Daily LinkedIn/X monitoring state, scheduler prompts, cross-run deduplication, source coverage and private reports.
- Chrome extension preparation, signed-in profile reuse and per-site readiness records.
- Application helpers for answer routing, resume handling, history and receipts.
- MIT License, Privacy Notice, security policy, contribution/community guidance, issue forms and pull request template.
- CI for privacy, integrity, public language and offline acceptance; Python 3.10 and 3.13 coverage.

### Fixed during acceptance

- New skill categories can be added after onboarding.
- Answered availability and location preferences are omitted from optional prompts.
- Unsupported Python versions stop with a clear message; schedules use the selected interpreter.
- Scheduler prompts omit surrounding whitespace so their hashes match host persistence.
- Browser instructions require visible location/date filter checks and preserve failed-channel checkpoints.

### Known limitations

Recorded live checks cover LinkedIn access and a temporary paused scheduler registration. Authenticated X discovery and unattended execution have not been verified. Native Windows discovery locking is unsupported; use WSL. Host browser, scheduler and model behavior remain external dependencies. See [acceptance details](docs/ACCEPTANCE.md).
