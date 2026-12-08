"""Record host-observed Chrome readiness without storing authentication data."""
from datetime import datetime, timezone

from .onboarding import reject_secrets
from .workspace import init, read, write

CONFIG = "auto_apply/config/browser.json"
SITE_STATES = {"signed_in", "sign_in_required", "blocked", "not_checked"}


def status(root):
    root = init(root)
    settings = read(root / CONFIG)
    check = settings.get("last_check")
    sites = check["sites"] if check else {"linkedin": "not_checked", "x": "not_checked"}
    connected = bool(check and check["connection"] == "connected")
    return {"required_browser": "Chrome with the official ChatGPT browser extension",
            "profile_label": (check or {}).get("profile_label"), "last_check": check,
            "last_recorded_ready": connected and all(v == "signed_in" for v in sites.values()),
            "channels_needing_setup": [k for k, v in sites.items() if not connected or v != "signed_in"],
            "setup_guide": "docs/BROWSER_SETUP.md",
            "note": "This is a saved host observation, not a live browser probe. Recheck the same Chrome profile at each run; never store passwords or cookies here."}


def record_check(root, file):
    root = init(root)
    value = read(file)
    reject_secrets(value)
    fields = {"browser", "connection", "profile_label", "sites", "observed_at", "tool_receipt_ref"}
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError("Browser check needs browser, connection, profile_label, sites, observed_at and tool_receipt_ref")
    if value["browser"] != "chrome" or value["connection"] not in {"connected", "unavailable"}:
        raise ValueError("Record the observed Chrome extension connection")
    if value["profile_label"] is not None and (not isinstance(value["profile_label"], str) or not value["profile_label"].strip()):
        raise ValueError("profile_label must be the selected Chrome profile label or null")
    if not isinstance(value["sites"], dict) or set(value["sites"]) != {"linkedin", "x"}:
        raise ValueError("Record LinkedIn and X readiness separately")
    if any(not isinstance(v, str) or v not in SITE_STATES for v in value["sites"].values()):
        raise ValueError("Unsupported site readiness state")
    if value["connection"] == "unavailable" and "signed_in" in value["sites"].values():
        raise ValueError("An unavailable browser cannot establish a signed-in session")
    if not isinstance(value["tool_receipt_ref"], str) or not value["tool_receipt_ref"].strip():
        raise ValueError("Use a real host browser observation reference")
    if not isinstance(value["observed_at"], str):
        raise ValueError("Browser observation needs an ISO-8601 timestamp with timezone")
    try:
        observed = datetime.fromisoformat(value["observed_at"].replace("Z", "+00:00"))
        if observed.tzinfo is None or observed > datetime.now(timezone.utc):
            raise ValueError()
    except ValueError as exc:
        raise ValueError("Browser observation needs a non-future ISO-8601 timestamp with timezone") from exc
    settings = read(root / CONFIG)
    settings["last_check"] = value
    write(root / CONFIG, settings)
    return status(root)
