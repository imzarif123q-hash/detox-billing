# syntax=docker/dockerfile:1.7

FROM node:20-slim AS assets
WORKDIR /build
COPY package.json package-lock.json* ./
RUN npm install --no-audit --no-fund
COPY . .
RUN npm run build


FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Asia/Dhaka

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tzdata \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libharfbuzz-subset0 \
        libfontconfig1 \
        shared-mime-info \
        fonts-inter \
        fonts-jetbrains-mono \
        fonts-noto-core \
        fonts-beng \
    && fc-cache -f \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system app && useradd --system --gid app --home-dir /app --shell /usr/sbin/nologin app

WORKDIR /app

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY . .
COPY --from=assets /build/static/css ./static/css
COPY --from=assets /build/static/vendor ./static/vendor

RUN mkdir -p /app/media /app/staticfiles \
    && chmod +x /app/docker/entrypoint.sh /app/docker/reminder-loop.sh \
    && DEBUG=False SECRET_KEY=build-time-only python manage.py collectstatic --noinput \
    && chown -R app:app /app/media /app/staticfiles

USER app
EXPOSE 8000

ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["sh", "-c", "exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers ${WEB_CONCURRENCY:-3} --timeout 120 --access-logfile - --error-logfile -"]
