# boring-tube

A deliberately boring way to find and watch YouTube videos. Django, server-rendered; the owner manages the Catalog in Django admin. See `GLOSSARY.md` and `docs/adr/`.

## Run

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser   # the owner
.venv/bin/python manage.py runserver         # admin at /admin/
```

Settings come from env vars: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG` (`1` default, set `0` in production), `DJANGO_ALLOWED_HOSTS` (comma separated). Adding a Video in admin needs `YOUTUBE_API_KEY` (a Google Cloud API key, server-side only, never committed).

## Test

```bash
.venv/bin/python manage.py test
```

Tests run against a real test database and never call the YouTube API.

## Refresh job

`refresh_videos` re-fetches every Video from YouTube (`videos.list`, 50 ids per call, never `search.list`). It updates views, likes and the other stored details. It hides Videos that are deleted, private or not embeddable, and shows a hidden Video again once YouTube returns it as available. A hidden Video stays in the Catalog.

Schedule it at least every 30 days (YouTube's limit on keeping stored data). Weekly cron example:

```
0 3 * * 1  cd /path/to/boring-tube && YOUTUBE_API_KEY=... .venv/bin/python manage.py refresh_videos
```
