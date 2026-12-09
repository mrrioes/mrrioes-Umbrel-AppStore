import json
import unittest
from unittest.mock import patch

from store_updates import candidate


class QuasarrReleaseTest(unittest.TestCase):
    def setUp(self):
        self.image = "ghcr.io/rix1337/quasarr"
        self.policy = {"upstream": "rix1337/Quasarr", "image": self.image,
                       "channel": "v.", "provenance": "release-arch-tags"}
        self.index, self.amd, self.arm = ("sha256:" + char * 64 for char in "abc")
        self.published = [{"tag_name": tag, "draft": False, "prerelease": beta}
                          for tag, beta in [("v.6.1.7", False), ("v.7.0.0", True)]]
        self.raw = {"manifests": [
            {"digest": self.amd, "platform": {"os": "linux", "architecture": "amd64"}},
            {"digest": self.arm, "platform": {"os": "linux", "architecture": "arm64"}},
        ]}

    def resolve(self, actual_arm):
        images = {f"{self.image}:6.1.7": self.index,
                  f"{self.image}:6.1.7-amd64": self.amd,
                  f"{self.image}:6.1.7-arm64": actual_arm}
        with patch("store_updates.api", return_value=self.published), \
             patch("store_updates.image_digest", side_effect=images.__getitem__), \
             patch("store_updates.run", return_value=json.dumps(self.raw)) as run:
            value = candidate(self.policy, "6.1.6@sha256:" + "d" * 64)
            run.assert_called_once_with("docker", "buildx", "imagetools", "inspect",
                                        f"{self.image}@{self.index}", "--raw")
            return value

    def test_selects_stable_release_and_uses_immutable_index(self):
        self.assertEqual(self.resolve(self.arm), (f"6.1.7@{self.index}", "6.1.7"))

    def test_rejects_mismatched_architecture(self):
        with self.assertRaisesRegex(ValueError, "digest mismatch: linux/arm64"):
            self.resolve(self.amd)

    def test_rejects_missing_architecture(self):
        self.raw["manifests"].pop()
        with self.assertRaisesRegex(ValueError, "digest mismatch: linux/arm64"):
            self.resolve(self.arm)
