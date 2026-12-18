"""Stands in for subprocess.run on the Claude CLI; the real CLI is never called in tests."""
import json
import subprocess

from contract.upload import MISCELLANEOUS


class FakeClaude:
    """Answers every item with answers[id], else Miscellaneous; ids in `drop` get no answer."""

    def __init__(self, answers=None, drop=()):
        self.answers, self.drop = answers or {}, set(drop)
        self.calls, self.prompts = [], []

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        self.prompts.append(kwargs["input"])
        items = json.loads(kwargs["input"].rsplit("\n", 1)[1])
        labels = [{"id": item["id"], "category": self.answers.get(item["id"], MISCELLANEOUS)}
                  for item in items if item["id"] not in self.drop]
        body = {"is_error": False, "result": json.dumps({"labels": labels}), "structured_output": {"labels": labels}}
        return subprocess.CompletedProcess(command, 0, json.dumps(body), "")
