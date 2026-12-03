#!/bin/sh
set -eu

case "${HOMEASSISTANT_URL:-}" in
  http://?*|https://?*) ready=yes ;;
  *) ready=no ;;
esac
# Preserve explicitly configured paths from the previous package.
if [ "$ready" = yes ] && [ -n "${HOMEASSISTANT_TOKEN:-}" ] && [ -z "${MCP_SECRET_PATH:-}" ]; then
  MCP_SECRET_PATH=$(python - <<'PY'
import os
import secrets
from pathlib import Path

os.umask(0o077)
p = Path.home() / ".ha-mcp" / "umbrel-mcp-path"
try:
    with p.open("x", encoding="ascii") as f:
        f.write("/private_" + secrets.token_hex(32) + "\n")
except FileExistsError:
    pass
print(p.read_text(encoding="ascii").strip())
PY
  )
  export MCP_SECRET_PATH
fi

case "${MCP_SECRET_PATH:-}" in
  /private_*)
    suffix=${MCP_SECRET_PATH#/private_}
    case "$suffix" in
      *[!0-9a-f]*) ready=no ;;
    esac
    [ "${#suffix}" -eq 64 ] || ready=no
    ;;
  *) ready=no ;;
esac
[ -n "${HOMEASSISTANT_TOKEN:-}" ] || ready=no

if [ "$ready" = yes ]; then
  exec ha-mcp-web
fi

# Fresh installs have a useful tile, but no working MCP endpoint.
exec python - <<'PY'
from http.server import BaseHTTPRequestHandler, HTTPServer

class SetupStatus(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/healthz":
            self.send_error(404)
            return
        body = (
            "HA-MCP ist noch nicht eingerichtet. "
            "Trage HOMEASSISTANT_URL und HOMEASSISTANT_TOKEN unter "
            "App-Einstellungen > Erweitert > Umgebungsvariablen ein und "
            "wähle Anwenden und neu starten. Der private MCP-Pfad entsteht automatisch."
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass

HTTPServer(("0.0.0.0", 8086), SetupStatus).serve_forever()
PY
