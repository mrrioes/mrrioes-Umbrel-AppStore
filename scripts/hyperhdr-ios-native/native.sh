#!/usr/bin/env bash
# Runs only on a fresh GitHub-hosted runner, never a self-hosted or live Umbrel.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]] || exit 78
phase=umbrel-container-start
app=mrrioes-hyperhdr
name=hyperhdr-native-ci
image=ghcr.io/getumbrel/umbrelos:2.1.0@sha256:ce968a0877d49e58ad3fc87fa9d4ce38ad7930cc4957c635c7f28046419b1a47
docker volume create "$name-data" >/dev/null
cleanup() {
  result=$?
  if [ "$result" != 0 ]; then
    echo "::error::Native Umbrel lab failed during $phase (exit $result)"
    docker logs --tail 80 "$name" || true
    docker exec "$name" systemctl --failed --no-pager || true
    docker exec "$name" journalctl -u umbreld -u docker --no-pager -n 100 || true
  fi
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker volume rm "$name-data" >/dev/null 2>&1 || true
  exit "$result"
}
trap cleanup EXIT
docker run --name "$name" --detach --privileged --hostname umbrel   --publish 127.0.0.1:18090:18090 --publish 127.0.0.1:18091:18091   --volume "$name-data:/data" "$image" /sbin/init
u() { docker exec "$name" "$@"; }
cli() { u umbreld client "$@"; }
registry() {
  # The Node CLI exits after printing. Redirect inside Umbrel to a regular
  # file so large registry output is not truncated by its async stdout pipe.
  u sh -ec 'umbreld client appStore.registry.query >/tmp/lab-hyperhdr-registry.json'
  u cat /tmp/lab-hyperhdr-registry.json
}
ready() {
  for i in $(seq 1 50); do
    if cli apps.state.query --appId "$app" 2>/dev/null | grep -qw ready; then return; fi
    sleep 2
  done
  cli apps.state.query --appId "$app" || true
  cli apps.logs.query --appId "$app" || true
  return 1
}
phase=umbrel-bootstrap-and-store
echo 'Boot Umbrel and wait for its default store'
store=''
boot_ready=false
for i in $(seq 1 60); do
  store=$(u sh -c 'find /home/umbrel/umbrel/app-stores -mindepth 1 -maxdepth 1 -type d -name "getumbrel-umbrel-apps-github-*" -print -quit' 2>/dev/null || true)
  if [ -n "$store" ] && registry >/tmp/native-registry.json 2>/dev/null; then boot_ready=true; break; fi
  sleep 3
