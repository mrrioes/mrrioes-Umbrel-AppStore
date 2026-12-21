"""Paho MQTT v2 adapter. MQTT 5 Retain-As-Published exposes retained commands."""
import os
import ssl
import threading

import paho.mqtt.client as mqtt

from pilot import availability_topic, command_topic


class PahoMQTT:
    def __init__(self, host, port=1883, username=None, password=None, tls=False,
                 client_id="umbrel-native-app-bridge", enable_switches=False,
                 switchable_app_id="", auto_switches=False):
        self.host, self.port = host, port
        self._handler = None
        self._connected = threading.Event()
        self._connect_error = None
        self.enable_switches = enable_switches
        self.switchable_app_id = switchable_app_id
        self.auto_switches = auto_switches
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id,
                                  protocol=mqtt.MQTTv5)
        if username:
            self.client.username_pw_set(username, password)
        if tls:
            self.client.tls_set(cert_reqs=ssl.CERT_REQUIRED)
        self.client.will_set(availability_topic(), "offline", qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    @classmethod
    def from_environment(cls, host, credentials=None):
        credentials = credentials or {}
        return cls(host, int(os.environ.get("MQTT_PORT", "1883")),
                   credentials.get("username") or None,
                   credentials.get("password") or None,
                   os.environ.get("MQTT_TLS", "false").lower() == "true")

    def set_message_handler(self, handler):
        self._handler = handler

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            # Preserve the publisher's RETAIN bit even for live subscribers;
            # MQTT 3.x clears it for those deliveries, which would be unsafe.
            if self.enable_switches:
                options = mqtt.SubscribeOptions(qos=1, retainAsPublished=True, retainHandling=0)
                topic = "umbrel/apps/+/command" if self.auto_switches else command_topic(self.switchable_app_id)
                client.subscribe(topic, options=options)
            self._connected.set()
        else:
            self._connect_error = "broker rejected connection"
            self._connected.set()

    def _on_message(self, client, userdata, msg):
        if self._handler:
            # Keep the Paho network loop free while MCP status checks/lifecycle
            # calls run. Bridge itself serializes actions and rejects overlaps.
            threading.Thread(target=self._handler,
                             args=(msg.topic, msg.payload, bool(msg.retain)),
                             daemon=True, name="umbrel-command").start()

    def connect(self):
        # Clean Start plus MQTT 5's default zero Session Expiry prevents queued
        # commands from being replayed into a new bridge process.
        self.client.connect(self.host, self.port, keepalive=30, clean_start=True)
        self.client.loop_start()
        if not self._connected.wait(10):
            raise TimeoutError("MQTT connection timed out")
        if self._connect_error:
            raise ConnectionError(self._connect_error)

    def publish(self, topic, payload, retain=False, qos=1):
        info = self.client.publish(topic, payload, qos=qos, retain=retain)
        info.wait_for_publish(timeout=5)
        if not info.is_published():
            raise TimeoutError("MQTT publish was not acknowledged")

    def disconnect(self):
        self.client.loop_stop()
        self.client.disconnect()

