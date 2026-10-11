#!/usr/bin/env bash
# Safe update of a Pelorus installation from git: fast-forward only, never stash, never touch .env.
#   ./update.sh            ship only
#   ./update.sh --office   ship + office (test machine; adds docker-compose.office.yml)
# Stops without changing anything if the working tree has local changes or the pull is not a fast-forward.
set -euo pipefail
cd "$(dirname "$0")"

files=(-f docker-compose.yml)
[ "${1:-}" = "--office" ] && files+=(-f docker-compose.office.yml)

if [ -n "$(git status --porcelain)" ]; then
  echo "STOP: the working tree has local changes (git status below). Nothing was pulled or rebuilt." >&2
  echo "      Commit or move them yourself, then run this again. Do not use 'git stash -u'." >&2
  git status --short >&2
  exit 1
fi

before=$(git rev-parse HEAD)
git pull --ff-only
after=$(git rev-parse HEAD)

if [ "$before" = "$after" ]; then
  echo "Already up to date ($(git rev-parse --short HEAD)). Rebuilding anyway uses the layer cache."
else
  echo "Updated $(git rev-parse --short "$before") -> $(git rev-parse --short "$after"). Changed files:"
  git diff --stat "$before" "$after" | tail -n 15
fi

# BuildKit is required for the cache mounts in the Dockerfiles. Never --remove-orphans.
DOCKER_BUILDKIT=1 docker compose "${files[@]}" up -d --build
docker compose "${files[@]}" ps
