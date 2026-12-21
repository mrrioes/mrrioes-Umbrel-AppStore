"""Paho MQTT v2 adapter. MQTT 5 Retain-As-Published exposes retained commands."""
import os
import ssl
import threading

import paho.mqtt.client as mqtt

from pilot import availability_topic, command_topic


def parse_mqtt_allow_anonymous(value):
    value = str(value).strip().lower()
    if value == "true":
        return True
    if value == "false":
        return False
    raise ValueError("MQTT_ALLOW_ANONYMOUS must be explicitly 'true' or 'false'")


def resolve_mqtt_credentials(allow_anonymous, username=None, password=None):
    username = username if username and username.strip() else None
    password = password if password and password.strip() else None
    if allow_anonymous:
        if username is not None or password is not None:
            raise ValueError("anonymous MQTT mode requires both credential fields to be empty")
        return None, None
    if username is None and password is None:
        raise ValueError("authenticated MQTT mode requires both credentials; set MQTT_ALLOW_ANONYMOUS=true only for an anonymous broker")
    if username is None or password is None:
        raise ValueError("MQTT_USERNAME and MQTT_PASSWORD must be supplied together")
    return username, password


def validate_mqtt_configuration(allow_anonymous, username=None, password=None,
                                enable_switches=False, switchable_app_id=""):
    if allow_anonymous and (enable_switches or switchable_app_id.strip()):
        raise ValueError("anonymous MQTT is status-only and cannot have switches or a target ID")
    return resolve_mqtt_credentials(allow_anonymous, username, password)


class PahoMQTT:
    def __init__(self, host, port=1883, username=None, password=None, tls=False,
                 allow_anonymous=False,
                 client_id="umbrel-native-app-bridge", enable_switches=False,
                 switchable_app_id=""):
        username, password = validate_mqtt_configuration(
            allow_anonymous, username, password, enable_switches, switchable_app_id
        )
        self.allow_anonymous = allow_anonymous
        self.host, self.port = host, port
        self._handler = None
        self._connected = threading.Event()
        self._connect_error = None
        self.enable_switches = enable_switches
        self.switchable_app_id = switchable_app_id
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id,
                                  protocol=mqtt.MQTTv5)
        if not allow_anonymous:
            self.client.username_pw_set(username, password)
        if tls:
            self.client.tls_set(cert_reqs=ssl.CERT_REQUIRED)
        self.client.will_set(availability_topic(), "offline", qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    @classmethod
    def from_environment(cls, host, credentials=None):
        credentials = credentials or {}
        allow_anonymous = parse_mqtt_allow_anonymous(
            os.environ.get("MQTT_ALLOW_ANONYMOUS", "false")
        )
        return cls(host, int(os.environ.get("MQTT_PORT", "1883")),
                   credentials.get("username") or None,
                   credentials.get("password") or None,
                   os.environ.get("MQTT_TLS", "false").lower() == "true",
                   allow_anonymous=allow_anonymous)

    def set_message_handler(self, handler):
        self._handler = handler

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            # Preserve the publisher's RETAIN bit even for live subscribers;
            # MQTT 3.x clears it for those deliveries, which would be unsafe.
            if self.enable_switches:
                options = mqtt.SubscribeOptions(qos=1, retainAsPublished=True, retainHandling=0)
                client.subscribe(command_topic(self.switchable_app_id), options=options)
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

