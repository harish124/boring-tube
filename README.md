# boring-tube

A deliberately boring way to find and watch YouTube videos. Django, server-rendered; the owner manages the Catalog in Django admin. See `GLOSSARY.md` and `docs/adr/`.

## Run

```bash
python3 -m venv .venv && .venv/bin/pip install .
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser   # the owner
.venv/bin/python manage.py runserver         # admin at /admin/
```

Settings come from env vars: `DJANGO_SECRET_KEY` (required unless `DJANGO_DEBUG=1`; `manage.py test` needs neither), `DJANGO_DEBUG` (off by default; set `1` for local dev, e.g. `DJANGO_DEBUG=1 .venv/bin/python manage.py runserver`), `DJANGO_ALLOWED_HOSTS` (comma separated). Adding a Video in admin needs `YOUTUBE_API_KEY` (a Google Cloud API key, server-side only, never committed).

## Test

```bash
.venv/bin/python manage.py test
```

Tests run against a real test database and never call the YouTube API.

## Refresh job

`refresh_videos` re-fetches every Video from YouTube (`videos.list`, 50 ids per call, never `search.list`). It updates views, likes and the other stored details. It marks Videos that are deleted, private or not embeddable as *unavailable*, and clears the mark once YouTube returns them as available. Unavailable Videos stay in the Catalog but are not listed, searched or playable.

Hiding in admin: the `hidden` checkbox is the owner's own hide and the refresh job never changes it. `unavailable` is set by the job only (read-only in admin). A Video is shown only when neither is set, so a Video you hid stays hidden even when YouTube serves it. (Videos hidden by an earlier refresh show as `hidden`; untick them by hand if they are back.)

Schedule it at least every 30 days (YouTube's limit on keeping stored data). Weekly cron example:

```
0 3 * * 1  cd /path/to/boring-tube && YOUTUBE_API_KEY=... .venv/bin/python manage.py refresh_videos
```

## Hacker News import

`import_hn` adds Hacker News stories that link to YouTube into Miscellaneous. `--incremental` asks only for stories since the last successful run (minus a one-day overlap; repeats are dropped by video id). The run time is kept in `hn_last_run` (override with `HN_IMPORT_STATE_FILE`) and moves forward only when a run finishes without errors. Weekly cron example:

```
0 4 * * 1  cd /path/to/boring-tube && YOUTUBE_API_KEY=... .venv/bin/python manage.py import_hn --incremental
```

`import_hn` then labels each new Video with the local Claude CLI (50 titles per call, one call at a time; see ADR-0002). Env vars: `LABEL_CLI` (binary, default `claude`; e.g. `pclaude`), `LABEL_MODEL` (passed as `--model`; unset uses the CLI default). Videos from label calls that succeeded are stored; a batch whose call fails after the retries is left unstored, and the run exits non-zero without moving the `--incremental` checkpoint. A server needs `CLAUDE_CODE_OAUTH_TOKEN`.

## License

[PolyForm Noncommercial 1.0.0](LICENSE): free to read, run and learn from; commercial use needs the owner's permission.
