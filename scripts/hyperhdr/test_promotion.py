import json
from pathlib import Path
import tempfile
import unittest

import promote


def lock(version="22.0.0.0"):
    upstream = "https://github.com/" + promote.UPSTREAM + "/releases/download/"
    asset_version = ".".join(version.split(".")[:3])
    return {"version": version, "tag": "v" + version, "assets": {
        arch: {
            "url": f"{upstream}v{version}/HyperHDR-{asset_version}.trixie-{suffix}.deb",
            "sha256": "a" * 64,
        } for arch, suffix in promote.PLATFORMS.items()
    }}


class PromoteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        package = self.root / promote.PACKAGE_ID
        package.mkdir()
        (self.root / "scripts").mkdir()
        self.compose = package / "docker-compose.yml"
        self.manifest = package / "umbrel-app.yml"
        self.config = self.root / "scripts" / "store-updates.json"
        self.compose.write_text(
            "services:\n  web:\n    image: " + promote.OLD_IMAGE + ":latest@sha256:" + "b" * 64 +
            "\n    ports: ['18090:8090']\n    volumes: ['./data:/config']\n"
        )
        self.manifest.write_text(
            "id: mrrioes-hyperhdr\nversion: '0.1.1'\nport: 18090\nreleaseNotes: 'Original icon'\n"
        )
        self.config.write_text(json.dumps({promote.PACKAGE_ID: {"channel": "watch-latest"}, "other": {"keep": True}}))
        self.verified = promote.IMAGE + "@sha256:" + "d" * 64

    def test_promotes_twice_and_preserves_port_data_and_other_apps(self):
        self.assertTrue(promote.offer(self.root, promote.validated_lock(lock()), self.verified))
        self.assertIn("version: '0.1.2'", self.manifest.read_text())
        self.assertIn("18090:8090", self.compose.read_text())
        self.assertIn("./data:/config", self.compose.read_text())
        self.assertIn("cap_add: [CHOWN, SETUID, SETGID]", self.compose.read_text())
        self.assertIn(promote.IMAGE + ":latest@sha256:", self.compose.read_text())
        self.assertTrue(json.loads(self.config.read_text())["other"]["keep"])
        self.assertFalse(promote.offer(self.root, promote.validated_lock(lock()), self.verified))
        self.assertTrue(promote.offer(self.root, promote.validated_lock(lock("30.0.0.0")), self.verified))
        self.assertIn("version: '0.1.3'", self.manifest.read_text())
        with self.assertRaisesRegex(ValueError, "downgrade"):
            promote.offer(self.root, promote.validated_lock(lock()), self.verified)

    def test_preserves_native_tile_and_browser_during_next_offer(self):
        package = Path(__file__).resolve().parents[2] / promote.PACKAGE_ID
        original = (package / "docker-compose.yml").read_text()
        manifest = (package / "umbrel-app.yml").read_text()
        if "\nport: 18091\n" not in manifest:
            self.skipTest("Direct-only recovery package")
        self.compose.write_text(original)
        self.manifest.write_text(manifest)
        next_lock = promote.validated_lock(lock("30.0.0.0"))
        self.assertTrue(promote.offer(self.root, next_lock, self.verified))
        actual = self.compose.read_text()
        self.assertEqual(original.splitlines()[3:], actual.splitlines()[3:])
        self.assertEqual(actual.splitlines()[2].strip(), "image: " + self.verified.replace("@", ":latest@"))
        self.assertIn("\nport: 18091\n", self.manifest.read_text())
        self.assertFalse(promote.offer(self.root, next_lock, self.verified))

    def test_rejects_another_registry_and_bad_source(self):
        before = self.compose.read_text()
        with self.assertRaisesRegex(ValueError, "promoted image"):
            promote.offer(self.root, promote.validated_lock(lock()), "example.com/evil@sha256:" + "0" * 64)
        self.assertEqual(self.compose.read_text(), before)
        wrong = lock()
        wrong["assets"]["amd64"]["url"] = wrong["assets"]["amd64"]["url"].replace("github.com", "example.com")
        with self.assertRaisesRegex(ValueError, "asset URL"):
            promote.validated_lock(wrong)


if __name__ == "__main__":
    unittest.main()
