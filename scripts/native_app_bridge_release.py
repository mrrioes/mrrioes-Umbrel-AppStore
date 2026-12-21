"""Apply a verified native-app-bridge image release to its Store files."""
from __future__ import annotations

import argparse
from pathlib import Path
import re

import yaml


APP_ID = "mrrioes-native-app-bridge"
IMAGE = "ghcr.io/mrrioes/umbrel-native-app-bridge"
REQUIRED_PLATFORMS = {"amd64", "arm64"}
VERSION_RE = re.compile(r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\Z")
DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}\Z")
IMAGE_LINE_RE = re.compile(
    rf"(?m)^(\s*image:\s*){re.escape(IMAGE)}:[^\s]+\s*$"
)
VERSION_LINE_RE = re.compile(r'(?m)^(version:\s*)["\']?[^\r\n"\']+["\']?\s*$')
NOTES_LINE_RE = re.compile(r'(?m)^(releaseNotes:\s*)["\'][^\r\n]*["\']\s*$')


class ReleaseError(ValueError):
    """Raised when a candidate release is not safe to apply."""


def semver(value: str) -> tuple[int, int, int]:
    if not VERSION_RE.fullmatch(value):
        raise ReleaseError("Release version must be a stable x.y.z version")
    return tuple(map(int, value.split(".")))


def require_new_version(current: str, target: str) -> None:
    if semver(target) <= semver(current):
        raise ReleaseError("Workflow VERSION must be greater than the current Store version")


def update_texts(
    manifest_text: str,
    compose_text: str,
    *,
    version: str,
    digest: str,
    platforms: set[str],
    image_available: bool,
) -> tuple[str, str, bool]:
    """Return updated texts; validate every gate before changing either file."""
    new_version = semver(version)
    if not image_available:
        raise ReleaseError("Published image is not anonymously available")
    if not DIGEST_RE.fullmatch(digest):
        raise ReleaseError("Image index digest is invalid")
    if platforms != REQUIRED_PLATFORMS:
        raise ReleaseError("Image index must contain exactly amd64 and arm64")

    current = yaml.safe_load(manifest_text)
    if current.get("id") != APP_ID:
        raise ReleaseError("Store manifest is not the native app bridge")
    old_version = str(current.get("version", ""))
    old_semver = semver(old_version)
    if new_version < old_semver:
        raise ReleaseError("Refusing to downgrade the Store app version")

    compose_match = IMAGE_LINE_RE.search(compose_text)
    manifest_version_match = VERSION_LINE_RE.search(manifest_text)
    notes_match = NOTES_LINE_RE.search(manifest_text)
    if not compose_match or not manifest_version_match or not notes_match:
        raise ReleaseError("Expected app version, release notes, or image pin is missing")
    old_image_ref = compose_match.group(0).split("image:", 1)[1].strip()
    new_image_ref = f"{IMAGE}:{version}@{digest}"
    if new_version == old_semver:
        if old_image_ref == new_image_ref:
            return manifest_text, compose_text, False
        raise ReleaseError("Version already exists with a different image digest")

    notes = f'Verified multi-architecture image release {version}.'
    new_manifest = manifest_text[:manifest_version_match.start()] + (
        manifest_version_match.group(1) + f'"{version}"'
    ) + manifest_text[manifest_version_match.end():]
    # Re-find the release notes in the changed text, then replace only that line.
    notes_match = NOTES_LINE_RE.search(new_manifest)
    new_manifest = new_manifest[:notes_match.start()] + (
        notes_match.group(1) + f'"{notes}"'
    ) + new_manifest[notes_match.end():]
    new_compose = compose_text[:compose_match.start()] + (
        compose_match.group(1) + new_image_ref
    ) + compose_text[compose_match.end():]
    return new_manifest, new_compose, True


def apply_release(repo: Path, **kwargs) -> bool:
    app = repo / APP_ID
    manifest_path = app / "umbrel-app.yml"
    compose_path = app / "docker-compose.yml"
    manifest, compose, changed = update_texts(
        manifest_path.read_text(), compose_path.read_text(), **kwargs
    )
    if changed:
        manifest_path.write_text(manifest)
        compose_path.write_text(compose)
    return changed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--digest", required=True)
    parser.add_argument("--platforms", required=True)
    parser.add_argument("--image-available", action="store_true")
    args = parser.parse_args()
    platforms = set(filter(None, args.platforms.split(",")))
    changed = apply_release(
        args.repo,
        version=args.version,
        digest=args.digest,
        platforms=platforms,
        image_available=args.image_available,
    )
    print("release_files_changed=" + ("true" if changed else "false"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
