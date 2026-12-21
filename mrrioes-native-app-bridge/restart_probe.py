"""Internal-network cold-start/reconnect probe with only synthetic app IDs."""
import os
import queue
import threading
import time

import paho.mqtt.client as mqtt

from bridge import Bridge
from mqtt_adapter import PahoMQTT


class FakeUmbrel:
    def __init__(self):
        self.calls = []

    def list_apps(self):
        return [{"id": "test-ankerctl", "name": "Synthetic Ankerctl", "state": "stopped"}]

    def status(self, app_id):
        return {"appId": app_id, "state": "stopped", "activeOperation": None}

    def tool(self, name, args):
        self.calls.append((name, args))
        print("UNEXPECTED_ACTION", flush=True)


host = os.environ["PILOT_TEST_MQTT_HOST"]
port = int(os.environ.get("PILOT_TEST_MQTT_PORT", "1883"))
umbrel = FakeUmbrel()
adapter = PahoMQTT(host, port, allow_anonymous=True, enable_switches=False)
publisher = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5,
                        client_id="synthetic-restart-probe-publisher")
publisher.connect(host, port, keepalive=20, clean_start=True)
publisher.loop_start()
reconnections = queue.Queue()
original_on_connect = adapter.client.on_connect


def connected(client, userdata, flags, reason_code, properties):
    original_on_connect(client, userdata, flags, reason_code, properties)
    reconnections.put(reason_code)


adapter.client.on_connect = connected
bridge = Bridge(umbrel, adapter, "/tmp/restart-probe-apps.json")
adapter.set_message_handler(bridge.handle_message)
adapter.connect()
assert reconnections.get(timeout=2) == 0
assert bridge.run_once()
assert not umbrel.calls


def publish_probe_commands(action):
    deadline = time.monotonic() + 15
    while not publisher.is_connected() and time.monotonic() < deadline:
        time.sleep(0.1)
    if not publisher.is_connected():
        raise RuntimeError("Synthetic publisher did not reconnect within 15 seconds")
    for retained in (True, False):
        info = publisher.publish("umbrel/apps/test-ankerctl/command", action,
                                 qos=1, retain=retained)
        info.wait_for_publish(3)
        if not info.is_published():
            raise RuntimeError("Synthetic command publish did not complete")


publish_probe_commands("stop")
print("PROBE_READY", flush=True)

# Stay running so the orchestrating test can restart the disposable broker and
# then this container. No real Umbrel, broker credentials, host port or app ID.
while True:
    try:
        reason = reconnections.get(timeout=1)
    except queue.Empty:
        continue
    if reason == 0:
        assert not umbrel.calls
        publish_probe_commands("start")
        time.sleep(0.2)
        assert not umbrel.calls
        print("RECONNECTED_NO_ACTION", flush=True)
        break

time.sleep(300)
