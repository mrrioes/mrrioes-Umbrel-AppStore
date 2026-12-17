import unittest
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
