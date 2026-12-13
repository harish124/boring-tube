"""AppClient against a real local server (redirects) and stubbed replies (odd shapes)."""
import io
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from import_job.app_client import AppClient, AppError

LOCAL_HOST = "127.0.0.1"
TOKEN = "secret-token"


class Recorder(BaseHTTPRequestHandler):
    """Class-level `seen` collects the Authorization header of each request; `redirect_to` makes it answer 302."""

    seen: list = []
    redirect_to: str | None = None

    def do_GET(self):
        self.seen.append(self.headers.get("Authorization"))
        if self.redirect_to:
            self.send_response(302)
            self.send_header("Location", self.redirect_to)
        else:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
        self.end_headers()
        if not self.redirect_to:
            self.wfile.write(b'{"categories": []}')

    def log_message(self, *args):
        pass


def serve(handler):
    server = HTTPServer((LOCAL_HOST, 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()


def answering(body: str):
    return mock.patch("import_job.app_client.urlopen", lambda request, timeout=None: FakeResponse(body.encode()))


class RedirectTests(unittest.TestCase):
    def test_redirect_is_not_followed_and_token_is_not_sent_on(self):
        target_seen: list = []
        target = type("Target", (Recorder,), {"seen": target_seen})
        elsewhere = serve(target)
        origin_seen: list = []
        origin = type("Origin", (Recorder,), {
            "seen": origin_seen, "redirect_to": f"http://{LOCAL_HOST}:{elsewhere.server_port}/steal"})
        here = serve(origin)
        self.addCleanup(lambda: [one.shutdown() for one in (here, elsewhere)])
        client = AppClient(f"http://localhost:{here.server_port}", TOKEN)
        with self.assertRaisesRegex(AppError, "302"):
            client.fetch_categories()
        self.assertEqual(origin_seen, [f"Bearer {TOKEN}"])
        self.assertEqual(target_seen, [])


class OddShapeTests(unittest.TestCase):
    def client(self):
        return AppClient("https://boring.example.com", TOKEN)

    def test_categories_without_the_key_is_an_app_error(self):
        with answering("{}"), self.assertRaises(AppError):
            self.client().fetch_categories()

    def test_json_list_instead_of_object_is_an_app_error(self):
        with answering("[1]"), self.assertRaises(AppError):
            self.client().fetch_known_ids()

    def test_known_ids_page_without_next_is_an_app_error(self):
        with answering(json.dumps({"ids": ["a"]})), self.assertRaises(AppError):
            self.client().fetch_known_ids()

    def test_upload_answer_without_rejected_is_an_app_error(self):
        with answering(json.dumps({"accepted": []})), self.assertRaises(AppError):
            self.client().upload([], [])

    def test_non_json_body_is_an_app_error(self):
        with answering("<html>"), self.assertRaises(AppError):
            self.client().fetch_categories()


if __name__ == "__main__":
    unittest.main()
