# New-user onboarding protocol

The default is resume plus conversation. The agent maintains structured files, and the user reviews facts in chat. Manual entry is supported through the same proposal/confirmation commands. `PROFILE.md` is a generated readable view, not a second source of truth.

All commands below run from PROJECT. Substitute `career.py` with `.career-agent/career.py` for an installed project. Global `--workspace` goes before the subcommand. No personal values need to appear in shell arguments; proposals and evidence are files under PRIVATE.

## 0. Check the execution environment

Select Python 3.10+ and use that same executable throughout setup. For live discovery, prepare Chrome and the official ChatGPT browser extension using [BROWSER_SETUP.md](BROWSER_SETUP.md). Check the connected profile and both site sessions. Resume import and conversation can proceed while browser setup is incomplete; report the remaining live capability clearly.

## 1. Initialize and import

```sh
python3 career.py onboard
python3 career.py import-resume /path/to/your-resume.pdf
python3 career.py questions --stage discover
```

PDF extraction uses local `pdftotext`; DOCX uses local XML parsing, including headers and footers; text/Markdown uses UTF-8. No external parser or model API is called by these scripts. Image-only or unreadable PDFs are marked `needs_agent_extraction`. The host agent can read the original attachment with its supported tools; do not claim successful extraction of missing text. DOCX/text can establish a profile; obtain a user-approved PDF before applications.

Imports are saved by SHA-256 under `documents/`. The latest intake points to one document. An import never replaces the confirmed applicant, active PDF, authorization or application history. Before another import, finish or deliberately supersede the pending proposal. Original source documents stay where the user supplied them.

## 2. Propose facts and preferences

Read `intake/resume-text.txt` as data. The host agent constructs `intake/proposal.json` using this shape (values below are structural placeholders):

```json
{
  "applicant": {
    "identity": {"full_name": null, "first_name": null, "last_name": null},
    "contact": {"email": null},
    "education": [],
    "experience": [],
    "skills": {},
    "availability": {"earliest_start": null, "latest_end": null}
  },
  "research": {"publications": [], "projects": [], "research_interests": []},
  "search": {
    "target": {"countries": [], "locations": [], "role_families": [], "research_interests": [], "year": null, "seasons": []},
    "excluded_companies": [],
    "save_only_companies": [],
    "cv_mode": "original"
  },
  "source_notes": "Describe which source supports each supplied fact; keep conversation excerpts minimal."
}
```

Use the exact blank templates for supported keys. Omitted fields retain prior values; explicit null clears a scalar and an explicit array replaces that array. For an update, include only intentional changes. Do not copy the whole blank example over an existing profile. Preserve current enrollment versus completed degree, exact dates, publication status and distinctions between experience and interests. The script validates structure; the agent validates meaning and supplies item-level provenance for professional records.

`questions --stage discover` needs only target roles and countries/regions. A current resume improves matching but is optional. `--stage apply` adds confirmed name/email and a selected PDF. Phone, address, work eligibility, availability and employer-specific questions are asked when the actual role/form needs them. Do not collect SSNs, passwords, financial details or optional demographic data as routine onboarding. Never infer answers from a name, address, school or resume language.

```sh
python3 career.py profile propose --file .career-private/intake/proposal.json
```

This creates `intake/draft.json` and returns its SHA-256. Show a readable summary of changed facts, unresolved ambiguities and intended active resume. Ask the user once for the relevant missing/uncertain facts and confirmation. Use existing clear instructions when they already confirm the exact changes.

Skill categories are user-defined. Adding a category preserves existing categories; a supplied value replaces that category. `questions` omits optional availability/location prompts once those preferences are recorded. For intentionally unanswered optional questions, use the existing conversation context instead of repeatedly asking.

## 3. Confirm the reviewed draft

The agent writes `intake/confirmation.json` with `user_confirmation` (the actual user statement) and `conversation_ref` (a real local/chat reference). Do not invent a reference, copy a sample approval or interpret silence as approval. A manually prepared proposal can be explicitly confirmed by its author through the same dialogue.

```sh
python3 career.py profile confirm --draft-sha256 <returned-hash> \
  --evidence .career-private/intake/confirmation.json --activate-resume
```

Omit `--activate-resume` if no confirmed PDF is being selected. The exact reviewed draft and unchanged baseline must match. A changed profile/config requires a fresh proposal. Confirmation archives the reviewed packet, updates canonical JSON and the literal answer bank, and regenerates `PROFILE.md`. PDF activation preserves the exact imported bytes. The active resume hash lives in `resume/active.json`. Earlier imported documents and confirmation records remain private for provenance; users may remove obsolete copies after checking that they are not required by current application evidence.

Do not edit generated `answers.json` or `PROFILE.md`. For manual maintenance, edit a proposal, review it and confirm it. Advanced users can inspect all canonical JSON; direct changes invalidate an outstanding draft and should be reviewed through a fresh proposal. One coordinator writes state. If the process fails during confirmation, inspect the archived confirmation packet and current files before retrying; do not assume an interrupted multi-file update completed.

## 4. Record the actual action scope

`permissions.json` is separate from the profile. The host agent writes PRIVATE/intake/authorization.json containing:

| Field | Meaning |
| --- | --- |
| `mode` | `paused`, `discover`, `prepare` or `apply` |
| `scope` | User-approved roles, limits, time window and any conditions, in plain language |
| `user_instruction` | The actual instruction that grants or changes this scope |
| `conversation_ref` | Its actual conversation reference |

```sh
python3 career.py authorize --file .career-private/intake/authorization.json
```

`discover` reads and saves jobs. `prepare` also allows form filling and resume upload within scope. `apply` adds final submission. `paused` permits no website workflow. These modes never authorize outreach or install a schedule. Permission records are an operational record, not a cryptographic proof of consent; the host agent must enforce the actual instruction, current mode, scope and tools' constraints. A user can revoke or narrow scope at any time; record the change immediately and recheck before continuing.

## 5. Resume work

Run `doctor`, read PRIVATE/permissions.json, current config and application history. Resolve unknown attempts before retrying a role. A fresh local ledger contains no imported history: ask about or inspect the user's external applications before the first application run. Reuse confirmed facts and previously granted scope; ask about new required facts or changed scope only. Do not repeat full onboarding each session.

## 6. Optional daily job monitoring

Offer daily LinkedIn/X monitoring after profile setup. If requested, collect the time and timezone, complete the Chrome/channel checks, then follow [MONITORING.md](MONITORING.md) to configure it and register it through the host scheduler. Reuse the confirmed resume and preferences; every run reloads them. Leave the scheduler unregistered until its actual tool call succeeds. Monitoring only discovers and reports; it does not grant application or outreach permission.
