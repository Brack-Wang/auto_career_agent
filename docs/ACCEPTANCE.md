# New-user acceptance

Run from a clean source checkout using Python 3.10+ and Poppler:

```sh
python3 tools/release_manifest.py --check
python3 -m unittest discover -s tests -p test_first_user.py -v
python3 tools/run_tests.py
```

The CLI acceptance test installs into a new project whose path contains spaces. It preserves existing project instructions, imports a valid text-bearing PDF, reads missing questions, supplies a clearly fictional dialogue, reviews/confirms a profile, activates the exact PDF, adds a skill category, records discovery scope, configures daily LinkedIn/X monitoring, generates a scheduler prompt, records a paused fixture receipt, saves a report with a blocked channel, and reinstalls without losing private state. It checks that private files are ignored by Git and applications remain disabled.

The PDF is generated from source in `tests/resume_fixture.py`; no binary resume or real applicant is distributed. The fixture deliberately omits work eligibility, which must remain unknown. The test supplies structured fictional answers to exercise the conversation protocol. It does not launch a separate LLM, verify the model's interpretation quality, connect to Chrome, or call a real scheduler.

## Live host acceptance

The receiving Codex/agent must also perform these checks with the user's authorized browser and host scheduler:

1. Follow [BROWSER_SETUP.md](BROWSER_SETUP.md). Observe the selected Chrome extension connection, LinkedIn and X sessions. Save credential-free results privately. A sign-in page is an unresolved channel.
2. Read the imported resume as the agent, propose supported facts, ask only missing questions and show the actual user the reviewed summary. Record their real answers and confirmation. Synthetic fixture confirmations must never enter a real applicant's workspace.
3. Perform bounded, read-only searches on the configured LinkedIn Jobs, Posts, feed and X channels. Verify visible filters; save observed coverage and failures. Verify promising openings before including them as open matches. Do not use a fixture role as a live finding.
4. For a scheduler integration test, create a clearly named temporary **paused** task through the actual host tool, using the generated prompt and requested timezone/time. Read it back, bind its actual receipt privately, then delete the test task through that tool. Verify cleanup. Do not change the user's existing automations.
5. For real activation, first resolve required browser channels (or obtain explicit partial-coverage scope), create/update the requested task, and verify its returned state/time. After a scheduled execution actually occurs, check its report and coverage before claiming unattended execution passed.

Record local tests, live browser checks, scheduler registration and unattended execution separately. A green local test or a recorded receipt cannot establish that a website was read or a future schedule fired. Keep real screenshots, account labels, machine paths, receipts and transcripts out of the public repository.

## Maintainer validation on 2026-12-08

| Check | Observed result |
| --- | --- |
| Fresh remote clone, separate project, real PDF extraction and fictional dialogue | Passed; confirmed facts, unchanged PDF bytes and private storage verified |
| Complete local suite | 260 tests passed: 198 core, 16 discovery, 46 onboarding/deployment/browser/monitoring |
| Existing signed-in Chrome through the official extension | Connected successfully without entering credentials |
| LinkedIn Jobs, recruiting Posts and home feed | Live pages accessible; Jobs location and Past week filters corrected and verified through visible controls |
| X authenticated discovery | Blocked by the sign-in page in the selected Chrome profile; manual sign-in still required |
| Real host scheduler integration | Temporary paused task created, read back, bound to the exact prompt and deleted; cleanup verified |
| Unattended future execution | Not tested; no recurring test task was left active |
| Privacy and public language | Worktree and known-private-term scans passed; public text is English |

The walkthrough exposed and fixed new skill-category updates, repeated answered preference questions, unsupported Python startup, scheduled interpreter selection and scheduler prompt whitespace/hash mismatch. Browser setup and per-site readiness were added to onboarding and generated daily prompts. Live checks were bounded capability tests; they did not complete a full candidate search or validate X results. Full live acceptance remains pending until the user signs in to X and a run completes with the required channels.
