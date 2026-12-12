"""Settings are loaded in a fresh interpreter so each env combination is observed for real."""
import os
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase

CODE = "import config.settings as s; print(s.DEBUG, s.SECRET_KEY)"


def load(**env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("DJANGO_")}
    return subprocess.run([sys.executable, "-c", CODE], cwd=settings.BASE_DIR, env={**clean, **env},
                          capture_output=True, text=True)


class SettingsTests(SimpleTestCase):
    def test_debug_is_off_by_default_and_a_secret_key_is_required(self):
        r = load()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY", r.stderr)

    def test_production_with_key_runs_with_debug_off(self):
        r = load(DJANGO_SECRET_KEY="k")
        self.assertEqual(r.stdout.split(), ["False", "k"])

    def test_dev_mode_needs_no_key(self):
        r = load(DJANGO_DEBUG="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("True"))
