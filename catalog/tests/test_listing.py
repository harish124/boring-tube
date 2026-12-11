from datetime import date

from django.test import TestCase
from django.urls import reverse

from catalog.models import Category, Video


def make_video(category, n, **kw):
    fields = dict(
        youtube_id=f"vid{n:08d}", category=category, title=f"Title {n}",
        duration_seconds=3725, views=1234, likes=56, uploaded_at=date(2024, 1, 1),
    )
    fields.update(kw)
    return Video.objects.create(**fields)


class CategoriesIndexTests(TestCase):
    def test_root_lists_categories_without_feed_or_thumbnails(self):
        cat = Category.objects.create(name="Science")
        Category.objects.create(name="Music")
        make_video(cat, 1, title="Should not be on the root")
        html = self.client.get("/").content.decode()
        self.assertIn("Science", html)
        self.assertIn("Music", html)
        self.assertNotIn("Should not be on the root", html)
        self.assertNotIn("<img", html)
        self.assertIn(reverse("listing", args=[cat.pk]), html)


class ListingTests(TestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="Science")
        self.url = reverse("listing", args=[self.cat.pk])

    def get(self):
        return self.client.get(self.url).content.decode()

    def test_row_shows_title_duration_views_likes_date_and_no_thumbnail(self):
        make_video(self.cat, 1, title="Black holes")
        html = self.get()
        for text in ["Black holes", "1:02:05", "1,234", "56", "2024-01-01"]:
            self.assertIn(text, html)
        self.assertNotIn("<img", html)

    def test_default_order_newest_first_then_most_likes(self):
        make_video(self.cat, 1, title="Old", uploaded_at=date(2020, 1, 1), likes=999)
        make_video(self.cat, 2, title="NewFew", uploaded_at=date(2024, 5, 5), likes=1)
        make_video(self.cat, 3, title="NewMany", uploaded_at=date(2024, 5, 5), likes=50)
        html = self.get()
        self.assertLess(html.index("NewMany"), html.index("NewFew"))
        self.assertLess(html.index("NewFew"), html.index("Old"))

    def test_hidden_videos_and_other_categories_are_excluded(self):
        make_video(self.cat, 1, title="Shown")
        make_video(self.cat, 2, title="Secret", hidden=True)
        make_video(Category.objects.create(name="Other"), 3, title="Elsewhere")
        html = self.get()
        self.assertIn("Shown", html)
        self.assertNotIn("Secret", html)
        self.assertNotIn("Elsewhere", html)

    def test_empty_category_shows_message(self):
        make_video(self.cat, 1, hidden=True)
        self.assertIn("No videos in this category", self.get())

    def test_unknown_category_is_404(self):
        self.assertEqual(self.client.get(reverse("listing", args=[9999])).status_code, 404)
