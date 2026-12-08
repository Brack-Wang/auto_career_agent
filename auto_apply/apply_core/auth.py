"""Offline account-routing policy; this module never logs in or reads mail.

All observations/evidence references must come from supported browser/mail tools.
A caller-supplied ``verified`` flag is not independent proof. Inputs deliberately
contain metadata only: never pass passwords, OTP values, email bodies or tokenized
links. Read a validated transient secret through the authorized tool at execution
time; do not write it to this package, a template, a trace or an application ledger.

CUA restrictions override standing authorization: creating or changing a password
or other persistent authentication credential requires user handoff. Ordinary
one-time email verification is not a credential-change operation. Any action accepting terms,
including ordinary login, requires a fresh, specific confirmation. Saving a credential needs
approval of its particular password-manager destination. These are capabilities
of the current execution tool, not claims that password reset is unauthorized.
Observed ordinary login buttons are covered by the user's standing authorization;
a button needing a user gesture is not itself a reason to hand control back.
"""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit


DEFAULT_ACCOUNT = None
GMAIL_READ_ACTIONS = frozenset({"get_profile", "search_messages", "list_messages", "read_message"})
MAIL_KINDS = frozenset({"password_reset", "login_link", "email_otp", "verify_account"})
ROUTINE_LOGIN_PROMPTS = frozenset({
    "account_selection", "continue_existing_login", "browser_signin_confirmation",
})
SECURITY_CHALLENGES = frozenset({"captcha", "device_confirmation", "hardware_key"})
EMAIL_VERIFICATION_METHODS = frozenset({"email_otp", "confirmation_link"})
# Google SSO is allowed as a login method. Changing the mailbox/Google identity's
# own credentials/settings is a different operation and is outside this scope.
MAILBOX_IDENTITY_ORIGINS = frozenset({
    "https://accounts.google.com", "https://myaccount.google.com", "https://mail.google.com",
})
SECRET_KEYS = frozenset({"password", "new_password", "otp", "code", "token", "reset_url",
                         "login_url", "body", "raw_message", "secret", "access_token",
                         "refresh_token", "cookie", "cookies"})
BOOLEAN_OBSERVATIONS = frozenset({
    "official_origin_verified", "session_active", "new_credential_entry_due", "save_credential_due",
    "credential_destination_approved", "credential_store_available", "credential_store_secure",
    "account_absence_verified", "absence_response_is_ambiguous",
    "registration_completion_due", "recovery_requested", "recovery_message_validated",
    "terms_acceptance_due", "sso_provider_login_observed", "sso_source_origin_verified",
    "login_secret_redacted", "mail_readonly_verified",
    "sso_available", "sso_attempted", "sso_can_create_account", "passwordless_available",
    "passwordless_attempted", "passwordless_can_create_account", "saved_credential_available",
    "saved_credential_attempted", "sso_linked_account_exists", "account_exists_verified",
    "recovery_available", "recovery_attempted",
    "new_oauth_scope_due",
    "email_verification_required", "verification_value_available",
    "targeted_verification_ui_authorized", "tool_user_action_required",
})


def _email(value):
    """Case/whitespace normalization only; no Gmail alias/plus-address inference."""
    return value.strip().casefold() if isinstance(value, str) else ""


def _origin(value):
    """Accept an HTTPS origin, never a tokenized URL or embedded credentials."""
    if not isinstance(value, str) or any(c.isspace() for c in value):
        return None
    try:
        part = urlsplit(value)
        if (part.scheme != "https" or not part.hostname or part.username or part.password
                or part.path not in ("", "/") or part.query or part.fragment):
            return None
        port = part.port
        if port not in (None, 443):
            return None
        return "https://" + part.hostname.casefold()
    except (ValueError, TypeError):
        return None


