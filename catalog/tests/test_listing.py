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


class ListingTests(TestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="Science")
        self.url = reverse("listing")

    def get(self):
        return self.client.get(self.url).content.decode()

    def test_row_shows_title_duration_views_likes_date_and_no_thumbnail(self):
        make_video(self.cat, 1, title="Black holes")
        html = self.get()
        for text in ["Black holes", "Science", "1:02:05", "1,234", "56", "2024-01-01"]:
            self.assertIn(text, html)
        self.assertNotIn("<img", html)

    def test_default_order_newest_first_then_most_likes(self):
        make_video(self.cat, 1, title="Old", uploaded_at=date(2020, 1, 1), likes=999)
        make_video(self.cat, 2, title="NewFew", uploaded_at=date(2024, 5, 5), likes=1)
        make_video(self.cat, 3, title="NewMany", uploaded_at=date(2024, 5, 5), likes=50)
        html = self.get()
        self.assertLess(html.index("NewMany"), html.index("NewFew"))
        self.assertLess(html.index("NewFew"), html.index("Old"))

    def test_hidden_videos_are_excluded_and_every_category_is_listed(self):
        make_video(self.cat, 1, title="Shown")
        make_video(self.cat, 2, title="Secret", hidden=True)
        make_video(Category.objects.create(name="Other"), 3, title="Elsewhere")
        html = self.get()
        self.assertIn("Shown", html)
        self.assertIn("Elsewhere", html)
        self.assertNotIn("Secret", html)

    def test_listing_with_no_visible_videos_shows_message(self):
        make_video(self.cat, 1, hidden=True)
        self.assertIn("No videos yet.", self.get())
