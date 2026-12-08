# Receiving-user setup

Follow CODE/docs/ONBOARDING.md for the canonical setup protocol. CODE identifies public programs; PRIVATE identifies the receiving project/.career-private directory. Run career.py onboard; it creates only missing blank data and keeps existing facts, history and permissions.

The agent maintains confirmed profile JSON, source records, literal answer bank and PROFILE.md through the proposal/confirmation commands. Original CV mode uses PRIVATE/resume/CV.pdf. Tailored mode also needs the matching editable TeX source and a working compiler. required_pdf_pages=null preserves the master PDF length; a positive integer sets a different explicitly chosen target.

PRIVATE/auto_apply/config/job_search.json holds user scope and preferences. Onboarding synchronizes exclusions and CV mode into the relevant private profile/CV config. Advanced changes such as company aliases, application caps and schedule timezone belong here; derive them from actual user instructions and employer evidence. Defaults contain no inherited employer, country, season or schedule preference. PRIVATE/permissions.json is the current operation permission record.

Connect the current user's browser/email tools. account-plan requires the intended account explicitly. Do not save credentials, OTPs or session cookies. Configure a schedule only through the host's supported scheduler when the user asks for it. daily_progress.py reads the private schedule timezone (default UTC) but does not schedule anything.

Ledger creates its database on first use at PRIVATE/auto_apply/state/applications.sqlite. Check the user's existing external/manual application history before the first submission; a blank local database cannot establish prior history.
