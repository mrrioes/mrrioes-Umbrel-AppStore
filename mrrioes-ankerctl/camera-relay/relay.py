"""Publish JPEG frames from the authenticated Ankerctl camera API to MQTT."""
import http.client
import json
import os
from pathlib import Path
import ssl
import time

import paho.mqtt.client as mqtt

CONFIG = Path("/bridge-config/mqtt-relay.json")
STATUS = Path("/status/mqtt-relay-status.json")
LIMIT = 4 * 1024 * 1024
INTERVAL = 30


def frame(api_key, host="server", port=4470):
    # Fixed destination and header authentication. Never follows redirects.
    with_connection = http.client.HTTPConnection(host, port, timeout=10)
    deadline = time.monotonic() + 15
    try:
        with_connection.request("GET", "/api/camera/frame",
                                headers={"X-Api-Key": api_key, "Accept": "image/jpeg"})
        response = with_connection.getresponse()
        if response.status != 200 or response.headers.get_content_type() != "image/jpeg":
            raise ValueError("Camera response rejected")
        chunks = bytearray()
        while len(chunks) <= LIMIT:
            if time.monotonic() >= deadline:
                raise TimeoutError("Camera read deadline")
            chunk = response.read1(min(65536, LIMIT + 1 - len(chunks)))
            if not chunk:
                break
            chunks.extend(chunk)
        if (len(chunks) > LIMIT or not chunks.startswith(b"\xff\xd8")
                or not chunks.endswith(b"\xff\xd9")):
            raise ValueError("Invalid JPEG")
        return bytes(chunks)
    finally:
        with_connection.close()


def publish(config, payload):
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, reconnect_on_failure=False)
    client.connect_timeout = 8
    client.tls_set_context(ssl.create_default_context())
    client.username_pw_set(config["username"], config["password"])
    client.connect(config["broker"], config.get("port", 8883), keepalive=20)
    client.loop_start()
    try:
        result = client.publish(config["topic"], payload, qos=1, retain=False)
        result.wait_for_publish(timeout=10)
        if not result.is_published():
            raise TimeoutError("MQTT acknowledgement timeout")
    finally:
        client.disconnect()
        client.loop_stop()


def status(state):
    temp = STATUS.with_suffix(".tmp")
    with temp.open("w") as file:
        json.dump({"state": state, "timestamp": int(time.time())}, file)
    temp.replace(STATUS)


def tick():
    if not CONFIG.is_file():
        return "idle"
    with CONFIG.open("rb") as file:
        raw = file.read(8193)
    if len(raw) > 8192:
        raise ValueError("Config too large")
    config = json.loads(raw)
    for key in ("broker", "topic", "username", "password"):
        if not isinstance(config[key], str) or not config[key].strip():
            raise ValueError("Incomplete configuration")
    if any(char in config["topic"] for char in ("+", "#", "\0")):
        raise ValueError("Invalid topic")
    publish(config, frame(os.environ["ANKERCTL_API_KEY"]))
    return "published"


if __name__ == "__main__":
    os.umask(0o077)
    while True:
        try:
            state = tick()
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, http.client.HTTPException):
            # Publish only a generic state. Exception strings may contain credentials or addresses.
            state = "error"
        status(state)
        time.sleep(INTERVAL)
