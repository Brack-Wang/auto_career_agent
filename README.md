# auto_career_agent

A portable career workflow for Codex and other agents with browser tools: private resume onboarding, daily job monitoring, deduplication, resume preparation, form checks, application accounting and receipt capture. Python handles local state. The host agent supplies reasoning, browsing and email access.

The repository contains code, blank templates and fictional fixtures. Resumes, profiles, preferences, permissions, job decisions and application records live in the receiving project's `.career-private/` directory, which is excluded from Git.

## Prepare Chrome

For Codex desktop monitoring, first install the official **ChatGPT browser extension** through **Settings > Computer Use > Chrome**, then sign in to LinkedIn and X in that same Chrome profile. Make **@Chrome** available to the chat. The agent reuses those sessions and checks each site before searching. See the [Chrome setup and first-run checks](docs/BROWSER_SETUP.md), including manual sign-in recovery. The local Python commands and Codex CLI alone do not supply Chrome control.

## Start with a resume and a conversation

Open this project in your agent and say:

> Use career-agent to set up my private career profile. I have prepared the ChatGPT browser extension and signed in to LinkedIn and X in Chrome. Check that you can use that Chrome profile. I will provide my resume. Extract the facts, let me review them together, and ask about my target roles, locations and availability. Save my information privately and help me find relevant jobs.

The agent imports a PDF, DOCX, TXT or Markdown resume, prepares a draft, and asks for confirmation of extracted facts. You can also start entirely through conversation. Unknown facts stay empty. The agent maintains structured JSON and a readable `PROFILE.md`; manual entry is optional.

Search needs target roles and regions. Employer-specific facts are requested when needed. Importing a resume does not authorize applications. Existing explicit instructions are recorded and reused within their scope. See [onboarding](docs/ONBOARDING.md).

## Daily monitoring on LinkedIn and X

Ask the receiving agent:

> Track jobs relevant to my confirmed resume and interests every day on LinkedIn and X. Use LinkedIn Jobs, recruiting posts and my accessible home feed, plus recent hiring posts on X. Verify promising roles against employer sources, deduplicate them, and give me a daily shortlist with reasons and gaps. Ask me for the time and timezone if missing. Do not apply or contact anyone.

The monitoring workflow reads the latest confirmed profile and resume on every run. It refreshes searches when that basis changes, retains cross-run history, and reports new roles and meaningful changes. LinkedIn and X posts for the same requisition are one opportunity. Inaccessible sources are reported as incomplete coverage. New roles include a concrete resume connection, material gaps, location, timing and links.

The local monitoring commands create private run briefs, reconcile observations, produce daily reports and generate a scheduler prompt. The agent registers that prompt using its platform's supported scheduler and records the returned schedule reference. A configuration file alone does not start a recurring task. Monitoring is discovery-only and is disabled in a fresh installation. See [daily monitoring](docs/MONITORING.md) for the complete setup and recovery protocol.

## Run in this repository

Use Python 3.10+ on macOS, Linux or WSL. Core commands use the standard library. Poppler enables PDF extraction and page checks; without it, the host agent can inspect supported attachments. Image-only PDFs require the agent's visual/OCR capability.

```sh
git clone <this-repository-url> auto_career_agent
cd auto_career_agent
python3 career.py onboard
python3 career.py doctor
python3 career.py import-resume /path/to/resume.pdf
python3 career.py questions --stage discover
python3 career.py monitor status
python3 career.py browser status
```

In Codex, read `AGENTS.md` and invoke `$career-agent`. The project skill lives in `.agents/skills/career-agent/SKILL.md`. Other agents can read the same instructions directly.

## Install into an existing project

From a downloaded or cloned source checkout:

```sh
python3 career.py install --project /path/to/existing-project
cd /path/to/existing-project
python3 .career-agent/career.py doctor
```

The installer copies manifest-verified public source into `.career-agent/`, registers the project skill and adds scoped instructions and Git ignore rules. Existing project content and private state are preserved. Reinstallation is supported; locally edited installed source is protected from automatic replacement. See [deployment and upgrades](docs/DEPLOYMENT.md).

```text
project/
  .career-agent/                       Public code in installed mode
  .agents/skills/career-agent/         Agent entry point
  .career-private/                    Private runtime; never commit
    PROFILE.md                        Generated readable profile
    profile/                          Confirmed facts, answers and provenance
    intake/                           Extracted text and pending proposals
    documents/                        Original resume copies
    resume/                           Confirmed application resume
    permissions.json                  Current operation scope and history
    auto_apply/config/                Private search and monitoring settings
    auto_apply/state/                 Application ledger
    job_list/                         Roles, discovery runs and monitoring index
    applied_list/                     Application materials, receipts and tracker
```

## Capabilities and prerequisites

| Work | Required capability |
| --- | --- |
| Intake, literal answer routing, inventory, accounting, monitoring state and reports | Local Python |
| Resume interpretation, matching, dialogue and dynamic form understanding | Host agent |
| LinkedIn/X discovery, official opening checks and website actions | Connected Chrome profile through the ChatGPT browser extension (or the receiving agent's supported Chrome adapter), signed-in sites and current authorization |
| Recurring monitoring | Host scheduler registration and an available execution environment |
| Email verification | Connected email tool or tool-required manual handoff |
| Tailored resume editing and review | Selected tailored mode, distinct writer/reviewer, TeX and Poppler |

Original PDF mode is the default and preserves exact file bytes. Tailored mode preserves the master page count unless the user selects another target. Process application forms sequentially; preserve unknown submission outcomes for reconciliation. The repository does not ship login sessions, a resident browser daemon or a preactivated schedule. Local scheduled execution depends on the host app, machine and supported tools being available.

## Development and publication

```sh
python3 tools/run_tests.py
python3 tools/check_public_language.py
python3 tools/privacy_check.py --worktree
python3 tools/release_manifest.py
git config core.hooksPath .githooks
git add .
python3 tools/privacy_check.py --staged
```

The hook scans staged bytes; CI scans committed files and runs tests. Private runtime, document/database artifacts, credentials and obvious personal email/home paths are blocked. Review source prose and git author metadata before publishing. See [privacy](docs/PRIVACY.md).

For the reproducible fictional new-user walkthrough and the separate live browser/scheduler checks, see [acceptance testing](docs/ACCEPTANCE.md).
