import unittest
import json
import os
import subprocess
import sys
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from store_updates import PREFIX, buildkit_revision, candidate, provenance, release_tag, update, version


def release(tag, *, draft=False, prerelease=False):
    return {"tag_name": tag, "draft": draft, "prerelease": prerelease}


def metadata(source, revision="a" * 40):
    return {"config": {"Labels": {
        PREFIX + "source": source, PREFIX + "revision": revision,
    }}}


class PolicyTests(unittest.TestCase):
    def test_bridge_is_managed_only_by_its_own_workflow(self):
        image = "ghcr.io/mrrioes/umbrel-native-app-bridge"
        policy = {"upstream": "mrrioes/mrrioes-Umbrel-AppStore", "image": image,
                  "channel": "managed-native-app-bridge", "services": ["bridge"]}
        pin = "0.4.0@sha256:" + "a" * 64
        with patch("store_updates.api", side_effect=AssertionError("unexpected API call")), \
             patch("store_updates.inspect", side_effect=AssertionError("unexpected image inspection")):
            self.assertIsNone(candidate(policy, pin))
            with self.assertRaises(ValueError):
                candidate(dict(policy, image="ghcr.io/other/image"), pin)

    def test_entrypoint_discovers_new_app_and_never_upgrades_its_image(self):
        """Exercise the workflow command with a new, unreviewed Store app."""
        source = Path(__file__).resolve().parent
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / "scripts"
            scripts.mkdir()
            for name in ("store_updates.py", "store_ytmusic.py"):
                (scripts / name).write_bytes((source / name).read_bytes())
            policy = {"upstream": "mrrioes/mrrioes-Umbrel-AppStore",
                      "image": "ghcr.io/mrrioes/umbrel-native-app-bridge",
                      "channel": "managed-native-app-bridge", "services": ["bridge"]}
            (scripts / "store-updates.json").write_text(json.dumps({"mrrioes-native-app-bridge": policy}))
            bridge = root / "mrrioes-native-app-bridge"
            bridge.mkdir()
            (bridge / "umbrel-app.yml").write_text("id: mrrioes-native-app-bridge\nversion: '0.4.0'\n")
            (bridge / "docker-compose.yml").write_text(
                "services:\n  bridge:\n    image: " + policy["image"] + ":0.4.0@sha256:" + "a" * 64 + "\n")
            workflows = root / ".github" / "workflows"
            workflows.mkdir(parents=True)
            (workflows / "native-app-bridge-image.yml").write_text(
                "on:\n  push:\n    branches: [main]\n"
                "    paths: [mrrioes-native-app-bridge/Dockerfile]\n"
                "env:\n  IMAGE: ghcr.io/mrrioes/umbrel-native-app-bridge\n"
                "  SOURCE: mrrioes-native-app-bridge\n  VERSION: '0.4.0'\n"
                "jobs:\n  build-and-test: {}\n  publish: {}\n"
                "  update-store-release:\n    needs: [publish]\n    steps:\n"
                "      - run: python scripts/native_app_bridge_release.py && git push\n")
            new = root / "mrrioes-new-app"
            new.mkdir()
            (new / "umbrel-app.yml").write_text("id: mrrioes-new-app\nversion: '0.1.0'\nrepo: https://github.com/example/source\n")
            image = "services:\n  server:\n    image: ghcr.io/example/unknown:1.0.0@sha256:" + "b" * 64 + "\n"
            (new / "docker-compose.yml").write_text(image)
            bindir = root / "bin"
            bindir.mkdir()
            # The entrypoint still executes real update and validation logic;
            # only the external Docker/Git binaries are stubbed.
            for name in ("git", "docker"):
                path = bindir / name
                body = "#!/bin/sh\nprintf '%s %s\\n' " + name + " \"$*\" >> \"$CALL_LOG\"\n"
                if name == "docker":
                    body += "if [ \"$1\" = buildx ]; then echo 'Digest: sha256:" + "c" * 64 + "'; fi\n"
                path.write_text(body)
                path.chmod(0o755)
            env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ["PATH"],
                       GITHUB_STEP_SUMMARY=str(root / "summary"), CALL_LOG=str(root / "calls"))
            env.pop("GITHUB_OUTPUT", None)
            result = subprocess.run([sys.executable, str(scripts / "store_updates.py")],
                                    cwd=root, env=env, capture_output=True, text=True, check=True)
            self.assertIn("::warning title=Update policy required::mrrioes-new-app", result.stdout)
            self.assertIn("mrrioes-new-app", (root / "summary").read_text())
            self.assertEqual((new / "docker-compose.yml").read_text(), image)
            calls = (root / "calls").read_text()
            self.assertEqual(calls.count("docker compose"), 2)
            self.assertNotIn("buildx", calls)

            # The PR/push entrypoint is entirely offline and fails for the
            # same app until its own reviewed policy is provided.
            (root / "calls").unlink()
            coverage = [sys.executable, str(scripts / "store_updates.py"), "--check-coverage"]
            missing = subprocess.run(coverage, cwd=root, env=env, capture_output=True, text=True)
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("mrrioes-new-app", missing.stderr)
            self.assertFalse((root / "calls").exists())
            local = {"upstream": "example/source", "image": "ghcr.io/example/unknown",
                     "channel": "v", "services": ["server"]}
            (new / "store-update.json").write_text(json.dumps(local))
            covered = subprocess.run(coverage, cwd=root, env=env, capture_output=True, text=True)
            self.assertEqual(covered.returncode, 0, covered.stderr)
            self.assertIn("2 Store packages", covered.stdout)
            self.assertFalse((root / "calls").exists())
            # A local policy is also used by the regular weekly entrypoint.
            watch = dict(local, channel="watch-latest")
            watched_image = image.replace(":1.0.0@", ":latest@")
            (new / "store-update.json").write_text(json.dumps(watch))
            (new / "docker-compose.yml").write_text(watched_image)
            weekly = subprocess.run([sys.executable, str(scripts / "store_updates.py")],
                                    cwd=root, env=env, capture_output=True, text=True, check=True)
            self.assertNotIn("Update policy required::mrrioes-new-app", weekly.stdout)
            self.assertIn("review before updating", weekly.stdout)
            self.assertIn("docker buildx", (root / "calls").read_text())
            self.assertEqual((new / "docker-compose.yml").read_text(), watched_image)
            (new / "docker-compose.yml").write_text(image)
            (new / "store-update.json").write_text(json.dumps(local))
            (scripts / "store-updates.json").write_text(json.dumps(
                {"mrrioes-native-app-bridge": policy, "mrrioes-new-app": local}))
            duplicate = subprocess.run(coverage, cwd=root, env=env, capture_output=True, text=True)
            self.assertNotEqual(duplicate.returncode, 0)
            self.assertIn("Duplicate central and local", duplicate.stderr)
            self.assertEqual((new / "docker-compose.yml").read_text(), image)
            (scripts / "store-updates.json").write_text(json.dumps({"mrrioes-native-app-bridge": policy}))
            (new / "store-update.json").write_text('{"channel":"v","channel":"rolling"}')
            duplicate_key = subprocess.run(coverage, cwd=root, env=env, capture_output=True, text=True)
            self.assertNotEqual(duplicate_key.returncode, 0)
            self.assertIn("Duplicate JSON key", duplicate_key.stderr)
            (new / "store-update.json").write_text(json.dumps(dict(local, services=["other"])))
            bad_services = subprocess.run(coverage, cwd=root, env=env, capture_output=True, text=True)
            self.assertNotEqual(bad_services.returncode, 0)
            self.assertIn("Unexpected coupled services", bad_services.stderr)

    def test_unchanged_and_downgrade(self):
        self.assertIsNone(release_tag([release("v1.2.1"), release("v1.2.0")],
                                      "v", "1.2.1", None))

    def test_version_order_and_release_boundaries(self):
        releases = [release("screens-v0.4.9"), release("screens-v0.4.112"),
                    release("screens-v0.5.1", draft=True),
                    release("screens-v0.5.0", prerelease=True), release("firmware-v1.0.0")]
        self.assertEqual(release_tag(releases, "screens-v", "0.4.8", None), "0.4.112")
        self.assertIsNone(release_tag([release("v9.4.0")], "v", "9.3.0", "9.3.0"))
        with self.assertRaises(ValueError):
            version("9.4.0-beta.1")

    def test_provenance_requires_both_platforms_and_correct_source(self):
        good = metadata("https://github.com/Owner/Project")
        self.assertEqual(provenance({"linux/amd64": good, "linux/arm64": good},
                                    "owner/project"), "a" * 40)
        for other in (None, metadata("https://github.com/fork/project"),
                      metadata("https://github.com/Owner/Project", "b" * 40)):
            configs = {"linux/amd64": good}
            if other is not None:
                configs["linux/arm64"] = other
            with self.assertRaises(ValueError):
                provenance(configs, "owner/project")

    def test_buildkit_uses_both_platforms_and_validates_source(self):
        platforms = {"linux/amd64": {}, "linux/arm64": {}}
        args = {"vcs:source": "https://github.com/OHF-Voice/wyoming-piper",
                "vcs:revision": "a" * 40}
        request = {"root": {"request": {"args": args}}}
        definition = {"externalParameters": {"request": request}}
        entry = {"SLSA": {"buildDefinition": definition}}
        attestations = dict.fromkeys(platforms, entry)
        self.assertEqual(buildkit_revision(platforms, attestations,
                                          "OHF-Voice/wyoming-piper"), "a" * 40)
        with self.assertRaises(ValueError):
            buildkit_revision(platforms, attestations, "other/wyoming-piper")
        del attestations["linux/arm64"]
        with self.assertRaises(ValueError):
            buildkit_revision(platforms, attestations, "OHF-Voice/wyoming-piper")

    def test_watch_latest_detects_new_digest_without_rewriting(self):
        image = "docker.io/nocturno/hyper-hdr"
        old, new = ("sha256:" + digit * 64 for digit in "ab")
        policy = {"upstream": "awawa-dev/HyperHDR", "image": image, "channel": "watch-latest"}
        for digest in (old, new):
            log = StringIO()
            with patch("store_updates.image_digest", return_value=digest) as inspect, redirect_stdout(log):
                self.assertIsNone(candidate(policy, "latest@" + old))
                inspect.assert_called_once_with(image + ":latest")
            self.assertEqual("review before updating" in log.getvalue(), digest != old)

    def test_update_coupled_services_and_reject_disagreement(self):
        image = "ghcr.io/owner/app"
        digest = "sha256:" + "a" * 64
        policy = {"image": image, "services": ["server", "relay"]}
        with TemporaryDirectory() as tmp:
            pkg = Path(tmp)
            compose = pkg / "docker-compose.yml"
            manifest = pkg / "umbrel-app.yml"
            original = (f"services:\n  server:\n    image: {image}:1.0.0@{digest}\n"
                        f"  relay:\n    image: {image}:1.0.0@{digest}\n")
            compose.write_text(original)
            manifest.write_text(f"id: {pkg.name}\nversion: '0.1.9'\nreleaseNotes: Old\nport: 1234\n")
            with patch("store_updates.candidate", return_value=(f"1.0.1@{digest}", "1.0.1")):
                update(pkg, policy)
            self.assertEqual(compose.read_text().count(":1.0.1@"), 2)
            self.assertIn("version: '0.1.10'", manifest.read_text())
            self.assertIn("port: 1234", manifest.read_text())
            compose.write_text(original.replace(":1.0.0@", ":1.0.1@", 1))
            with self.assertRaises(ValueError):
                update(pkg, policy)


if __name__ == "__main__":
    unittest.main()
