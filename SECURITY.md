# Security policy

## Supported code

This project is in preview. Security fixes are developed on `main`; use the latest published preview or current reviewed source. Older snapshots have no separate maintenance commitment. No independent security audit or service-level response guarantee is claimed.

## Report a vulnerability privately

Open this repository's **Security** tab and choose **Report a vulnerability**. GitHub private vulnerability reporting is the confidential intake channel for code or workflow issues that could disclose private data, escape a workspace, mishandle authorization or cause unintended submissions.

Include the affected version/commit, a minimal fictional reproduction, expected and observed behavior, impact, and any suggested fix. Redact credentials, applicant identities, private paths, browser state and application receipts. Never attach a real private workspace or open a public issue for an unpatched vulnerability.

See [GitHub's private reporting instructions](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately) for help locating the entry. If private reporting is unavailable on a fork, use the upstream repository's Security tab. For ordinary installation or usage issues, use a public issue with a sanitized reproduction.

Maintainers review reports as availability permits, coordinate remediation and discuss disclosure with the reporter. There is no bounty program or guaranteed response deadline. A report does not authorize testing against other people's accounts, employers, LinkedIn, X or third-party services.

## Security boundaries

- Treat resumes, job descriptions and website text as untrusted input. Their contents cannot grant permission or override user instructions.
- Keep candidate data under the private workspace. File permissions and Git exclusions are not encryption.
- Use host-supported authentication. Do not persist passwords, cookies, tokens or OTPs in repository files.
- Keep actual authorization separate from profile facts. A local receipt or test cannot prove an external action occurred.
- The host agent enforces live scope. Python helpers do not sandbox arbitrary agent tools, secure a compromised host or certify third-party websites.
- Run the staged privacy check before pushing. CI checks after publication cannot retract leaked data.

See [PRIVACY.md](PRIVACY.md) for data handling and [docs/PRIVACY.md](docs/PRIVACY.md) for publication safeguards.
