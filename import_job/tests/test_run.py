"""The Import job's run entry, with the network stubbed at urlopen (the edge)."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock
from urllib.error import HTTPError

from import_job import run

TOKEN = "secret-token"
HTTPS_APP = "https://boring.example.com"
LOCAL_APP = "http://localhost:8000"
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class FakeResponse(io.BytesIO):
    def __init__(self, body: dict):
        super().__init__(json.dumps(body).encode())

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()


class FakeApp:
    """Stands in for urlopen: serves the App's read endpoints from fixed pages."""

    def __init__(self, status: int = 200):
        self.status, self.requests = status, []
        self.pages = {"": {"ids": ["aaaaaaaaaaa", "bbbbbbbbbbb"], "next": "bbbbbbbbbbb"},
                      "bbbbbbbbbbb": {"ids": ["ccccccccccc"], "next": None}}

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        if self.status != 200:
            raise HTTPError(request.full_url, self.status, "Unauthorized", {}, None)
        if "/api/categories/" in request.full_url:
            return FakeResponse({"categories": ["Miscellaneous", "Music"]})
        after = request.full_url.partition("after=")[2]
        return FakeResponse(self.pages[after])


def run_job(app_url: str | None, fake_app: FakeApp) -> tuple[int, str, str]:
    environ = {run.TOKEN_ENV: TOKEN}
    if app_url:
        environ[run.APP_URL_ENV] = app_url
    out, err = io.StringIO(), io.StringIO()
    def no_stories(url, *args, **kwargs):
        return FakeResponse({"hits": [], "nbHits": 0, "nbPages": 0})

    with tempfile.TemporaryDirectory() as state_dir, \
            mock.patch.dict(os.environ, {"HN_IMPORT_STATE_FILE": os.path.join(state_dir, "hn_last_run")}), \
            mock.patch("import_job.hacker_news.urlopen", no_stories), \
            mock.patch("import_job.app_client.urlopen", fake_app), redirect_stdout(out), redirect_stderr(err):
        code = run.main(environ)
    return code, out.getvalue(), err.getvalue()


class RunTests(unittest.TestCase):
    def test_non_https_address_is_refused_without_any_request(self):
        fake_app = FakeApp()
        code, _, err = run_job("http://boring.example.com", fake_app)
        self.assertNotEqual(code, 0)
        self.assertIn("https", err.lower())
        self.assertEqual(fake_app.requests, [])

    def test_localhost_is_allowed_over_plain_http(self):
        code, _, _ = run_job(LOCAL_APP, FakeApp())
        self.assertEqual(code, 0)

    def test_missing_app_address_stops_with_a_message(self):
        code, _, err = run_job(None, FakeApp())
        self.assertNotEqual(code, 0)
        self.assertIn(run.APP_URL_ENV, err)

    def test_fetches_category_names_and_every_id_page(self):
        fake_app = FakeApp()
        code, out, _ = run_job(HTTPS_APP, fake_app)
        self.assertEqual(code, 0)
        self.assertIn("2 categories", out)
        self.assertIn("3 known ids", out)
        urls = [request.full_url for request in fake_app.requests]
        self.assertEqual(urls, [f"{HTTPS_APP}/api/categories/", f"{HTTPS_APP}/api/known-ids/?after=",
                                f"{HTTPS_APP}/api/known-ids/?after=bbbbbbbbbbb"])

    def test_every_request_carries_the_bearer_token(self):
        fake_app = FakeApp()
        run_job(HTTPS_APP, fake_app)
        headers = {request.get_header("Authorization") for request in fake_app.requests}
        self.assertEqual(headers, {f"Bearer {TOKEN}"})

    def test_401_stops_with_non_zero_exit_and_a_clear_message(self):
        code, _, err = run_job(HTTPS_APP, FakeApp(status=401))
        self.assertNotEqual(code, 0)
        self.assertIn("401", err)
        self.assertIn("token", err.lower())

    def test_job_imports_without_django_installed(self):
        script = "import sys; sys.modules['django'] = None; import import_job.run"
        done = subprocess.run([sys.executable, "-c", script], cwd=REPO_ROOT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
