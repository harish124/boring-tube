from datetime import date

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from catalog.models import Category
from catalog.pager import go_page, window
from catalog.tests.test_listing import make_video


class SortTests(TestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="Science")
        self.url = reverse("search") + "?q=tv"
        make_video(self.cat, 1, title="Bravo", views=10, likes=3, duration_seconds=300, uploaded_at=date(2024, 1, 1))
        make_video(self.cat, 2, title="Alpha", views=30, likes=1, duration_seconds=100, uploaded_at=date(2024, 3, 1))
        make_video(self.cat, 3, title="Charlie", views=20, likes=2, duration_seconds=200, uploaded_at=date(2024, 2, 1))

    def titles(self, query, names=("Alpha", "Bravo", "Charlie")):
        html = self.client.get(self.url + query.replace("?", "&", 1)).content.decode()
        return [t for _, t in sorted((html.index(t), t) for t in names)]

    def test_every_column_sorts_both_directions(self):
        cases = {
            "title": ["Alpha", "Bravo", "Charlie"],
            "duration": ["Alpha", "Charlie", "Bravo"],
            "views": ["Bravo", "Charlie", "Alpha"],
            "likes": ["Alpha", "Charlie", "Bravo"],
            "uploaded": ["Bravo", "Charlie", "Alpha"],
        }
        for col, asc in cases.items():
            self.assertEqual(self.titles(f"?sort={col}&dir=asc"), asc, col)
            self.assertEqual(self.titles(f"?sort={col}&dir=desc"), asc[::-1], col)

    def test_header_link_flips_direction_of_active_column_and_resets_page(self):
        html = self.client.get(self.url + "&sort=views&dir=asc&page=2").content.decode()
        self.assertIn("?q=tv&amp;sort=views&amp;dir=desc&amp;size=5&amp;page=1&amp;start=1", html)

    def test_header_link_to_other_column_uses_text_asc_numbers_desc(self):
        html = self.client.get(self.url + "&sort=views&dir=asc").content.decode()
        self.assertIn("?q=tv&amp;sort=title&amp;dir=asc&amp;size=5&amp;page=1&amp;start=1", html)
        self.assertIn("?q=tv&amp;sort=likes&amp;dir=desc&amp;size=5&amp;page=1&amp;start=1", html)

    def test_category_column_sorts_a_to_z_then_by_pk(self):
        make_video(Category.objects.create(name="Art"), 4, title="Delta")
        self.assertEqual(self.titles("?sort=category&dir=asc", ("Alpha", "Bravo", "Charlie", "Delta")),
                         ["Delta", "Bravo", "Alpha", "Charlie"])

    def test_garbage_sort_params_fall_back_to_default_order(self):
        self.assertEqual(self.titles("?sort=nope&dir=sideways"), ["Alpha", "Charlie", "Bravo"])


class PagingTests(TestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="Science")
        self.url = reverse("search") + "?q=tv"
        for n in range(1, 31):  # 30 videos; likes desc => "Title 30" first
            make_video(self.cat, n, likes=n)

    def get(self, query=""):
        return self.client.get(self.url + "&sort=likes&dir=desc" + query).content.decode()

    def test_default_page_size_is_5_and_row_numbers_continue_across_pages(self):
        p1, p2 = self.get(), self.get("&page=2")
        self.assertIn("Title 26", p1)
        self.assertNotIn("Title 25", p1)
        self.assertIn("Title 25", p2)
        self.assertIn("<td class=\"n s\">1</td>", p1)
        self.assertIn("<td class=\"n s\">6</td>", p2)
        self.assertNotIn("<td class=\"n s\">1</td>", p2)

    def test_size_10_is_accepted_and_other_sizes_fall_back_to_5(self):
        self.assertIn("Title 21", self.get("&size=10"))
        self.assertNotIn("Title 21", self.get("&size=7"))

    def test_page_beyond_the_last_is_clamped(self):
        self.assertIn("Title 1 tv<", self.get("&page=99"))

    def test_pager_links_carry_all_state_in_the_url(self):
        html = self.get("&size=10&page=2&start=1")
        self.assertIn("sort=likes&amp;dir=desc&amp;size=10&amp;page=3&amp;start=1", html)
        self.assertIn("sort=likes&amp;dir=desc&amp;size=5&amp;page=1&amp;start=1", html)  # rows per page

    def test_pager_has_no_numbers_beyond_the_page_count(self):
        html = self.get()
        self.assertIn("page=6&amp;", html)
        self.assertNotIn("page=7&amp;", html)


class PagerWindowTests(SimpleTestCase):
    def test_window_is_at_most_10_numbers(self):
        self.assertEqual(window(start=1, pages=120), (1, 10))
        self.assertEqual(window(start=1, pages=4), (1, 4))

    def test_window_start_is_clamped_so_the_window_stays_full(self):
        self.assertEqual(window(start=118, pages=120), (111, 120))
        self.assertEqual(window(start=0, pages=3), (1, 3))

    def test_last_number_slides_forward_first_slides_back(self):
        self.assertEqual(go_page(10, start=1, pages=120), 10)
        self.assertEqual(go_page(10, start=10, pages=120), 1)
        self.assertEqual(go_page(19, start=10, pages=120), 19)
        self.assertEqual(go_page(19, start=19, pages=120), 10)
        self.assertEqual(go_page(5, start=3, pages=120), 3)

    def test_middle_number_keeps_window_and_edges_stay_put(self):
        self.assertEqual(go_page(5, start=1, pages=120), 1)
        self.assertEqual(go_page(1, start=1, pages=120), 1)
        self.assertEqual(go_page(120, start=111, pages=120), 111)


class StableOrderTests(TestCase):
    def test_default_order_ties_break_by_pk(self):
        cat = Category.objects.create(name="Tie")
        made = [make_video(cat, n) for n in range(1, 8)]
        seen = []
        for page in (1, 2):
            seen += [r["video"].pk for r in self.client.get(f"/search/?q=tv&page={page}").context["rows"]]
        self.assertEqual(seen, [v.pk for v in made])
