import json
import unittest

from pilot import (ALLOWLIST, command_to_action, discovery_messages,
                   removal_messages, state_message, validate_inventory,
                   switch_targets, PROTECTED_IDS)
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
        self.assertEqual(len(gone), 6)
        self.assertTrue(all(m.retain and m.payload == "" for m in gone))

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
                            switchable_app_id="test-ankerctl", mqtt_authenticated=True,
                            command_acl_confirmed=True)
            self.assertTrue(bridge.run_once())
            command = "umbrel/apps/test-ankerctl/command"
            self.assertFalse(bridge.handle_message(command, b"start", retained=True))
            self.assertFalse(bridge.handle_message(command, b"start", retained=False))
            self.assertEqual(umbrel.calls, [])
            # Explicit synthetic opt-in is the only route exercised in this test.
            bridge.enable_switches = True
            self.assertTrue(bridge.run_once())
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
                            enable_switches=True, switchable_app_id="test-ankerctl",
                            mqtt_authenticated=True, command_acl_confirmed=True)
            self.assertTrue(bridge.run_once())
            self.assertTrue(bridge.handle_message("umbrel/apps/test-ankerctl/command", b"start"))
            self.assertEqual(umbrel.calls, 1)

    def test_auto_switches_are_inventory_bound_and_exclude_critical_apps(self):
        apps = [
            {"id": "synthetic-alpha", "name": "Alpha", "state": "ready"},
            {"id": "synthetic-beta", "name": "Beta", "state": "stopped"},
            {"id": "home-assistant", "name": "HA", "state": "ready"},
            {"id": "mrrioes-native-app-bridge", "name": "Bridge", "state": "ready"},
        ]
        targets = switch_targets(apps, "all", protected=PROTECTED_IDS)
        self.assertEqual(targets, {"synthetic-alpha", "synthetic-beta"})
        msgs = discovery_messages(apps, enable_switches=True, allowlist=targets)
        switches = [m for m in msgs if "/switch/" in m.topic and m.payload]
        self.assertEqual(len(switches), 2)
        self.assertTrue(any('"state":"stopped"' in m.payload for m in
                            [state_message("synthetic-beta", {"appId":"synthetic-beta", "state":"stopped"})]))

    def test_auto_mode_does_nothing_on_start_and_rejects_retained_or_foreign_targets(self):
        class FakeUmbrel:
            calls=[]
            def list_apps(self):
                return [
                    {"id":"synthetic-alpha", "name":"Alpha", "state":"stopped"},
                    {"id":"synthetic-beta", "name":"Beta", "state":"ready"},
                    {"id":"tailscale", "name":"Tailscale", "state":"ready"},
                ]
            def status(self, app_id):
                return {"appId":app_id,"state":"stopped","activeOperation":None}
            def tool(self, name, args): self.calls.append((name,args))
        class FakeMQTT:
            def __init__(self): self.messages=[]
            def publish(self, topic, payload, retain=False, qos=1): self.messages.append((topic,payload,retain,qos))
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            u,m=FakeUmbrel(),FakeMQTT()
            b=Bridge(u,m,td+"/apps.json",auto_switches=True,mqtt_authenticated=True,
                     command_acl_confirmed=True)
            self.assertTrue(b.run_once())
            self.assertEqual(u.calls, [])
            self.assertEqual(b._switch_targets, {"synthetic-alpha","synthetic-beta"})
            topic="umbrel/apps/synthetic-alpha/command"
            self.assertFalse(b.handle_message(topic,b"start",retained=True))
            self.assertFalse(b.handle_message("umbrel/apps/foreign-app/command",b"start",retained=False))
            self.assertFalse(b.handle_message("umbrel/apps/tailscale/command",b"stop",retained=False))
            self.assertEqual(u.calls, [])

    def test_anonymous_or_unconfirmed_acl_never_exposes_switches(self):
        class U:
            def list_apps(self): return [dict(self_outer.apps[0])]
        class M:
            def publish(self,*a,**k): pass
        self_outer=self
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            b=Bridge(U(),M(),td+"/apps.json",auto_switches=True,
                     mqtt_authenticated=False,command_acl_confirmed=True)
            self.assertTrue(b.run_once())
            self.assertFalse(b._switch_targets)
            b2=Bridge(U(),M(),td+"/other.json",auto_switches=True,
                      mqtt_authenticated=True,command_acl_confirmed=False)
            self.assertTrue(b2.run_once())
            self.assertFalse(b2._switch_targets)

    def test_unprotected_opt_in_and_status_mode_rollback_remove_switch_config(self):
        class U:
            def list_apps(self):
                return [{"id":"synthetic-alpha","name":"Alpha","state":"stopped"}]
            def status(self, app_id): return {"appId":app_id,"state":"stopped"}
        class M:
            def __init__(self): self.messages=[]
            def publish(self,topic,payload,retain=False,qos=1): self.messages.append((topic,payload,retain,qos))
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            mqtt=M()
            bridge=Bridge(U(),mqtt,td+"/apps.json",auto_switches=True,
                          allow_unprotected_commands=True)
            self.assertTrue(bridge.run_once())
            switch="homeassistant/switch/umbrel_native_apps_synthetic-alpha/config"
            self.assertTrue(any(t==switch and p for t,p,_,_ in mqtt.messages))
            bridge.auto_switches=False
            bridge.allow_unprotected_commands=False
            self.assertTrue(bridge.run_once())
            self.assertEqual(mqtt.messages[-1],("umbrel/availability","online",True,1))
            self.assertTrue(any(t==switch and p=="" for t,p,_,_ in mqtt.messages))
            self.assertTrue(any(t=="homeassistant/sensor/umbrel_native_apps_synthetic-alpha/config" and p
                                for t,p,_,_ in mqtt.messages))

    def test_critical_opt_in_includes_bridge_without_faking_self_stop_or_start(self):
        bridge_id="mrrioes-native-app-bridge"
        class U:
            def __init__(self): self.calls=[]; self.stopping=False
            def list_apps(self): return [{"id":bridge_id,"name":"Bridge","state":"ready"}]
            def status(self, app_id):
                if self.stopping: raise TimeoutError("bridge process is stopping")
                return {"appId":app_id,"state":"ready","activeOperation":None}
            def tool(self,name,args): self.calls.append((name,args.copy())); self.stopping=True
        class M:
            def __init__(self): self.messages=[]
            def publish(self,topic,payload,retain=False,qos=1): self.messages.append((topic,payload,retain,qos))
        import tempfile, json
        with tempfile.TemporaryDirectory() as td:
            umbrel,mqtt=U(),M()
            bridge=Bridge(umbrel,mqtt,td+"/apps.json",auto_switches=True,
                          allow_protected=True,allow_unprotected_commands=True)
            self.assertTrue(bridge.run_once())
            self.assertIn(bridge_id,bridge._switch_targets)
            # A stop request is sent once, but the process cannot attest to its
            # own successful stop after the lifecycle call.
            self.assertFalse(bridge.handle_message(f"umbrel/apps/{bridge_id}/command",b"stop"))
            self.assertEqual(umbrel.calls,[("stop_app",{"appId":bridge_id})])
            states=[json.loads(p)["state"] for t,p,_,_ in mqtt.messages
                    if t==f"umbrel/apps/{bridge_id}/state" and p]
            self.assertTrue(states)
            self.assertNotIn("stopped",states)
            class StoppedU:
                calls=[]
                def list_apps(self): return [{"id":bridge_id,"name":"Bridge","state":"stopped"}]
                def status(self,app_id): return {"appId":app_id,"state":"stopped","activeOperation":None}
                def tool(self,name,args): self.calls.append((name,args.copy()))
            stopped=StoppedU(); mqtt2=M()
            bridge2=Bridge(stopped,mqtt2,td+"/apps-stopped.json",auto_switches=True,
                           allow_protected=True,allow_unprotected_commands=True)
            self.assertTrue(bridge2.run_once())
            self.assertFalse(bridge2.handle_message(f"umbrel/apps/{bridge_id}/command",b"start"))
            self.assertEqual(stopped.calls,[])

    def test_unwritable_legacy_volume_skips_removal_but_keeps_valid_state_online(self):
        class U:
            def list_apps(self):
                return [{"id":"synthetic-current","name":"Current","state":"stopped"}]
        class M:
            def __init__(self): self.messages=[]
            def publish(self,topic,payload,retain=False,qos=1): self.messages.append((topic,payload,retain,qos))
        import tempfile, pathlib
        with tempfile.TemporaryDirectory() as td:
            path=pathlib.Path(td)/"apps.json"
            path.write_text('["synthetic-current", "synthetic-removed"]')
            mqtt=M(); bridge=Bridge(U(),mqtt,path)
            bridge._manifest_writable=lambda: False
            bridge._write_manifest=lambda ids: (_ for _ in ()).throw(AssertionError("must not touch legacy volume"))
            self.assertTrue(bridge.run_once())
            self.assertTrue(bridge.online)
            self.assertIn(("umbrel/availability","online",True,1),mqtt.messages)
            self.assertFalse(any("synthetic-removed" in topic and payload==""
                                 for topic,payload,_,_ in mqtt.messages))


if __name__ == "__main__":
    unittest.main()
