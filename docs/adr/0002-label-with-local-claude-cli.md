# ADR-0002: Label imported Videos through the local Claude CLI
**Status:** Proposed | **Date:** 2026-12-13

> **Update:** Labelling now runs in the **Import job** (`import_job/`), not in the App. The `claude -p` decision below still holds; see spec #29 and `GLOSSARY.md`. The `import_hn` command it mentions has been removed.

## Context
- **Labelling** must pick a **Category** for about 3,600 imported **Videos** from their Hacker News and YouTube titles.
- The owner already runs Claude through the local `claude -p` CLI (Pro/Max login) in `mock-ai-interviewer`; no API key is in use.
- `--json-schema` makes the CLI return one fixed shape, so output is checkable.

| Option | Key Strength | Primary Trade-off / Verdict |
| :--- | :--- | :--- |
| **Local `claude -p` subprocess** | No key, no new dependency, same pattern as the Java app | **Chosen:** needs the CLI installed and logged in; counts against Pro/Max usage |
| **`anthropic` Python SDK** | Built-in retries, no subprocess | **Rejected:** needs an API key and a new dependency |
| **One call per title** | Simplest prompt | **Rejected:** about 3,600 calls, slow |

## Decision
- **We will:** run `LABEL_CLI` (default `claude`) with `--model $LABEL_MODEL`, `--json-schema` and `--output-format json`, 50 titles per call, one call at a time. The schema restricts `category` to existing **Category** names.
- **Failures:** a failed call is retried 3 times with exponential waits (2s, 4s, 8s). A usage-limit error stops the run.
- **Parking:** a video the answer skips 3 times, or that YouTube rejects, gets an `error_code` row and is never sent again. Deleting the row in Django admin un-parks it.
- **Invariant:** **Labelling** never creates a **Category**, and a **Video** is stored only with a valid label.

## Consequences
- **Positive:** no secret to manage, cost is the existing subscription, answers are schema-checked.
- **Negative (Trade-off):** the importer depends on a local CLI; a server needs `CLAUDE_CODE_OAUTH_TOKEN`.
- **Compliance:** tests run `import_hn` with `subprocess.run` stubbed at the edge and assert batch size 50, retry waits, parking after 3 skips, and no stored **Video** without a valid **Category**.
