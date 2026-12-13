# boring-tube

A deliberately boring way to find and watch YouTube videos. Django, server-rendered; the owner manages the Catalog in Django admin. See `GLOSSARY.md` and `docs/adr/`.

## Contents

- [Architecture](#architecture)
- [Run](#run)
- [Test](#test)
- [Refresh job](#refresh-job)
- [Feeder](#feeder)
- [License](#license)

## Architecture

Diagram: [docs/architecture.excalidraw](docs/architecture.excalidraw) (open in the Excalidraw app).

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

## Feeder

The Feeder (`feeder/`) runs on the owner's Mac, not on the hosted App. It reads Hacker News, checks videos on YouTube, labels them with the local Claude CLI (ADR-0002) and uploads the results to the App. The App no longer fetches or labels anything itself.

```bash
IMPORT_APP_URL=https://your-app IMPORT_TOKEN=... YOUTUBE_API_KEY=... python -m feeder --incremental
```

`--incremental` asks only for stories since the last successful run; `--full` pages through all history.

Two more commands keep stored videos up to date, both through the App's upload endpoint:

```bash
python -m feeder --add "https://youtu.be/<id>" --category Music   # one video by link
python -m feeder --refresh                                          # views, likes, details; marks dead videos unavailable
```

| Env var | Needed | Meaning |
|---|---|---|
| `IMPORT_APP_URL` | yes | Base URL of the App |
| `IMPORT_TOKEN` | yes | Import token from the App's admin |
| `YOUTUBE_API_KEY` | yes | Google Cloud API key for the Feeder |
| `LABEL_CLI` | no | Claude binary, default `claude` |
| `LABEL_MODEL` | no | Passed as `--model`; unset uses the CLI default |
| `HN_IMPORT_STATE_FILE` | no | Where the last-run time is kept (default `hn_last_run`) |

Import token flow: in the App's admin open Import tokens and add one. The secret is shown once and works for one day. Set it as `IMPORT_TOKEN` and run the job.

A one-day token can expire during a long `--full` run: create a new token and re-run; Videos already uploaded are updated in place, not duplicated. Expired tokens are not purged or revoked in v1.

Tests: `python -m unittest discover -s feeder/tests -t .`

## License

[PolyForm Noncommercial 1.0.0](LICENSE): free to read, run and learn from; commercial use needs the owner's permission.
