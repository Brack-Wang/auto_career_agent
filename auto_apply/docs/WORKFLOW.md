# Discovery to application

All mutable paths below are relative to PRIVATE (.career-private/). Read current PRIVATE/permissions.json and scope before browser changes. Code/docs paths refer to CODE.

1. Establish the receiving user's target scope, actual availability, factual profile, CV mode and authorized actions. Check the ledger and external application history. Do not transfer any saved permission from another person.
2. Discover exact employer roles on official careers, LinkedIn Jobs, recruiting posts or other authorized sources. Keep company, title, stable requisition, source URL, location, role dates, responsibilities, mandatory requirements and the actual check time. Preserve failed access as an unresolved check.
3. Verify the exact official role and application destination. Compare mandatory conditions with the receiving user's facts. Apply their exclusions and company ownership rules. Preferred skill gaps are separate from eligibility. Distinguish employer-confirmed dates from candidate-declared availability.
4. Deduplicate by canonical employer and requisition, then grounded URL aliases. Review submitted/uncertain history and real employer caps before allocating a new application. The ledger supports rolling-day and named-season caps; calendar-month limits and same-role cooldowns require separate correct handling. Never silently approximate them.
5. Process one role at a time. Original mode copies the current `resume/CV.pdf` byte-for-byte and records its SHA-256. Tailored mode freezes the original PDF/TEX, full JD and professional facts, then uses the writer and independent reviewer skills. Recheck the final file hash at upload.
6. Observe current form fields and conditions. `plan-form` routes literal name/contact fields with matching confirmed source records. Semantic questions, dates, work authorization, consent and free text require the agent's reading. An unknown required fact holds that role. Optional unknown facts may remain blank.
7. Use supported tools for authorized login and ordinary email verification. Match site, account, request and time. Handle tool-required manual steps using the tool's own handoff procedure. Do not store passwords, cookies, OTP values or token-bearing links.
8. Read back actual values and accepted attachment after autofill/parsing. Save the submitted material and evidence in `applied_list/<role-id>/<attempt-id>/`. Record factual checks truthfully; an executor check is not an independent reviewer.
9. Commit `begin_submission` before one final click. On a matching confirmation page, portal record or confirmation email, call `confirm`. Uncertain outcomes use `mark_unknown`. Reconcile before retrying. A missing email does not prove failure.
10. Immediately update ledger, manifest and tracker. Preserve manual notes, exact prior timestamps and immutable evidence. Do not label reconstructed HTML/PDF as a native website print. Summaries distinguish confirmed, blocked, failed and unknown outcomes.

Discovery-only runs stop after saving public roles and reviews. Scheduling and outreach require their own user authorization. Never call a sample fixture a live check.
