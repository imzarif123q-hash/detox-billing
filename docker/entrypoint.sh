#!/bin/sh
set -e

for app in accounts core clients catalog invoices payments reports; do
  if [ ! -d "/app/$app/migrations" ]; then
    echo "Missing migrations for '$app'." >&2
    echo "Run 'python manage.py makemigrations accounts core clients catalog invoices payments reports' on your machine," >&2
    echo "commit the migrations folders, then rebuild the image." >&2
    exit 1
  fi
done

if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
  python manage.py migrate --noinput
  if [ -n "${DJANGO_SUPERUSER_USERNAME:-}" ] && [ -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
    python manage.py createsuperuser --noinput || true
  fi
  # Optional demo data (safe to leave on: existing records are skipped).
  if [ "${SEED_DEMO_DATA:-0}" = "1" ]; then
    python manage.py seed_detox_data --force --password "${SEED_PASSWORD:-DetoxDemo#2026}" || true
    if python manage.py shell -c "import sys; from invoices.models import Invoice; sys.exit(1 if Invoice.objects.exists() else 0)"; then
      python manage.py seed_detox_invoices --force || true
    fi
  fi
fi

exec "$@"
