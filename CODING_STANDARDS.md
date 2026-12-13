# Coding standards

Adapted from `qvision-sensor-cbom` `crates/tde/CODING_STANDARDS.md` for this Django site.

## Caught in review

No linter can check these. A reviewer looks for each one.

- **Reuse before adding.** Before adding a default, limit or helper, look for an existing one (for example `MAX_IDS_PER_CALL` and the seconds constants in `catalog/youtube.py`). Share it by importing it, not by copying the number.
- **The verb matches the work.** `validate_*` checks and returns the value, `parse_*` converts, `build_*` constructs the thing the name says, `fetch_*` calls out to YouTube. A check can only see that a name starts with a verb, not that the verb is true.
- **A yes/no function says what it checks, as a sentence.** Name it `is_<subject>_<state>` (`is_skip_count_mapping_valid`), so it reads "is the skip-count mapping valid?". Spell out the subject: not `is_valid_skips` (what are skips?) and not `validate_skip_counts` (reads as validating while counting). Not mechanically checkable: a linter cannot tell whether a subject is clear.
- **Name a thing by its role.** "hidden" means the owner hid it; "unavailable" means YouTube stopped serving it. Never use a family word (`status`, `flag`, `record`) that fits both. Use the words in `GLOSSARY.md`.
- **A claim about YouTube gets a test.** If a doc or comment says the API accepts, refuses or returns something, a test with `videos.list` stubbed at the HTTP edge shows it. Do not rest it on memory.
- **A constant says why.** A named constant carries a comment giving the reason for its value, not a restatement of its name.
- **Test names say the behaviour.** `test_<expected_behaviour>_<condition>`, for example `test_hidden_video_is_excluded_from_listing`.
- **Answer a question once, in the repo.** When a reviewer asks where a value comes from or how two things relate, put the answer in a comment, `GLOSSARY.md` or an ADR, not only in the PR thread.
- **One try covers the whole step, not one statement.** Run, parse and read the answer inside a single `try`, then catch the few expected errors once.
- **A fixed value gets a named constant.** CLI flags and prompt text that never change are constants, not literals inside a function.

## Enforced by `tools/check_standards.py`

The checker is in the repo. Each developer runs it from a local, untracked pre-push hook (`.git/hooks/pre-push`) that also runs `ruff` (including McCabe complexity over 10) and the Django test suite. There is no CI job.

- no magic numbers outside a named constant (0, 1 and -1 are fine, but not 0 as a fallback: `.get(key, 0)` and `x or 0` need a named constant)
- no function over 30 lines
- no comment block over 2 lines and no docstring over 3 lines: the code is the source of truth
- no one-letter names, and no vague ones (`temp`, `data`, `res`, `resp`, `qs`, `cand` ...)
- no name ending in `_re`: call a pattern `ISO_DURATION_PATTERN`, by what it matches
- the first statement of every `except` clause logs the error
- the first statement of every `try` logs what is about to run
- a `return` of nothing or an empty value (`None`, `{}`, `[]`) is preceded by a log line saying why
