"""Phase 6 frontend contracts for verification and password recovery."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


NEW_TRANSLATION_KEYS = (
    "account_email_verified",
    "account_email_unverified",
    "account_verify_resend",
    "account_verify_sent",
    "account_verify_success",
    "account_verify_invalid",
    "account_forgot_password",
    "account_forgot_title",
    "account_forgot_lead",
    "account_forgot_action",
    "account_forgot_sent",
    "account_reset_title",
    "account_reset_lead",
    "account_new_password",
    "account_confirm_password",
    "account_password_mismatch",
    "account_password_hint",
    "account_reset_action",
    "account_reset_success",
    "account_reset_invalid",
    "account_back_to_login",
    "account_reset_request_another",
    "account_registered_verify",
    "account_welcome_verify",
    "account_verify_reminder",
    "account_rate_limited",
    "account_signing_in",
    "account_creating_account",
)


class Phase6FrontendAuthContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.html = (cls.root / "index.html").read_text(encoding="utf-8")
        cls.script = (cls.root / "script.js").read_text(encoding="utf-8")
        cls.api = (cls.root / "api.js").read_text(encoding="utf-8")
        cls.styles = (cls.root / "style.css").read_text(encoding="utf-8")

    def translation_row(self, key):
        marker = f'"{key}": ['
        start = self.script.index(marker)
        array_start = start + len(marker) - 1
        depth = 0
        in_string = False
        escaped = False

        for index in range(array_start, len(self.script)):
            character = self.script[index]
            if in_string:
                if escaped:
                    escaped = False
                elif character == "\\":
                    escaped = True
                elif character == '"':
                    in_string = False
            else:
                if character == '"':
                    in_string = True
                elif character == "[":
                    depth += 1
                elif character == "]":
                    depth -= 1
                    if depth == 0:
                        return json.loads(
                            self.script[array_start : index + 1]
                        )

        self.fail(f"Translation row {key!r} is not a closed array.")

    def test_all_phase6_translation_keys_have_five_languages(self):
        for key in NEW_TRANSLATION_KEYS:
            with self.subTest(key=key):
                row = self.translation_row(key)
                self.assertEqual(len(row), 5)
                for value in row:
                    self.assertTrue(value.strip())

        # User-facing strings must not fall back to raw translation keys.
        for key in (
            "account_password_hint",
            "account_verify_resend",
            "account_rate_limited",
        ):
            with self.subTest(key=key):
                self.assertNotIn(
                    key, self.translation_row(key)[0]
                )

    def test_api_client_exposes_all_phase6_auth_methods(self):
        for method in (
            "verifyEmail(token)",
            "resendVerification(email)",
            "forgotPassword(email)",
            "resetPassword(token, password)",
        ):
            with self.subTest(method=method):
                self.assertIn(method, self.api)

        for endpoint in (
            "/auth/verify-email",
            "/auth/resend-verification",
            "/auth/forgot-password",
            "/auth/reset-password",
        ):
            with self.subTest(endpoint=endpoint):
                self.assertIn(endpoint, self.api)

        self.assertIn("errorFromResponse", self.api)
        self.assertIn("response.headers.get('Retry-After')", self.api)
        self.assertIn("apiError.retryAfter", self.api)

    def test_account_modal_contains_recovery_and_verification_flows(self):
        for marker in (
            'id="account-resend-verification"',
            "data-account-mode=\"forgot\"",
            'id="account-forgot-form"',
            'id="account-reset-form"',
            'name="confirm_password"',
            "account_password_mismatch",
            "state.account.resetToken",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.script)

        self.assertIn('id="account-modal"', self.html)
        self.assertIn('id="account-panel"', self.html)

        # The sign-in panel must render reset/verification notices, and only
        # one alert box, after a password reset returns the user to sign in.
        login_start = self.script.index('<form id="account-login-form"')
        login_start = self.script.rindex('panel.innerHTML', 0, login_start)
        login_template = self.script[login_start : self.script.index("`;", login_start)]
        self.assertEqual(login_template.count("${noticeBox}"), 1)
        self.assertEqual(login_template.count("${errorBox}"), 1)

    def test_login_and_register_show_loading_indicators(self):
        for marker in (
            "data-busy-label=\"${escapeHtml(t('account_signing_in'))}\"",
            "data-busy-label=\"${escapeHtml(t('account_creating_account'))}\"",
            "button.dataset.busyLabel",
            "button.textContent = button.dataset.idleLabel",
            "button.classList.add('is-loading')",
            "button.setAttribute('aria-busy', 'true')",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.script)

        self.assertIn(".btn.is-loading", self.styles)
        self.assertIn("fb-button-spin", self.styles)

    def test_account_form_errors_clear_before_retry(self):
        start = self.script.index("function clearFormErrors(form)")
        end = self.script.index("\n}", start) + 2
        body = self.script[start:end]
        self.assertIn("form.querySelector('.account-error')", body)
        self.assertIn("accountError.textContent = ''", body)
        self.assertIn("accountError.hidden = true", body)

    def test_email_links_use_fragments_and_are_removed_before_use(self):
        # Verification/reset links carry the token in the fragment, which is
        # never sent to the server or included in Referer headers.
        self.assertIn("params.get('verify')", self.script)
        self.assertIn("params.get('reset')", self.script)
        self.assertIn("window.location.hash", self.script)
        self.assertIn("window.history.replaceState", self.script)
        self.assertIn(
            "window.location.pathname + window.location.search",
            self.script,
        )

        self.assertNotIn("location.search", self.api)
        self.assertNotIn("?verify=", self.script)
        self.assertNotIn("?reset=", self.script)
        self.assertNotIn("sessionStorage", self.script)
        self.assertNotIn("sessionStorage", self.api)
        self.assertNotIn("resetToken", self.api)

    def test_auth_link_is_processed_during_boot_after_session_restore(self):
        init_start = self.script.index("async function init()")
        init_end = self.script.index(
            "document.addEventListener('DOMContentLoaded', init);",
            init_start,
        )
        init_body = self.script[init_start:init_end]
        self.assertLess(
            init_body.index("await loadApplicationData();"),
            init_body.index("await handleAuthLink();"),
        )
        self.assertLess(
            init_body.index("await handleAuthLink();"),
            init_body.index("loadScreen.ready();"),
        )

    def test_auth_links_are_processed_without_a_page_reload(self):
        self.assertIn("window.addEventListener('hashchange'", self.script)
        watch_start = self.script.index("function watchAuthLinks()")
        watch_body = self.script[
            watch_start : self.script.index("watchAuthLinks();", watch_start)
        ]
        self.assertIn("hash.startsWith('#verify=')", watch_body)
        self.assertIn("hash.startsWith('#reset=')", watch_body)
        self.assertIn("void handleAuthLink()", watch_body)

    def test_view_router_does_not_consume_auth_fragments(self):
        # Chromium fires popstate before hashchange for fragment navigation.
        # The router must leave auth fragments alone or the token is lost.
        popstate_start = self.script.index("window.addEventListener('popstate'")
        popstate_end = self.script.index("window.addEventListener('resize'", popstate_start)
        popstate_body = self.script[popstate_start:popstate_end]
        self.assertIn("view.startsWith('verify=')", popstate_body)
        self.assertIn("view.startsWith('reset=')", popstate_body)
        self.assertLess(
            popstate_body.index("view.startsWith('verify=')"),
            popstate_body.index("setView("),
        )

    def test_reset_requires_matching_confirmation_and_policy_hint(self):
        self.assertIn("password !== confirmation", self.script)
        self.assertIn(
            "fields.confirm_password = t('account_password_mismatch')",
            self.script,
        )
        self.assertIn('minlength="12"', self.script)
        self.assertIn('autocomplete="new-password"', self.script)
        self.assertIn("account_password_hint", self.script)

    def test_rate_limit_errors_are_shown_without_exposing_account_data(self):
        self.assertIn("error.code === 'RATE_LIMITED'", self.script)
        self.assertIn("account_rate_limited", self.script)
        self.assertIn("accountErrorMessage", self.script)
        # The generic rate-limit response must not name a throttled email.
        for message in self.translation_row("account_rate_limited"):
            self.assertNotIn("@", message)

    def test_verified_state_is_visible_in_the_account_panel(self):
        self.assertIn("payload.user.email_verified", self.script)
        self.assertIn("user.email_verified", self.script)
        self.assertIn("account_email_verified", self.script)
        self.assertIn("account_email_unverified", self.script)
        self.assertIn("account_welcome_verify", self.script)
        self.assertIn("account_registered_verify", self.script)

    def test_auth_notice_styles_are_added_without_restyling_the_site(self):
        for selector in (
            ".account-notice",
            ".account-hint",
            ".account-verify .account-switch",
        ):
            with self.subTest(selector=selector):
                self.assertIn(selector, self.styles)

    def test_phase5_loader_and_certificate_contracts_are_untouched(self):
        for marker in (
            'id="fb-loader"',
            'class="fb-loader__vs">VS</span>',
            "fb-loader__edge--leds",
            '<strong id="cert-steward">Sharon Rose</strong>',
            '<strong id="cert-signature">Sharon Rose</strong>',
            '<small id="cert-signature-role">Community Steward</small>',
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.html)

        # No duplicate script tags or removed API asset.
        self.assertEqual(self.html.count("<script src="), 2)
        self.assertLess(
            self.html.index('<script src="api.js"></script>'),
            self.html.index('<script src="script.js"></script>'),
        )

    def test_recovery_copy_mentions_privacy_of_unknown_accounts(self):
        english = self.translation_row("account_forgot_sent")[0].lower()
        self.assertIn("if an account exists", english)
        self.assertIn("reset link", english)
        verify_english = self.translation_row("account_verify_sent")[0].lower()
        self.assertIn("if verification", verify_english)


if __name__ == "__main__":
    unittest.main()
