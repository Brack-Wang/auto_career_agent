# Contributing

Focused fixes, better onboarding, useful adapters and clear documentation are welcome. Use English for public source, documentation and issue reports.

## Before opening an issue

Read the setup guide and [acceptance limits](docs/ACCEPTANCE.md). Use the bug-report template with an OS, Python version, commit/release and minimal fictional reproduction. Describe expected and actual behavior. Remove personal details from output and screenshots. Use [private reporting](SECURITY.md) for security issues.

## Development workflow

Use Python 3.10+ on macOS, Linux or WSL and install Poppler for PDF acceptance tests. Core helpers need no Python package dependencies. Work on a branch from `main`; keep candidate data and local outputs in ignored/private directories.

```sh
git switch -c your-change
git config core.hooksPath .githooks
# Refresh the manifest before tests that install this source.
python3 tools/release_manifest.py
python3 tools/run_tests.py
python3 tools/check_public_language.py
python3 tools/privacy_check.py --worktree
git diff --check
```

Enable this hook only in a standalone source checkout. Preserve an existing project's hook policy. The manifest defines what the installer copies; add new public root documents to its allowlist so the license and policies travel with installed code. Do not hand-edit file hashes.

Add regression coverage when it helps verify changed behavior. Documentation-only edits need content/link review and distribution checks. Use fictional fixtures with reserved `example.invalid` addresses. Never copy user resumes, private chats, saved sessions or personal preferences into tests.

Before committing, stage only intended changes and inspect the exact staged snapshot:

```sh
git diff --cached
python3 tools/privacy_check.py --staged
python3 tools/release_manifest.py --check
```

Choose Git author metadata you intend to publish. A worktree edit cannot sanitize a sensitive staged version. The optional `--deny-file` accepts a local JSON list of additional private strings; keep that file outside public source.

## Pull requests

Explain the concrete problem, resulting behavior, validation and remaining limitations. Distinguish offline fixtures from live browser/scheduler checks. Preserve authorization, provenance, unknown submission outcomes and private-state compatibility. Update relevant guides and `CHANGELOG.md` for user-visible changes.

Maintainers review contributions as availability permits and may request changes, defer a feature or close work outside project scope. Respect the [community guidelines](CODE_OF_CONDUCT.md).

By submitting a contribution, you agree that it may be distributed under the [MIT License](LICENSE). Submit only material you have the right to contribute, preserve third-party notices, and identify new dependencies and licenses. No contributor license agreement is currently required.
