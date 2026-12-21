"""Verify Bridge manifest behavior on real Compose-style named volumes."""
import json
import logging
import os
import sys
from pathlib import Path

from bridge import Bridge
from pilot import availability_topic


class SyntheticUmbrel:
    def list_apps(self):
        return [{"id": "test-current-app", "name": "Synthetic current", "state": "ready"}]


class RecordingMQTT:
    def __init__(self):
        self.messages = []

    def publish(self, topic, payload, retain=False, qos=1):
        self.messages.append((topic, payload, retain, qos))


class WarningCapture(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


case = sys.argv[1]
data_dir = Path("/data")
if case == "fresh":
    assert os.geteuid() == 1000
    assert data_dir.stat().st_uid == 1000, "fresh named volume did not inherit app ownership"
    # Seed only a synthetic previous ID to verify safe removal on a writable volume.
    (data_dir / "apps.json").write_text(json.dumps(["test-old-app"]))
elif case == "root-owned":
    assert os.geteuid() == 1000
    assert data_dir.stat().st_uid == 0, "legacy fixture is not root-owned"
else:
    raise AssertionError("unknown synthetic volume case")

mqtt = RecordingMQTT()
bridge = Bridge(SyntheticUmbrel(), mqtt, "/data/apps.json")
warnings = WarningCapture()
logger = logging.getLogger("bridge")
logger.addHandler(warnings)
try:
    assert bridge.run_once()
finally:
    logger.removeHandler(warnings)

assert bridge.online
assert any(topic == "umbrel/apps/test-current-app/state" for topic, _, _, _ in mqtt.messages)
assert [payload for topic, payload, _, _ in mqtt.messages if topic == availability_topic()] == ["online"]
removed_old = any("test-old-app" in topic and payload == "" for topic, payload, _, _ in mqtt.messages)
if case == "fresh":
    assert removed_old
    assert json.loads((data_dir / "apps.json").read_text()) == ["test-current-app"]
    assert not warnings.messages
else:
    assert not removed_old
    assert warnings.messages and "PermissionError" in warnings.messages[0]
    assert json.loads((data_dir / "apps.json").read_text()) == ["test-old-app"]
print("volume_case", case, "refresh_online", bridge.online,
      "old_discovery_removed", removed_old, "cache_warning", bool(warnings.messages))
