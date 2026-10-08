# syntax=docker/dockerfile:1
# Updater: checks for signed releases and swaps the ship server and bridge images. Build context: core/
# Holds the Docker socket (see docker-compose.yml): the only container that does. No ports published.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY --from=docker:27-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:27-cli /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose
WORKDIR /src
COPY pyproject.toml ./
COPY pelorus_core ./pelorus_core
RUN pip install . "cryptography>=42" && rm -rf /src
VOLUME /state
EXPOSE 8081
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD ["python", "-c", "import socket; socket.create_connection(('127.0.0.1', 8081), 2)"]
CMD ["python", "-m", "pelorus_core.updater"]
