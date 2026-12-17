FROM node:24-bookworm-slim AS frontend
WORKDIR /ui
COPY web/package*.json ./
# Optional extra public CA for builders behind a TLS proxy. Never copied into the image.
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi; \
    npm ci --no-fund --no-audit
COPY web/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 BENCH_DB=/data/bench.sqlite3
WORKDIR /srv
COPY requirements.txt .
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; \
    pip install --no-cache-dir --disable-pip-version-check -r requirements.txt \
    && groupadd -g 10001 bench \
    && useradd -u 10001 -g bench --no-create-home bench \
    && install -d -o bench -g bench /data
COPY app/ app/
COPY --from=frontend /ui/dist/ web/dist/
RUN chmod -R a+rX /srv/app /srv/web
USER 10001:10001
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=3s --retries=3 \
  CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/api/scenarios', timeout=2).close()"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
