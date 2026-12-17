import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import update
import yaml


def digest(character):
    return "sha256:" + character * 64


def index(amd64, arm64):
    return {"manifests": [
        {"platform": {"os": "linux", "architecture": arch}, "digest": value}
        for arch, value in {"amd64": amd64, "arm64": arm64}.items()
    ]}


class RelayUpdates(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        app = root / "mrrioes-ankerctl"
        source = app / "camera-relay"
        source.mkdir(parents=True)
        for setting, value in {"APP": app, "SOURCE": source, "LOCK": source / "image-lock.json"}.items():
            active = patch.object(update, setting, value)
            active.start()
            self.addCleanup(active.stop)
        self.old = f"{update.IMAGE}:git-{'a' * 40}@{digest('b')}"
        self.compose = app / "docker-compose.yml"
        self.compose.write_text(
            "services:\n  server:\n    image: upstream/ankerctl:latest\n" +
            "".join(f"  {service}:\n    image: {self.old}\n    user: 1000:1000\n"
                    for service in sorted(update.SERVICES)))
        self.manifest = app / "umbrel-app.yml"
        self.manifest.write_text("version: '1.0.0'\nreleaseNotes: 'Previous'\n")
        (source / "Dockerfile").write_text(f"FROM {update.BASE}@{digest('5')}\n")
        (source / "relay.py").write_text("print('relay')\n")
        (source / "requirements.txt").write_text(f"paho-mqtt==2.1.0 --hash={digest('9')}\n")
        self.work = root / "work"
        self.revision = "c" * 40
        self.platforms = {"amd64": digest("d"), "arm64": digest("e")}

    def prepare(self):
        with patch.object(update, "registry", return_value=lambda *_: (digest("6"), index(digest("7"), digest("8")))):
            with patch.object(update, "as_json", return_value={"info": {"version": "2.1.0"}}):
                update.plan(self.work)
        return update.load(self.work / "plan.json")

    def simulated_registry(self, plan, wrong_labels=False):
        labels = {
            "org.opencontainers.image.source": f"https://github.com/{update.REPO}",
            "org.opencontainers.image.revision": self.revision,
            "org.opencontainers.image.base.digest": plan["base"].split("@")[1],
            "io.mrrioes.anker-camera-relay.fingerprint": plan["fingerprint"],
        }
        if wrong_labels:
            labels["org.opencontainers.image.revision"] = "0" * 40
        manifests = {
            digest("f"): index(**self.platforms),
            **{value: {"config": {"digest": value}} for value in self.platforms.values()},
        }
        blobs = {
            value: {"os": "linux", "architecture": arch, "config": {"Labels": labels}}
            for arch, value in self.platforms.items()
        }
        return lambda layer, value: (value, (manifests if layer == "manifests" else blobs)[value])

    def test_promote_only_three_pins_and_app_version(self):
        plan = self.prepare()
        self.assertTrue(plan["changed"])
        with patch.object(update, "registry", return_value=self.simulated_registry(plan)):
            update.promote(self.work / "plan.json", digest("f"), self.revision, self.platforms)
        services = yaml.safe_load(self.compose.read_text())["services"]
        self.assertEqual(services["server"]["image"], "upstream/ankerctl:latest")
        for service in update.SERVICES:
            self.assertTrue(services[service]["image"].endswith(digest("f")))
            self.assertEqual(services[service]["user"], "1000:1000")
        self.assertEqual(yaml.safe_load(self.manifest.read_text())["version"], "1.0.1")
        self.assertFalse(self.prepare()["changed"])

    def test_bad_labels_or_platforms_leave_store_untouched(self):
        plan = self.prepare()
        for registry, expected in (
            (self.simulated_registry(plan, True), self.platforms),
            (self.simulated_registry(plan), dict(self.platforms, arm64=digest("1"))),
        ):
            with self.subTest(expected=expected), patch.object(update, "registry", return_value=registry):
                with self.assertRaises(ValueError):
                    update.promote(self.work / "plan.json", digest("f"), self.revision, expected)
                self.assertIn(self.old, self.compose.read_text())
                self.assertIn("1.0.0", self.manifest.read_text())
                self.assertFalse(update.LOCK.exists())

    def test_only_updates_to_stable_official_hashed_wheel(self):
        upstream = {
            "info": {"version": "3.0"},
            "urls": [{"filename": "paho_mqtt-3.0-py3-none-any.whl", "yanked": False,
                      "url": "https://files.pythonhosted.org/path/wheel", "digests": {"sha256": "1" * 64}}],
        }
        with patch.object(update, "as_json", return_value=upstream):
            self.assertEqual(update.current_paho(), f"paho-mqtt==3.0 --hash={digest('1')}\n".encode())
            upstream["info"]["version"] = "3.0rc1"
            self.assertIn(b"==2.1.0", update.current_paho())
            upstream["info"]["version"] = "3.0"
            upstream["urls"][0]["yanked"] = True
            with self.assertRaises(ValueError):
                update.current_paho()


if __name__ == "__main__":
    unittest.main()
