# Privacy and publication

For the user-facing data handling, retention and deletion notice, read [PRIVACY.md](../PRIVACY.md). This guide covers technical storage and publication safeguards.

Public source includes blank templates, local scripts, workflow instructions and fictional fixtures. Private runtime includes identity/contact details, full resume bytes and extracted text, education/employment facts, job preferences, authorization history, role assessments, applications and receipts. Even public job details become private when combined with a person's choices/history, so the runtime keeps all of them under `.career-private/`.

Files are created with mode 0600 and the private root/directories with 0700 on supported systems. Writes use atomic file replacement. This is filesystem access control, not encryption. The local Python tools do not make model or network calls for resume processing. The host agent may process content through its own model/tool provider when you share a resume or ask it to read local files; that provider's settings and policies apply. Git ignore rules do not control cloud backups, manual sharing, other programs or a compromised account.

Credentials, cookies, OTPs, password reset tokens and API keys never belong in the profile or repository. Keep them in the host's supported authentication flow. Original resumes may contain PDF/DOCX metadata and hidden text; the complete document is kept private. A submission intentionally sends the user's approved information to the chosen employer. Read the actual form and use the user's authorized scope.

## Preventing accidental publication

- Root `.gitignore` and the private directory's own ignore rule hide private runtime. These rules cannot remove data that was committed earlier.
- `tools/privacy_check.py --staged` inspects the exact Git index bytes, including force-added files, before commit. A worktree edit does not hide a sensitive staged version.
- The optional pre-commit hook runs the staged check. GitHub Actions scans committed files and runs tests. CI runs after a push; it cannot retract a leak, so check locally first.
- The checker rejects private/runtime paths, resume/document/database artifacts, known credential patterns, personal email addresses (fictional `example.invalid` fixtures allowed) and personal machine home paths. `--deny-file` accepts a local JSON list of extra private strings for a publisher's final audit. Keep this file outside public source.
- Pattern scans cannot recognize every name, career claim or identifier. Review added documents, fixtures, source comments, git author metadata and the staged diff before publishing. Do not publish a private blacklist as part of a test.

Enable the hook in a standalone source checkout using `git config core.hooksPath .githooks`. For an installed existing project, preserve its hook policy and add the checker to its existing pre-commit workflow if desired. The installer deliberately leaves host hooks alone. To check the whole host repo run `python3 .career-agent/tools/privacy_check.py --staged --repo .`.

This release was rebuilt from public code and blank data templates. No original resume, personal profile, application history, saved login, source chat, private job recommendation or historical user authorization is part of the release. Publish new code from this clean repository, never by adding the original private working directory to Git.
