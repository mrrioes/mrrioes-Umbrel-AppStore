#!/usr/bin/env python3
"""Resolve both official Debian assets from one stable HyperHDR GitHub release."""
import json
import os
import re
import sys
import urllib.request

PROJECT = "awawa-dev/HyperHDR"
API = f"https://api.github.com/repos/{PROJECT}"
DOWNLOAD = f"https://github.com/{PROJECT}/releases/download"
PLATFORMS = {"amd64": "x86_64", "arm64": "aarch64"}
TAG = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+(?:\.[0-9]+)?\Z")
DIGEST = re.compile(r"sha256:([a-f0-9]{64})\Z")


def resolve(release):
    tag = release["tag_name"]
    if not TAG.fullmatch(tag) or release["draft"] is not False or release["prerelease"] is not False:
        raise ValueError(f"Not a stable release: {tag!r}")
    version = tag[1:]
    package_version = ".".join(version.split(".")[:3])
    assets = {}
    for arch, suffix in PLATFORMS.items():
        name = f"HyperHDR-{package_version}.trixie-{suffix}.deb"
        matches = [a for a in release["assets"] if a["name"] == name]
        if len(matches) != 1:
            raise ValueError(f"Expected one official release asset named {name}")
        asset = matches[0]
        expected_url = f"{DOWNLOAD}/{tag}/{name}"
        digest = DIGEST.fullmatch(asset.get("digest") or "")
        if asset["state"] != "uploaded" or asset["browser_download_url"] != expected_url or not digest:
            raise ValueError(f"Missing digest, incomplete upload, or unexpected URL for {name}")
        assets[arch] = {"url": expected_url, "sha256": digest.group(1)}
    return {"version": version, "tag": tag, "assets": assets}


def main():
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "mrrioes-umbrel-hyperhdr-image",
    }
    # Never authorize the separate release-asset download, which redirects to GitHub's CDN.
    if token := os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(f"{API}/releases/latest", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            lock = resolve(json.load(reply))
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(f"Could not resolve upstream HyperHDR: {error}", file=sys.stderr)
        return 1
    print(json.dumps(lock, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
