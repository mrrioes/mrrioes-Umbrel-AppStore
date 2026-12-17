"""Offer only smoke-tested, anonymously pullable HyperHDR images in Umbrel."""
import json
import os
from pathlib import Path
import re
import sys

PACKAGE_ID = "mrrioes-hyperhdr"
UPSTREAM = "awawa-dev/HyperHDR"
IMAGE = "ghcr.io/mrrioes/umbrel-hyperhdr"
OLD_IMAGE = "docker.io/nocturno/hyper-hdr"
VERSION = r"[0-9]+(?:\.[0-9]+){2,3}"
DIGEST = r"sha256:[0-9a-f]{64}"
PLATFORMS = {"amd64": "x86_64", "arm64": "aarch64"}


def version_key(version):
    if not isinstance(version, str) or not re.fullmatch(VERSION, version):
        raise ValueError("Invalid HyperHDR version")
    parts = tuple(map(int, version.split(".")))
    return parts + (0,) * (4 - len(parts))


def validated_lock(lock):
    version = lock["version"]
    version_key(version)
    if lock["tag"] != "v" + version or set(lock["assets"]) != PLATFORMS.keys():
        raise ValueError("Wrong official HyperHDR release or architectures")
    prefix = f"https://github.com/{UPSTREAM}/releases/download/{lock['tag']}/"
    for arch, suffix in PLATFORMS.items():
        asset = lock["assets"][arch]
        checksum = asset["sha256"]
        if not re.fullmatch(r"[a-f0-9]{64}", checksum):
            raise ValueError(f"Unverified release asset: {arch}")
        url = asset["url"]
        if not url.startswith(prefix) or not re.fullmatch(
            rf"HyperHDR-{VERSION}\.trixie-{suffix}\.deb", url.removeprefix(prefix)
        ):
            raise ValueError(f"Unexpected official asset URL: {arch}")
        file_version = url.removeprefix(prefix).split("-", 2)[1].split(".trixie")[0]
        if version_key(file_version) != version_key(version):
            raise ValueError(f"Asset version differs from release tag: {arch}")
    return {"version": version, "tag": lock["tag"], "assets": lock["assets"]}


def needs_build(root, lock):
    marker = root / PACKAGE_ID / "upstream-image.json"
    if not marker.exists():
        return True
    existing = json.loads(marker.read_text())
    old_key = version_key(existing["version"])
    new_key = version_key(lock["version"])
    if old_key > new_key:
        raise ValueError("Upstream latest would downgrade HyperHDR")
    if old_key == new_key and validated_lock(existing) != lock:
        raise ValueError("Assets changed for an already released version; review before proceeding")
    return old_key < new_key


def replace_line(contents, pattern, replacement):
    new, count = re.subn(pattern, replacement, contents, flags=re.MULTILINE)
    if count != 1:
        raise ValueError(f"Expected exactly one package field: {pattern}")
    return new


