"""Import token and the bearer-guarded Category endpoint, through the Django test client."""
from datetime import timedelta

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from catalog.models import MISCELLANEOUS, Category, ImportToken

CATEGORIES_URL = "/api/categories/"
ONE_DAY = timedelta(days=1)
ONE_MINUTE = timedelta(minutes=1)


def create_token_in_admin(client):
    """Owner adds a token in admin; returns the raw token shown in the success message."""
    resp = client.post("/admin/catalog/importtoken/add/", {}, follow=True)
    shown = [str(m) for m in resp.context["messages"]]
    return shown[0].split()[-1]


class ImportTokenTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_superuser("owner", password="pw")
        self.client.login(username="owner", password="pw")
        Category.objects.create(name="Science")
        self.token = create_token_in_admin(self.client)
        self.client.logout()

    def get(self, **extra):
        return self.client.get(CATEGORIES_URL, **extra)

    def bearer(self, token):
        return {"headers": {"Authorization": f"Bearer {token}"}}

    def test_valid_token_gets_category_names_including_miscellaneous(self):
        resp = self.get(**self.bearer(self.token))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(sorted(resp.json()["categories"]), sorted([MISCELLANEOUS, "Science"]))

    def test_missing_token_gets_401(self):
        self.assertEqual(self.get().status_code, 401)

    def test_wrong_token_gets_401(self):
        self.assertEqual(self.get(**self.bearer("wrong")).status_code, 401)

    def test_non_bearer_header_gets_401(self):
        resp = self.get(headers={"Authorization": f"Basic {self.token}"})
        self.assertEqual(resp.status_code, 401)

    def test_token_expires_one_day_after_creation(self):
        row = ImportToken.objects.get()
        row.created_at = timezone.now() - ONE_DAY - ONE_MINUTE
        row.save()
        self.assertEqual(self.get(**self.bearer(self.token)).status_code, 401)

    def test_token_still_works_just_before_one_day(self):
        row = ImportToken.objects.get()
        row.created_at = timezone.now() - ONE_DAY + ONE_MINUTE
        row.save()
        self.assertEqual(self.get(**self.bearer(self.token)).status_code, 200)

    def test_only_a_hash_of_the_token_is_stored(self):
        row = ImportToken.objects.get()
        self.assertNotIn(self.token, row.token_hash)

    def test_token_is_not_shown_again_on_change_list(self):
        self.client.login(username="owner", password="pw")
        resp = self.client.get("/admin/catalog/importtoken/")
        self.assertNotContains(resp, self.token)


class ImportTokenAdminAddTests(TestCase):
    def test_add_in_admin_saves_one_row_that_the_log_entry_points_at(self):
        get_user_model().objects.create_superuser("owner", password="pw")
        self.client.login(username="owner", password="pw")
        resp = self.client.post("/admin/catalog/importtoken/add/", {})
        self.assertEqual(resp.status_code, 302)
        row = ImportToken.objects.get()
        entry = LogEntry.objects.get()
        self.assertEqual(entry.object_id, str(row.pk))
