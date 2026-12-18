from django.test import TestCase
from django.urls import reverse

from catalog.models import Category
from catalog.tests.test_listing import make_video


class VideoPageTests(TestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="Science")
        self.video = make_video(self.cat, 1, title="Black holes", description="Plain <b>text</b>")
        self.url = reverse("video", args=[self.video.pk])
        self.listing_url = reverse("listing")

    def test_shows_player_and_details(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn("https://www.youtube-nocookie.com/embed/vid00000001", html)
        for text in ["Black holes", "2024-01-01", "1,234", "56", "Plain &lt;b&gt;text&lt;/b&gt;"]:
            self.assertIn(text, html)

    def test_loops_and_never_autoplays(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn("loop=1&amp;playlist=vid00000001", html)
        self.assertNotIn("autoplay", html)

    def test_no_comments_or_recommendations(self):
        html = self.client.get(self.url).content.decode().lower()
        for word in ["comment", "up next", "recommend"]:
            self.assertNotIn(word, html)

    def test_back_returns_to_same_listing_page(self):
        back = self.listing_url + "?sort=views&dir=desc&size=10&page=2&start=1"
        resp = self.client.get(self.url, {"back": back})
        self.assertContains(resp, 'href="%s"' % back.replace("&", "&amp;"))

    def test_back_ignores_offsite_address(self):
        resp = self.client.get(self.url, {"back": "https://evil.example/"})
        self.assertNotContains(resp, "evil.example")
        self.assertContains(resp, 'href="%s"' % self.listing_url)

    def test_hidden_video_not_reachable(self):
        self.video.hidden = True
        self.video.save()
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_listing_rows_link_to_video_with_listing_state(self):
        resp = self.client.get(reverse("search"), {"q": self.video.title, "sort": "views", "page": 1})
        html = resp.content.decode().replace("&amp;", "&")
        self.assertIn(f'href="{self.url}?back=', html)
        self.assertIn("sort%3Dviews", html)

    def test_player_sends_origin_as_referrer_so_youtube_accepts_it(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn('referrerpolicy="strict-origin-when-cross-origin"', html)
