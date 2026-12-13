# boring-tube

A deliberately boring way to find and watch YouTube videos. Django, server-rendered; the owner manages the Catalog in Django admin. See `GLOSSARY.md` and `docs/adr/`.

## Contents

- [Architecture](#architecture)
- [Run](#run)
- [Test](#test)
- [Hiding and unavailable](#hiding-and-unavailable)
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

Settings come from env vars: `DJANGO_SECRET_KEY` (required unless `DJANGO_DEBUG=1`; `manage.py test` needs neither), `DJANGO_DEBUG` (off by default; set `1` for local dev, e.g. `DJANGO_DEBUG=1 .venv/bin/python manage.py runserver`), `DJANGO_ALLOWED_HOSTS` (comma separated). The App holds no YouTube key and never imports `feeder/`.

## Test

```bash
.venv/bin/python manage.py test
```

Tests run against a real test database and never call the YouTube API.

## Hiding and unavailable

The `hidden` checkbox in admin is the owner's own hide; an upload or `--refresh` never changes it. `unavailable` is set by the Feeder's `--refresh` only (read-only in admin). A Video is shown only when neither is set. Unavailable Videos stay in the Catalog but are not listed, searched or playable. Videos are added with the Feeder (`--add`), not in admin. Run `python -m feeder --refresh` at least every 30 days (YouTube's limit on keeping stored data).

## Feeder

The Feeder (`feeder/`) runs on the owner's Mac, not on the hosted App. It reads Hacker News, checks videos on YouTube, labels them with the local Claude CLI (ADR-0002) and uploads the results to the App. Setup, commands and env vars: [feeder/README.md](feeder/README.md).

## License

[PolyForm Noncommercial 1.0.0](LICENSE): free to read, run and learn from; commercial use needs the owner's permission.
