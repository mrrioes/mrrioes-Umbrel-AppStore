import unittest

from store_updates import caddy_platforms, caddy_release


REV = "a" * 40
RECIPE = f"""Tags: 2.12.1-alpine, alpine
GitRepo: https://github.com/caddyserver/caddy-docker.git
Directory: 2.12/alpine
GitCommit: {REV}
Architectures: amd64, arm64v8

Tags: 2.13.0-builder-alpine
GitRepo: https://github.com/caddyserver/caddy-docker.git
Directory: 2.13/builder
GitCommit: {REV}
Architectures: amd64, arm64v8
"""


class CaddyTests(unittest.TestCase):
    def test_selects_official_release_without_fixed_ceiling(self):
        self.assertEqual(caddy_release(RECIPE, "2.11.9-alpine"),
                         ("2.12.1-alpine", REV, "2.12/alpine"))
        self.assertIsNone(caddy_release(RECIPE, "2.12.1-alpine"))
        self.assertIsNone(caddy_release(RECIPE.replace("caddyserver/", "untrusted/"), "2.11.9-alpine"))

    def test_provenance_requires_both_platforms_and_matching_recipe(self):
        annotations = {
            "org.opencontainers.image.source": f"https://github.com/caddyserver/caddy-docker.git#{REV}:2.12/alpine",
            "org.opencontainers.image.revision": REV,
            "org.opencontainers.image.version": "2.12.1-alpine",
        }
        records = [{"platform": {"os": "linux", "architecture": arch}, "annotations": annotations.copy()}
                   for arch in ("amd64", "arm64")]
        caddy_platforms({"manifests": records}, "2.12.1-alpine", REV, "2.12/alpine")
        for bad in (records[:1], records + records[:1]):
            with self.assertRaises(ValueError):
                caddy_platforms({"manifests": bad}, "2.12.1-alpine", REV, "2.12/alpine")
        records[1]["annotations"]["org.opencontainers.image.revision"] = "b" * 40
        with self.assertRaises(ValueError):
            caddy_platforms({"manifests": records}, "2.12.1-alpine", REV, "2.12/alpine")
