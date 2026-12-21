import json
import unittest

from pilot import (ALLOWLIST, command_to_action, discovery_messages,
                   availability_topic, removal_messages, state_message,
                   validate_inventory)
from bridge import Bridge


def envelope(items):
    return {"result": {"content": [{"text": json.dumps(items)}]}}


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.apps = [
            {"id": "test-ankerctl", "name": "Synthetic Ankerctl", "state": "ready"},
            {"id": "test-home-assistant", "name": "Synthetic HA", "state": "ready"},
            {"id": "test-new-app_2", "name": "Synthetic new app", "state": "stopped"},
        ]

    def test_inventory_validation_and_empty_guard(self):
        self.assertEqual(validate_inventory(envelope(self.apps)), self.apps)
        self.assertIsNone(validate_inventory(envelope([])))
        self.assertIsNone(validate_inventory({"isError": True, **envelope(self.apps)}))
        self.assertIsNone(validate_inventory({"partial": True, **envelope(self.apps)}))
        self.assertIsNone(validate_inventory(envelope(self.apps + [{"id": "bad id"}])))

    def test_default_is_read_only_and_explicit_allowlist_is_synthetic(self):
        messages = discovery_messages(self.apps)
        switches = [json.loads(m.payload) for m in messages if "/switch/" in m.topic and m.payload]
        sensors = [json.loads(m.payload) for m in messages if "/sensor/" in m.topic and m.payload]
        self.assertEqual(switches, [])
        self.assertEqual(len(sensors), 3)
        self.assertTrue(all(m.retain for m in messages))
        messages = discovery_messages(self.apps, enable_switches=True,
                                      allowlist={"test-ankerctl"})
        switches = [json.loads(m.payload) for m in messages if "/switch/" in m.topic and m.payload]
        self.assertEqual([s["unique_id"] for s in switches], ["umbrel_native_apps_test-ankerctl"])

    def test_command_requires_explicit_synthetic_allowlist_and_live_nonretained(self):
        app = "test-ankerctl"
        self.assertIsNone(command_to_action(app, "start", False))
        self.assertEqual(command_to_action(app, "start", False, True, {app}), "start_app")
        self.assertEqual(command_to_action(app, "stop", False, True, {app}), "stop_app")
        self.assertIsNone(command_to_action(app, "start", True, True, {app}))
        self.assertIsNone(command_to_action("test-home-assistant", "stop", False, True, {app}))
        self.assertIsNone(command_to_action("test-new-app_2", "start", False, True, {app}))
        self.assertIsNone(command_to_action(app, "restart", False, True, {app}))
        self.assertIsNone(command_to_action("test-mqtt", "stop", False, True,
                                            {"test-mqtt"}, {"test-mqtt"}))

    def test_state_requires_matching_synthetic_status_id(self):
        msg = state_message("test-ankerctl", {"appId": "test-ankerctl", "state": "ready"})
        self.assertTrue(msg.retain)
        self.assertEqual(json.loads(msg.payload)["state"], "ready")
        with self.assertRaises(ValueError):
            state_message("test-ankerctl", {"appId": "other", "state": "ready"})

    def test_removed_apps_only_after_nonempty_complete_inventory(self):
        current = self.apps[:1]
        old = [a["id"] for a in self.apps]
        self.assertEqual(removal_messages(old, [], True), [])
        self.assertEqual(removal_messages(old, current, False), [])
        gone = removal_messages(old, current, True)
        self.assertEqual(len(gone), 4)
        self.assertTrue(all(m.retain and m.payload == "" for m in gone))

    def test_unwritable_manifest_keeps_live_state_online_and_skips_removals(self):
        class CacheDeniedBridge(Bridge):
            def _manifest_writable(self):
                raise PermissionError("synthetic root-owned volume")

        class FakeUmbrel:
            def list_apps(self):
                return [{"id": "test-current-app", "name": "Synthetic current", "state": "ready"}]

        class FakeMQTT:
            def __init__(self): self.messages = []
            def publish(self, topic, payload, retain=False, qos=1):
                self.messages.append((topic, payload, retain, qos))

        mqtt = FakeMQTT()
        bridge = CacheDeniedBridge(FakeUmbrel(), mqtt, "/synthetic-root-owned/apps.json")
        bridge._previous_ids = {"test-old-app"}
        with self.assertLogs("bridge", level="WARNING") as captured:
            self.assertTrue(bridge.run_once())

        self.assertTrue(bridge.online)
        self.assertTrue(any(t == "umbrel/apps/test-current-app/state" for t, _, _, _ in mqtt.messages))
        self.assertEqual([p for t, p, _, _ in mqtt.messages if t == availability_topic()], ["online"])
        self.assertFalse(any("test-old-app" in t and p == "" for t, p, _, _ in mqtt.messages))
        self.assertTrue(any("PermissionError" in line and "skipping removals" in line
                            for line in captured.output))

    def test_executable_bridge_entrypoint_with_fake_transports(self):
        class FakeUmbrel:
            def __init__(self):
                self.apps = [dict(self_outer.apps[0])]
                self.state = "stopped"
                self.calls = []

            def list_apps(self):
                return self.apps

            def status(self, app_id):
                return {"appId": app_id, "state": self.state, "activeOperation": None,
                        "progress": 0, "lastOperationFailure": None}

            def tool(self, name, args):
                self.calls.append((name, args.copy()))
                self.state = "ready" if name == "start_app" else "stopped"

        class FakeMQTT:
            def __init__(self): self.messages = []; self.handler = None
            def publish(self, topic, payload, retain=False, qos=1):
                self.messages.append((topic, payload, retain, qos))
            def set_message_handler(self, handler): self.handler = handler
            def connect(self): pass
            def disconnect(self): pass

        self_outer = self
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            umbrel, mqtt = FakeUmbrel(), FakeMQTT()
            bridge = Bridge(umbrel, mqtt, td + "/apps.json", action_timeout=0,
                            switchable_app_id="test-ankerctl")
            self.assertTrue(bridge.run_once())
            command = "umbrel/apps/test-ankerctl/command"
            self.assertFalse(bridge.handle_message(command, b"start", retained=True))
            self.assertFalse(bridge.handle_message(command, b"start", retained=False))
            self.assertEqual(umbrel.calls, [])
            # Explicit synthetic opt-in is the only route exercised in this test.
            bridge.enable_switches = True
            # Immediate state transition is observable from MCP, never optimistically published.
            bridge.action_timeout = 1
            self.assertTrue(bridge.handle_message(command, b"start", retained=False))
            self.assertEqual([c[0] for c in umbrel.calls], ["start_app"])
            state_payloads = [json.loads(payload) for topic, payload, _, _ in mqtt.messages
                              if topic == "umbrel/apps/test-ankerctl/state"]
            self.assertTrue(all(p["state"] in {"stopped", "ready"} for p in state_payloads))
            self.assertEqual(state_payloads[-1]["state"], "ready")
            self.assertTrue(bridge.handle_message(command, b"start", retained=False))
            self.assertEqual(len(umbrel.calls), 1)  # known-state idempotence

    def test_ambiguous_lifecycle_result_is_read_back_without_retry(self):
        class AmbiguousUmbrel:
            state = "stopped"
            calls = 0
            def list_apps(self): return [dict(self_outer.apps[0])]
            def status(self, app_id):
                return {"appId": app_id, "state": self.state, "activeOperation": None}
            def tool(self, name, args):
                self.calls += 1
                self.state = "ready"  # action applied but response was lost
                raise TimeoutError("simulated lost response")
        class FakeMQTT:
            def publish(self, *args, **kwargs): pass
        self_outer = self
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            umbrel = AmbiguousUmbrel()
            bridge = Bridge(umbrel, FakeMQTT(), td + "/apps.json", action_timeout=1,
                            enable_switches=True, switchable_app_id="test-ankerctl")
            self.assertTrue(bridge.handle_message("umbrel/apps/test-ankerctl/command", b"start"))
            self.assertEqual(umbrel.calls, 1)


if __name__ == "__main__":
    unittest.main()
