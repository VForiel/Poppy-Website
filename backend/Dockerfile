# Backend de contenu (admin Django + export JSON lu par le build Astro). Contexte de build : la racine du dépôt.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    DJANGO_DEBUG=False DATABASE_PATH=/data/db.sqlite3 MEDIA_ROOT=/data/media CONTENT_SEED_DIR=/app/seed

WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ .
# Contenu Markdown/YAML d'avant Django : importé dans une base neuve au premier démarrage
COPY src/content/ seed/
RUN DJANGO_SECRET_KEY=build python manage.py collectstatic --no-input -v0 \
    && useradd --uid 1000 --no-create-home app && mkdir -p /data/media && chown -R app /data
USER app

VOLUME /data
EXPOSE 8000
# Pas de journal des requêtes : seules les erreurs sont gardées
CMD ["sh", "-c", "python manage.py migrate --no-input -v0 && python manage.py import_content --if-empty && exec gunicorn config.wsgi --bind 0.0.0.0:8000 --workers 1 --threads 4"]
