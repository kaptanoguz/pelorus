# syntax=docker/dockerfile:1
# Ship server: FastAPI + uvicorn. Build context: core/
FROM python:3.12-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /src
COPY pyproject.toml ./
COPY pelorus_core ./pelorus_core
RUN pip wheel --wheel-dir /wheels ".[ship,reports,serial]"

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PELORUS_DB=/data/pelorus-ship.sqlite PELORUS_ENV=production
RUN --mount=type=bind,from=build,source=/wheels,target=/wheels \
    pip install --no-index --find-links=/wheels "pelorus-core[ship,reports,serial]" \
 && useradd --system --uid 10001 --home-dir /data pelorus \
 && mkdir -p /data && chown pelorus /data
USER pelorus
WORKDIR /data
VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2)"]
CMD ["uvicorn", "--factory", "pelorus_core.main:app_from_env", "--host", "0.0.0.0", "--port", "8080", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"]
