# Prepare Chrome before the first live run

The default LinkedIn/X workflow uses the user's existing Chrome profile. Prepare the official **ChatGPT browser extension** before asking Codex to run live discovery. A Python installation or Codex CLI by itself does not provide desktop Chrome control.

## One-time preparation

1. In the desktop app, open **Settings > Computer Use**, choose Chrome (under **More browsers** if needed), and follow the official extension-store link shown there.
2. Enable the extension in the Chrome profile you intend to use. Return to the app and check that Chrome shows **Manage**.
3. In that same Chrome profile, sign in to LinkedIn and X yourself. Keep that browser available.
4. Start or reopen the Codex chat with **@Chrome** available. Allow the site access needed for LinkedIn and X when prompted; discovery does not require file-upload access.

These steps follow the [official ChatGPT browser extension setup](https://learn.chatgpt.com/docs/chrome-extension). The [built-in browser](https://learn.chatgpt.com/docs/browser) has a separate session; regular Chrome sign-ins are available through the extension. Sessions can expire and websites can request verification again.

## Agent preflight

Before the first search, inspect the host's available browser tools. Identify the intended Chrome profile from the current inventory or the user's browser mention. If several profiles are plausible, ask which one to use. Do not create a fresh isolated profile, log out, clear browser state, or reinstall an already connected extension.

Use the documented host browser API to open LinkedIn Jobs and X Home in that profile. Establish readiness from the visible page: a signed-in navigation/search surface, a sign-in page, or an access error. Do not inspect cookie databases, password stores, browser files or hidden application state. Record each site separately. Reading an old receipt is not a live check.

Write the actual observation under PRIVATE/intake/browser-check.json:

```json
{
  "browser": "chrome",
  "connection": "connected",
  "profile_label": null,
  "sites": {"linkedin": "signed_in", "x": "sign_in_required"},
  "observed_at": "2030-01-02T09:00:00+00:00",
  "tool_receipt_ref": "Replace with the actual browser tool result reference"
}
```

Use the observed profile label when available. Site states are `signed_in`, `sign_in_required`, `blocked` and `not_checked`; connection is `connected` or `unavailable`. Replace the example timestamp and states with real observations. Never add account identifiers, cookies, session tokens, passwords or page dumps to this record.

```sh
python3 career.py browser record-check --file .career-private/intake/browser-check.json
python3 career.py browser status
python3 career.py doctor
```

These commands only save and summarize host observations. They cannot install an extension, log in or prove current connectivity. The files are private and ignored by Git. Other agent runtimes need their own supported Chrome adapter with access to the selected profile; reading this repository does not grant that capability.

## Complete the first monitoring setup

Run one bounded search for the confirmed target on each enabled channel. Inspect visible query, location, date and sort controls: LinkedIn can retain previous account filters even when a search URL specifies another location. Use current controls to correct them. On X, inspect Latest and date filters when available. Record incomplete access honestly; do not count a sign-in page as a successful empty search.

If a channel needs login, request the host's manual browser handoff and let the user sign in there. Do not ask them to paste a password into chat or JSON. Resume in the same Chrome profile after control returns and verify the target page. Complete the available local setup and other checks while a channel is unavailable. Keep initial scheduler registration paused or unregistered until required channels work, unless the user explicitly requests partial coverage.

After a successful first run, register the requested schedule through the host scheduler and read it back. Each daily run reuses the selected Chrome profile and checks its current sessions. A later login expiry produces a blocked-channel report and preserves the last successful search checkpoint. Avoid repeated login attempts. Follow the host's current authentication and handoff rules; authentication access never grants application or outreach permission.
