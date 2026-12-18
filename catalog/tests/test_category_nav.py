"""The chips row in the page header: every Category is one link away, and the current one is marked."""
from django.test import TestCase
from django.urls import reverse

from catalog.models import Category
from catalog.tests.test_listing import make_video


class CategoryNavTests(TestCase):
    def setUp(self):
        self.science = Category.objects.create(name="Science")
        self.music = Category.objects.create(name="Music")

    def chips(self, url):
        html = self.client.get(url).content.decode()
        return html[html.index('<nav class="bar chips">'):html.index("</nav>")]

    def test_home_links_to_every_category(self):
        chips = self.chips("/")
        for category in (self.science, self.music):
            self.assertIn(f'href="{reverse("listing", args=[category.pk])}"', chips)
        self.assertNotIn('class="on"', chips)

    def test_listing_marks_its_own_category_and_links_the_others(self):
        chips = self.chips(reverse("listing", args=[self.science.pk]))
        self.assertIn('<span class="on">Science</span>', chips)
        self.assertIn(f'href="{reverse("listing", args=[self.music.pk])}"', chips)
        self.assertNotIn(f'href="{reverse("listing", args=[self.science.pk])}"', chips)

    def test_video_page_marks_the_video_category(self):
        video = make_video(self.music, 1)
        self.assertIn('<span class="on">Music</span>', self.chips(reverse("video", args=[video.pk])))

    def test_search_marks_no_category(self):
        self.assertNotIn('class="on"', self.chips("/search/?q=x"))
