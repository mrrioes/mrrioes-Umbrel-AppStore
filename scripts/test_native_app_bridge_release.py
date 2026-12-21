"""Fixture tests for verified native-app-bridge Store releases."""
from pathlib import Path
import tempfile
import unittest

from native_app_bridge_release import ReleaseError, apply_release, require_new_version


OLD_DIGEST = "sha256:" + "1" * 64
NEW_DIGEST = "sha256:" + "2" * 64
MANIFEST = '''manifestVersion: 1.1
id: mrrioes-native-app-bridge
version: "0.3.0"
releaseNotes: "Initial status-only release."
'''
COMPOSE = f'''services:
  bridge:
    image: ghcr.io/mrrioes/umbrel-native-app-bridge:0.3.0@{OLD_DIGEST}
'''


class ReleaseTests(unittest.TestCase):
    def test_build_requires_a_new_monotonic_version(self):
        require_new_version("0.3.0", "0.3.1")
        for target in ("0.3.0", "0.2.9"):
            with self.subTest(target=target), self.assertRaisesRegex(ReleaseError, "greater than"):
                require_new_version("0.3.0", target)

    def fixture(self):
        temp = tempfile.TemporaryDirectory()
        root = Path(temp.name)
        app = root / "mrrioes-native-app-bridge"
        app.mkdir()
        (app / "umbrel-app.yml").write_text(MANIFEST)
        (app / "docker-compose.yml").write_text(COMPOSE)
        return temp, root, app

    def test_verified_release_updates_only_target_app_files(self):
        temp, root, app = self.fixture()
        self.addCleanup(temp.cleanup)
        changed = apply_release(
            root, version="0.3.1", digest=NEW_DIGEST,
            platforms={"amd64", "arm64"}, image_available=True,
        )
        self.assertTrue(changed)
        manifest = (app / "umbrel-app.yml").read_text()
        compose = (app / "docker-compose.yml").read_text()
        self.assertIn('version: "0.3.1"', manifest)
        self.assertIn('releaseNotes: "Verified multi-architecture image release 0.3.1."', manifest)
        self.assertIn(f"image: ghcr.io/mrrioes/umbrel-native-app-bridge:0.3.1@{NEW_DIGEST}", compose)
        self.assertEqual({p.name for p in app.iterdir()}, {"umbrel-app.yml", "docker-compose.yml"})

    def test_identical_release_is_idempotent(self):
        temp, root, app = self.fixture()
        self.addCleanup(temp.cleanup)
        manifest_before = (app / "umbrel-app.yml").read_text()
        compose_before = (app / "docker-compose.yml").read_text()
        changed = apply_release(
            root, version="0.3.0", digest=OLD_DIGEST,
            platforms={"amd64", "arm64"}, image_available=True,
        )
        self.assertFalse(changed)
        self.assertEqual((app / "umbrel-app.yml").read_text(), manifest_before)
        self.assertEqual((app / "docker-compose.yml").read_text(), compose_before)

    def test_unavailable_image_leaves_fixture_unchanged(self):
        temp, root, app = self.fixture()
        self.addCleanup(temp.cleanup)
        before = [(p, p.read_text()) for p in app.iterdir()]
        with self.assertRaisesRegex(ReleaseError, "not anonymously available"):
            apply_release(
                root, version="0.3.1", digest=NEW_DIGEST,
                platforms={"amd64", "arm64"}, image_available=False,
            )
        self.assertEqual([(p, p.read_text()) for p in app.iterdir()], before)

    def test_missing_architecture_fails_closed(self):
        temp, root, _ = self.fixture()
        self.addCleanup(temp.cleanup)
        with self.assertRaisesRegex(ReleaseError, "exactly amd64 and arm64"):
            apply_release(
                root, version="0.3.1", digest=NEW_DIGEST,
                platforms={"amd64"}, image_available=True,
            )

    def test_version_cannot_reuse_a_different_digest(self):
        temp, root, _ = self.fixture()
        self.addCleanup(temp.cleanup)
        with self.assertRaisesRegex(ReleaseError, "different image digest"):
            apply_release(
                root, version="0.3.0", digest=NEW_DIGEST,
                platforms={"amd64", "arm64"}, image_available=True,
            )


if __name__ == "__main__":
    unittest.main()
