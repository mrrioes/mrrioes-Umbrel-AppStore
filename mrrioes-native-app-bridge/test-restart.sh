#!/usr/bin/env bash
set -euo pipefail

compose_file="${1:-$(dirname "$0")/test-compose.yml}"
compose=(docker compose -f "$compose_file")
cleanup() { "${compose[@]}" down --remove-orphans; }
trap cleanup EXIT

count_log_matches() {
  local pattern="$1" logs
  logs=$("${compose[@]}" logs --no-color restart-probe 2>&1 || true)
  printf '%s\n' "$logs" | grep -cF -- "$pattern" || true
}

wait_for_count() {
  local pattern="$1" expected="$2" i logs count
  for i in $(seq 1 30); do
    logs=$("${compose[@]}" logs --no-color restart-probe 2>&1 || true)
    count=$(printf '%s\n' "$logs" | grep -cF -- "$pattern" || true)
    if [ "${count:-0}" -ge "$expected" ]; then
      printf 'Observed %s occurrence(s) of %s.\n' "$count" "$pattern"
      return 0
    fi
    sleep 1
  done
  printf 'Timed out after 30s waiting for occurrence %s of %s.\n' "$expected" "$pattern" >&2
  printf '%s\n' "$logs" >&2
  return 1
}

"${compose[@]}" up -d broker restart-probe
wait_for_count PROBE_READY 1
"${compose[@]}" restart broker
wait_for_count RECONNECTED_NO_ACTION 1

ready_before=$(count_log_matches PROBE_READY)
if [ "${ready_before:-0}" -lt 1 ]; then
  echo "Probe had no initial start marker before container restart." >&2
  exit 1
fi
"${compose[@]}" restart restart-probe
wait_for_count PROBE_READY "$((ready_before + 1))"

logs=$("${compose[@]}" logs --no-color restart-probe 2>&1)
if printf '%s\n' "$logs" | grep -qF UNEXPECTED_ACTION; then
  echo "Unexpected synthetic app action observed during startup or reconnect." >&2
  printf '%s\n' "$logs" >&2
  exit 1
fi
printf '%s\n' "$logs"
