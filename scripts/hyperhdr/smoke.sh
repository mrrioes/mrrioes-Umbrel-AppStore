#!/usr/bin/env bash
# Test the same fresh bind, owned database, network endpoints and permissions as Umbrel.
set -euo pipefail

image=${1:?Usage: smoke.sh IMAGE}
tmp=$(mktemp -d)
container=
config="$tmp/config"
cleanup() {
  result=$?
  set +e
  if [[ -n $container ]]; then
    if (( result != 0 )); then docker logs "$container" >&2; fi
    docker rm -f "$container" >/dev/null
  fi
  rm -rf "$tmp" || sudo rm -rf "$tmp"
  exit "$result"
}
trap cleanup EXIT

# Intentionally leave the bind source absent: Docker creates it root-owned,
# matching a fresh Umbrel install that hasn't supplied a template data dir.
caps=(--cap-drop=ALL --cap-add=CHOWN --cap-add=SETUID --cap-add=SETGID --security-opt=no-new-privileges)
start() {
  container=$(docker run -d "${caps[@]}" \
    -v "$config:/config" -p 127.0.0.1::8090 "$image")
  wait_ready
}
wait_ready() {
  port=$(docker port "$container" 8090/tcp)
  base="http://$port"
  for ((i=0; i<60; i++)); do
    if curl --silent --fail --max-time 2 "$base/hyperhdr_heart_beat" >/dev/null; then
      return
    fi
    [[ $(docker inspect -f '{{.State.Running}}' "$container") = true ]] || return 1
    sleep 1
  done
  echo 'HyperHDR never became ready' >&2
  return 1
}

start
curl --silent --show-error --fail --max-time 10 "$base/" -o "$tmp/index.html"
grep -qi 'HyperHDR' "$tmp/index.html"
python3 "$(dirname "$0")/smoke_ws.py" "${port##*:}"
docker exec --user 1000:1000 "$container" sh -ec '
  grep -Eq "^Uid:[[:space:]]+1000[[:space:]]+1000[[:space:]]+1000[[:space:]]+1000$" /proc/1/status
  grep -Eq "^Gid:[[:space:]]+1000[[:space:]]+1000[[:space:]]+1000[[:space:]]+1000$" /proc/1/status
  grep -Eq "^CapEff:[[:space:]]+0+$" /proc/1/status
  test -s /config/db/hyperhdr.db
  test -w /config/db/hyperhdr.db
  printf preserved >/config/.volume-smoke
'
if [[ -n ${HYPERHDR_EXPECTED_VERSION:-} ]]; then
  version=$(docker exec --user 1000:1000 "$container" /usr/bin/hyperhdr --version \
    | awk '$1 == "Version" && $2 == ":" {print $3}')
  short=$(cut -d . -f 1-3 <<<"$HYPERHDR_EXPECTED_VERSION")
  [[ $version == "$HYPERHDR_EXPECTED_VERSION" || $version == "$short" ]] || {
    echo "Expected HyperHDR $HYPERHDR_EXPECTED_VERSION, got ${version:-<unknown>}" >&2
    exit 1
  }
fi
docker stop "$container" >/dev/null
docker rm "$container" >/dev/null
container=
start
docker exec --user 1000:1000 "$container" sh -ec '
  test -s /config/db/hyperhdr.db
  test "$(cat /config/.volume-smoke)" = preserved
'

# Upgrade a synthetic configuration created by the previously offered image.
# This uses an isolated fixture, never the user's data or devices.
if [[ -n ${HYPERHDR_PREVIOUS_IMAGE:-} ]]; then
  docker stop "$container" >/dev/null
  docker rm "$container" >/dev/null
  container=
  config="$tmp/upgrade"
  docker pull "$HYPERHDR_PREVIOUS_IMAGE"
  container=$(docker run -d -e PUID=1000 -e PGID=1000 \
    -v "$config:/config" -p 127.0.0.1::8090 "$HYPERHDR_PREVIOUS_IMAGE")
  wait_ready
  docker exec "$container" stat -c '%u:%g %a %n' /config /config/db /config/db/hyperhdr.db
  docker exec --user 1000:1000 "$container" sh -ec '
    test -s /config/db/hyperhdr.db
    printf preserved >/config/.upgrade-smoke
  '
  docker stop "$container" >/dev/null
  docker rm "$container" >/dev/null
  container=
  start
  python3 "$(dirname "$0")/smoke_ws.py" "${port##*:}"
  docker exec --user 1000:1000 "$container" sh -ec '
    test -s /config/db/hyperhdr.db
    test -w /config/db/hyperhdr.db
    test "$(cat /config/.upgrade-smoke)" = preserved
  '
fi
