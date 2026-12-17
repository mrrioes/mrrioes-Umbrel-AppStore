from base64 import b64encode
import json
from pathlib import Path
from shutil import copytree
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import yaml

from store_ytmusic import CHANNEL, REPO, update_ytmusic


PACKAGE = "mrrioes-ytmusic"
REAL_PACKAGE = Path(__file__).resolve().parents[1] / PACKAGE
NEW_SHA = "a" * 40


class TestProviderStoreUpdate(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.package = Path(tmp.name) / PACKAGE
        copytree(REAL_PACKAGE, self.package)
        self.compose = self.package / "docker-compose.yml"
        self.manifest = self.package / "umbrel-app.yml"
        self.original = self.compose.read_text(), self.manifest.read_text()
        # With future pins, the synthetic test still tests known versions.
        config = yaml.safe_load(self.original[0])["services"]["worker"]["environment"]
        self.old = config["YTMUSIC_BUNDLED_TAG"], config["YTMUSIC_BUNDLED_COMMIT"]
        self.new = ("v9999.2.6", NEW_SHA if self.old[1] != NEW_SHA else "b" * 40)
        self.calls = []
        self.policy = {"channel": CHANNEL, "upstream": REPO}

    def api(self, tag, sha, *, draft=False, prerelease=False, domain="ytmusic_free"):
        def get(repo, route):
            self.assertEqual(repo, REPO)
            self.calls.append(route)
            return {
                "releases/latest": {"tag_name": tag, "prerelease": prerelease, "draft": draft},
                f"commits/{tag}": {"sha": sha},
                f"contents/ytmusic_free/manifest.json?ref={sha}": {
                    "type": "file", "encoding": "base64",
                    "content": b64encode(json.dumps({"domain": domain, "type": "music"}).encode()).decode(),
                },
                f"contents/ytmusic_free/__init__.py?ref={sha}": {"type": "file", "size": 20},
            }[route]
        return get

    def assert_unchanged(self):
        self.assertEqual((self.compose.read_text(), self.manifest.read_text()), self.original)

    def test_new_release_changes_only_worker_env_and_umbrel_version_notes(self):
        compose, manifest = map(yaml.safe_load, self.original)
        update_ytmusic(self.package, self.policy, self.api(*self.new))
        self.assertEqual(self.calls[-2:], [
            f"contents/ytmusic_free/manifest.json?ref={self.new[1]}",
            f"contents/ytmusic_free/__init__.py?ref={self.new[1]}",
        ])
        env = compose["services"]["worker"]["environment"]
        env.update(YTMUSIC_BUNDLED_TAG=self.new[0], YTMUSIC_BUNDLED_COMMIT=self.new[1])
        self.assertEqual(yaml.safe_load(self.compose.read_text()), compose)
        major, minor, patch = manifest["version"].split(".")
        actual = yaml.safe_load(self.manifest.read_text())
        self.assertIn(self.new[0], actual["releaseNotes"])
        manifest.update(version=f"{major}.{minor}.{int(patch) + 1}", releaseNotes=actual["releaseNotes"])
        self.assertEqual(actual, manifest)
        self.assertIn("music-assistant", actual["dependencies"])

    def test_same_release_is_noop(self):
        update_ytmusic(self.package, self.policy, self.api(*self.old))
        self.assertEqual(self.calls, ["releases/latest", "commits/" + self.old[0]])
        self.assert_unchanged()

    def test_skip_draft_prerelease_and_downgrade(self):
        for tag, flags in ((self.new[0], {"draft": True}),
                           ("preview", {"prerelease": True}), ("v0.0.0", {})):
            with self.subTest(tag=tag):
                self.calls.clear()
                update_ytmusic(self.package, self.policy, self.api(tag, self.new[1], **flags))
                self.assertEqual(self.calls, ["releases/latest"])
                self.assert_unchanged()

    def test_fail_closed(self):
        for tag, sha, domain in (("v1.2.6-rc.2", self.new[1], "ytmusic_free"),
                                 (self.old[0], self.new[1], "ytmusic_free"),
                                 (self.new[0], "main", "ytmusic_free"),
                                 (*self.new, "wrong")):
            with self.subTest(tag=tag, sha=sha, domain=domain):
                with self.assertRaises(ValueError):
                    update_ytmusic(self.package, self.policy, self.api(tag, sha, domain=domain))
                self.assert_unchanged()

    def test_runtime_contract(self):
        subprocess.run(
            [sys.executable, "-B", str(REAL_PACKAGE / "tests.py")],
            cwd=REAL_PACKAGE, check=True, capture_output=True, timeout=30,
        )

    def test_wrong_repo_not_contacted(self):
        with self.assertRaises(ValueError):
            update_ytmusic(self.package, dict(self.policy, upstream="wrong/repo"), self.api(*self.new))
        self.assertEqual(self.calls, [])
        self.assert_unchanged()


if __name__ == "__main__":
    unittest.main()
