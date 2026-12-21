"""Optional real-Paho integration test for an isolated local MQTT 5 broker.

Set PILOT_TEST_MQTT_HOST and optionally PILOT_TEST_MQTT_PORT. It never calls
Umbrel or external services; the broker must be disposable and private.
"""
import json
import os
import queue
import tempfile
import threading
import time
import unittest
import socket
from unittest.mock import Mock

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None

from bridge import Bridge
from mqtt_adapter import PahoMQTT


class FakeUmbrel:
    app_id = "test-ankerctl"
    def __init__(self):
        self.state = "ready"
        self.calls = []
        self.fail_inventory = False

    def list_apps(self):
        if self.fail_inventory:
            if self.fail_inventory == "auth":
                raise PermissionError("simulated MCP authentication failure")
            raise TimeoutError("simulated MCP timeout")
        return [
            {"id": self.app_id, "name": "Synthetic Ankerctl", "state": self.state},
            {"id": "test-home-assistant", "name": "Synthetic HA", "state": "ready"},
        ]

    def status(self, app_id):
        return {"appId": app_id, "state": self.state, "progress": 0,
                "activeOperation": None, "lastOperationFailure": None}

    def tool(self, name, arguments):
        self.calls.append((name, dict(arguments)))
        self.state = "ready" if name == "start_app" else "stopped"
        return {"ok": True}


@unittest.skipUnless(mqtt and os.environ.get("PILOT_TEST_MQTT_HOST")
                     and os.environ.get("PILOT_TEST_MQTT_AUTH_HOST"),
                     "requires disposable anonymous and authenticated MQTT brokers")
