#!/bin/bash
# A throwaway Home Assistant in Docker with this repo mounted, to try packages
# and dashboards in the real interface before they reach the house.
# Usage: tests/docker.sh up     fresh instance on http://localhost:8123
#        tests/docker.sh down   stop and delete it
#        tests/docker.sh logs   show warnings and errors
# Fake thermostats: Developer tools > States > input_select.*_action.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
HA_VERSION="$(sed -n 's/^HA_VERSION="\(.*\)"$/\1/p' "$HERE/run.sh")"
IMAGE="ghcr.io/home-assistant/home-assistant:$HA_VERSION"
NAME="ha-blueprints-test"
PORT="${PORT:-8123}"
REPO="${REPO:-$(dirname "$HERE")}"
CONF="${TMPDIR:-/tmp}/ha-blueprints-docker"

down() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  rm -rf "$CONF"
}

case "${1:-}" in
  up)
    down
    mkdir -p "$CONF/ha-blueprints"
    cp "$HERE/docker/configuration.yaml" "$CONF/"
    docker run -d --name "$NAME" -p "127.0.0.1:$PORT:8123" \
      -v "$CONF:/config" -v "$REPO:/config/ha-blueprints" "$IMAGE" >/dev/null
    echo "Starting Home Assistant $HA_VERSION ..."
    for _ in $(seq 90); do
      curl -sf "http://localhost:$PORT/api/onboarding" >/dev/null && break
      sleep 2
    done
    docker exec -i "$NAME" python3 - < "$HERE/docker/seed.py"
    echo "Dashboard: http://localhost:$PORT/heating-cooling"
    ;;
  down) down ;;
  logs) docker logs "$NAME" 2>&1 | sed 's/\x1b\[[0-9;]*m//g' | grep -E 'WARNING|ERROR' || echo "none" ;;
  *) sed -n '2,7p' "$0"; exit 1 ;;
esac
