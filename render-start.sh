#!/usr/bin/env bash
set -euo pipefail
export DJANGO_SETTINGS_MODULE=djangoProject13.settings
python manage.py check --deploy --tag files --tag database --tag security
# Never silently create/reseed a production database at startup. After a verified
# backup, apply reviewed migrations in the pre-deploy step or Render Shell.
python manage.py migrate --check
# Photos that exist in the repo's media/ folder but were never copied to Cloudinary
# show as broken images. Copy just those (never overwrites, never changes the DB).
# A failure here is logged but must not stop the site from starting.
python manage.py sync_media || echo "sync_media: some photos could not be synced; see the lines above"
exec gunicorn djangoProject13.wsgi:application --bind "0.0.0.0:${PORT:-10000}" --access-logfile - --error-logfile -