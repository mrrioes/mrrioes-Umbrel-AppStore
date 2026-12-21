"""Small native Umbrel-app MQTT Discovery bridge.

Runtime I/O is behind two adapters. Tests use fakes; importing this module does
not connect to Umbrel or MQTT. MQTT commands are deliberately never retained.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from pilot import (ALLOWLIST, DEVICE_ID, PREFIX, availability_topic,
                   command_to_action, discovery_messages, removal_messages,
                   state_message, switch_targets, validate_inventory, PROTECTED_IDS)

APP_ID = "mrrioes-ankerctl"                # never broker-configurable
BRIDGE_APP_ID = "mrrioes-native-app-bridge"
POLL_SECONDS = 30
ACTION_TIMEOUT_SECONDS = 45


def mqtt_authentication_active(username, password, allow_anonymous):
    """Anonymous connections cannot satisfy the authenticated ACL gate."""
    return bool(username and password) and not allow_anonymous


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class UmbrelMCP:
    """Minimal stateless MCP client using only the previously verified tools."""
    def __init__(self, token: str, url: str, timeout: float = 8):
        parts = urlsplit(url)
        if (not token or parts.scheme not in {"http", "https"} or not parts.hostname or
                parts.username or parts.password or parts.path != "/mcp" or
                parts.query or parts.fragment):
            raise ValueError("valid Umbrel MCP URL and token are required")
        self._token, self._url, self._timeout, self._seq = token, url, timeout, 0
        self._request_lock = threading.Lock()
        self._opener = urllib.request.build_opener(NoRedirect)

    def _request(self, method, params=None):
        with self._request_lock:
            self._seq += 1
            body = {"jsonrpc": "2.0", "id": self._seq, "method": method}
            if params is not None:
                body["params"] = params
            req = urllib.request.Request(
                self._url, data=json.dumps(body).encode(), method="POST",
                headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                         "Authorization": "Bearer " + self._token},
            )
            with self._opener.open(req, timeout=self._timeout) as response:
                raw = response.read().decode("utf-8")
            for line in raw.splitlines():
                if line.startswith("data: "):
                    result = json.loads(line[6:])
                    if result.get("error"):
                        raise RuntimeError("Umbrel MCP returned a JSON-RPC error")
                    return result.get("result")
            try:
                result = json.loads(raw)
            except ValueError as exc:
                raise RuntimeError("Umbrel MCP returned an invalid response") from exc
            if result.get("error"):
                raise RuntimeError("Umbrel MCP returned a JSON-RPC error")
            return result.get("result")

    @staticmethod
    def _content_json(result):
        if not isinstance(result, dict) or result.get("isError"):
            raise RuntimeError("Umbrel MCP tool call failed")
        parts = result.get("content")
        if not isinstance(parts, list):
            raise RuntimeError("Umbrel MCP result shape is unknown")
        text = next((p.get("text") for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str)), None)
        if text is None:
            raise RuntimeError("Umbrel MCP result has no text payload")
        try:
            return json.loads(text)
        except ValueError as exc:
            raise RuntimeError("Umbrel MCP result payload is not JSON") from exc

    def tool(self, name, arguments=None):
        if name not in {"list_apps", "get_app_status", "start_app", "stop_app"}:
            raise ValueError("tool is not in the fixed native-app contract")
        return self._content_json(self._request("tools/call", {"name": name, "arguments": arguments or {}}))

    def list_apps(self):
        # Wrap returned content for the conservative validator.
        result = self._request("tools/call", {"name": "list_apps", "arguments": {}})
        return validate_inventory({"result": result})

    def status(self, app_id):
        if not isinstance(app_id, str) or not app_id or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in app_id):
            raise ValueError("invalid native app ID")
        result = self.tool("get_app_status", {"appId": app_id})
        if not isinstance(result, dict) or result.get("appId") != app_id or not isinstance(result.get("state"), str):
            raise RuntimeError("get_app_status response shape is unknown")
        return result


class Bridge:
    def __init__(self, umbrel, mqtt, manifest_path, poll_seconds=POLL_SECONDS,
                 action_timeout=ACTION_TIMEOUT_SECONDS, enable_switches=False,
                 switchable_app_id="", allowlist=ALLOWLIST,
                 auto_switches=False, protected_ids=(), allow_protected=False,
                 command_acl_confirmed=False, mqtt_authenticated=False,
                 allow_unprotected_commands=False,
                 clock=time.monotonic, sleep=time.sleep):
        self.umbrel, self.mqtt = umbrel, mqtt
        self.manifest_path = Path(manifest_path)
        self.poll_seconds, self.action_timeout = poll_seconds, action_timeout
        self.enable_switches = enable_switches
        self.switchable_app_id = switchable_app_id
        self.allowlist = frozenset(allowlist)
        self.auto_switches = auto_switches
        self.protected_ids = frozenset(protected_ids)
        self.allow_protected = allow_protected
        self.command_acl_confirmed = command_acl_confirmed
        self.mqtt_authenticated = mqtt_authenticated
        self.allow_unprotected_commands = allow_unprotected_commands
        self.clock, self.sleep = clock, sleep
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._apps = {}
        self._current_ids = frozenset()
        self._switch_targets = frozenset()
        self.online = False
        self._previous_ids = self._read_manifest()

    def _read_manifest(self):
        try:
            value = json.loads(self.manifest_path.read_text())
            if isinstance(value, list) and all(isinstance(i, str) for i in value):
                return set(value)
        except (OSError, ValueError):
            pass
        return set()

    def _write_manifest(self, ids):
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.manifest_path.with_suffix(self.manifest_path.suffix + ".tmp")
        temp.write_text(json.dumps(sorted(ids)) + "\n")
        os.chmod(temp, 0o600)
        temp.replace(self.manifest_path)

    def _manifest_writable(self):
        """Probe only this app's cache directory; never chown or migrate it."""
        probe = self.manifest_path.with_name(self.manifest_path.name + ".write-probe")
        try:
            self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
            probe.write_text("probe")
            probe.unlink()
            return True
        except OSError:
            try:
                probe.unlink(missing_ok=True)
            except OSError:
                pass
            return False

    def _publish(self, message):
        self.mqtt.publish(message.topic, message.payload, retain=message.retain, qos=message.qos)

    def _offline(self):
        self.online = False
        try:
            self.mqtt.publish(availability_topic(), "offline", retain=True, qos=1)
        except Exception:
            pass

    def refresh(self):
        """Reconcile only after non-empty, valid native inventory; publish real status."""
        try:
            apps = self.umbrel.list_apps()
            if not apps:
                raise RuntimeError("empty or invalid native app inventory")
            mode = "all" if self.auto_switches else ("allowlist" if self.enable_switches else "off")
            protected = (frozenset() if self.allow_protected else PROTECTED_IDS) | self.protected_ids
            candidates = self.allowlist | ({self.switchable_app_id} if self.switchable_app_id else set())
            eligible = switch_targets(apps, mode, allowlist=candidates, protected=protected)
            # Bridge authentication alone does not establish publisher ACLs.
            # Switches stay hidden until the broker command-topic ACL is confirmed.
            command_path_ready = (self.mqtt_authenticated and self.command_acl_confirmed) or self.allow_unprotected_commands
            exposed_ids = eligible if command_path_ready else frozenset()
            messages = discovery_messages(apps, enable_switches=bool(exposed_ids),
                                          allowlist=exposed_ids, protected=protected)
            for message in messages:
                self._publish(message)
            for app in apps:
                if app["id"] in exposed_ids:
                    status = self.umbrel.status(app["id"])
                    self._publish(state_message(app["id"], status))
                    self._apps[app["id"]] = status
                else:
                    # list_apps itself is the documented status source for non-switch sensors.
                    status = {"appId": app["id"], "state": app["state"], "progress": 0,
                              "activeOperation": None, "lastOperationFailure": None}
                    self._publish(state_message(app["id"], status))
            cache_writable = self._manifest_writable()
            if cache_writable:
                for message in removal_messages(self._previous_ids, apps, inventory_complete=True):
                    self._publish(message)
                try:
                    self._write_manifest([app["id"] for app in apps])
                except OSError:
                    cache_writable = False
            if cache_writable:
                self._previous_ids = {app["id"] for app in apps}
            self._current_ids = frozenset(self._previous_ids)
            self._switch_targets = exposed_ids
            self.mqtt.publish(availability_topic(), "online", retain=True, qos=1)
            self.online = True
            return True
        except Exception:
            self._offline()
            return False

    def handle_message(self, topic, payload, retained=False):
        """A retained/replayed command is ignored; status is read before acting."""
        if not self._switch_targets:
            return False
        target = topic.removeprefix(f"{PREFIX}/apps/").removesuffix("/command")
        if (topic != f"{PREFIX}/apps/{target}/command" or
                target not in self._switch_targets or target not in self._current_ids):
            return False
        try:
            protected = (frozenset() if self.allow_protected else PROTECTED_IDS) | self.protected_ids
            action = command_to_action(target, payload.decode("ascii"), retained,
                                       enable_switches=True, allowlist=self._switch_targets,
                                       protected=protected)
        except (UnicodeDecodeError, AttributeError):
            return False
        if action is None or not self._lock.acquire(blocking=False):
            return False
        try:
            before = self.umbrel.status(target)
            self._publish(state_message(target, before))
            current = before["state"]
            desired = "ready" if action == "start_app" else "stopped"
            expected = "stopped" if action == "start_app" else "ready"
            if current == desired:
                return True  # idempotent: already at requested state
            if current != expected or before.get("activeOperation") is not None:
                return False  # no command on unknown/transitional state
            if target == BRIDGE_APP_ID and action == "start_app":
                # A stopped Bridge cannot receive this message; do not claim a
                # self-start based on a stale or contradictory MCP status.
                return False
            # Exactly one lifecycle call. After an ambiguous response/timeout, only read.
            try:
                self.umbrel.tool(action, {"appId": target})
            except Exception:
                pass
            if target == BRIDGE_APP_ID and action == "stop_app":
                # Umbrel may terminate this process before a readback. Let the
                # MQTT LWT mark it unavailable; never publish a guessed stopped
                # state or success for a self-stop.
                return False
            deadline = self.clock() + self.action_timeout
            while self.clock() < deadline:
                try:
                    after = self.umbrel.status(target)
                    self._publish(state_message(target, after))
                    if after.get("state") == desired and after.get("activeOperation") is None:
                        return True
                except Exception:
                    self._offline()
                self.sleep(min(1, max(0, deadline - self.clock())))
            return False
        finally:
            self._lock.release()

    def run(self):
        self.mqtt.set_message_handler(self.handle_message)
        self.mqtt.connect()
        while not self._stop.is_set():
            self.run_once()
            self._stop.wait(self.poll_seconds)

    def run_once(self):
        """One complete executable service cycle, reusable by offline tests."""
        return self.refresh()

    def stop(self):
        self._stop.set()
        self._offline()
        self.mqtt.disconnect()


