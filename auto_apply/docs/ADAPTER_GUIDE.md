# Using another agent or browser tool

The Python code is tool-independent. The receiving agent supplies these operations through tools available in its own environment:

| Operation | Data passed to this system |
| --- | --- |
| Read exact job page | Company, requisition, URL, full JD snapshot, location, dates, requirements, observed time |
| Read form | `origin`, `role_key`, `account`, page/locale, `all_steps_observed`, `fields`, validation errors |
| Plan fields | CLI plan-form reads trusted local profile and answer bank |
| Fill/choose/upload | Agent executes only observed current controls and authorized actions |
| Read back | Actual form values plus exact local file hash, selection evidence ID and observed acceptance |
| Submit | Ledger begin_submission commits first; agent clicks final submit once |
| Confirm | Matching role/account/time and evidence saved before ledger confirm |
| Email verification | Correlated request/message metadata to auth.py; transient code stays inside the supported tool |

No selector, hidden HTTP endpoint or cookie database is assumed. Re-observe controls after navigation or dynamic changes. Browser and email tool requirements remain applicable. Current-session user authorization is recorded accurately; offline helper outputs do not grant additional permissions.

`auth.py` implements conservative account routing with action-time agreement checks. This policy can require a concrete confirmation even when a site session already exists. Keep the user's actual authorization and the current tool's requirements clear in any handoff. Do not invent a tool error.

To adapt to an agent without subagent support, use original CV mode. Tailored mode requires an independent fresh-context reviewer; do not fabricate that identity. Agent skills are ordinary Markdown files and can be read directly without global installation.
