"""One look only (dark): no theme switch, no theme script, no cookies, no animation or media markup."""
from django.test import TestCase


class ThemeTests(TestCase):
    def setUp(self):
        self.pages = ["/", "/search/?q=x"]

    def page(self, url):
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200, url)
        return resp

    def test_dark_is_the_only_look_with_no_switch_or_theme_script(self):
        for url in self.pages:
            html = self.page(url).content.decode()
            for banned in ("theme-toggle", "data-theme", "localStorage", "prefers-color-scheme", "<script"):
                self.assertNotIn(banned, html, url)
            self.assertIn("color-scheme:dark", html, url)

    def test_pages_set_no_cookies(self):
        for url in self.pages:
            self.assertEqual(len(self.page(url).cookies), 0, url)

    def test_no_animation_or_media_markup(self):
        html = self.page("/").content.decode()
        for banned in ("@keyframes", "animation", "<img", "<video", "<iframe"):
            self.assertNotIn(banned, html)
