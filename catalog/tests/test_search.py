from django.test import TestCase
from django.urls import reverse

from catalog.models import Category
from catalog.tests.test_listing import make_video


class SearchTests(TestCase):
    def setUp(self):
        self.sci = Category.objects.create(name="Science")
        self.mus = Category.objects.create(name="Music")
        self.url = reverse("search")
        make_video(self.sci, 1, title="Black Holes Explained", views=5)
        make_video(self.mus, 2, title="Holes in the Wall", views=50)
        make_video(self.sci, 3, title="Cooking Pasta", views=500)
        make_video(self.sci, 4, title="Hidden Holes", hidden=True)

    def get(self, query):
        return self.client.get(self.url, query).content.decode()

    def test_matches_titles_across_categories_case_insensitively_excluding_hidden(self):
        html = self.get({"q": "HOLES"})
        self.assertIn("Black Holes Explained", html)
        self.assertIn("Holes in the Wall", html)
        self.assertNotIn("Cooking Pasta", html)
        self.assertNotIn("Hidden Holes", html)

    def test_capitals_match_in_every_language(self):
        make_video(self.mus, 5, title="Café Société, море")
        for query in ("CAFÉ", "МОРЕ", "société"):
            self.assertIn("Café Société", self.get({"q": query}), query)

    def test_percent_and_underscore_are_plain_characters(self):
        make_video(self.mus, 6, title="100% sure")
        self.assertNotIn("100% sure", self.get({"q": "_"}))
        self.assertIn("100% sure", self.get({"q": "0% s"}))

    def test_matches_titles_only(self):
        self.assertIn("No videos match", self.get({"q": "vid0000"}))

    def test_empty_results_show_message(self):
        html = self.get({"q": "zzz"})
        self.assertIn("No videos match", html)
        self.assertIn("zzz", html)

    def test_results_use_sorting_and_pager_and_keep_text_in_urls(self):
        html = self.get({"q": "holes", "sort": "views", "dir": "desc"})
        self.assertLess(html.index("Holes in the Wall"), html.index("Black Holes Explained"))
        self.assertIn("?q=holes&amp;sort=title&amp;dir=asc&amp;size=5&amp;page=1&amp;start=1", html)
        self.assertIn("?q=holes&amp;sort=views&amp;dir=desc&amp;size=10&amp;page=1&amp;start=1", html)

    def test_search_text_is_escaped_in_url_state(self):
        make_video(self.sci, 5, title="a&b <x>")
        html = self.get({"q": "a&b <x>"})
        self.assertNotIn("<x>", html)
        self.assertIn("q=a%26b+%3Cx%3E", html)

    def test_search_box_on_pages_prefilled(self):
        self.assertIn('name="q"', self.client.get("/").content.decode())
        self.assertIn('value="holes"', self.get({"q": "holes"}))

    def test_blank_query_shows_message_not_whole_catalog(self):
        self.assertNotIn("Cooking Pasta", self.get({"q": "  "}))
