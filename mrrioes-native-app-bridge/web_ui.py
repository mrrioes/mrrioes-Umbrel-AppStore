"""Read-only app status page; credentials are entered in Umbrel app settings."""
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import threading


def start_ui(bridge, port=3000):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def do_GET(self):
            if self.path not in ("/", "/health"):
                self.send_error(404)
                return
            ready = all(os.environ.get(k) for k in
                        ("UMBREL_MCP_URL", "UMBREL_MCP_TOKEN", "MQTT_HOST", "MQTT_USERNAME", "MQTT_PASSWORD"))
            state = "online" if getattr(bridge, "online", False) else "offline / waiting"
            switches = "enabled" if bridge.enable_switches else "disabled (read-only pilot)"
            body = f"""<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>
            <title>Umbrel App Bridge</title><h1>Umbrel App Bridge</h1>
            <p>Bridge status: {escape(state)}</p><p>Credentials configured: {str(ready).lower()}</p>
            <p>App switching: {escape(switches)}</p>
            <p>Configure credentials and the optional switch setting in Umbrel → this app → Settings.
            No setup form is exposed by this service.</p>"""
            data = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            self.send_error(404)

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True, name="bridge-status").start()
    return server
