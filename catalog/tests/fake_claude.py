"""Stands in for subprocess.run on the Claude CLI; the real CLI is never called in tests."""
import json
import subprocess

from catalog.models import MISCELLANEOUS


class FakeClaude:
    """Answers every item with answers[id], else Miscellaneous. Shape mirrors the real CLI's JSON output."""

    def __init__(self, answers=None, returncode=0, is_error=False, drop=()):
        self.answers, self.returncode, self.is_error, self.drop = answers or {}, returncode, is_error, set(drop)
        self.calls = []

    def items(self, kwargs):
        return json.loads(kwargs["input"].split("\n", 1)[1])

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        labels = [{"id": item["id"], "category": self.answers.get(item["id"], MISCELLANEOUS)}
                  for item in self.items(kwargs) if item["id"] not in self.drop]
        body = {"is_error": self.is_error, "result": json.dumps({"labels": labels}), "structured_output": {"labels": labels}}
        return subprocess.CompletedProcess(command, self.returncode, json.dumps(body), "")