def _time(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else None
    except (ValueError, OverflowError):
        return None


def _ref(value):
    return isinstance(value, str) and bool(value.strip())


def _contains_secret_fields(value):
    if isinstance(value, dict):
        return any(str(k).casefold() in SECRET_KEYS or _contains_secret_fields(v)
                   for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(_contains_secret_fields(v) for v in value)
    return False


def gmail_action_allowed(action, connected_email, expected_email=DEFAULT_ACCOUNT, *,
                         readonly_behavior_verified=False,
                         targeted_verification_ui_authorized=False,
                         login_secret_redacted=False):
    """Check targeted mail scope on the exact account; never execute a mail action.

    An adapter must map its actual tool operations to this small allowlist. A UI
    read that marks a message read cannot be mapped to read_message. Instead,
    open_target_verification_message represents the user's explicit authorization
    to open a recruiting verification message in Gmail UI, including its incidental
    read mark. It does not permit a standalone mark-read or any other mail write.
    Sending, drafts, labels, mark-read, deleting, settings and credentials are not
    in the allowlist. Full-message reads additionally require verified side-effect-
    free behavior: permission to read alone does not prove a connector preserves
    unread state. A known withheld value blocks further targeted reads through
    either channel. This function cannot grant missing connector permission or
    attest that an actual UI message matches the authorized recruiting request.
    """
    if not _email(expected_email) or _email(connected_email) != _email(expected_email):
        return False
    if type(login_secret_redacted) is not bool or (login_secret_redacted and action != "get_profile"):
        return False
    if action == "open_target_verification_message":
        return targeted_verification_ui_authorized is True
    return (action in GMAIL_READ_ACTIONS
            and (action != "read_message" or readonly_behavior_verified is True))


def _decision(action, reason):
    return {"action": action, "reason": reason, "scope": "offline_policy_only",
            "executes_browser_or_mail": False}


def _fresh_confirmation(observation, now, action="complete_registration"):
    confirmation = observation.get("action_confirmation", {})
    if not isinstance(confirmation, dict):
        return False
    confirmed_at = _time(confirmation.get("confirmed_at"))
    current = _time(now)
    fingerprint_key = "terms_fingerprint" if action == "accept_terms" else "registration_fingerprint"
    fingerprint = observation.get(fingerprint_key)
    return bool(
        confirmation.get("action") == action
        and confirmation.get("confirmed") is True
        and _ref(confirmation.get("evidence_id"))
        and _ref(fingerprint)
        and confirmation.get(fingerprint_key) == fingerprint
        and _email(confirmation.get("account_email")) == _email(observation.get("account_email"))
        and _origin(confirmation.get("site_origin")) == _origin(observation.get("site_origin"))
        and confirmed_at and current and timedelta(0) <= current - confirmed_at <= timedelta(minutes=5)
    )


def _terms_decision(observation, now):
    if _fresh_confirmation(observation, now, "accept_terms"):
        return _decision("accept_terms", "fresh_confirmation_bound_to_current_terms_action_origin_account_and_form")
    return _decision("needs_action_time_confirmation", "cua_requires_confirmation_for_any_terms_acceptance_including_login")


def _challenge_decision(observation):
    """Unknown prompts need inspection, not an invented user-intervention rule."""
    challenge = observation.get("challenge")
    if not challenge or challenge == "user_gesture":
        return None
    if isinstance(challenge, str) and challenge in SECURITY_CHALLENGES:
        return _decision("needs_user_action", "security_challenge_requires_current_tool_rules")
    if isinstance(challenge, str) and challenge in ({"mfa"} | EMAIL_VERIFICATION_METHODS):
        method = observation.get("email_verification_method")
        if (observation.get("email_verification_required") is True
                and isinstance(method, str) and method in EMAIL_VERIFICATION_METHODS
                and challenge in ("mfa", method)):
            return None
        return _decision("inspect_login_prompt", "observe_verification_method_before_routing")
    return _decision("inspect_login_prompt", "unclassified_challenge_requires_observed_prompt")


def _email_verification_decision(observation, expected_email, now):
    """Route ordinary email verification using metadata, never a secret or URL.

    verification_request/message use validate_mail_evidence's schema. The current
    verification_control must have available=True plus evidence_id, method,
    site_origin, account_email and request_id bound to this observed prompt.
    After a supported tool actually exposes the unredacted value/link, record
    verification_value_available=True, its evidence_id and message_id in
    verification_value_evidence_id/verification_value_message_id, and explicitly
    record login_secret_redacted=False. These are tool observations, not permission
    to retrieve a previously withheld value. The runtime must reobserve controls
    and keep the transient value out of router input, output and stored artifacts.
    """
    method = observation.get("email_verification_method")
    request = observation.get("verification_request")
    control = observation.get("verification_control")
    if (not isinstance(method, str) or method not in EMAIL_VERIFICATION_METHODS
            or not isinstance(request, dict) or not isinstance(control, dict)):
        return _decision("inspect_email_verification", "observed_method_request_and_control_required")
    expected_kinds = {"email_otp"} if method == "email_otp" else {"login_link", "verify_account"}
    origin = _origin(observation.get("site_origin"))
    sent, expiry, current = (_time(request.get("requested_at")),
                             _time(request.get("expires_at")), _time(now))
    senders = request.get("expected_sender_addresses")
    destinations = request.get("expected_destination_origins")
    if not (isinstance(request.get("kind"), str) and request.get("kind") in expected_kinds
            and _origin(request.get("site_origin")) == origin
            and _email(request.get("account_email")) == _email(expected_email)
            and request.get("official_origin_verified") is True
            and all(_ref(request.get(key)) for key in
                    ("request_id", "origin_evidence_id", "sender_evidence_id", "destination_evidence_id"))
            and isinstance(senders, list) and senders and all(_email(value) for value in senders)
            and isinstance(destinations, list) and destinations and all(_origin(value) for value in destinations)
            and sent and expiry and current and sent <= current < min(expiry, sent + timedelta(minutes=20))):
        return _decision("inspect_email_verification", "verification_request_unverified_mismatched_or_expired")
    if not (control.get("available") is True and _ref(control.get("evidence_id"))
            and control.get("method") == method
            and _origin(control.get("site_origin")) == origin
            and _email(control.get("account_email")) == _email(expected_email)
            and control.get("request_id") == request.get("request_id")):
        return _decision("inspect_email_verification", "current_verification_control_not_bound_to_request")
    message = observation.get("verification_message")
    if message is None:
        if (observation.get("mail_readonly_verified") is True
                or observation.get("targeted_verification_ui_authorized") is True):
            return _decision("read_correlated_verification_mail", "read_only_connector_or_authorized_target_gmail_ui")
        return _decision("inspect_mail_access", "verify_supported_targeted_mail_access")
    if (not isinstance(message, dict)
            or not _ref(observation.get("mail_validation_evidence_id"))
            or ("value_redacted" in message and message["value_redacted"] is not False)
            or not validate_mail_evidence(request, message, now, expected_email)["pass"]):
        return _decision("inspect_email_verification", "correlated_validated_mail_evidence_required")
    if not (observation.get("login_secret_redacted") is False
            and observation.get("verification_value_available") is True
            and _ref(observation.get("verification_value_evidence_id"))
            and observation.get("verification_value_message_id") == message.get("message_id")):
        return _decision("inspect_email_verification", "available_unredacted_value_evidence_required")
    action = "fill_email_verification_code" if method == "email_otp" else "open_email_confirmation_link"
    return _decision(action, "current_control_and_available_value_bound_to_validated_request")


def _routine_login_decision(observation):
    """Call only after origin/account and every sensitive-action guard passes.

    The observed prompt evidence must identify a currently visible button with
    one of the allowlisted meanings. A generic user_gesture label or a caller's
    routine=True flag cannot prove that meaning. This metadata router still does
    not execute clicks or independently attest to the supplied evidence.
    """
    prompt_type = observation.get("login_prompt_type")
    if (isinstance(prompt_type, str) and prompt_type in ROUTINE_LOGIN_PROMPTS
            and _ref(observation.get("prompt_evidence_id"))):
        return _decision("continue_observed_login", "ordinary_login_click_covered_by_standing_authorization")
    if prompt_type is not None or observation.get("challenge") == "user_gesture":
        return _decision("inspect_login_prompt", "current_allowlisted_prompt_and_evidence_required")
    return None


def choose_next_action(observation, expected_email=DEFAULT_ACCOUNT, now=None):
    """Choose one bounded next step from *observed* state, without executing it.

    Priority: required verified email step, matching session, offered SSO/passwordless, approved saved credential,
    controlled recovery, verified-absence registration. Registration/recovery
    sub-stages and tool-required handoffs take precedence. Unknown account absence
    never becomes permission to register; a generic anti-enumeration response is
    not absence evidence. Method-attempt flags prevent repeated failed loops.
    """
    if _contains_secret_fields(observation):
        return _decision("reject_metadata", "raw_secret_fields_not_allowed")
    if any(key in observation and type(observation[key]) is not bool for key in BOOLEAN_OBSERVATIONS):
        return _decision("reject_metadata", "boolean_observation_required")
    if not _email(expected_email) or _email(observation.get("account_email")) != _email(expected_email):
        return _decision("needs_user_action", "wrong_or_unverified_account")
    origin = _origin(observation.get("site_origin"))
    if (not origin or observation.get("official_origin_verified") is not True
            or not _ref(observation.get("origin_evidence_id"))):
        return _decision("verify_official_origin", "official_site_evidence_required")
    if _origin(observation.get("observed_origin")) != origin:
        return _decision("inspect_navigation", "observed_origin_must_match_current_verified_step")
    verification_message = observation.get("verification_message")
    if (observation.get("login_secret_redacted") is True
            or (isinstance(verification_message, dict) and verification_message.get("value_redacted") is True)):
        # A protected/withheld value must not be recovered by asking for the same
        # mail in HTML, raw form, headers, another connector or another rendering.
        return {**_decision("needs_user_action", "protected_login_value_unavailable"),
                "alternate_representation_retry_allowed": False}
    if observation.get("tool_user_action_required") is True:
        return _decision("needs_user_action", "current_execution_tool_requires_personal_action")
    if origin in MAILBOX_IDENTITY_ORIGINS:
        # Following an observed Google SSO provider flow is permitted. This is
        # distinct from recovering/resetting the Google/mailbox identity itself.
        source_origin = _origin(observation.get("sso_source_origin"))
        if (origin == "https://accounts.google.com"
                and observation.get("identity_operation") == "sso_login"
                and observation.get("sso_provider_login_observed") is True
                and observation.get("sso_source_origin_verified") is True
                and source_origin and source_origin not in MAILBOX_IDENTITY_ORIGINS
                and _ref(observation.get("sso_source_evidence_id"))
                and not any(observation.get(key) is True for key in
                            ("new_credential_entry_due", "save_credential_due", "recovery_available",
                             "recovery_requested", "registration_completion_due"))):
            challenge_decision = _challenge_decision(observation)
            if challenge_decision:
                return challenge_decision
            if observation.get("new_oauth_scope_due") is True:
                return _decision("needs_action_time_confirmation", "additional_oauth_scope_not_ordinary_login")
            if (observation.get("session_active") is True
                    and _email(observation.get("session_account_email")) != _email(expected_email)):
                return _decision("select_authorized_account", "identity_provider_account_mismatch")
            if observation.get("terms_acceptance_due") is True:
                return _terms_decision(observation, now)
            if observation.get("email_verification_required") is True:
                return _decision("inspect_login_prompt", "identity_provider_verification_needs_its_own_observed_supported_method")
            routine_decision = _routine_login_decision(observation)
            if routine_decision:
                return routine_decision
            return _decision("inspect_identity_provider_login", "authorized_observed_google_sso_only_no_identity_changes_or_new_oauth_scope")
        return _decision("out_of_scope", "mailbox_identity_changes_not_recruitment_account_actions")
    challenge_decision = _challenge_decision(observation)
    if challenge_decision and challenge_decision["action"] == "needs_user_action":
        return challenge_decision
    if (observation.get("session_active") is True
            and _email(observation.get("session_account_email")) != _email(expected_email)):
        return _decision("select_authorized_account", "active_session_belongs_to_other_or_unknown_account")
    # This flag means creation/change of a persistent credential, not OTP entry.
    # It cannot be bypassed by standing permission or a stored confirmation.
    if observation.get("new_credential_entry_due") is True:
        return _decision("needs_user_handoff", "cua_requires_handoff_before_new_auth_credential_entry")
    if observation.get("terms_acceptance_due") is True:
        return _terms_decision(observation, now)
    if observation.get("new_oauth_scope_due") is True:
        return _decision("needs_action_time_confirmation", "additional_oauth_scope_not_ordinary_login")
    if observation.get("save_credential_due") is True:
        if (observation.get("credential_store_available") is not True
                or observation.get("credential_store_secure") is not True):
            return _decision("needs_user_action", "secure_password_manager_save_capability_required")
        if not (_ref(observation.get("credential_destination"))
                and observation.get("credential_destination_approved") is True
                and _ref(observation.get("credential_destination_approval_evidence_id"))):
            return _decision("needs_user_action", "specific_credential_destination_approval_required")
        return _decision("save_via_approved_password_manager", "specific_destination_approved_no_plaintext_storage")

    absent = (observation.get("account_absence_verified") is True
              and _ref(observation.get("account_absence_evidence_id"))
              and observation.get("absence_response_is_ambiguous") is not True)
    if observation.get("registration_completion_due") is True:
        if not absent:
            return _decision("verify_account_existence", "registration_requires_proven_absence")
        if _fresh_confirmation(observation, now):
            return _decision("complete_registration", "fresh_confirmation_bound_to_account_origin_and_form")
        return _decision("needs_action_time_confirmation", "cua_requires_confirmation_for_registration_terms")
    if challenge_decision:
        return challenge_decision
    if observation.get("email_verification_required") is True:
        return _email_verification_decision(observation, expected_email, now)
    routine_decision = _routine_login_decision(observation)
    if routine_decision:
        return routine_decision
    if observation.get("session_active") is True:
        return _decision("reuse_session", "matching_authenticated_session")
    if observation.get("recovery_requested") is True:
        if observation.get("recovery_message_validated") is True and _ref(observation.get("mail_validation_evidence_id")):
            return _decision("open_validated_recovery_step", "stop_before_new_credential_entry")
        if observation.get("mail_readonly_verified") is not True:
            return _decision("needs_user_action", "mail_body_reads_suspended_until_side_effect_free_behavior_verified")
        return _decision("read_correlated_recovery_mail", "read_only_mail_evidence_required")

    if observation.get("sso_available") is True and observation.get("sso_attempted") is not True:
        # Inspect an unfamiliar SSO flow before accepting an implicit registration.
        if observation.get("sso_can_create_account") is not False and not absent:
            return _decision("inspect_sso_account_linking", "avoid_unverified_duplicate_registration")
        return _decision("use_observed_sso", "select_authorized_identity_inspect_terms_registration_and_additional_scope")
    if observation.get("passwordless_available") is True and observation.get("passwordless_attempted") is not True:
        if observation.get("passwordless_can_create_account") is not False and not absent:
            return _decision("inspect_passwordless_account_linking", "avoid_unverified_duplicate_registration")
        return _decision("request_passwordless_login", "use_correlated_read_only_mail_validation")
    if observation.get("saved_credential_available") is True and observation.get("saved_credential_attempted") is not True:
        if (_origin(observation.get("saved_credential_origin")) == origin
                and _email(observation.get("saved_credential_account_email")) == _email(expected_email)):
            return _decision("use_saved_credential", "credential_manager_fills_exact_origin_and_account")
        return _decision("inspect_saved_credential", "credential_scope_mismatch")
    if absent:
        if observation.get("sso_linked_account_exists") is True:
            return _decision("inspect_sso_account_linking", "conflicting_absence_and_existing_sso_evidence")
        return _decision("prepare_registration", "fill_nonsecret_fields_only_then_handoff_or_confirm_as_required")
    if (observation.get("account_exists_verified") is True
            and _ref(observation.get("account_exists_evidence_id"))
            and observation.get("recovery_available") is True):
        if observation.get("recovery_attempted") is True:
            return _decision("needs_user_action", "recovery_attempt_failed_do_not_repeat_reset_requests")
        return _decision("request_password_recovery", "request_mail_only_password_change_later_requires_handoff")
    return _decision("verify_account_existence", "unknown_account_state_no_registration_or_reset_guess")


def validate_mail_evidence(request, message, now, expected_email=DEFAULT_ACCOUNT):
    """Validate metadata of one mail result against a particular observed request.

    Expected sender addresses/destination origins must be established from the
    trusted site or prior verified correspondence, never learned solely from the
    candidate email. Origin matching is exact, not substring/suffix matching.
    Request correlation and authentication evidence are tool-observed attestations;
    this offline function cannot cryptographically authenticate an email itself.
    Expiry is capped at 20 minutes even if a message asserts a longer lifetime.
    """
    failures = []
    if _contains_secret_fields(request) or _contains_secret_fields(message):
        return {"pass": False, "failures": ["raw_secret_fields_not_allowed"], "scope": "metadata_only"}
    if request.get("kind") not in MAIL_KINDS or message.get("kind") != request.get("kind"):
        failures.append("mail_purpose_mismatch")
    for label, value in (("request_account", request.get("account_email")),
                         ("connected_account", message.get("connected_email")),
                         ("recipient", message.get("recipient_email"))):
        if not _email(expected_email) or _email(value) != _email(expected_email):
            failures.append(label + "_mismatch")
    origin = _origin(request.get("site_origin"))
    if (not origin or origin in MAILBOX_IDENTITY_ORIGINS
            or request.get("official_origin_verified") is not True
            or not _ref(request.get("origin_evidence_id"))):
        failures.append("unverified_or_out_of_scope_site")
    if not origin or _origin(message.get("site_origin")) != origin:
        failures.append("site_mismatch")
    if (not _ref(request.get("request_id")) or message.get("request_id") != request.get("request_id")
            or not _ref(message.get("request_match_evidence_id"))):
        failures.append("request_correlation_missing")
    if (not _ref(message.get("message_id")) or type(message.get("matching_message_count")) is not int
            or message.get("matching_message_count") != 1):
        failures.append("ambiguous_or_missing_message")
    senders = request.get("expected_sender_addresses", [])
    if (not isinstance(senders, list) or not senders or not all(_email(x) for x in senders)
            or not _ref(request.get("sender_evidence_id"))
            or _email(message.get("sender_address")) not in {_email(x) for x in senders}):
        failures.append("sender_mismatch_or_unverified")
    if message.get("sender_authenticated") is not True or not _ref(message.get("sender_auth_evidence_id")):
        failures.append("sender_authentication_missing")
    destinations = request.get("expected_destination_origins", [])
    if (not isinstance(destinations, list) or not destinations or not all(_origin(x) for x in destinations)
            or not _ref(request.get("destination_evidence_id"))
            or _origin(message.get("destination_origin")) not in {_origin(x) for x in destinations}):
        failures.append("destination_mismatch_or_unverified")
    sent, received, current, expiry = (_time(request.get("requested_at")),
                                      _time(message.get("received_at")), _time(now),
                                      _time(request.get("expires_at")))
    message_expiry = _time(message.get("expires_at")) if "expires_at" in message else None
    if (not all((sent, received, current, expiry)) or ("expires_at" in message and not message_expiry)):
        failures.append("invalid_or_missing_timestamps")
    elif not (sent <= received <= current < min(expiry, sent + timedelta(minutes=20), message_expiry or expiry)):
        failures.append("mail_stale_future_or_expired")
    return {"pass": not failures, "failures": failures, "scope": "metadata_only",
            "request_id": request.get("request_id"), "message_id": message.get("message_id")}