class PahoAdapterIntegration(unittest.TestCase):
    def setUp(self):
        self.host = os.environ.get("PILOT_TEST_MQTT_AUTH_IP", os.environ["PILOT_TEST_MQTT_AUTH_HOST"])
        self.anonymous_host = os.environ.get("PILOT_TEST_MQTT_IP", os.environ["PILOT_TEST_MQTT_HOST"])
        self.port = int(os.environ.get("PILOT_TEST_MQTT_PORT", "1883"))
        self.events = queue.Queue()
        self.connected = threading.Event()
        self.subscribed = threading.Event()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5,
                                  client_id="umbrel-bridge-test-observer")
        self.client.username_pw_set("bridge-test", "synthetic-test-password")
        self.client.on_connect = lambda c, u, f, rc, p: (self.connected.set() if rc == 0 else None)
        self.client.on_message = lambda c, u, msg: self.events.put((msg.topic, msg.payload, msg.retain))
        self.client.on_subscribe = lambda c, u, mid, reasons, p: self.subscribed.set()
        self.client.connect(self.host, self.port, keepalive=20, clean_start=True)
        self.client.loop_start()
        self.assertTrue(self.connected.wait(5), "observer did not connect to local broker")
        options = mqtt.SubscribeOptions(qos=1, retainAsPublished=True, retainHandling=0)
        self.client.subscribe([("homeassistant/#", options), ("umbrel/#", options)])
        self.assertTrue(self.subscribed.wait(5), "observer subscriptions not acknowledged")

    def tearDown(self):
        self.client.disconnect()
        self.client.loop_stop()

    def wait_events(self, predicate, timeout=5):
        found = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                item = self.events.get(timeout=max(0.01, deadline - time.monotonic()))
            except queue.Empty:
                break
            found.append(item)
            if predicate(item):
                return found
        self.fail("expected MQTT event was not observed")

    def publish(self, topic, payload, retain=False):
        info = self.client.publish(topic, payload, qos=1, retain=retain)
        info.wait_for_publish(3)
        self.assertTrue(info.is_published())

    def test_discovery_commands_offline_and_safe_removal(self):
        fake = FakeUmbrel()
        command = "umbrel/apps/test-ankerctl/command"
        removed = "homeassistant/sensor/umbrel_native_apps_test-ghost-app/config"
        # Seed a stale retained discovery config and its ID-only prior manifest.
        self.publish(removed, '{"old":true}', retain=True)
        with tempfile.TemporaryDirectory() as td:
            manifest = os.path.join(td, "apps.json")
            with open(manifest, "w") as f:
                json.dump(["test-ankerctl", "test-ghost-app"], f)
            adapter = PahoMQTT(self.host, self.port, "bridge-test", "synthetic-test-password")
            bridge = Bridge(fake, adapter, manifest, action_timeout=2, poll_seconds=1,
                            switchable_app_id="test-ankerctl")
            adapter.set_message_handler(bridge.handle_message)
            adapter.connect()
            self.assertTrue(bridge.run_once())
            events = self.wait_events(lambda e: e[0] == removed and e[1] == b"")
            self.assertTrue(any(topic == "homeassistant/sensor/umbrel_native_apps_test-ankerctl/config"
                                and json.loads(payload).get("state_topic") == "umbrel/apps/test-ankerctl/state"
                                for topic, payload, _ in events if payload))
            self.assertFalse(any(topic == "homeassistant/switch/umbrel_native_apps_test-ankerctl/config" and payload
                                 for topic, payload, _ in events))
            self.assertTrue(any(topic == "umbrel/apps/test-ankerctl/state" and
                                json.loads(payload)["state"] == "ready" for topic, payload, _ in events))
            self.assertEqual(fake.calls, [])  # cold start publishes no lifecycle command
            self.assertTrue(any(topic == removed and payload == b"" and retain for topic, payload, retain in events))

            # Startup defaults to no command subscription, including retained and live commands.
            self.publish(command, "stop", retain=True)
            self.publish(command, "stop", retain=False)
            time.sleep(0.2)
            self.assertEqual(fake.calls, [])

            # Explicit synthetic-only opt-in tests MQTT 5 Retain-As-Published.
            bridge.enable_switches = True
            adapter.enable_switches = True
            adapter.switchable_app_id = "test-ankerctl"
            options = mqtt.SubscribeOptions(qos=1, retainAsPublished=True, retainHandling=0)
            adapter.client.subscribe(command, options=options)
            time.sleep(0.1)
            self.publish(command, "stop", retain=True)
            time.sleep(0.2)
            self.assertEqual(fake.calls, [])
            self.publish(command, "stop", retain=False)
            self.wait_events(lambda e: e[0] == "umbrel/apps/test-ankerctl/state" and
                             json.loads(e[1])["state"] == "stopped")
            self.assertEqual([call[0] for call in fake.calls], ["stop_app"])

            # Failed/timeout inventory goes offline and cannot delete known entities.
            protected = "homeassistant/sensor/umbrel_native_apps_kept-app/config"
            self.publish(protected, '{"keep":true}', retain=True)
            with open(manifest, "w") as f:
                json.dump(["test-ankerctl", "test-kept-app"], f)
            for failure in ("auth", True):
                failing = FakeUmbrel()
                failing.fail_inventory = failure
                offline_bridge = Bridge(failing, adapter, manifest)
                self.assertFalse(offline_bridge.run_once())
                self.wait_events(lambda e: e[0] == "umbrel/availability" and e[1] == b"offline")
                # A fresh subscription must still receive the retained config.
                options = mqtt.SubscribeOptions(qos=1, retainAsPublished=True, retainHandling=0)
                self.client.subscribe(protected, options=options)
                kept = self.wait_events(lambda e: e[0] == protected)
                self.assertTrue(any(topic == protected and payload == b"{\"keep\":true}" and retain
                                    for topic, payload, retain in kept), repr(kept))
            bridge.stop()

    def test_anonymous_connection_sends_no_mqtt_auth(self):
        adapter = PahoMQTT(self.anonymous_host, self.port, allow_anonymous=True)
        auth_spy = Mock(wraps=adapter.client.username_pw_set)
        adapter.client.username_pw_set = auth_spy
        adapter.connect()
        try:
            self.assertTrue(adapter.allow_anonymous)
            auth_spy.assert_not_called()
            adapter.publish("umbrel/test-anonymous-auth", "connected", retain=False)
        finally:
            adapter.disconnect()

    def test_authenticated_connection_uses_supplied_credentials(self):
        adapter = PahoMQTT(self.host, self.port, "bridge-test", "synthetic-test-password")
        self.assertEqual(adapter.client._username, b"bridge-test")
        self.assertEqual(adapter.client._password, b"synthetic-test-password")
        adapter.connect()
        try:
            adapter.publish("umbrel/test-authenticated-auth", "connected", retain=False)
        finally:
            adapter.disconnect()




if __name__ == "__main__":
    unittest.main()
