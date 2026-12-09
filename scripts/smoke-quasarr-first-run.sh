#!/usr/bin/env bash
set -euo pipefail

root="$(mktemp -d)"
export APP_DATA_DIR="$root"
mkdir -p "$root/data"
cat > "$root/isolation.yml" <<'YAML'
services:
  app_proxy:
    image: scratch
networks:
  default:
    internal: true
YAML
compose=(docker compose -p quasarr-first-run-ci -f mrrioes-quasarr/docker-compose.yml -f "$root/isolation.yml")
trap '"${compose[@]}" down -v --remove-orphans; rm -rf "$root"' EXIT
"${compose[@]}" config --quiet
"${compose[@]}" pull server
"${compose[@]}" up -d --no-deps server
"${compose[@]}" exec -T server python3 - <<'PY'
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

base = "http://127.0.0.1:8080"
for _ in range(90):
    try:
        with urlopen(base + "/", timeout=2) as res:
            html = res.read().decode()
        break
    except (OSError, URLError):
        time.sleep(1)
else:
    raise SystemExit("Quasarr first-run HTTP server never started")

assert "Add your sites" in html, "first-run wizard not rendered"
match = re.search(r"window\.QUASARR_API_KEY\s*=\s*['\"]([a-f0-9]{64})['\"]", html)
assert match, "server did not include its first-run key in the wizard"

def check_status(key):
    headers = {"Content-Type": "application/json"}
    if key is not None:
        headers["X-API-Key"] = key
    req = Request(base + "/api/sites/check", headers=headers,
                  data=json.dumps({"hostnames": ""}).encode(), method="POST")
    try:
        with urlopen(req, timeout=5) as res:
            return res.status, res.read()
    except HTTPError as error:
        return error.code, error.read()

assert check_status(None)[0] == 401, "endpoint no longer requires a key"
assert check_status("not-the-key")[0] == 403, "invalid key unexpectedly accepted"
status, body = check_status(match.group(1))
assert status == 400 and b"Enter at least one hostname" in body, "authenticated request did not reach the source validator"
print("Fresh setup UI rendered. Its key reached the validator. Missing and invalid keys rejected.")
PY
