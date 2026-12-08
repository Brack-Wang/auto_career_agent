"""Synthetic metadata only; no credentials, codes, message bodies or live requests."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apply_core.auth import choose_next_action, gmail_action_allowed, validate_mail_evidence


EMAIL = "candidate@example.invalid"
ORIGIN = "https://careers.example.invalid"
NOW = "2026-10-01T14:05:00Z"


def observed(**updates):
    base = {"account_email": EMAIL, "site_origin": ORIGIN, "observed_origin": ORIGIN,
            "official_origin_verified": True, "origin_evidence_id": "browser-origin-1"}
    base.update(updates)
    return base


def mail_pair():
    request = {"request_id": "request-1", "kind": "password_reset", "account_email": EMAIL,
               "site_origin": ORIGIN, "official_origin_verified": True,
               "origin_evidence_id": "browser-origin-1", "requested_at": "2026-10-01T14:00:00Z",
               "expires_at": "2026-10-01T14:15:00Z",
               "expected_sender_addresses": ["accounts@example.invalid"],
               "sender_evidence_id": "observed-sender-1", "expected_destination_origins": [ORIGIN],
               "destination_evidence_id": "observed-destination-1"}
    message = {"message_id": "message-1", "request_id": "request-1", "kind": "password_reset",
               "connected_email": EMAIL, "recipient_email": EMAIL, "site_origin": ORIGIN,
               "request_match_evidence_id": "request-match-1", "matching_message_count": 1,
               "sender_address": "accounts@example.invalid", "sender_authenticated": True,
               "sender_auth_evidence_id": "mail-auth-1", "destination_origin": ORIGIN,
               "received_at": "2026-10-01T14:01:00Z"}
    return request, message


def email_verification(method="email_otp"):
    request, message = mail_pair()
    request["kind"] = message["kind"] = "email_otp" if method == "email_otp" else "verify_account"
    return observed(
        email_verification_required=True, email_verification_method=method, challenge="mfa",
        verification_request=request, verification_message=message,
        verification_control={"available": True, "evidence_id": "visible-control-1", "method": method,
                              "site_origin": ORIGIN, "account_email": EMAIL, "request_id": request["request_id"]},
        mail_validation_evidence_id="validated-mail-1", login_secret_redacted=False,
        verification_value_available=True, verification_value_evidence_id="transient-value-observed-1",
        verification_value_message_id=message["message_id"])


class GmailScopeTests(unittest.TestCase):
    def test_explicit_target_ui_read_scope_includes_no_generic_write(self):
        action = "open_target_verification_message"
        self.assertFalse(gmail_action_allowed(action, EMAIL, EMAIL))
        self.assertTrue(gmail_action_allowed(action, EMAIL, EMAIL, targeted_verification_ui_authorized=True))
        for granted in (False, "true", 1, None):
            self.assertFalse(gmail_action_allowed(action, EMAIL, EMAIL,
                                                 targeted_verification_ui_authorized=granted))
        self.assertFalse(gmail_action_allowed(action, "other@example.invalid", EMAIL,
                                             targeted_verification_ui_authorized=True))
        for action in ("read_message", "open_target_verification_message", "search_messages", "mark_read"):
            self.assertFalse(gmail_action_allowed(action, EMAIL, EMAIL, readonly_behavior_verified=True,
                                                 targeted_verification_ui_authorized=True,
                                                 login_secret_redacted=True))
        for action in ("send_message", "create_draft", "mark_read", "mark_unread", "add_label",
                       "delete_message", "trash", "archive", "change_password", "update_settings"):
            self.assertFalse(gmail_action_allowed(action, EMAIL, EMAIL, targeted_verification_ui_authorized=True))

    def test_exact_read_account_and_explicit_allowlist(self):
        for action in ("get_profile", "list_messages", "search_messages"):
            self.assertTrue(gmail_action_allowed(action, EMAIL, EMAIL))
        self.assertFalse(gmail_action_allowed("read_message", "other@example.invalid", EMAIL))

    def test_full_message_read_requires_verified_readonly_behavior(self):
        self.assertFalse(gmail_action_allowed("read_message", EMAIL, EMAIL))
        for verified in (False, "true", 1, None):
            self.assertFalse(gmail_action_allowed("read_message", EMAIL, EMAIL,
                                                 readonly_behavior_verified=verified))
        self.assertTrue(gmail_action_allowed("read_message", EMAIL, EMAIL,
                                             readonly_behavior_verified=True))
        self.assertFalse(gmail_action_allowed("read_message", "other@example.invalid", EMAIL,
                                              readonly_behavior_verified=True))

    def test_every_write_and_unknown_operation_denied(self):
        for action in ("send_message", "create_draft", "mark_read", "mark_unread", "add_label",
                       "delete_message", "trash", "archive", "change_password", "update_settings",
                       "get_attachment", "execute", "", "READ_MESSAGE"):
            with self.subTest(action=action):
                self.assertFalse(gmail_action_allowed(action, EMAIL, EMAIL))

    def test_no_alias_equivalence_or_empty_policy_account(self):
        self.assertFalse(gmail_action_allowed("read_message", "candidate+jobs@example.invalid", EMAIL))
        self.assertFalse(gmail_action_allowed("read_message", "", ""))


class AuthRoutingTests(unittest.TestCase):
    def route(self, **updates):
        return choose_next_action(observed(**updates), EMAIL, NOW)["action"]

    def test_valid_session_precedes_recovery(self):
        self.assertEqual(self.route(session_active=True, session_account_email=EMAIL,
                                    recovery_available=True), "reuse_session")

    def test_other_session_never_reused(self):
        self.assertEqual(self.route(session_active=True, session_account_email="other@example.invalid"),
                         "select_authorized_account")
        self.assertEqual(self.route(session_active=True, session_account_email="other@example.invalid",
                                    registration_completion_due=True), "select_authorized_account")

    def test_wrong_account_or_unverified_origin_stops(self):
        self.assertEqual(self.route(account_email="other@example.invalid"), "needs_user_action")
        self.assertEqual(self.route(official_origin_verified=False), "verify_official_origin")
        self.assertEqual(self.route(origin_evidence_id=""), "verify_official_origin")

    def test_origin_cannot_be_a_link_credentials_or_lookalike(self):
        for origin in ("http://careers.example.invalid", ORIGIN + "/reset", ORIGIN + "?state=example",
                       "https://userinfo@careers.example.invalid", "https://careers.example.invalid:8443"):
            with self.subTest(origin=origin):
                self.assertEqual(self.route(site_origin=origin), "verify_official_origin")
        self.assertEqual(self.route(observed_origin="https://careers.example.invalid.attacker.invalid"),
                         "inspect_navigation")

    def test_mailbox_identity_cannot_be_password_reset_target(self):
        for origin in ("https://accounts.google.com", "https://mail.google.com", "https://myaccount.google.com"):
            self.assertEqual(self.route(site_origin=origin, observed_origin=origin,
                                        new_credential_entry_due=True), "out_of_scope")

    def test_observed_google_sso_can_be_inspected_without_identity_changes(self):
        base = {"site_origin": "https://accounts.google.com", "observed_origin": "https://accounts.google.com",
                "identity_operation": "sso_login", "sso_provider_login_observed": True,
                "sso_source_origin_verified": True, "sso_source_origin": ORIGIN,
                "sso_source_evidence_id": "observed-sso-entry-1"}
        self.assertEqual(self.route(**base), "inspect_identity_provider_login")
        for update in ({"sso_source_evidence_id": ""}, {"sso_source_origin_verified": False},
                       {"sso_source_origin": "https://mail.google.com"}, {"new_credential_entry_due": True},
                       {"identity_operation": "change_settings"}, {"recovery_requested": True}):
            self.assertEqual(self.route(**{**base, **update}), "out_of_scope")
        self.assertEqual(self.route(**base, challenge="mfa"), "inspect_login_prompt")
        self.assertEqual(self.route(**base, terms_acceptance_due=True), "needs_action_time_confirmation")

    def test_all_new_credential_entry_requires_handoff(self):
        for destination_ready in (False, True):
            self.assertEqual(self.route(new_credential_entry_due=True,
                                        credential_destination_approved=destination_ready,
                                        credential_destination="User-chosen manager"), "needs_user_handoff")
        self.assertEqual(self.route(new_credential_entry_due=True, session_active=True,
                                    session_account_email=EMAIL), "needs_user_handoff")

    def test_specific_destination_approval_required_for_saving(self):
        self.assertEqual(self.route(save_credential_due=True), "needs_user_action")
        self.assertEqual(self.route(save_credential_due=True, credential_destination_approved=True),
                         "needs_user_action")
        self.assertEqual(self.route(save_credential_due=True, credential_store_available=True,
                                    credential_store_secure=True, credential_destination="User-chosen manager"),
                         "needs_user_action")
        self.assertEqual(self.route(save_credential_due=True, credential_destination_approved=True,
                                    credential_store_available=True, credential_store_secure=True,
                                    credential_destination="User-chosen manager",
                                    credential_destination_approval_evidence_id="approval-1"),
                         "save_via_approved_password_manager")
        self.assertEqual(self.route(save_credential_due=True, credential_destination_approved=True,
                                    credential_store_available=True, credential_store_secure=False,
                                    credential_destination="Plaintext file",
                                    credential_destination_approval_evidence_id="approval-2"),
                         "needs_user_action")

    def test_security_challenges_are_never_bypassed(self):
        for challenge in ("captcha", "device_confirmation", "hardware_key"):
            self.assertEqual(self.route(challenge=challenge), "needs_user_action")
        self.assertEqual(self.route(challenge="captcha", session_active=True, session_account_email=EMAIL),
                         "needs_user_action")

    def test_unknown_challenge_and_user_gesture_are_inspected_without_handoff(self):
        for challenge in ("user_gesture", "unknown", "unfamiliar_prompt", {"unexpected": True}):
            self.assertEqual(self.route(challenge=challenge), "inspect_login_prompt")
        self.assertEqual(self.route(challenge="unknown", login_prompt_type="continue_existing_login",
                                    prompt_evidence_id="visible-button-1"), "inspect_login_prompt")

    def test_observed_routine_login_clicks_use_standing_authorization(self):
        for prompt_type in ("account_selection", "continue_existing_login", "browser_signin_confirmation"):
            for challenge in (None, "user_gesture"):
                self.assertEqual(self.route(login_prompt_type=prompt_type, challenge=challenge,
                                            prompt_evidence_id="current-visible-button-1"),
                                 "continue_observed_login")

    def test_routine_label_without_current_prompt_evidence_is_inspected(self):
        for update in ({"login_prompt_type": "continue_existing_login"},
                       {"login_prompt_type": "continue_existing_login", "prompt_evidence_id": " "},
                       {"login_prompt_type": "unknown", "prompt_evidence_id": "button-1"},
                       {"login_prompt_type": ["continue_existing_login"], "prompt_evidence_id": "button-1"},
                       {"challenge": "user_gesture", "routine": True}):
            self.assertEqual(self.route(**update), "inspect_login_prompt")

    def test_routine_click_never_overrides_sensitive_guards(self):
        prompt = {"login_prompt_type": "continue_existing_login", "prompt_evidence_id": "button-1",
                  "challenge": "user_gesture"}
        cases = (({"new_credential_entry_due": True}, "needs_user_handoff"),
                 ({"terms_acceptance_due": True}, "needs_action_time_confirmation"),
                 ({"new_oauth_scope_due": True}, "needs_action_time_confirmation"),
                 ({"save_credential_due": True}, "needs_user_action"),
                 ({"registration_completion_due": True, "account_absence_verified": True,
                   "account_absence_evidence_id": "absence-1"}, "needs_action_time_confirmation"),
                 ({"challenge": "mfa"}, "inspect_login_prompt"),
                 ({"challenge": "captcha"}, "needs_user_action"),
                 ({"challenge": "device_confirmation"}, "needs_user_action"),
                 ({"login_secret_redacted": True}, "needs_user_action"))
        for update, action in cases:
            with self.subTest(update=update):
                self.assertEqual(self.route(**{**prompt, **update}), action)

    def test_routine_click_still_requires_current_origin_and_authorized_account(self):
        prompt = {"login_prompt_type": "account_selection", "prompt_evidence_id": "button-1"}
        cases = (({"account_email": "other@example.invalid"}, "needs_user_action"),
                 ({"origin_evidence_id": ""}, "verify_official_origin"),
                 ({"observed_origin": "https://other.invalid"}, "inspect_navigation"),
                 ({"session_active": True, "session_account_email": "other@example.invalid"},
                  "select_authorized_account"))
        for update, action in cases:
            self.assertEqual(self.route(**{**prompt, **update}), action)

    def test_google_routine_login_requires_verified_sso_source_and_no_extra_scope(self):
        base = {"site_origin": "https://accounts.google.com", "observed_origin": "https://accounts.google.com",
                "identity_operation": "sso_login", "sso_provider_login_observed": True,
                "sso_source_origin_verified": True, "sso_source_origin": ORIGIN,
                "sso_source_evidence_id": "observed-sso-entry-1", "challenge": "user_gesture",
                "login_prompt_type": "browser_signin_confirmation", "prompt_evidence_id": "button-1"}
        self.assertEqual(self.route(**base), "continue_observed_login")
        cases = (({"sso_source_evidence_id": ""}, "out_of_scope"),
                 ({"new_credential_entry_due": True}, "out_of_scope"),
                 ({"save_credential_due": True}, "out_of_scope"),
                 ({"terms_acceptance_due": True}, "needs_action_time_confirmation"),
                 ({"new_oauth_scope_due": True}, "needs_action_time_confirmation"),
                 ({"challenge": "mfa"}, "inspect_login_prompt"),
                 ({"challenge": "unknown"}, "inspect_login_prompt"))
        for update, action in cases:
            self.assertEqual(self.route(**{**base, **update}), action)

    def test_ssopasswordless_precedes_saved_password(self):
        self.assertEqual(self.route(sso_available=True, sso_can_create_account=False,
                                    saved_credential_available=True), "use_observed_sso")
        self.assertEqual(self.route(passwordless_available=True, passwordless_can_create_account=False,
                                    saved_credential_available=True), "request_passwordless_login")

    def test_unknown_sso_or_passwordless_account_creation_is_inspected(self):
        self.assertEqual(self.route(sso_available=True), "inspect_sso_account_linking")
        self.assertEqual(self.route(passwordless_available=True), "inspect_passwordless_account_linking")

    def test_saved_credential_bound_to_origin_and_account(self):
        base = {"saved_credential_available": True, "saved_credential_account_email": EMAIL,
                "saved_credential_origin": ORIGIN}
        self.assertEqual(self.route(**base), "use_saved_credential")
        self.assertEqual(self.route(**{**base, "saved_credential_account_email": "other@example.invalid"}),
                         "inspect_saved_credential")
        self.assertEqual(self.route(**{**base, "saved_credential_origin": "https://other.invalid"}),
                         "inspect_saved_credential")

    def test_unknown_absence_never_registers(self):
        for update in ({}, {"account_absence_verified": True},
                       {"account_absence_verified": True, "account_absence_evidence_id": "generic-response",
                        "absence_response_is_ambiguous": True}):
            self.assertEqual(self.route(**update), "verify_account_existence")

    def test_verified_absence_allows_nonsecret_preparation_only(self):
        base = {"account_absence_verified": True, "account_absence_evidence_id": "absence-1"}
        self.assertEqual(self.route(**base), "prepare_registration")
        self.assertEqual(self.route(**base, sso_linked_account_exists=True), "inspect_sso_account_linking")
        self.assertEqual(self.route(**base, registration_completion_due=True), "needs_action_time_confirmation")

    def test_registration_confirmation_is_fresh_and_narrowly_bound(self):
        base = observed(account_absence_verified=True, account_absence_evidence_id="absence-1",
                        registration_completion_due=True, registration_fingerprint="form-revision-1")
        confirm = {"action": "complete_registration", "confirmed": True, "evidence_id": "user-confirm-1",
                   "registration_fingerprint": "form-revision-1", "account_email": EMAIL,
                   "site_origin": ORIGIN, "confirmed_at": "2026-10-01T14:04:00Z"}
        base["action_confirmation"] = confirm
        self.assertEqual(choose_next_action(base, EMAIL, NOW)["action"], "complete_registration")
        for key, value in (("account_email", "other@example.invalid"), ("site_origin", "https://other.invalid"),
                           ("registration_fingerprint", "changed-form"), ("confirmed_at", "2026-10-01T13:00:00Z"),
                           ("confirmed_at", "2026-10-01T15:00:00Z"), ("evidence_id", "")):
            changed = copy.deepcopy(base); changed["action_confirmation"][key] = value
            self.assertEqual(choose_next_action(changed, EMAIL, NOW)["action"], "needs_action_time_confirmation")

    def test_login_terms_require_fresh_specific_confirmation_even_for_existing_account(self):
        base = observed(terms_acceptance_due=True, terms_fingerprint="terms-and-form-1",
                        account_exists_verified=True, account_exists_evidence_id="account-1",
                        passwordless_available=True, passwordless_can_create_account=False)
        self.assertEqual(choose_next_action(base, EMAIL, NOW)["action"], "needs_action_time_confirmation")
        base["session_active"] = True; base["session_account_email"] = EMAIL
        self.assertEqual(choose_next_action(base, EMAIL, NOW)["action"], "needs_action_time_confirmation")
        base["action_confirmation"] = {
            "action": "accept_terms", "confirmed": True, "evidence_id": "user-terms-confirm-1",
            "terms_fingerprint": "terms-and-form-1", "account_email": EMAIL, "site_origin": ORIGIN,
            "confirmed_at": "2026-10-01T14:04:00Z",
        }
        self.assertEqual(choose_next_action(base, EMAIL, NOW)["action"], "accept_terms")
        for key, value in (("action", "complete_registration"), ("terms_fingerprint", "changed-terms"),
                           ("site_origin", "https://other.invalid"), ("account_email", "other@example.invalid"),
                           ("confirmed_at", "2026-10-01T12:00:00Z"), ("evidence_id", "")):
            changed = copy.deepcopy(base); changed["action_confirmation"][key] = value
            self.assertEqual(choose_next_action(changed, EMAIL, NOW)["action"], "needs_action_time_confirmation")

    def test_confirmation_never_authorizes_new_credential_entry(self):
        self.assertEqual(self.route(new_credential_entry_due=True, action_confirmation={"confirmed": True}),
                         "needs_user_handoff")

    def test_recovery_request_requires_account_evidence(self):
        self.assertEqual(self.route(recovery_available=True), "verify_account_existence")
        base = {"account_exists_verified": True, "account_exists_evidence_id": "account-1",
                "recovery_available": True}
        self.assertEqual(self.route(**base), "request_password_recovery")
        self.assertEqual(self.route(**base, recovery_attempted=True), "needs_user_action")

    def test_recovery_waits_for_correlated_mail_then_stops_before_password(self):
        self.assertEqual(self.route(recovery_requested=True, mail_readonly_verified=True), "read_correlated_recovery_mail")
        self.assertEqual(self.route(recovery_requested=True, recovery_message_validated=True,
                                    mail_readonly_verified=True),
                         "read_correlated_recovery_mail")
        self.assertEqual(self.route(recovery_requested=True, recovery_message_validated=True,
                                    mail_validation_evidence_id="validated-mail-1"), "open_validated_recovery_step")
        self.assertEqual(self.route(recovery_requested=True, recovery_message_validated=True,
                                    mail_validation_evidence_id="validated-mail-1", new_credential_entry_due=True),
                         "needs_user_handoff")

    def test_unverified_mail_body_read_does_not_execute_or_retry(self):
        self.assertEqual(self.route(recovery_requested=True), "needs_user_action")
        self.assertEqual(self.route(recovery_requested=True, mail_readonly_verified=False), "needs_user_action")
        self.assertEqual(self.route(recovery_requested=True, mail_readonly_verified="true"), "reject_metadata")

    def test_redacted_login_secret_never_falls_back_to_alternate_representation(self):
        result = choose_next_action(observed(login_secret_redacted=True, recovery_requested=True,
                                             mail_readonly_verified=True, sso_available=True,
                                             sso_can_create_account=False), EMAIL, NOW)
        self.assertEqual(result["action"], "needs_user_action")
        self.assertEqual(result["reason"], "protected_login_value_unavailable")
        self.assertFalse(result["alternate_representation_retry_allowed"])
        self.assertEqual(self.route(login_secret_redacted=True, recovery_requested=True,
                                    recovery_message_validated=True, mail_validation_evidence_id="mail-1"),
                         "needs_user_action")

    def test_no_secret_fields_even_nested_and_no_truthy_string_flags(self):
        self.assertEqual(self.route(extra={"password": None}), "reject_metadata")
        self.assertEqual(self.route(new_credential_entry_due="false"), "reject_metadata")
        self.assertEqual(self.route(new_oauth_scope_due="false"), "reject_metadata")
        self.assertEqual(self.route(session_active=1), "reject_metadata")


class EmailVerificationRoutingTests(unittest.TestCase):
    def decide(self, value=None):
        return choose_next_action(value or email_verification(), EMAIL, NOW)

    def test_known_email_methods_route_automatically_without_executing(self):
        for method, action in (("email_otp", "fill_email_verification_code"),
                               ("confirmation_link", "open_email_confirmation_link")):
            for challenge in (None, "user_gesture", "mfa", method):
                value = email_verification(method); value["challenge"] = challenge
                value.update(session_active=True, session_account_email=EMAIL)
                decision = self.decide(value)
                self.assertEqual(decision["action"], action)
                self.assertEqual(decision["scope"], "offline_policy_only")
                self.assertFalse(decision["executes_browser_or_mail"])
                self.assertEqual(set(decision), {"action", "reason", "scope", "executes_browser_or_mail"})

    def test_generic_mfa_and_unknown_method_require_inspection(self):
        self.assertEqual(self.decide(observed(challenge="mfa"))["action"], "inspect_login_prompt")
        for method in ("totp", "sms", None, ["email_otp"]):
            value = email_verification(); value["email_verification_method"] = method
            self.assertEqual(self.decide(value)["action"], "inspect_login_prompt")
        value = email_verification(); value["challenge"] = "confirmation_link"
        self.assertEqual(self.decide(value)["action"], "inspect_login_prompt")

    def test_correlated_mail_read_can_use_authorized_target_ui(self):
        value = email_verification(); value.pop("verification_message")
        self.assertEqual(self.decide(value)["action"], "inspect_mail_access")
        for key in ("mail_readonly_verified", "targeted_verification_ui_authorized"):
            ready = copy.deepcopy(value); ready[key] = True
            self.assertEqual(self.decide(ready)["action"], "read_correlated_verification_mail")
        value["targeted_verification_ui_authorized"] = True
        value["verification_request"]["request_id"] = "different-request"
        self.assertEqual(self.decide(value)["action"], "inspect_email_verification")

    def test_redacted_value_blocks_automatic_fill_and_every_read_fallback(self):
        for include_message in (True, False):
            value = email_verification()
            if not include_message:
                value.pop("verification_message")
            value.update(login_secret_redacted=True, mail_readonly_verified=True,
                         targeted_verification_ui_authorized=True)
            decision = self.decide(value)
            self.assertEqual(decision["reason"], "protected_login_value_unavailable")
            self.assertFalse(decision["alternate_representation_retry_allowed"])
        value = email_verification(); value["verification_message"]["value_redacted"] = True
        self.assertEqual(self.decide(value)["reason"], "protected_login_value_unavailable")

    def test_current_account_origin_and_session_guards_still_apply(self):
        for changes, action in (({"account_email": "other@example.invalid"}, "needs_user_action"),
                                ({"official_origin_verified": False}, "verify_official_origin"),
                                ({"observed_origin": "https://other.invalid"}, "inspect_navigation"),
                                ({"session_active": True, "session_account_email": "other@example.invalid"},
                                 "select_authorized_account")):
            value = email_verification(); value.update(changes)
            self.assertEqual(self.decide(value)["action"], action)

    def test_control_and_value_evidence_must_match_current_request_message(self):
        for key, replacement in (("available", False), ("available", "true"), ("evidence_id", ""),
                                 ("method", "confirmation_link"), ("site_origin", "https://other.invalid"),
                                 ("account_email", "other@example.invalid"), ("request_id", "old-request")):
            value = email_verification(); value["verification_control"][key] = replacement
            self.assertEqual(self.decide(value)["action"], "inspect_email_verification")
        for key, replacement in (("verification_value_available", False), ("verification_value_evidence_id", ""),
                                 ("verification_value_message_id", "old-message"),
                                 ("mail_validation_evidence_id", "")):
            value = email_verification(); value[key] = replacement
            self.assertEqual(self.decide(value)["action"], "inspect_email_verification")
        value = email_verification(); value.pop("login_secret_redacted")
        self.assertEqual(self.decide(value)["action"], "inspect_email_verification")

    def test_mail_validation_is_recomputed_instead_of_trusting_pass_flag(self):
        for key, replacement in (("request_id", "old-request"), ("recipient_email", "other@example.invalid"),
                                 ("site_origin", "https://other.invalid"), ("sender_authenticated", False),
                                 ("matching_message_count", 2), ("received_at", "2026-10-01T13:00:00Z"),
                                 ("destination_origin", "https://other.invalid"), ("kind", "password_reset")):
            value = email_verification(); value["verification_message"][key] = replacement
            value["mail_validation_passed"] = True
            self.assertEqual(self.decide(value)["action"], "inspect_email_verification")

    def test_request_checks_precede_any_target_mail_read(self):
        for key, replacement in (("site_origin", "https://other.invalid"), ("account_email", "other@example.invalid"),
                                 ("kind", "password_reset"), ("kind", []), ("sender_evidence_id", ""),
                                 ("expires_at", "2026-10-01T14:04:00Z"), ("expected_destination_origins", []),
                                 ("requested_at", "0001-01-01T00:00:00+01:00"),
                                 ("expires_at", "9999-12-31T23:59:59-01:00")):
            value = email_verification(); value.pop("verification_message")
            value["targeted_verification_ui_authorized"] = True
            value["verification_request"][key] = replacement
            self.assertEqual(self.decide(value)["action"], "inspect_email_verification")

    def test_credential_terms_registration_and_tool_guards_precede_email_action(self):
        for changes, action in (({"new_credential_entry_due": True}, "needs_user_handoff"),
                                ({"terms_acceptance_due": True}, "needs_action_time_confirmation"),
                                ({"new_oauth_scope_due": True}, "needs_action_time_confirmation"),
                                ({"save_credential_due": True}, "needs_user_action"),
                                ({"registration_completion_due": True, "account_absence_verified": True,
                                  "account_absence_evidence_id": "absence-1"}, "needs_action_time_confirmation"),
                                ({"tool_user_action_required": True}, "needs_user_action"),
                                ({"challenge": "hardware_key"}, "needs_user_action"),
                                ({"challenge": "captcha"}, "needs_user_action"),
                                ({"challenge": "device_confirmation"}, "needs_user_action")):
            value = email_verification(); value.update(changes)
            self.assertEqual(self.decide(value)["action"], action)

    def test_secret_values_and_truthy_flags_never_enter_verification_metadata(self):
        for key in ("email_verification_required", "verification_value_available",
                    "targeted_verification_ui_authorized", "tool_user_action_required"):
            value = email_verification(); value[key] = "true"
            self.assertEqual(self.decide(value)["action"], "reject_metadata")
        value = email_verification(); value["verification_message"]["otp"] = None
        self.assertEqual(self.decide(value)["action"], "reject_metadata")


class MailEvidenceTests(unittest.TestCase):
    def validate(self, request=None, message=None, now=NOW):
        default_request, default_message = mail_pair()
        return validate_mail_evidence(request or default_request, message or default_message, now, EMAIL)

    def test_fresh_exact_correlated_metadata_passes(self):
        self.assertTrue(self.validate()["pass"])

    def test_wrong_account_site_sender_destination_and_request_fail(self):
        for key, value in (("connected_email", "other@example.invalid"), ("recipient_email", "other@example.invalid"),
                           ("site_origin", "https://other.invalid"), ("sender_address", "accounts@other.example.invalid"),
                           ("destination_origin", "https://careers.example.invalid.other.invalid"),
                           ("request_id", "previous-request"), ("kind", "verify_account")):
            req, msg = mail_pair(); msg[key] = value
            with self.subTest(key=key): self.assertFalse(self.validate(req, msg)["pass"])

    def test_missing_independent_evidence_fails(self):
        for key in ("origin_evidence_id", "sender_evidence_id", "destination_evidence_id"):
            req, msg = mail_pair(); req[key] = ""
            self.assertFalse(self.validate(req, msg)["pass"])
        for key in ("request_match_evidence_id", "sender_auth_evidence_id"):
            req, msg = mail_pair(); msg[key] = ""
            self.assertFalse(self.validate(req, msg)["pass"])

    def test_sender_address_alone_is_not_authentication(self):
        for value in (False, "true", None):
            req, msg = mail_pair(); msg["sender_authenticated"] = value
            self.assertFalse(self.validate(req, msg)["pass"])

    def test_ambiguous_message_sets_and_boolean_counts_fail(self):
        for value in (0, 2, True, "1"):
            req, msg = mail_pair(); msg["matching_message_count"] = value
            self.assertFalse(self.validate(req, msg)["pass"])

    def test_old_mail_future_mail_expired_link_and_timezone_naive_fail(self):
        for received in ("2026-10-01T13:59:59Z", "2026-10-01T14:06:00Z", "2026-10-01T14:01:00"):
            req, msg = mail_pair(); msg["received_at"] = received
            self.assertFalse(self.validate(req, msg)["pass"])
        req, msg = mail_pair(); msg["expires_at"] = "2026-10-01T14:04:00Z"
        self.assertFalse(self.validate(req, msg)["pass"])
        self.assertFalse(self.validate(now="2026-10-01T14:15:00Z")["pass"])

    def test_long_claimed_lifetime_cannot_extend_policy_window(self):
        req, msg = mail_pair(); req["expires_at"] = "2026-10-02T14:00:00Z"
        self.assertFalse(self.validate(req, msg, "2026-10-01T14:21:00Z")["pass"])

    def test_raw_secret_fields_or_tokenized_destination_never_accepted(self):
        req, msg = mail_pair(); msg["otp"] = None
        self.assertFalse(self.validate(req, msg)["pass"])
        req, msg = mail_pair(); msg["destination_origin"] = ORIGIN + "/reset"
        self.assertFalse(self.validate(req, msg)["pass"])

    def test_expected_sender_and_destination_must_be_lists_of_valid_metadata(self):
        for key, value in (("expected_sender_addresses", "accounts@example.invalid"),
                           ("expected_destination_origins", ["http://careers.example.invalid"]),
                           ("expected_destination_origins", [])):
            req, msg = mail_pair(); req[key] = value
            self.assertFalse(self.validate(req, msg)["pass"])


if __name__ == "__main__":
    unittest.main()
