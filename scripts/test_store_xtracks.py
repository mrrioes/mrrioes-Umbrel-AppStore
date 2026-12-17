import json
import subprocess
import unittest
from unittest.mock import patch

import store_updates as updater


POLICY = {"upstream": "cloudwerxlabs/x-tracks", "image": "docker.io/cloudwerxlabs/x-tracks",
          "channel": "dockerhub-release", "services": ["prepare", "server"]}
OLD = "0.13.0@sha256:" + "a" * 64
NEW_DIGEST = "sha256:" + "b" * 64


class DockerHubReleaseTests(unittest.TestCase):
    @patch.object(updater, "dockerhub_release", return_value=("0.14.0", NEW_DIGEST))
    @patch.object(updater, "image_digest", return_value=NEW_DIGEST)
    @patch.object(updater, "run")
    def test_candidate_checks_both_architectures(self, run, _digest, _release):
        run.return_value = json.dumps({"manifests": [
            {"platform": {"os": "linux", "architecture": "amd64"}},
            {"platform": {"os": "linux", "architecture": "arm64"}},
        ]})
        self.assertEqual(updater.candidate(POLICY, OLD), (f"0.14.0@{NEW_DIGEST}", "0.14.0"))
        run.return_value = json.dumps({"manifests": [
            {"platform": {"os": "linux", "architecture": "amd64"}}
        ]})
        with self.assertRaisesRegex(ValueError, "platforms missing"):
            updater.candidate(POLICY, OLD)

    @patch.object(updater, "dockerhub_release", return_value=("0.14.0", NEW_DIGEST))
    @patch.object(updater, "image_digest", return_value="sha256:" + "c" * 64)
    def test_changed_registry_digest_is_rejected(self, _digest, _release):
        with self.assertRaisesRegex(ValueError, "digest changed"):
            updater.candidate(POLICY, OLD)

    def test_unexpected_publisher_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "release source"):
            updater.candidate(dict(POLICY, upstream="untrusted/project"), OLD)

    @patch.object(updater, "dockerhub_release", return_value=("0.14.0", NEW_DIGEST))
    @patch.object(updater, "image_digest", return_value=NEW_DIGEST)
    @patch.object(updater, "run")
    def test_incompatible_recorder_patch_blocks_update(self, run, _digest, _release):
        index = json.dumps({"manifests": [
            {"platform": {"os": "linux", "architecture": "amd64"}},
            {"platform": {"os": "linux", "architecture": "arm64"}},
        ]})
        run.side_effect = [index, subprocess.CalledProcessError(1, 'docker')]
        with self.assertRaises(subprocess.CalledProcessError):
            updater.candidate(POLICY, OLD)


if __name__ == "__main__":
    unittest.main()