def main():
    from mqtt_adapter import PahoMQTT
    from web_ui import start_ui
    data_dir = Path(os.environ.get("APP_DATA_ROOT", "/data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    token = os.environ.get("UMBREL_MCP_TOKEN", "")
    umbrel_url = os.environ.get("UMBREL_MCP_URL", "")
    host = os.environ.get("MQTT_HOST", "")
    username = os.environ.get("MQTT_USERNAME", "")
    password = os.environ.get("MQTT_PASSWORD", "")
    enable_switches = os.environ.get("ENABLE_SWITCHES", "false").lower() == "true"
    auto_switches = os.environ.get("AUTO_SWITCHES", "false").lower() == "true"
    allow_protected = os.environ.get("ALLOW_PROTECTED_SWITCHES", "false").lower() == "true"
    acl_confirmed = os.environ.get("COMMAND_ACL_CONFIRMED", "false").lower() == "true"
    allow_unprotected = os.environ.get("ALLOW_UNPROTECTED_COMMANDS", "false").lower() == "true"
    allow_anonymous = os.environ.get("MQTT_ALLOW_ANONYMOUS", "false").lower() == "true"
    protected_ids = {item.strip() for item in os.environ.get("PROTECTED_APP_IDS", "").split(",") if item.strip()}
    switchable_app_id = os.environ.get("SWITCHABLE_APP_ID", "").strip()
    if enable_switches and switchable_app_id != APP_ID:
        raise RuntimeError("switch target must be explicitly set to the reviewed native app ID")
    mqtt_authenticated = mqtt_authentication_active(username, password, allow_anonymous)
    if bool(username) != bool(password):
        raise RuntimeError("MQTT username and password must be provided together")
    if (enable_switches or auto_switches) and not ((mqtt_authenticated and acl_confirmed) or allow_unprotected):
        # Status-only remains available; do not silently enable commands from
        # an authenticated bridge account without broker-side command ACL.
        enable_switches = auto_switches = False
    bridge = Bridge(None, None, os.environ.get("MANIFEST_PATH", str(data_dir / "apps.json")),
                    enable_switches=enable_switches, switchable_app_id=switchable_app_id,
                    auto_switches=auto_switches, protected_ids=protected_ids,
                    allow_protected=allow_protected, command_acl_confirmed=acl_confirmed,
                    mqtt_authenticated=mqtt_authenticated,
                    allow_unprotected_commands=allow_unprotected)
    start_ui(bridge, int(os.environ.get("WEB_PORT", "3000")))
    mqtt_configured = host and (allow_anonymous or mqtt_authenticated)
    if not (token and umbrel_url and mqtt_configured):
        # The authenticated Umbrel tile explains which app settings are missing.
        threading.Event().wait()
        return
    bridge.umbrel = UmbrelMCP(token, umbrel_url)
    mqtt = PahoMQTT(host, int(os.environ.get("MQTT_PORT", "1883")),
                    None if allow_anonymous else username,
                    None if allow_anonymous else password,
                    enable_switches=enable_switches or auto_switches,
                    switchable_app_id=switchable_app_id, auto_switches=auto_switches)
    bridge.mqtt = mqtt
    try:
        bridge.run()
    except KeyboardInterrupt:
        pass
    finally:
        bridge.stop()


if __name__ == "__main__":
    main()
