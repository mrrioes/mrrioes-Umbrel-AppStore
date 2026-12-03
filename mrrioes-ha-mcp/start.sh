#!/bin/sh
set -eu

case "${HOMEASSISTANT_URL:-}" in
  http://?*|https://?*) ready=yes ;;
  *) ready=no ;;
esac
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
            "Hinterlege lokal app.env mit Home-Assistant-Adresse, Token und "
            "einem zufälligen MCP-Pfad. Siehe README im mrrioes Umbrel AppStore."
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
