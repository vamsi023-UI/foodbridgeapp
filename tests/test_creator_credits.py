"""Creator credit contracts for the FoodBridge frontend and README.

The website showcases Sharon Rose as Creator & Lead Developer on shared
presentation surfaces only. These checks guard the wording, footer/About
placement, five-language account credit, loader preservation, and absence of
external personal links.
"""

from __future__ import annotations

import html
import json
import re
import unittest
from pathlib import Path


class CreatorCreditsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.html = (cls.root / "index.html").read_text(encoding="utf-8")
        cls.script = (cls.root / "script.js").read_text(encoding="utf-8")
        cls.styles = (cls.root / "style.css").read_text(encoding="utf-8")
        cls.readme = (cls.root / "README.md").read_text(encoding="utf-8")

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

    def test_footer_credit_uses_required_wording_on_every_view(self):
        footer_start = self.html.index('<footer class="app-footer">')
        footer_end = self.html.index("</footer>", footer_start) + len("</footer>")
        footer = self.html[footer_start:footer_end]
        self.assertEqual(self.html.count('class="app-footer"'), 1)

        text = html.unescape(re.sub(r"<[^>]+>", "", footer))
        text = re.sub(r"\s+", " ", text).strip()
        self.assertIn(
            "© 2026 FoodBridge | Created & Developed by Sharon Rose",
            text,
        )
        self.assertIn(
            "Every meal finds a home. Every kindness is remembered.",
            text,
        )
        self.assertNotIn("<a ", footer)
        self.assertNotIn("http", footer)

        # The shared footer sits after the SPA view container so every page
        # view renders it.
        self.assertGreater(footer_start, self.html.index("</main>"))

    def test_about_section_introduces_sharon_rose_as_creator(self):
        about_marker = self.html.index('id="about"')
        about_start = self.html.rindex("<section", 0, about_marker)
        about_end = self.html.index("</section>", about_marker)
        about = self.html[about_start:about_end]

        for marker in (
            'class="panel about-panel"',
            'aria-labelledby="about-heading"',
            'id="about-heading"',
            "Meet Sharon Rose",
            "Creator &amp; Lead Developer",
            "<strong>Sharon Rose</strong>",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, about)

        self.assertGreater(about_start, self.html.index('id="view-dashboard"'))
        self.assertLess(about_start, self.html.index("</main>"))
        self.assertNotIn("<a ", about)
        self.assertNotIn("http", about)

        for selector in (
            ".about-panel",
            ".about-crest",
            ".about-copy",
            ".about-signature",
            "@media (max-width: 640px)",
        ):
            with self.subTest(selector=selector):
                self.assertIn(selector, self.styles)

    def test_login_and_register_show_subtle_creator_credit(self):
        self.assertIn(
            "const creatorCredit = `<p class=\"account-creator-credit\">"
            "${escapeHtml(t('account_creator_credit'))}</p>`;",
            self.script,
        )

        register_start = self.script.index("if (mode === 'register') {")
        register_template = self.script[
            register_start : self.script.index("    return;", register_start)
        ]
        self.assertIn("${creatorCredit}", register_template)

        login_marker = self.script.index('<form id="account-login-form"')
        login_start = self.script.rindex("panel.innerHTML", 0, login_marker)
        login_template = self.script[
            login_start : self.script.index("`;", login_start)
        ]
        self.assertIn("${creatorCredit}", login_template)

        row = self.translation_row("account_creator_credit")
        self.assertEqual(len(row), 5)
        self.assertEqual(row[0], "Created & Developed by Sharon Rose")
        for message in row:
            self.assertTrue(message.strip())
            self.assertNotIn("http", message)
            self.assertNotIn("@", message)

        for selector in (
            ".account-creator-credit",
            ".account-creator-credit::before",
            ".account-creator-credit::after",
        ):
            with self.subTest(selector=selector):
                self.assertIn(selector, self.styles)

    def test_loader_credit_preserves_vs_loader_and_animations(self):
        loader_start = self.html.index('id="fb-loader"')
        loader_end = self.html.index('id="sidebar-overlay"', loader_start)
        loader = self.html[loader_start:loader_end]

        for marker in (
            'class="fb-loader__credit"',
            "Created &amp; Developed by <strong>Sharon Rose</strong>",
            'class="fb-loader__credit-rule"',
            'class="fb-loader__vs">VS</span>',
            "fb-loader__edge--leds",
            'id="fb-loader-percent"',
            'id="fb-loader-progress"',
            'id="fb-loader-fill"',
            'class="fb-loader__tagline"',
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, loader)

        self.assertLess(
            loader.index('class="fb-loader__tagline"'),
            loader.index('class="fb-loader__credit"'),
        )
        self.assertNotIn("<a ", loader)
        self.assertNotIn("http", loader)

        for keyframes in (
            "@keyframes fb-edge-spin",
            "@keyframes fb-led-run",
            "@keyframes fb-vs-pulse",
            "@keyframes fb-loader-failsafe",
        ):
            with self.subTest(keyframes=keyframes):
                self.assertIn(keyframes, self.styles)

        credit_start = self.styles.index(".fb-loader__credit {")
        credit_end = self.styles.index(".fb-loader__loading {", credit_start)
        credit_css = self.styles[credit_start:credit_end]
        for selector in (
            ".fb-loader__credit",
            ".fb-loader__credit strong",
            ".fb-loader__credit-rule",
        ):
            with self.subTest(selector=selector):
                self.assertIn(selector, credit_css)
        self.assertNotIn("animation", credit_css)

    def test_readme_credits_sharon_rose_as_original_creator(self):
        head = "\n".join(self.readme.splitlines()[:15])
        self.assertIn("Original Creator & Lead Developer: Sharon Rose", head)
        self.assertIn(
            "| Original creator & lead developer | Sharon Rose |",
            self.readme,
        )
        acknowledgements = self.readme[
            self.readme.index("## 19. Acknowledgements") :
        ]
        self.assertIn("originally created", acknowledgements)
        self.assertIn("**Sharon Rose**", acknowledgements)
        self.assertIn("Creator & Lead Developer", acknowledgements)


if __name__ == "__main__":
    unittest.main()
