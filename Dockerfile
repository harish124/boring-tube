# The App only: the Feeder runs on the owner's Mac and is not in this image.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 DJANGO_DB_PATH=/data/db.sqlite3
WORKDIR /app
COPY pyproject.toml .
RUN pip install --no-cache-dir .
COPY manage.py ./
COPY config config
COPY catalog catalog
COPY contract contract
RUN DJANGO_SECRET_KEY=build-only python manage.py collectstatic --noinput
VOLUME /data
EXPOSE 8000
# Migrations run on every start, so a new image brings its own schema changes.
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn config.wsgi --bind 0.0.0.0:8000"]
