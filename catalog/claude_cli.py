"""The one place that runs the local Claude CLI (see ADR-0002). Tests stub subprocess.run here."""
import json
import os
import subprocess

DEFAULT_CLI = "claude"
# A 50-title call answers in seconds; two minutes covers a slow start without hanging a run.
TIMEOUT_SECONDS = 120
# Enough of an error message to diagnose from the log without dumping a whole answer.
ERROR_TEXT_CHARS = 200


class CliError(Exception):
    """The CLI failed, timed out, was missing, or answered with something unusable."""


def ask_json(prompt: str, schema: dict) -> dict:
    """Run the CLI once with the prompt on stdin; return the schema-checked answer (`structured_output`)."""
    command = [os.environ.get("LABEL_CLI") or DEFAULT_CLI, "-p", "--output-format", "json",
               "--no-session-persistence", "--tools", "", "--setting-sources", "project",
               "--strict-mcp-config", "--json-schema", json.dumps(schema)]
    model = os.environ.get("LABEL_MODEL")
    if model:
        command += ["--model", model]
    try:
        done = subprocess.run(command, input=prompt, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CliError(f"claude cli did not run: {exc!r}") from exc
    if done.returncode != 0:
        raise CliError(f"claude cli exited {done.returncode}: {done.stderr[:ERROR_TEXT_CHARS]}")
    try:
        body = json.loads(done.stdout)
    except ValueError as exc:
        raise CliError("claude cli output is not json") from exc
    if body.get("is_error") or not isinstance(body.get("structured_output"), dict):
        raise CliError(f"claude cli reported an error: {str(body.get('result'))[:ERROR_TEXT_CHARS]}")
    return body["structured_output"]
