# syntax=docker/dockerfile:1
# Office server: sync service + fleet routes (main_office). Build context: core/
#
# Layer order (slow-changing first), so a source-only update downloads nothing:
#   reqs    - dependency list read from pyproject.toml; its output changes only when the dependencies do
#   deps    - pip install of that list (cached by content, plus a BuildKit pip cache)
#   source  - pelorus_core installed with --no-deps (the only layers that re-run on a code change)
ARG PYTHON_IMAGE=python:3.12-slim
ARG EXTRAS=office

FROM ${PYTHON_IMAGE} AS reqs
ARG EXTRAS
COPY pyproject.toml /tmp/pyproject.toml
RUN python - "$EXTRAS" <<'PY' > /requirements.txt
import sys, tomllib
p = tomllib.load(open("/tmp/pyproject.toml", "rb"))["project"]
deps = list(p.get("dependencies", []))
for extra in filter(None, sys.argv[1].split(",")):
    deps += p["optional-dependencies"][extra]
print("\n".join(sorted(set(deps))))
PY

FROM ${PYTHON_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PELORUS_OFFICE_DATA=/data
COPY --from=reqs /requirements.txt /tmp/requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r /tmp/requirements.txt "setuptools>=68"
WORKDIR /src
COPY pyproject.toml ./
COPY pelorus_core ./pelorus_core
RUN pip install --no-deps --no-build-isolation . \
 && rm -rf /src \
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
