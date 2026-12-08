# Privacy Notice

Last updated: December 8, 2026

This notice describes the Auto Career Agent source distribution and local helpers. It does not replace the privacy notices or settings of your agent provider, browser extension, employer or connected services. The project is a self-hosted workflow, with no project-operated applicant service or built-in telemetry endpoint.

## Data and purpose

| Data | Local location | Purpose |
| --- | --- | --- |
| Imported resume bytes and extracted text | `documents/`, `intake/` | Drafting and reviewing a profile |
| Confirmed identity, contact, education, experience and skills | `profile/`, `PROFILE.md` | Matching roles and supplying approved facts |
| Preferences, authorization and confirmations | `profile/`, `intake/`, `permissions.json` | Recording decisions, scope and provenance |
| Selected application resume | `resume/` | Preserving the approved document and its hash |
| Job observations, assessments and checkpoints | `job_list/` | Deduplication, monitoring and reporting |
| Application state, materials and receipts | `auto_apply/`, `applied_list/` | Tracking attempts and avoiding duplicates |
| Browser readiness and scheduler references | `auto_apply/config/`, `intake/` | Recording last observed setup and registration |

These paths are inside the receiving project's `.career-private/` directory unless you explicitly select another directory with that name. Imported resumes preserve original bytes, including document metadata and hidden text. Public job details combined with your choices or history are treated as private runtime data.

Discovery needs target roles and regions. Employer-specific facts are requested when needed. Do not provide passwords, cookies, access tokens, government identifiers or voluntary demographic information as routine profile input. Sign in through the host's browser authentication flow. The project does not export or manage browser cookies.

## Where data can go

- **Local helpers:** resume extraction and profile/state management run locally. They do not call a model API or send applicant data to a project backend.
- **Host agent and model provider:** an agent reading your resume, private files or conversation may process that content through its provider. Your provider settings, retention and access policies apply.
- **Browser extension and websites:** browser tools can read authorized pages and interact with signed-in accounts. Search terms go to the selected website. The workflow instructs the agent to use general professional topics and keep identity/contact details out of job queries.
- **Employers:** an authorized application or upload sends selected data to the employer or its recruiting provider. Discovery permission alone does not authorize those actions.
- **Host scheduler:** task prompts contain local workspace paths and execution instructions. The scheduler stores them under its own policies. Prompts reference private files rather than embedding a resume; later agent runs can read those files within their permitted environment.
- **GitHub and support:** issues, pull requests, commits and CI logs may be public. Use fictional reproductions. Your GitHub account and public contributions remain visible under GitHub's policies.
- **Backups and sync:** system backups, cloud-synced folders, shared devices and other applications may retain additional copies outside this project's control.

## Storage and retention

The private workspace helpers use Git ignore rules and restrictive filesystem permissions. These controls do not encrypt files or prevent the host account, its software or backups from accessing them. Git ignore rules cannot remove data already tracked in Git. See the [technical safeguards](docs/PRIVACY.md).

Private state persists until you remove it. There is no automatic expiration policy. New imports and corrections can leave earlier source documents, proposals and confirmations for provenance. Pausing a task does not delete existing data. Removing public code does not remove the private workspace.

## Review, export, correct or delete

1. Inspect `.career-private/PROFILE.md` and canonical files under `profile/`. Correct facts through a reviewed proposal and confirmation; the readable view and answer bank are generated outputs.
2. Export a copy of the private workspace to storage you control. Treat the export as sensitive and choose appropriate storage protection.
3. Before removing runtime data, stop active work, pause or delete the actual host scheduler task, and disable local monitoring. Preserve records needed to reconcile uncertain application outcomes.
4. Remove the intended `.career-private/` directory using your file manager. Also review original documents, external workspace locations, downloads, backups, shared copies and host conversations. Local deletion does not recall employer submissions or erase provider-retained records.
5. Revoke extension site access and connected services through the host's settings when no longer needed. Follow each provider's deletion process for data held there.

Maintainers cannot retrieve or delete files on your device. If you accidentally publish a secret, revoke or rotate it promptly and address published copies and history. If personal data is exposed, remove public access where possible and use the affected platform's removal process. Avoid reposting it in a bug report.

## Questions and changes

Open an issue with a fictional example for non-sensitive questions. Report code vulnerabilities or unsafe disclosure behavior privately through [SECURITY.md](SECURITY.md). Do not send a complete resume or private workspace as support material. Changes to this notice are recorded in Git history; the date above identifies this revision.
