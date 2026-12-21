"""Offline-safe policy and MQTT message planner for native Umbrel apps.

No networking or MQTT client is used here. Runtime adapters must verify MCP
success and MQTT retain flags before applying these plans.
"""
from dataclasses import dataclass
import json
import re

PREFIX = "umbrel"
DISCOVERY_PREFIX = "homeassistant"
DEVICE_ID = "umbrel_native_apps"
ALLOWLIST = frozenset()
PROTECTED_IDS = frozenset({
    "home-assistant", "mosquitto", "mqtt", "tailscale",
    "mrrioes-ha-mcp", "ha-mcp", "umbrel-mcp", "umbrel-mcp-bridge",
    "mrrioes-native-app-bridge", "native-app-bridge",
})
VALID_STATES = frozenset({"ready", "stopped", "starting", "stopping", "installing", "updating", "error", "failed"})


@dataclass(frozen=True)
class Message:
    topic: str
    payload: str
    retain: bool
    qos: int = 1


def _safe_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]+", value))


def validate_inventory(tool_result):
    """Return normalized apps only for a successful, non-empty complete list.

    `tool_result` is the native tools/call result. Partial/error envelopes,
    malformed rows, empty lists and explicit partial markers are rejected.
    """
    if not isinstance(tool_result, dict) or tool_result.get("isError"):
        return None
    if any(tool_result.get(k) for k in ("partial", "has_more", "next_cursor")):
        return None
    result = tool_result.get("result", tool_result)
    if not isinstance(result, dict) or result.get("isError"):
        return None
    if any(result.get(k) for k in ("partial", "has_more", "next_cursor")):
        return None
    content = result.get("content")
    if not isinstance(content, list):
        return None
    texts = [part.get("text") for part in content if isinstance(part, dict) and isinstance(part.get("text"), str)]
    try:
        data = json.loads("\n".join(texts))
    except (ValueError, TypeError):
        return None
    if not isinstance(data, list) or not data:
        return None
    rows, seen = [], set()
    for item in data:
        if not isinstance(item, dict) or not _safe_id(item.get("id")) or item["id"] in seen:
            return None
        if not isinstance(item.get("name"), str) or not item["name"].strip():
            return None
        if item.get("state") not in VALID_STATES:
            return None
        seen.add(item["id"])
        rows.append({"id": item["id"], "name": item["name"], "state": item["state"]})
    return rows


def _uid(app_id):
    return f"{DEVICE_ID}_{app_id}"


def state_topic(app_id):
    return f"{PREFIX}/apps/{app_id}/state"


def availability_topic():
    return f"{PREFIX}/availability"


def command_topic(app_id):
    return f"{PREFIX}/apps/{app_id}/command"


def switchable(app_id, allowlist=ALLOWLIST, protected=PROTECTED_IDS):
    return app_id in allowlist and app_id not in protected


def switch_targets(apps, mode="off", allowlist=ALLOWLIST, protected=PROTECTED_IDS):
    """Choose switch targets from this validated inventory only.

    `all` is deliberately explicit. IDs are copied from the current complete
    Umbrel inventory; callers cannot inject targets through MQTT.
    """
    if mode == "off":
        return frozenset()
    if mode == "allowlist":
        candidates = set(allowlist)
    elif mode == "all":
        candidates = {app["id"] for app in apps}
    else:
        raise ValueError("switch mode must be off, allowlist, or all")
    return frozenset(app_id for app_id in candidates
                     if app_id not in protected and any(a["id"] == app_id for a in apps))


def discovery_messages(apps, enable_switches=False, allowlist=ALLOWLIST, protected=PROTECTED_IDS):
    """Build retained discovery configs; switches are opt-in and off by default."""
    out = []
    for app in apps:
        app_id, name = app["id"], app["name"]
        common = {
            "name": name,
            "unique_id": _uid(app_id),
            "object_id": f"umbrel_app_{app_id}",
            "state_topic": state_topic(app_id),
            "value_template": "{{ value_json.state }}",
            "availability_topic": availability_topic(),
            "payload_available": "online",
            "payload_not_available": "offline",
            "device": {"identifiers": [DEVICE_ID], "name": "Umbrel native apps", "manufacturer": "Umbrel"},
            "json_attributes_topic": state_topic(app_id),
            "json_attributes_template": "{{ value_json | tojson }}",
        }
        entity = dict(common)
        if enable_switches and switchable(app_id, allowlist, protected):
            entity.update({"platform": "switch", "command_topic": command_topic(app_id),
                           "payload_on": "start", "payload_off": "stop",
                           "state_on": "ready", "state_off": "stopped"})
            kind = "switch"
        else:
            entity.update({"platform": "sensor", "icon": "mdi:docker"})
            kind = "sensor"
        topic = f"{DISCOVERY_PREFIX}/{kind}/{_uid(app_id)}/config"
        out.append(Message(topic, json.dumps(entity, separators=(",", ":")), True))
        other = "sensor" if kind == "switch" else "switch"
        out.append(Message(f"{DISCOVERY_PREFIX}/{other}/{_uid(app_id)}/config", "", True))
    return out


def state_message(app_id, status):
    """Status payload must come from get_app_status for the exact app ID."""
    if not isinstance(status, dict) or status.get("appId") != app_id or status.get("state") not in VALID_STATES:
        raise ValueError("status is not a validated get_app_status response for this app")
    payload = {"app_id": app_id, "state": status["state"], "progress": status.get("progress", 0),
               "active_operation": status.get("activeOperation"), "last_operation_failure": status.get("lastOperationFailure")}
    return Message(state_topic(app_id), json.dumps(payload, separators=(",", ":")), True)


def command_to_action(app_id, payload, retained, enable_switches=False, allowlist=ALLOWLIST,
                      protected=PROTECTED_IDS):
    """Reject retained/replayed or non-allowlisted commands before MCP calls."""
    if retained or not enable_switches or not switchable(app_id, allowlist, protected):
        return None
    if payload == "start":
        return "start_app"
    if payload == "stop":
        return "stop_app"
    return None


def removal_messages(previous_ids, current_apps, inventory_complete):
    """Delete only this integration's stale discovery configs after a valid list."""
    if not inventory_complete or not current_apps:
        return []
    present = {a["id"] for a in current_apps}
    gone = set(previous_ids) - present
    out = []
    for app_id in sorted(gone):
        for kind in ("sensor", "switch"):
            out.append(Message(f"{DISCOVERY_PREFIX}/{kind}/{_uid(app_id)}/config", "", True))
        # State is retained by the bridge too; remove only this exact app topic
        # after the complete inventory proves that the app is gone.
        out.append(Message(state_topic(app_id), "", True))
    return out
