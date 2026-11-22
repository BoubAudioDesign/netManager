FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 NM_PLUGINS_DIR=/app/plugins
WORKDIR /app

COPY pyproject.toml ./
COPY netmanager_engine ./netmanager_engine
RUN pip install --no-cache-dir .

COPY plugins ./plugins

CMD ["python", "-m", "netmanager_engine.worker"]
