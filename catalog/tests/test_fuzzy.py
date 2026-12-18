from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from catalog.fuzzy import edit_distance, match_count, matches_needed
from catalog.models import Category
from catalog.tests.test_listing import make_video


class EditDistanceTests(SimpleTestCase):
    def test_a_wrong_missing_extra_or_swapped_letter_is_one_typo(self):
        for first, second in (("python", "pythen"), ("python", "pyton"), ("python", "pythons"), ("python", "pyhton")):
            self.assertEqual(edit_distance(first, second), 1, (first, second))

    def test_same_word_is_zero(self):
        self.assertEqual(edit_distance("python", "python"), 0)


def is_close_match(query, title):
    return match_count(query, title) >= matches_needed(query)


class CloseMatchTests(SimpleTestCase):
    def test_typos_match_by_word_with_the_allowance_growing_with_length(self):
        self.assertTrue(is_close_match("pyhton", "learn python fast"))
        self.assertTrue(is_close_match("kubernets", "kubernetes explained"))
        self.assertFalse(is_close_match("pyhon", "pie hat"))

    def test_short_words_must_match_exactly(self):
        self.assertFalse(is_close_match("cat", "cut"))

    def test_at_least_half_the_words_must_match(self):
        self.assertTrue(is_close_match("pyhton tutorial", "python basics"))
        self.assertTrue(is_close_match("python web scraping", "python web servers"))
        self.assertFalse(is_close_match("python web scraping", "python basics"))

    def test_filler_words_do_not_count(self):
        self.assertTrue(is_close_match("how to get into google", "inside google"))
        self.assertFalse(is_close_match("how to get into google", "how to cook"))

    def test_a_query_of_only_filler_words_still_matches_them(self):
        self.assertTrue(is_close_match("how to", "how to cook"))

    def test_half_typed_word_matches_the_start_of_a_longer_word(self):
        self.assertTrue(is_close_match("pyhto", "python"))

    def test_other_languages_and_empty_query(self):
        self.assertTrue(is_close_match("cafe", "café société"))
        self.assertFalse(is_close_match("", "anything"))
        self.assertFalse(is_close_match("%", "100 sure"))


class FuzzySearchTests(TestCase):
    def setUp(self):
        cat = Category.objects.create(name="Science")
        make_video(cat, 1, title="Learn Python Fast")
        make_video(cat, 2, title="Gardening Basics")
        make_video(cat, 3, title="Pythons of Africa")

    def titles(self, query):
        html = self.client.get(reverse("search"), {"q": query}).content.decode()
        return [t for t in ("Learn Python Fast", "Gardening Basics", "Pythons of Africa") if t in html]

    def test_a_typo_still_finds_the_video(self):
        self.assertEqual(self.titles("pyhton"), ["Learn Python Fast", "Pythons of Africa"])

    def test_exact_matches_come_before_close_ones(self):
        html = self.client.get(reverse("search"), {"q": "pythons"}).content.decode()
        self.assertLess(html.index("Pythons of Africa"), html.index("Learn Python Fast"))

    def test_more_matching_words_rank_higher_and_filler_words_are_ignored(self):
        cat = Category.objects.get(name="Science")
        make_video(cat, 4, title="Python web scraping")
        make_video(cat, 5, title="Python web servers")
        html = self.client.get(reverse("search"), {"q": "how to do python web scraping"}).content.decode()
        self.assertLess(html.index("Python web scraping"), html.index("Python web servers"))
        self.assertNotIn("Gardening Basics", html)

    def test_unrelated_text_still_finds_nothing(self):
        self.assertEqual(self.titles("zzzzzz"), [])