def offer(root, lock, image):
    if not re.fullmatch(re.escape(IMAGE) + "@" + DIGEST, image):
        raise ValueError("Unexpected promoted image")
    if not needs_build(root, lock):
        return False

    compose = root / PACKAGE_ID / "docker-compose.yml"
    manifest = root / PACKAGE_ID / "umbrel-app.yml"
    policies = root / "scripts" / "store-updates.json"
    marker = root / PACKAGE_ID / "upstream-image.json"
    compose_old = compose.read_text()
    manifest_old = manifest.read_text()
    if not re.search(r"^port: 18090$", manifest_old, flags=re.MULTILINE):
        raise ValueError("HyperHDR Web port unexpectedly changed")
    gateway = (
        "  app_proxy:\n"
        "    environment:\n"
        "      APP_HOST: mrrioes-hyperhdr_web_1\n"
        "      APP_PORT: 8090\n"
        "      PROXY_AUTH_ADD: 'false'\n"
    )
    if gateway not in compose_old:
        if re.search(r"^  app_proxy:", compose_old, flags=re.MULTILINE):
            raise ValueError("Unexpected existing HyperHDR gateway")
        # Give Umbrel the external port: its gateway provides HTTP and HTTPS
        # on the advertised port, while the app stays HTTP on the bridge.
        # Preserve the app's existing authentication policy and app data.
        compose_old = replace_line(
            compose_old, r"^    ports:\n      - '18090:8090'\n", "",
        )
        compose_old = replace_line(compose_old, r"^services:$", "services:\n" + gateway.rstrip())
    if not re.search(r"^  web:$", compose_old, flags=re.MULTILINE):
        raise ValueError("HyperHDR web service missing")
    old_names = rf"(?:{re.escape(OLD_IMAGE)}|{re.escape(IMAGE)})"
    digest = image.split("@", 1)[1]
    compose_new = replace_line(
        compose_old, rf"^(\s+image:\s*){old_names}:latest@{DIGEST}$",
        rf"\g<1>{IMAGE}:latest@{digest}",
    )
    if OLD_IMAGE in compose_old:
        if re.search(r"^\s+(cap_drop|cap_add|security_opt|privileged|user):", compose_old, flags=re.MULTILINE):
            raise ValueError("Unexpected existing container permission configuration")
        compose_new = replace_line(
            compose_new, rf"^( +)image: {re.escape(IMAGE)}:latest@{DIGEST}$",
            rf"\g<0>\n\g<1>cap_drop: [ALL]\n\g<1>cap_add: [CHOWN, SETUID, SETGID]\n"
            r"\g<1>security_opt: ['no-new-privileges:true']",
        )
    old_app = re.findall(r"^version: '([0-9]+)\.([0-9]+)\.([0-9]+)'$", manifest_old, flags=re.MULTILINE)
    if len(old_app) != 1:
        raise ValueError("Unexpected Umbrel version")
    major, minor, patch = map(int, old_app[0])
    manifest_new = replace_line(manifest_old, r"^version: .+$", f"version: '{major}.{minor}.{patch+1}'")
    manifest_new = replace_line(
        manifest_new, r"^releaseNotes: .+$",
        f"releaseNotes: 'HyperHDR {lock['version']} aus offiziellen Linux-Paketen; Port 18090 über das Umbrel-Gateway.'",
    )
    manifest_new = manifest_new.replace(
        "HyperHDR mit separatem Web- und WebSocket-Port 18090.",
        "HyperHDR über das Umbrel-Gateway auf Port 18090.",
    )
    old_line = "Verwendet das unveränderte Docker-Image nocturno/hyper-hdr."
    if old_line in manifest_new:
        manifest_new = manifest_new.replace(old_line,
            "Verwendet unveränderte offizielle HyperHDR-Linux-Pakete in einem Store-Container.")
    config = json.loads(policies.read_text())
    if config[PACKAGE_ID]["channel"] not in ("watch-latest", "managed-hyperhdr"):
        raise ValueError("Unable to replace unexpected HyperHDR update policy")
    config[PACKAGE_ID] = {
        "upstream": UPSTREAM, "image": IMAGE, "channel": "managed-hyperhdr", "services": ["web"],
    }

    compose.write_text(compose_new)
    manifest.write_text(manifest_new)
    policies.write_text(json.dumps(config, indent=2) + "\n")
    marker.write_text(json.dumps(dict(lock, image=image), indent=2) + "\n")
    return True


def main():
    if len(sys.argv) not in (3, 4):
        raise SystemExit("Usage: promote.py plan LOCK | promote.py offer LOCK IMAGE@DIGEST")
    command = sys.argv[1]
    lock = validated_lock(json.loads(Path(sys.argv[2]).read_text()))
    root = Path.cwd()
    if command == "plan" and len(sys.argv) == 3:
        build = needs_build(root, lock)
        print(f"HyperHDR {lock['version']}: {'build and test' if build else 'already offered'}")
        if output := os.environ.get("GITHUB_OUTPUT"):
            with Path(output).open("a") as fp:
                fp.write(f"build={'yes' if build else 'no'}\n")
    elif command == "offer" and len(sys.argv) == 4:
        print("Updated the Umbrel package." if offer(root, lock, sys.argv[3]) else "Already offered.")
    else:
        raise SystemExit("Invalid promotion command")


if __name__ == "__main__":
    main()