done
test -n "$store" && test "$boot_ready" = true || { echo "::error::Umbrel registry did not become ready"; exit 1; }
destination="$store/$app"
active="/home/umbrel/umbrel/app-data/$app"
fixture="$(pwd)/scripts/hyperhdr-ios-native"
stage_version() {
  local manifest=$1 compose=$2 version=$3
  phase="stage-$version-staging-directory"
  u install -d -o 1000 -g 1000 "$destination"
  phase="stage-$version-stream-compose"
  docker exec -i "$name" sh -ec 'cat > "$1"' sh "$destination/docker-compose.yml" <"$compose"
  phase="stage-$version-stream-manifest"
  docker exec -i "$name" sh -ec 'cat > "$1"' sh "$destination/umbrel-app.yml" <"$manifest"
  phase="stage-$version-file-ownership"
  u chown 1000:1000 "$destination/docker-compose.yml" "$destination/umbrel-app.yml"
  phase="stage-$version-registry-rpc"
  if ! registry >/tmp/native-registry.json 2>/tmp/native-registry.stderr; then
    echo "::error::Registry RPC failed: $(head -2 /tmp/native-registry.stderr | tr '\n' ' ' | cut -c1-240)"
    exit 1
  fi
  phase="stage-$version-registry-parse"
  python3 - "$app" "$version" <<'PY'
import json, sys
from pathlib import Path
src = Path("/tmp/native-registry.json").read_text()
try:
    registry=json.loads(src)
except (TypeError, ValueError) as e:
    print(f"::error::Invalid registry JSON: {e.msg}; position={e.pos}; length={len(src)}")
    raise SystemExit(1)
def walk(x):
    if isinstance(x,dict):
        yield x
        for y in x.values():
            yield from walk(y)
    elif isinstance(x,list):
        for y in x:
            yield from walk(y)
found = [x.get("version") for x in walk(registry) if x.get("id")==sys.argv[1] and "version" in x]
if found != [sys.argv[2]]:
    print(f"::error::Staged app version did not resolve: expected {sys.argv[2]}, found {found}")
    raise SystemExit(1)
PY
}
direct() {
  curl -fsS --retry 8 --retry-connrefused --retry-delay 1 --max-time 10 http://127.0.0.1:18090/hyperhdr_heart_beat >/dev/null || { echo "::error::Direct HyperHDR HTTP probe failed"; return 1; }
  python3 "$fixture/probe.py" 18090 http standard 101 || { echo "::error::Direct HyperHDR WebSocket probe failed"; return 1; }
}
tile() {
  curl -fsS --retry 8 --retry-connrefused --retry-delay 1 --max-time 10 --cacert test-cert.pem --resolve umbrel.local:18091:127.0.0.1 https://umbrel.local:18091/hyperhdr_heart_beat >/dev/null
  python3 "$fixture/probe.py" 18091 https standard 101
}
phase=baseline-native-install
stage_version "$fixture/previous-manifest.yml" "$fixture/previous-compose.yml" 0.1.5
phase=baseline-native-install-rpc
cli apps.install.mutate --appId "$app" >/tmp/install-rpc.log 2>&1 || { tail -3 /tmp/install-rpc.log | tr '\n' ' ' | cut -c1-240 | xargs -0 printf '::error::Install RPC: %s\n'; exit 1; }
phase=baseline-native-install-ready
ready
phase=baseline-native-install-direct
direct
u test -s "$active/data/db/hyperhdr.db"
u mkdir -p "$active/Tile.Nginx.conf"
u sh -ec 'printf "disposable-web-config-state\n" > "$1/data/lab-marker"' sh "$active"
phase=candidate-native-update
stage_version mrrioes-hyperhdr/umbrel-app.yml mrrioes-hyperhdr/docker-compose.yml 0.1.6
cli apps.update.mutate --appId "$app"
ready
u grep -F '0.1.6' "$active/umbrel-app.yml"
u test -d "$active/Tile.Nginx.conf"
u test -s "$active/data/db/hyperhdr.db"
u grep -qx disposable-web-config-state "$active/data/lab-marker"
phase=trusted-https-and-direct-websocket
u cat /home/umbrel/umbrel/lan-ingress/ca.pem >test-cert.pem
direct
tile
phase=optional-tile-outage-and-restart
# An optional tile outage must not take the existing web service down.
tile_id=$(u docker ps -q --filter "label=com.docker.compose.project=$app" --filter "label=com.docker.compose.service=tile")
test -n "$tile_id"
u docker stop "$tile_id" >/dev/null
direct
cli apps.restart.mutate --appId "$app"
ready
direct
tile
phase=native-rollback
sed "s/version: '0.1.5'/version: '0.1.7'/" "$fixture/previous-manifest.yml" >/tmp/native-rollback.yml
stage_version /tmp/native-rollback.yml "$fixture/previous-compose.yml" 0.1.7
cli apps.update.mutate --appId "$app"
ready
u grep -F '0.1.7' "$active/umbrel-app.yml"
u grep -qx disposable-web-config-state "$active/data/lab-marker"
direct
test -z "$(u docker ps -q --filter "label=com.docker.compose.project=$app" --filter "label=com.docker.compose.service=tile")"
echo 'Verified native install, update, independent browser access, restart and rollback'
