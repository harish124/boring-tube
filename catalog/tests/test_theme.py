import re

from django.test import TestCase

from catalog.models import Category


class ThemeTests(TestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="Science")
        self.pages = ["/", f"/category/{self.cat.pk}/"]

    def page(self, url):
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200, url)
        return resp

    def test_follows_system_setting_by_default(self):
        html = self.page("/").content.decode()
        self.assertIn("prefers-color-scheme: dark", html)

    def test_manual_toggle_on_every_page_without_cookies(self):
        for url in self.pages:
            resp = self.page(url)
            html = resp.content.decode()
            self.assertIn('id="theme-toggle"', html, url)
            self.assertIn('data-theme', html, url)
            self.assertEqual(len(resp.cookies), 0, url)
            self.assertNotIn("document.cookie", html, url)

    def test_no_animation_or_promo_markup(self):
        html = self.page("/").content.decode()
        for banned in ("@keyframes", "animation", "transition", "<svg", "<img", "<video", "<iframe"):
            self.assertNotIn(banned, html)


class ThemeFlashTests(TestCase):
    def test_saved_theme_is_applied_in_head_before_first_paint(self):
        html = self.client.get("/").content.decode()
        self.assertLess(html.index('localStorage.getItem("theme")'), html.index("</head>"))
