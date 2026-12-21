#!/usr/bin/env bash
set -euo pipefail

image="${IMAGE:-ghcr.io/mrrioes/umbrel-native-app-bridge}:${VERSION:-0.3.1}"
script_dir="$(cd "$(dirname "$0")" && pwd)"
suffix="$$"
fresh_volume="bridge-test-fresh-${suffix}"
legacy_volume="bridge-test-root-owned-${suffix}"
cleanup() { docker volume rm "$fresh_volume" "$legacy_volume" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker volume create "$fresh_volume" >/dev/null
docker volume create "$legacy_volume" >/dev/null
# Prepare a test-only legacy volume as root; the Bridge itself always runs as image UID 1000.
docker run --rm --user 0:0 -v "$legacy_volume:/data" "$image" python -c \
  'import json,os; os.chown("/data",0,0); os.chmod("/data",0o755); open("/data/apps.json","w").write(json.dumps(["test-old-app"]))'
docker run --rm -e PYTHONPATH=/app -v "$fresh_volume:/data" -v "$script_dir/volume_probe.py:/tests/volume_probe.py:ro" \
  "$image" python /tests/volume_probe.py fresh
docker run --rm -e PYTHONPATH=/app -v "$legacy_volume:/data" -v "$script_dir/volume_probe.py:/tests/volume_probe.py:ro" \
  "$image" python /tests/volume_probe.py root-owned
