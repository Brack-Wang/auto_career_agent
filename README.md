# Auto Career Agent

**A private career workspace for Codex and other browser-enabled agents.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](docs/DEPLOYMENT.md)
[![Status: Preview](https://img.shields.io/badge/Status-Preview-orange.svg)](CHANGELOG.md)

Turn a resume and a conversation into a confirmed profile, a daily job shortlist, and a controlled application workflow. Keep candidate data in your own project, reuse your signed-in Chrome sessions, and let your agent handle the dialogue and website interactions.

[Get started](#quick-start) · [Chrome setup](docs/BROWSER_SETUP.md) · [Monitoring](docs/MONITORING.md) · [Privacy](PRIVACY.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

Auto Career Agent is an independent community project, unaffiliated with OpenAI, LinkedIn or X. It is in preview. Browser access and scheduling depend on the host agent; the [acceptance record](docs/ACCEPTANCE.md) distinguishes local tests from live checks.

## What it does

| Capability | How it works |
| --- | --- |
| Resume onboarding | Import PDF, DOCX, TXT or Markdown, review extracted facts, and answer missing questions. Conversation-only onboarding is also supported. |
| Private profile | Keep confirmed facts, provenance, preferences and a readable profile under `.career-private/`. |
| Daily LinkedIn/X monitoring | Match jobs and recruiting posts to your current profile, merge duplicates, and report new or changed opportunities with reasons and gaps. |
| Application controls | Record explicit discovery, preparation or submission scope; preserve history and unknown outcomes. |
| Portable deployment | Use this repository directly or install verified source and the agent skill into an existing project. |

Fresh installations have applications and recurring monitoring disabled. Importing a resume does not enable either. Monitoring discovers and reports; it does not apply or contact recruiters.

## Quick start

### 1. Prepare your environment

- Python **3.10+** on macOS, Linux or WSL. Core helpers use the standard library.
- Poppler (`pdftotext` and `pdfinfo`) for local PDF extraction and page checks. Image-only PDFs need the host agent's visual/OCR tools.
- For live Codex desktop discovery, the official **ChatGPT browser extension** connected to your intended Chrome profile. Sign in to LinkedIn and X in that profile, then make `@Chrome` available to the chat. Follow [Chrome setup](docs/BROWSER_SETUP.md).

Clone this repository using GitHub's **Code** menu, open its folder, and run:

```sh
python3 --version
python3 career.py onboard
python3 career.py doctor
```

If `python3` is older than 3.10, select a supported executable and use it throughout. Local Python and Codex CLI alone do not supply desktop Chrome or scheduling tools.

### 2. Start with your resume

In Codex, invoke `$career-agent`. Other agents can read `AGENTS.md` and `.agents/skills/career-agent/SKILL.md` directly. Use this starting prompt:

> Set up my private career profile using career-agent. I will provide my resume. Extract the facts, show me a draft, and ask about missing target roles, locations and availability. Save my confirmed information privately. Check my prepared Chrome connection and signed-in LinkedIn/X sessions. Keep applications paused.

The default entry is **resume plus conversation**. You review facts; the agent maintains structured JSON and a generated `PROFILE.md`. Manual proposals use the same confirmation flow. Unknown facts stay empty.

```sh
python3 career.py import-resume "/path/to/resume.pdf"
python3 career.py questions --stage discover
```

See [onboarding](docs/ONBOARDING.md) for proposals, confirmation, permissions and updates.

### 3. Enable daily monitoring when ready

> Track jobs relevant to my confirmed resume and interests every day on LinkedIn and X. Search jobs, recruiting posts and my accessible LinkedIn feed. Verify promising roles against employer sources, deduplicate them, and report new or changed roles with reasons and gaps. Ask for my preferred time and timezone if missing. Do not apply or contact anyone.

The agent checks each channel, configures the private monitor, registers the task with its host scheduler and reads back the result. Daily runs reload your profile and reuse the selected Chrome sessions. Expired logins produce a blocked-channel report and manual sign-in handoff. Saving configuration alone does not schedule a task.

```sh
python3 career.py browser status
python3 career.py monitor status
```

See [monitoring setup and recovery](docs/MONITORING.md). Local execution requires the host app, machine and supported tools to be available.

## Install into an existing project

From this source checkout:

```sh
python3 career.py install --project "/path/to/My Project"
cd "/path/to/My Project"
python3 .career-agent/career.py doctor
```

The installer preserves existing project files and private state. It adds scoped instructions, the project skill and Git ignore rules. Upgrades protect locally edited installed source. See [deployment and upgrades](docs/DEPLOYMENT.md).

```text
project/
  .career-agent/                 Public source and license, in installed mode
  .agents/skills/career-agent/   Agent entry point
  .career-private/              Private runtime, excluded from Git
    PROFILE.md                  Readable confirmed profile
    profile/                    Facts, answers and provenance
    intake/                     Extracted text, proposals and confirmations
    documents/                  Imported resume copies
    resume/                     Confirmed application resume
    permissions.json            Authorized scope
    auto_apply/                 Configuration, state and reports
    job_list/                   Discovery and monitoring history
    applied_list/               Application materials and receipts
```

## Architecture and privacy

```mermaid
flowchart LR
    A[Resume and user answers] --> B[Private intake]
    B --> C[Host agent review and user confirmation]
    C --> D[Confirmed private profile]
    D --> E[Host agent with signed-in Chrome]
    F[Host scheduler] --> E
    E --> G[Private job history and digest]
    D --> H[Explicitly authorized applications]
```

Python manages local files, confirmation records, deduplication and reports. The host agent interprets documents, talks with the user and operates websites. The project has no hosted applicant database or built-in telemetry endpoint. Host model providers, browser extensions, websites and backups have their own data handling. Local files are **not encrypted by this project**.

Read the [Privacy Notice](PRIVACY.md) for data flows, retention and deletion, and the [publication safeguards](docs/PRIVACY.md) before sharing code. Keep resumes, credentials, screenshots and application records out of issues and pull requests.

## Status and limitations

- Local onboarding, installation, monitoring state and application helpers have automated tests. See the [CI workflow](.github/workflows/checks.yml) and [acceptance record](docs/ACCEPTANCE.md).
- Live LinkedIn access and a temporary paused host-scheduler registration have been checked. Authenticated X search and unattended scheduled execution remain unverified in the recorded acceptance run.
- Feeds and search results provide bounded coverage. Source failures and actual filters are recorded; inaccessible pages are not treated as successful empty searches.
- Native Windows discovery locking is unsupported; use WSL. The receiving agent needs browser and scheduler tools.
- Original PDF mode preserves selected bytes. Tailored mode needs additional editing/review tools. No login sessions, passwords or active schedules ship with this project.

## Documentation

| Guide | Purpose |
| --- | --- |
| [Onboarding](docs/ONBOARDING.md) | Resume import, conversation, updates and action scope |
| [Chrome setup](docs/BROWSER_SETUP.md) | Extension, session reuse and sign-in recovery |
| [Monitoring](docs/MONITORING.md) | Scheduling, matching, deduplication and reports |
| [Deployment](docs/DEPLOYMENT.md) | Installation, interpreter selection and upgrades |
| [Acceptance](docs/ACCEPTANCE.md) | Reproducible tests and live-check coverage |
| [Privacy Notice](PRIVACY.md) | Stored data, external processing and deletion |
| [Security policy](SECURITY.md) | Private reports and supported versions |
| [Changelog](CHANGELOG.md) | Release history and limitations |

## Contributing and support

Bug reports, documentation improvements and focused pull requests are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the [community guidelines](CODE_OF_CONDUCT.md). Use issue templates for ordinary support and **Security > Report a vulnerability** for confidential security reports.

```sh
python3 tools/run_tests.py
python3 tools/check_public_language.py
python3 tools/privacy_check.py --worktree
python3 tools/release_manifest.py
```

## License

Distributed under the [MIT License](LICENSE). Retain its copyright and permission notice when redistributing the software. Your resumes, credentials and private workspace remain your data; the software license does not grant access to them. Third-party products and content remain subject to their respective terms.
