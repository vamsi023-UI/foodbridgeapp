"""Phase 5 frontend integration contract tests.

These checks protect the complete Flask/MySQL integration of the existing
FoodBridge interface: asset order, storage policy, loader markup, navigation,
certificate identity, API coverage, and auth/loading resilience.
"""

import json
import re
import unittest
from pathlib import Path


class Phase5FrontendContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.html = (cls.root / "index.html").read_text(encoding="utf-8")
        cls.script = (cls.root / "script.js").read_text(encoding="utf-8")
        cls.api = (cls.root / "api.js").read_text(encoding="utf-8")
        cls.styles = (cls.root / "style.css").read_text(encoding="utf-8")

    def translation_row(self, key):
        """Return the five-language array for a translation key."""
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

    def test_api_client_loads_before_application_script(self):
        api_position = self.html.index('<script src="api.js"></script>')
        script_position = self.html.index('<script src="script.js"></script>')
        self.assertLess(api_position, script_position)
        self.assertEqual(self.html.count("<script src="), 2)

    def test_only_language_preference_uses_local_storage(self):
        self.assertIn(
            "const LANG_STORAGE_KEY = 'foodbridge_lang_v1';", self.script
        )
        calls = re.findall(
            r"localStorage\.(?:getItem|setItem)\(([^)]*)\)", self.script
        )
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertIn("LANG_STORAGE_KEY", call)

        for legacy_key in (
            "foodbridge_donations_v1",
            "foodbridge_requests_v1",
            "foodbridge_volunteers_v1",
            "foodbridge_connections_v1",
        ):
            with self.subTest(legacy_key=legacy_key):
                self.assertNotIn(legacy_key, self.script)
                self.assertNotIn(legacy_key, self.api)
                self.assertNotIn(legacy_key, self.html)

        for alternate_store in ("sessionStorage", "indexedDB"):
            self.assertNotIn(alternate_store, self.script)
            self.assertNotIn(alternate_store, self.api)

    def test_loader_preserves_vs_emblem_and_led_border(self):
        for marker in (
            'id="fb-loader"',
            'class="fb-loader__vs">VS</span>',
            "fb-loader__edge--leds",
            "fb-loader__led--trail",
            "fb-loader__led--comet",
            "fb-loader__led--spark",
            'id="fb-loader-percent"',
            'id="fb-loader-progress"',
            'id="fb-loader-fill"',
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.html)

        for selector in (
            ".fb-loader__edge-spin",
            ".fb-loader__edge-spin--leds",
            ".fb-loader__vs",
            ".fb-loader__led--trail",
            ".fb-loader__led--comet",
        ):
            with self.subTest(selector=selector):
                self.assertIn(selector, self.styles)

        self.assertIn("loadScreen", self.script)
        self.assertIn("dismiss", self.script)

    def test_navigation_targets_have_matching_view_sections(self):
        targets = set(re.findall(r'data-view="([a-z-]+)"', self.html))
        sections = set(
            re.findall(r'data-view-section="([a-z-]+)"', self.html)
        )
        expected = {
            "dashboard",
            "donations",
            "donate",
            "nearby",
            "ngos",
            "volunteers",
            "tracking",
        }

        self.assertEqual(targets, expected)
        self.assertEqual(sections, expected)
        for view in expected:
            with self.subTest(view=view):
                self.assertIn(f'id="view-{view}"', self.html)
                self.assertIn(f"'{view}'", self.script)

    def test_certificate_signatory_is_unchanged(self):
        self.assertIn(
            '<strong id="cert-steward">Sharon Rose</strong>', self.html
        )
        self.assertIn(
            '<strong id="cert-signature">Sharon Rose</strong>', self.html
        )
        self.assertIn(
            '<small id="cert-signature-role">Community Steward</small>',
            self.html,
        )
        self.assertIn(
            '"cert_signature": '
            '["Sharon Rose", "Sharon Rose", "Sharon Rose", '
            '"Sharon Rose", "Sharon Rose"]',
            self.script,
        )
        self.assertIn(
            '"cert_signature_role": ["Community Steward"', self.script
        )

    def test_identity_is_dynamic_and_neutral_before_boot(self):
        self.assertIn('"welcome_dashboard_guest"', self.script)
        self.assertIn('"account_created_signin"', self.script)
        self.assertIn('"toast_data_partial"', self.script)
        self.assertNotIn("COMMUNITY_FIRST_NAME", self.script)
        self.assertNotIn("apiReady", self.script)

        self.assertIn(
            '<strong id="profile-name">Guest</strong>', self.html
        )
        self.assertIn('<small id="profile-role">Sign in</small>', self.html)
        self.assertIn(
            '<p id="page-welcome">Welcome to FoodBridge', self.html
        )

        # Creator credits are presentation-only; the guest profile placeholders
        # checked above must remain neutral before boot. Sharon Rose appears in
        # script copy only for the certificate and account creator credit rows.
        for line in self.script.splitlines():
            if "Sharon" in line:
                self.assertTrue(
                    '"cert_signature"' in line
                    or '"account_creator_credit"' in line,
                    line,
                )

        self.assertIn(
            "const firstName = state.account.user && "
            "state.account.user.full_name",
            self.script,
        )
        self.assertIn("state.currentView === 'dashboard' && !firstName", self.script)
        self.assertIn("t(welcomeKey, { name: firstName })", self.script)

    def test_new_translation_keys_cover_all_five_languages(self):
        for key in (
            "welcome_dashboard_guest",
            "account_created_signin",
            "toast_data_partial",
        ):
            with self.subTest(key=key):
                row = self.translation_row(key)
                self.assertEqual(len(row), 5)
                for value in row:
                    self.assertTrue(value.strip())

        guest_welcome = self.translation_row("welcome_dashboard_guest")[0]
        self.assertTrue(guest_welcome.startswith("Welcome to FoodBridge"))
        created_message = self.translation_row("account_created_signin")[0]
        self.assertIn("sign in", created_message.lower())

    def test_render_all_refreshes_page_identity(self):
        render_all = self.script[
            self.script.index("function renderAll()") :
            self.script.index("/* ============================================================\n   TOASTS")
        ]
        self.assertLess(
            render_all.index("updatePageMeta();"),
            render_all.index("updateDashboard();"),
        )

    def test_api_client_covers_every_frontend_domain(self):
        for endpoint in (
            "/auth/me",
            "/auth/register",
            "/auth/login",
            "/auth/logout",
            "/auth/csrf",
            "/donations",
            "/requests",
            "/ngos",
            "/connections",
            "/volunteers",
        ):
            with self.subTest(endpoint=endpoint):
                self.assertIn(endpoint, self.api)

        for method in ("POST", "PATCH", "DELETE"):
            self.assertIn(f"method: '{method}'", self.api)

        self.assertIn("credentials: 'include'", self.api)
        self.assertNotIn("credentials: 'same-origin'", self.api)
        self.assertIn("headers['X-CSRFToken']", self.api)
        self.assertIn("CSRF_TOKEN_INVALID", self.api)
        self.assertIn("NETWORK_ERROR", self.api)

    def test_api_client_supports_cross_origin_backend_configuration(self):
        self.assertIn('name="foodbridge-api-base"', self.html)
        self.assertIn('content=""', self.html)
        self.assertIn("window.FOODBRIDGE_CONFIG", self.api)
        self.assertIn("apiBaseUrl", self.api)
        self.assertIn('meta[name="foodbridge-api-base"]', self.api)
        for marker in (
            "API_NOT_CONFIGURED",
            "API_CONFIG_INVALID",
            "API_NOT_FOUND",
            "isGitHubPagesHost",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, self.api)

    def test_frontend_uses_api_for_every_domain_action(self):
        for call in (
            "FoodBridgeAPI.auth.login",
            "FoodBridgeAPI.auth.logout",
            "FoodBridgeAPI.auth.register",
            "FoodBridgeAPI.connections.create",
            "FoodBridgeAPI.connections.remove",
            "FoodBridgeAPI.donations.collect",
            "FoodBridgeAPI.donations.create",
            "FoodBridgeAPI.donations.remove",
            "FoodBridgeAPI.donations.update",
            "FoodBridgeAPI.requests.approve",
            "FoodBridgeAPI.requests.collect",
            "FoodBridgeAPI.requests.create",
            "FoodBridgeAPI.requests.reject",
            "FoodBridgeAPI.volunteers.create",
            "FoodBridgeAPI.volunteers.update",
        ):
            with self.subTest(call=call):
                self.assertIn(call, self.script)

    def test_async_actions_have_busy_states(self):
        self.assertIn("function setActionBusy(button, busy)", self.script)
        self.assertIn("function trackAction(button, promise)", self.script)
        self.assertIn("trackAction(actionButton, actionResult)", self.script)
        self.assertIn("setActionBusy(submit, true)", self.script)
        self.assertIn("setActionBusy(button, true)", self.script)
        self.assertIn('button[aria-busy="true"]', self.styles)
        self.assertIn('form[aria-busy="true"] button', self.styles)

    def test_auth_transitions_survive_follow_up_failures(self):
        login_block = self.script[
            self.script.index("async function handleAccountLogin") :
            self.script.index("async function handleAccountRegister")
        ]
        self.assertLess(
            login_block.index("closeModal('account-modal')"),
            login_block.index("refreshDomainData()"),
        )
        self.assertIn("state.account.mode = 'login';", self.script)
        self.assertIn(
            "showToast(t('account_created_signin'), 'info')", self.script
        )
        self.assertIn("if (error.status !== 401)", self.script)
        self.assertIn("state.account.user = null;", self.script)
        self.assertIn("showToast(t('toast_data_partial'), 'error')", self.script)

    def test_partial_refresh_preserves_loaded_sources(self):
        for source in (
            "Array.isArray(payloads.donations)",
            "Array.isArray(payloads.requests)",
            "Array.isArray(payloads.volunteers)",
            "Array.isArray(payloads.ngos)",
            "Array.isArray(payloads.connections)",
        ):
            with self.subTest(source=source):
                self.assertIn(source, self.script)

        self.assertIn("Promise.allSettled", self.script)
        self.assertIn("failures.length === results.length", self.script)
        self.assertIn(
            "result.status === 'fulfilled' && result.value && "
            "Array.isArray(result.value[key])",
            self.script,
        )


if __name__ == "__main__":
    unittest.main()
