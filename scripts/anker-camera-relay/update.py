#!/usr/bin/env python3
"""Resolve and promote only the three Ankerctl companion image references."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import yaml
from packaging.version import Version


APP = Path("mrrioes-ankerctl")
SOURCE = APP / "camera-relay"
LOCK = SOURCE / "image-lock.json"
IMAGE = "ghcr.io/mrrioes/anker-camera-relay"
REPO = "mrrioes/mrrioes-Umbrel-AppStore"
BASE = "docker.io/library/python:3.13-slim"
SERVICES = {"transport", "transport-host", "camera-relay"}
ARCHES = {"amd64", "arm64"}
DIGEST = r"sha256:[0-9a-f]{64}"
ACCEPT = ", ".join(
    ["application/vnd.oci.image." + part + ".v1+json" for part in ("index", "manifest")] +
    ["application/vnd.docker.distribution.manifest." + part + "+json" for part in ("list.v2", "v2")]
)


def load(path):
    return json.loads(path.read_text())


def as_json(url, headers=None):
    with urlopen(Request(url, headers=headers or {}), timeout=30) as reply:
        return json.load(reply)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def registry(auth, registry_host, name):
    query = urlencode({"scope": f"repository:{name}:pull", "service": registry_host})
    token = as_json(f"https://{auth}?{query}")["token"]
    host = "registry-1.docker.io" if registry_host == "registry.docker.io" else registry_host
    root = f"https://{host}/v2/{name}"
    headers = {"Authorization": f"Bearer {token}", "Accept": ACCEPT}

    def fetch(collection, reference):
        expected = reference if re.fullmatch(DIGEST, reference) else None
        with urlopen(Request(f"{root}/{collection}/{reference}", headers=headers), timeout=30) as r:
            raw = r.read(8 * 1024 * 1024)
            digest = "sha256:" + hashlib.sha256(raw).hexdigest()
            require(not expected or expected == digest, f"Registry returned wrong digest for {reference}")
            require(r.headers.get("Docker-Content-Digest", digest) == digest, "Registry digest mismatch")
            return digest, json.loads(raw)

    return fetch


def platform_digests(index):
    result = {}
    for entry in index["manifests"]:
        platform = entry["platform"]
        arch = platform.get("architecture")
        if platform.get("os") == "linux" and arch in ARCHES:
            digest = entry["digest"]
            require(arch not in result and re.fullmatch(DIGEST, digest), f"Invalid {arch} descriptor")
            result[arch] = digest
    require(result.keys() == ARCHES, "Both linux/amd64 and linux/arm64 are required")
    return result


def pins():
    compose = (APP / "docker-compose.yml").read_text()
    services = yaml.safe_load(compose)["services"]
    old = {services[service]["image"] for service in SERVICES}
    require(len(old) == 1, "The three companion references do not agree")
    reference = old.pop()
    require(re.fullmatch(rf"{re.escape(IMAGE)}:[a-z0-9.-]+@{DIGEST}", reference), "Unexpected companion package")
    return compose, services, reference


def current_paho():
    pin = (SOURCE / "requirements.txt").read_text()
    match = re.fullmatch(r"paho-mqtt==([^ ]+) --hash=sha256:[0-9a-f]{64}\n", pin)
    require(match is not None, "Dependency lock has changed; revisit the updater")
    upstream = as_json("https://pypi.org/pypi/paho-mqtt/json")
    release = upstream["info"]["version"]
    if Version(release).is_prerelease or Version(release) <= Version(match[1]):
        return pin.encode()
    wheels = [
        item for item in upstream["urls"]
        if item["filename"].endswith("-py3-none-any.whl") and not item["yanked"]
        and item["url"].startswith("https://files.pythonhosted.org/")
    ]
    require(len(wheels) == 1, "Expected one official paho-mqtt universal wheel")
    digest = wheels[0]["digests"]["sha256"]
    require(re.fullmatch(r"[a-f0-9]{64}", digest), "Invalid official PyPI wheel hash")
    return f"paho-mqtt=={release} --hash=sha256:{digest}\n".encode()


def build_inputs(base_digest):
    dockerfile = (SOURCE / "Dockerfile").read_text()
    dockerfile, count = re.subn(rf"(?m)^FROM {re.escape(BASE)}@{DIGEST}$",
                               f"FROM {BASE}@{base_digest}", dockerfile)
    require(count == 1, "Original Python build channel changed; revisit the updater")
    return {"Dockerfile": dockerfile.encode(),
            "requirements.txt": current_paho(),
            "relay.py": (SOURCE / "relay.py").read_bytes()}


def plan(output):
    docker = registry("auth.docker.io/token", "registry.docker.io", "library/python")
    digest, index = docker("manifests", BASE.split(":")[-1])
    platform_digests(index)
    inputs = build_inputs(digest)
    fingerprint = hashlib.sha256(json.dumps(
        {k: hashlib.sha256(v).hexdigest() for k, v in inputs.items()}, sort_keys=True).encode()).hexdigest()
    _, _, reference = pins()
    state = load(LOCK) if LOCK.exists() else {}
    output.mkdir(parents=True, exist_ok=True)
    for name, value in inputs.items():
        (output / name).write_bytes(value)
    (output / "plan.json").write_text(json.dumps({
        "base": f"{BASE}@{digest}", "fingerprint": fingerprint, "previous": reference,
        "changed": state.get("fingerprint") != fingerprint or state.get("image") != reference,
    }))


def promote(plan_path, digest, revision, expected_platforms):
    target = load(plan_path)
    require(target["changed"], "Refusing an unnecessary promotion")
    require(re.fullmatch(DIGEST, digest), "Invalid image digest")
    require(re.fullmatch(r"[a-f0-9]{40}", revision), "Invalid source revision")
    ghcr = registry("ghcr.io/token", "ghcr.io", "mrrioes/anker-camera-relay")
    _, index = ghcr("manifests", digest)
    platforms = platform_digests(index)
    require(platforms == expected_platforms, "Public index does not match the two tested builds")
    labels = {
        "org.opencontainers.image.source": f"https://github.com/{REPO}",
        "org.opencontainers.image.revision": revision,
        "org.opencontainers.image.base.digest": target["base"].split("@")[1],
        "io.mrrioes.anker-camera-relay.fingerprint": target["fingerprint"],
    }
    for arch, image_digest in platforms.items():
        _, image = ghcr("manifests", image_digest)
        _, config = ghcr("blobs", image["config"]["digest"])
        require(config["os"] == "linux" and config["architecture"] == arch, f"Invalid image for {arch}")
        require(all(config["config"]["Labels"].get(k) == v for k, v in labels.items()),
                f"Invalid provenance for {arch}")
    compose, services, previous = pins()
    require(previous == target["previous"], "Previous app pin changed after planning; retry")
    reference = f"{IMAGE}:git-{revision}-{target['fingerprint'][:12]}@{digest}"
    require(reference != previous and compose.count(previous) == len(SERVICES), "Unexpected pin replacement")
    changed_compose = compose.replace(previous, reference)
    definition = yaml.safe_load(compose)
    for service in SERVICES:
        definition["services"][service]["image"] = reference
    require(yaml.safe_load(changed_compose) == definition, "Unexpected Compose changes")
    manifest = APP / "umbrel-app.yml"
    metadata = manifest.read_text()
    (major, minor, patch) = map(int, re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", yaml.safe_load(metadata)["version"]).groups())
    updated, count = re.subn(r"(?m)^version: '\d+\.\d+\.\d+'$", f"version: '{major}.{minor}.{patch+1}'", metadata)
    require(count == 1, "Could not safely increment Umbrel app version")
    updated, count = re.subn(r"(?m)^releaseNotes: .*?$",
                            "releaseNotes: 'Aktualisierte Kamera-Bridge und PPPP-Transport; "
                            "Drucker- und Verbindungseinstellungen bleiben erhalten.'", updated)
    require(count == 1, "Could not safely update release notes")
    (APP / "docker-compose.yml").write_text(changed_compose)
    manifest.write_text(updated)
    for name in ("Dockerfile", "requirements.txt"):
        (SOURCE / name).write_bytes(plan_path.with_name(name).read_bytes())
    LOCK.write_text(json.dumps({
        "base": target["base"], "fingerprint": target["fingerprint"], "image": reference,
        "platforms": platforms,
    }, indent=2, sort_keys=True) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("plan")
    prepare.add_argument("dir", type=Path)
    publish = commands.add_parser("promote")
    publish.add_argument("plan", type=Path)
    publish.add_argument("digest")
    publish.add_argument("revision")
    publish.add_argument("amd64")
    publish.add_argument("arm64")
    args = parser.parse_args()
    if args.command == "plan":
        plan(args.dir)
    else:
        promote(args.plan, args.digest, args.revision, {arch: getattr(args, arch) for arch in ARCHES})


if __name__ == "__main__":
    main()
