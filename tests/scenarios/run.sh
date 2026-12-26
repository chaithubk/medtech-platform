#!/usr/bin/env bash
# Build the candidate services from source and run the fault scenarios against them.
#   tests/scenarios/run.sh [pytest args]
# The @smoke scenarios need the shipped stack instead: see smoke.sh.
# SCENARIO_LOG_DIR keeps the service logs and junit.xml (default: scenario-logs).
# SCENARIO_NO_BUILD=1 reuses the images from the last run.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_DIR="${SCENARIO_LOG_DIR:-scenario-logs}"
WORK="$(mktemp -d)"
mkdir -p "$LOG_DIR"
# shellcheck source=cloud-ref.env
source "$HERE/cloud-ref.env"

for name in CLOUD:"$CLOUD_REF" CLOUD_PREV:"$CLOUD_PREV_REF"; do
  dir="$WORK/${name%%:*}"
  git init -q "$dir"
  git -C "$dir" fetch -q --depth 1 https://github.com/chaithubk/medtech-telemetry-cloud.git "${name#*:}"
  git -C "$dir" checkout -q FETCH_HEAD
  export "${name%%:*}_DIR=$dir"
done

COMPOSE=(docker compose -f "$HERE/docker-compose.yml" --profile publisher)
cleanup() {
  "${COMPOSE[@]}" logs --no-color --timestamps > "$LOG_DIR/services.log" 2>&1 || true
  "${COMPOSE[@]}" down --volumes --timeout 5 >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT

"${COMPOSE[@]}" down --volumes --timeout 5 >/dev/null 2>&1 || true
[[ -n "${SCENARIO_NO_BUILD:-}" ]] || "${COMPOSE[@]}" build
python3 -m pytest "$HERE" -m "not smoke" -v -p no:cacheprovider --junitxml "$LOG_DIR/junit.xml" "$@"
