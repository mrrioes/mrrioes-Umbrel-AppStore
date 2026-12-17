"""Publish native Umbrel updates for the upstream YouTube Music provider."""

from base64 import b64decode
import json
import re

import yaml


REPO = "sproft/ytmusic-free-provider"
CHANNEL = "ytmusic-provider-release"
TAG = r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
SHA = r"[0-9a-f]{40}"
VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"


def update_ytmusic(package, policy, api):
    if (package.name != "mrrioes-ytmusic"
            or policy != {"upstream": REPO, "channel": CHANNEL}):
        raise ValueError("Unexpected YouTube Music provider policy")

    compose_path = package / "docker-compose.yml"
    manifest_path = package / "umbrel-app.yml"
    compose_text = compose_path.read_text()
    compose = yaml.safe_load(compose_text)
    worker_env = compose["services"]["worker"]["environment"]
    old_tag = worker_env["YTMUSIC_BUNDLED_TAG"]
    old_sha = worker_env["YTMUSIC_BUNDLED_COMMIT"]
    if not re.fullmatch(TAG, old_tag) or not re.fullmatch(SHA, old_sha):
        raise ValueError("Unexpected YouTube Music provider pin")
    manifest_text = manifest_path.read_text()
    manifest = yaml.safe_load(manifest_text)
    if manifest["id"] != package.name or not re.fullmatch(VERSION, manifest["version"]):
        raise ValueError("Unexpected Umbrel manifest")

    rel = api(REPO, "releases/latest")
    tag = rel["tag_name"]
    if rel["draft"] is not False or rel["prerelease"] is not False:
        return
    if not re.fullmatch(TAG, tag):
        raise ValueError(f"Unsupported YouTube Music provider release: {tag!r}")
    if tuple(map(int, tag[1:].split("."))) < tuple(map(int, old_tag[1:].split("."))):
        return
    sha = api(REPO, "commits/" + tag)["sha"]
    if not re.fullmatch(SHA, sha):
        raise ValueError("Invalid upstream commit")
    if tag == old_tag:
        if sha != old_sha:
            raise ValueError("Upstream moved the already-published release tag")
        return

    # Check the immutable revision contains the intended provider, not an
    # alternate Music Assistant server image, archive, or arbitrary repo URL.
    upstream = api(REPO, f"contents/ytmusic_free/manifest.json?ref={sha}")
    manifest_raw = b64decode("".join(upstream["content"].splitlines()), validate=True)
    metadata = json.loads(manifest_raw)
    if (upstream["type"] != "file" or upstream["encoding"] != "base64"
            or metadata["domain"] != "ytmusic_free" or metadata["type"] != "music"):
        raise ValueError("Commit does not contain the expected music provider")
    init = api(REPO, f"contents/ytmusic_free/__init__.py?ref={sha}")
    if init["type"] != "file" or init["size"] <= 0:
        raise ValueError("Commit is missing the provider entry point")

    major, minor, patch = map(int, manifest["version"].split("."))
    new_version = f"{major}.{minor}.{patch + 1}"
    notes = (f"Originaler Provider {tag} von sproft. "
             "Das Update startet Music Assistant kurz neu, wenn der Provider aktiv ist.")
    updated, count = re.subn(r"^version:.*$", f"version: '{new_version}'",
                             manifest_text, flags=re.MULTILINE)
    new_manifest, count_notes = re.subn(r"^releaseNotes:.*$", f"releaseNotes: '{notes}'",
                                        updated, flags=re.MULTILINE)
    if count != 1 or count_notes != 1 or yaml.safe_load(new_manifest) != dict(
        manifest, version=new_version, releaseNotes=notes
    ):
        raise ValueError("Unexpected Umbrel manifest changes")
    new_compose = compose_text
    for key, old, new in (("YTMUSIC_BUNDLED_TAG", old_tag, tag),
                          ("YTMUSIC_BUNDLED_COMMIT", old_sha, sha)):
        new_compose, count = re.subn(rf"^( +{key}: )'{re.escape(old)}'$",
                                     rf"\g<1>'{new}'", new_compose, flags=re.MULTILINE)
        if count != 1:
            raise ValueError("Unexpected provider pin formatting")
        worker_env[key] = new
    if yaml.safe_load(new_compose) != compose:
        raise ValueError("Unexpected YouTube Music Compose changes")

    compose_path.write_text(new_compose)
    manifest_path.write_text(new_manifest)
