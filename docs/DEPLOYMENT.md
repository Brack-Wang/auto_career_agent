# Deployment and upgrades

Use Python 3.10+ on macOS, Linux or WSL. Core operations require no API key and no Python package installation. For PDF extraction/layout checks install Poppler (`pdftotext` and `pdfinfo`) with the operating system's package manager. Tailored LaTeX resumes also need a compatible TeX engine. Native Windows is not supported by the POSIX discovery lock helper; use WSL.

Two supported layouts:

1. Open the cloned repository as the career project. Run `python3 career.py onboard` from its root.
2. Install into a separate project: `python3 career.py install --project /path/to/project`. From that project run `python3 .career-agent/career.py onboard`.

The installer verifies `release_files.json` against every copied file. It copies public source only, never a current private workspace, `.git`, cache or machine account. It registers `.agents/skills/career-agent/`, adds a scoped block to AGENTS.md, appends Git ignore rules and initializes blank private templates. Existing unrelated files and AGENTS content are preserved. If source or skill files were edited, upgrade stops with an explanation; save/merge those edits explicitly. Unknown existing vendor/skill directories are not overwritten. Reinstalling does not reset private profiles, permissions or history. The installer does not replace a project's Git hooks or execute package managers.

To upgrade, update a separate checkout of this repository, review the change, run its tests, then run its installer against the existing project. The release manifest must match the checked-out code. There is no automatic network update. Back up `.career-private/` privately before a version migration. Removing `.career-agent/` and its registered skill does not remove user data; remove the marked AGENTS section if uninstalling. Delete `.career-private/` only on that user's explicit request.

CODE paths identify programs and blank templates. PRIVATE paths identify all actual data. `CAREER_WORKSPACE` can point to an external directory whose final component is `.career-private`; use a distinct workspace per person and do not share its contents. Launch commands from the intended project root. Symbolic links in private workspace paths are rejected so writes cannot escape into another directory.

Codex discovers the repository skill through `.agents/skills/career-agent/SKILL.md`; if a session has already loaded skills, reopen/reload the project or explicitly ask it to read the file. Agent guidance also lives in AGENTS.md. See the official [Codex skills documentation](https://developers.openai.com/codex/skills) and [AGENTS.md documentation](https://developers.openai.com/codex/guides/agents-md). Other agent runtimes can read the same Markdown instructions without a Codex-specific service.

Before live applications, the host must expose supported tools for current browser observations, input, uploads and confirmation evidence. If email verification is needed, connect a supported email tool or use the tool's manual handoff. No login session, credential or connected account ships with this project. See `auto_apply/docs/ADAPTER_GUIDE.md` for the interface contract. Local smoke tests cover onboarding and offline adapters; they do not certify every employer's live website.

Daily monitoring requires both supported LinkedIn/X access and a registered host scheduler. Installation adds an inactive private monitoring template; it never copies or activates the publisher's schedule. Existing installations receive the new file only when absent. See [MONITORING.md](MONITORING.md) for configuration, scheduler readback, run reports and recovery. A local schedule also needs the host execution environment to be available at run time.
