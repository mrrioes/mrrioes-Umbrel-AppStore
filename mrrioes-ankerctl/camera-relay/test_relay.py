from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

import relay


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path != "/api/camera/frame" or self.headers.get("X-Api-Key") != "fixture":
            self.send_error(401)
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.end_headers()
        self.wfile.write(b"\xff\xd8fixture\xff\xd9")


class RelayTest(unittest.TestCase):
    def test_authenticated_jpeg_and_mqtt_delivery(self):
        with HTTPServer(("127.0.0.1", 0), Fixture) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                payload = relay.frame("fixture", "127.0.0.1", server.server_port)
                with self.assertRaises(ValueError):
                    relay.frame("incorrect", "127.0.0.1", server.server_port)
                with patch.object(relay, "LIMIT", 5), self.assertRaises(ValueError):
                    relay.frame("fixture", "127.0.0.1", server.server_port)
            finally:
                server.shutdown()

        with patch("relay.mqtt.Client") as factory:
            client = factory.return_value
            relay.publish({"broker": "mqtt.invalid", "topic": "test/camera",
                           "username": "fixture", "password": "fixture"}, payload)
            client.connect.assert_called_once_with("mqtt.invalid", 8883, keepalive=20)
            client.publish.assert_called_once_with("test/camera", b"\xff\xd8fixture\xff\xd9",
                                                   qos=1, retain=False)
            client.tls_set_context.assert_called_once()
            client.loop_stop.assert_called_once()

    def test_missing_config_is_idle_and_keeps_existing_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            old = root / "bridge.json"
            old.write_text("fixture")
            with patch.object(relay, "CONFIG", root / "mqtt-relay.json"), \
                    patch.object(relay, "STATUS", root / "mqtt-relay-status.json"):
                self.assertEqual(relay.tick(), "idle")
                relay.status("idle")
                self.assertIn('"state": "idle"', relay.STATUS.read_text())
            self.assertEqual(old.read_text(), "fixture")


if __name__ == "__main__":
    unittest.main()
