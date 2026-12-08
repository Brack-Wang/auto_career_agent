"""Offline CV branch selection; does not establish application eligibility."""

MODES = ("original", "tailored", "selective")


def resolve_cv_route(company, config, mode=None):
    if config.get("schema_version") != 1:
        raise ValueError("Unsupported CV routing configuration")
    selected = mode if mode is not None else config["default_mode"]
    if selected not in MODES:
        raise ValueError("Unknown CV mode")
    if not isinstance(company, str) or not company.strip():
        raise ValueError("An observed employer name is required")
    aliases = {k.strip().casefold(): v.strip().casefold()
               for k, v in config.get("company_aliases", {}).items()}

    def normalized(value):
        name = value.strip().casefold()
        return aliases.get(name, name)

    name = normalized(company)
    excluded = {normalized(c) for c in config["excluded_companies"]}
    designated = {normalized(c) for c in config["tailored_companies"]}
    effective = None if name in excluded else (
        "tailored" if selected == "tailored" or
        (selected == "selective" and name in designated) else "original")
    return {
        "company": company.strip(), "requested_mode": selected,
        "mode_source": "explicit_override" if mode is not None else "config_default",
        "effective_cv_mode": effective,
        "blocked_company": name in excluded,
        "cv_agents": ["tailor-research-cv", "audit-research-cv"]
        if effective == "tailored" else [],
        "independent_cv_review_required": effective == "tailored",
        "submission_ready": False,
        "scope": "Material routing only; verify live job, sensitivity, eligibility, history and caps separately.",
    }
