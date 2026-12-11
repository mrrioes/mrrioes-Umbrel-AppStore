#!/usr/bin/env bash
set -euo pipefail
package=mrrioes-ankerctl
# The resolver only runs the smoke test when the pinned build changes.
if git diff --quiet HEAD -- "$package/docker-compose.yml"; then
  exit 0
fi

scratch=$(mktemp -d)
export APP_DATA_DIR="$PWD/$package" APP_PASSWORD=synthetic-test-password
project="ankerctl-smoke-${GITHUB_RUN_ID:-$$}"
export STORE_TEST_CONTAINER="$project-server"
git show "HEAD:$package/docker-compose.yml" > "$scratch/previous.yml"
cp "$package/docker-compose.yml" "$scratch/candidate.yml"
cat > "$scratch/test.yml" <<'YAML'
services:
  app_proxy:
    image: app-proxy-config-only
  server:
    container_name: ${STORE_TEST_CONTAINER:?}
    environment:
      http_proxy: ""
      HTTP_PROXY: ""
networks:
  isolated:
    internal: true
YAML

compose() {
  local revision=$1
  shift
  local extra=()
  # Exercise the pinned backend without giving CI access to the runner's LAN.
  if grep -q '^    network_mode: host$' "$scratch/$revision.yml"; then
    cat > "$scratch/no-lan.yml" <<'YAML'
services:
  server:
    network_mode: none
YAML
    extra=(-f "$scratch/no-lan.yml")
  fi
  docker compose -p "$project" -f "$scratch/$revision.yml" -f "$scratch/test.yml" "${extra[@]}" "$@"
}

cleanup() {
  compose candidate down --volumes >/dev/null 2>&1 || true
}
trap cleanup EXIT

fresh() {
  export APP_DATA_ROOT="$scratch/$1"
  mkdir -p "$APP_DATA_ROOT"/{config,logs,captures}
}

check() {
  local revision=$1
  for ((attempt=0; attempt<30; attempt++)); do
    if compose "$revision" exec -T server wget -qO- http://127.0.0.1:4470/api/health; then
      break
    fi
    sleep 1
  done
  compose "$revision" exec -T server sh -ec '
    test "$(id -u):$(id -g)" = 1000:1000
    wget -qO- http://127.0.0.1:4470/api/health | grep -q ""ok""
    wget -qO /dev/null http://127.0.0.1:4470/
    for dir in /home/ankerctl/.ankerctl-ng /logs /captures; do test -w "$dir"; done
  '
}

fresh cold
compose candidate up -d server
check candidate
compose candidate down --volumes

fresh upgrade
compose previous up -d server
check previous
compose previous exec -T server sh -ec   'echo retained > /home/ankerctl/.ankerctl-ng/synthetic.txt'
compose candidate up -d server
check candidate
compose candidate exec -T server sh -ec   'test "$(cat /home/ankerctl/.ankerctl-ng/synthetic.txt)" = retained'
compose previous up -d server
check previous
compose previous exec -T server sh -ec 'test "$(cat /home/ankerctl/.ankerctl-ng/synthetic.txt)" = retained'
