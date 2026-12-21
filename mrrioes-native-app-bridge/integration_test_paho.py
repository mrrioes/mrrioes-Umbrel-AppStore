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

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None

from bridge import Bridge
from mqtt_adapter import PahoMQTT


class FakeUmbrel:
    app_id = "test-ankerctl"
    def __init__(self):
        self.states = {self.app_id: "ready", "test-home-assistant": "ready"}
        self.calls = []
        self.fail_inventory = False

    def list_apps(self):
        if self.fail_inventory:
            if self.fail_inventory == "auth":
                raise PermissionError("simulated MCP authentication failure")
            raise TimeoutError("simulated MCP timeout")
        return [
            {"id": self.app_id, "name": "Synthetic Ankerctl", "state": self.states[self.app_id]},
            {"id": "test-home-assistant", "name": "Synthetic HA", "state": self.states["test-home-assistant"]},
        ]

    def status(self, app_id):
        return {"appId": app_id, "state": self.states[app_id], "progress": 0,
                "activeOperation": None, "lastOperationFailure": None}

    def tool(self, name, arguments):
        self.calls.append((name, dict(arguments)))
        self.states[arguments["appId"]] = "ready" if name == "start_app" else "stopped"
        return {"ok": True}


@unittest.skipUnless(mqtt and os.environ.get("PILOT_TEST_MQTT_HOST"), "requires disposable local MQTT broker")
class PahoAdapterIntegration(unittest.TestCase):
    def setUp(self):
        self.host = os.environ["PILOT_TEST_MQTT_HOST"]
        self.port = int(os.environ.get("PILOT_TEST_MQTT_PORT", "1883"))
        self.events = queue.Queue()
        self.connected = threading.Event()
        self.subscribed = threading.Event()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5,
                                  client_id="umbrel-bridge-test-observer")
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
        switch_config = "homeassistant/switch/umbrel_native_apps_test-ankerctl/config"
        # Seed a stale retained discovery config and its ID-only prior manifest.
        self.publish(switch_config, "", retain=True)
        self.publish(removed, '{"old":true}', retain=True)
        while not self.events.empty():
            try:
                self.events.get_nowait()
            except queue.Empty:
                break
        with tempfile.TemporaryDirectory() as td:
            manifest = os.path.join(td, "apps.json")
            with open(manifest, "w") as f:
                json.dump(["test-ankerctl", "test-ghost-app"], f)
            adapter = PahoMQTT(self.host, self.port)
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

            # The isolated broker permits anonymous clients, so even an app
            # configured with switch intent must remain status-only.
            bridge.enable_switches = True
            bridge.mqtt_authenticated = False
            bridge.command_acl_confirmed = True
            bridge.run_once()
            self.assertFalse(bridge._switch_targets)
            adapter.enable_switches = True
            adapter.client.subscribe(command, options=mqtt.SubscribeOptions(
                qos=1, retainAsPublished=True, retainHandling=0))
            time.sleep(0.1)
            self.publish(command, "stop", retain=True)
            self.publish(command, "stop", retain=False)
            time.sleep(0.2)
            self.assertEqual(fake.calls, [])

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

    def test_private_unprotected_opt_in_start_stop_and_removal(self):
        fake = FakeUmbrel()
        fake.states[fake.app_id] = "stopped"
        ghost_topic = "homeassistant/sensor/umbrel_native_apps_test-ghost-app/config"
        self.publish(ghost_topic, '{"old":true}', retain=True)
        command = "umbrel/apps/test-ankerctl/command"
        with tempfile.TemporaryDirectory() as td:
            manifest = os.path.join(td, "apps.json")
            with open(manifest, "w") as f:
                json.dump([fake.app_id, "test-home-assistant", "test-ghost-app"], f)
            adapter = PahoMQTT(self.host, self.port, enable_switches=True, auto_switches=True)
            bridge = Bridge(fake, adapter, manifest, auto_switches=True,
                            allow_unprotected_commands=True, mqtt_authenticated=False,
                            command_acl_confirmed=False, action_timeout=2)
            adapter.set_message_handler(bridge.handle_message)
            adapter.connect()
            self.assertTrue(bridge.run_once())
            switch_configs = self.wait_events(
                lambda e: e[0] == "homeassistant/switch/umbrel_native_apps_test-ankerctl/config" and e[1])
            self.assertTrue(any(topic.endswith("test-ankerctl/config") and payload
                                for topic,payload,_ in switch_configs))
            self.assertEqual(bridge._switch_targets, {"test-ankerctl", "test-home-assistant"})
            self.assertTrue(any(topic == ghost_topic and payload == b"" and retained
                                for topic,payload,retained in self.wait_events(
                                    lambda e: e[0] == ghost_topic and e[1] == b"")))

            self.publish(command, "start", retain=True)
            time.sleep(0.2)
            self.assertEqual(fake.calls, [])
            for payload in ("restart", "invalid"):
                self.publish(command, payload, retain=False)
                time.sleep(0.1)
            self.publish("umbrel/apps/not-in-inventory/command", "stop", retain=False)
            time.sleep(0.1)
            self.assertEqual(fake.calls, [])

            self.publish(command, "start", retain=False)
            self.wait_events(lambda e: e[0] == "umbrel/apps/test-ankerctl/state" and
                             json.loads(e[1])["state"] == "ready")
            self.assertEqual([name for name,_ in fake.calls], ["start_app"])
            self.publish(command, "stop", retain=False)
            self.wait_events(lambda e: e[0] == "umbrel/apps/test-ankerctl/state" and
                             json.loads(e[1])["state"] == "stopped")
            self.assertEqual([name for name,_ in fake.calls], ["start_app", "stop_app"])
            bridge.stop()


if __name__ == "__main__":
    unittest.main()
