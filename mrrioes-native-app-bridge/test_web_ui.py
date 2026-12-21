import http.client
import threading
import unittest

from web_ui import start_ui


class StatusPageTests(unittest.TestCase):
    def test_status_only_no_setup_or_command_route(self):
        bridge = type("BridgeState", (), {"online": False, "enable_switches": False})()
        server = start_ui(bridge, 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        host, port = server.server_address
        try:
            conn = http.client.HTTPConnection(host, port, timeout=3)
            conn.request("GET", "/")
            response = conn.getresponse()
            result = response.read().decode()
            self.assertEqual(response.status, 200)
            self.assertIn("read-only pilot", result)
            self.assertNotIn("<form", result)
            self.assertNotIn('action="/setup"', result)
            conn.request("POST", "/setup", "token=synthetic-secret")
            response = conn.getresponse()
            response.read()
            self.assertEqual(response.status, 404)
            conn.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
