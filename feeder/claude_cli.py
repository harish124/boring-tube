"""The one place that runs the local Claude CLI (see ADR-0002). Tests stub subprocess.run here."""
import json
import logging
import os
import subprocess

log = logging.getLogger(__name__)

# Fixed flags: no saved session, no tools, only project settings and MCP config, so a call stays plain Q&A.
CLI_FLAGS = ("-p", "--output-format", "json", "--no-session-persistence", "--tools", "",
             "--setting-sources", "project", "--strict-mcp-config")

DEFAULT_CLI = "claude"
# A 50-title call answers in seconds; two minutes covers a slow start without hanging a run.
TIMEOUT_SECONDS = 120
# Enough of an error message to diagnose from the log without dumping a whole answer.
ERROR_TEXT_CHARS = 200


# UNVERIFIED wording: the real usage-limit message was never seen; match loosely, lower-cased.
USAGE_LIMIT_PHRASES = ("usage limit", "limit reached")


class CliError(Exception):
    """The CLI failed, timed out, was missing, or answered with something unusable."""


class UsageLimitError(CliError):
    """The subscription's usage limit is hit; retrying cannot help until it resets."""


def cli_error(message: str, detail: str) -> CliError:
    """A UsageLimitError when `detail` reads like a usage-limit message, else a plain CliError."""
    is_limit = any(phrase in detail.lower() for phrase in USAGE_LIMIT_PHRASES)
    return (UsageLimitError if is_limit else CliError)(message)


def ask_json(prompt: str, schema: dict) -> dict:
    """Run the CLI once with the prompt on stdin; return the schema-checked answer (`structured_output`)."""
    command = [os.environ.get("LABEL_CLI") or DEFAULT_CLI, *CLI_FLAGS, "--json-schema", json.dumps(schema)]
    model = os.environ.get("LABEL_MODEL")
    if model:
        command += ["--model", model]
    try:
        log.debug("trying: done = subprocess.run(command, input=prompt, captu")
        done = subprocess.run(command, input=prompt, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
        if done.returncode != 0:
            raise cli_error(f"claude cli exited {done.returncode}: {done.stderr[:ERROR_TEXT_CHARS]}",
                            done.stderr + done.stdout)
        body = json.loads(done.stdout)
        if not isinstance(body, dict):
            raise CliError("claude cli output is not a json object")
        result = str(body.get("result"))
        if body.get("is_error"):  # only error output is checked for a usage limit, never a successful answer's text
            raise cli_error(f"claude cli reported an error: {result[:ERROR_TEXT_CHARS]}", result)
        if not isinstance(body.get("structured_output"), dict):
            raise CliError(f"claude cli gave no structured answer: {result[:ERROR_TEXT_CHARS]}")
        return body["structured_output"]
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.error("claude cli did not run: %r", exc)
        raise CliError(f"claude cli did not run: {exc!r}") from exc
    except ValueError as exc:
        log.error("claude cli output is not json: %s", exc)
        raise CliError("claude cli output is not json") from exc
