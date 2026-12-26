#!/usr/bin/env bash
# Run the @smoke scenarios against the shipped stack, which must already be running:
#   docker compose up -d && tests/scenarios/smoke.sh [pytest args]
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# The ports published by docker-compose.yml.
export SCENARIO_MQTT_PORT="${SCENARIO_MQTT_PORT:-1883}" SCENARIO_UI_PORT="${SCENARIO_UI_PORT:-8080}"
exec python3 -m pytest "$HERE" -m smoke -v -p no:cacheprovider "$@"
