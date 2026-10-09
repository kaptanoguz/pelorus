# syntax=docker/dockerfile:1
# Office server: sync service + fleet routes (main_office). Build context: core/
FROM python:3.12-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /src
COPY pyproject.toml ./
COPY pelorus_core ./pelorus_core
RUN pip wheel --wheel-dir /wheels ".[office]"

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PELORUS_OFFICE_DATA=/data
RUN --mount=type=bind,from=build,source=/wheels,target=/wheels \
    pip install --no-index --find-links=/wheels "pelorus-core[office]" \
 && useradd --system --uid 10001 --home-dir /data pelorus \
 && mkdir -p /data && chown pelorus /data
USER pelorus
WORKDIR /data
VOLUME /data
EXPOSE 8090
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import socket; socket.create_connection(('127.0.0.1', 8090), 2).close()"]
CMD ["uvicorn", "--factory", "pelorus_core.main_office:app_from_env", "--host", "0.0.0.0", "--port", "8090", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"]
