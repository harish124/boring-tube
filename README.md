# boring-tube

A deliberately boring way to find and watch YouTube videos. Django, server-rendered; the owner manages the Catalog in Django admin. See `GLOSSARY.md` and `docs/adr/`.

## Contents

- [Architecture](#architecture)
- [Run](#run)
- [Deploy](#deploy)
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

## Deploy

The App runs from the `Dockerfile` (or the same steps by hand: `pip install .`, `collectstatic`, `migrate`, `gunicorn config.wsgi`). Start applies pending migrations, then serves on port 8000. Put an HTTPS proxy in front (Caddy, nginx or the host's own) and set `DJANGO_BEHIND_HTTPS_PROXY=1`.

```bash
docker build -t boring-tube .
docker run -p 8000:8000 -v boring-data:/data -e DJANGO_SECRET_KEY=change-me -e DJANGO_ALLOWED_HOSTS=tube.example.com boring-tube
docker run --rm -it -v boring-data:/data -e DJANGO_SECRET_KEY=change-me boring-tube python manage.py createsuperuser
```

| Env var | Needed | Meaning |
|---|---|---|
| `DJANGO_SECRET_KEY` | yes | Signs sessions; keep it stable and secret |
| `DJANGO_ALLOWED_HOSTS` | yes | Comma-separated host names the App answers to |
| `DJANGO_BEHIND_HTTPS_PROXY` | with a proxy | `1` trusts `X-Forwarded-Proto` and sets secure cookies |
| `DJANGO_DB_PATH` | no | SQLite file, default `/data/db.sqlite3` in the image; mount `/data` or the Catalog is lost |

The Feeder and the App must update together when a release changes the upload contract (migrations 0007 and 0008 renamed the parked-video reason). Back up the SQLite file before updating.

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
