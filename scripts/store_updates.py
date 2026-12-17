"""Resolve and validate updates for explicitly configured Store packages."""
from base64 import b64decode
from functools import cache
import hashlib
import json
import os
from pathlib import Path
import re
from shutil import copytree
import subprocess
from tempfile import TemporaryDirectory
from time import sleep, time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

import yaml


DIGEST = r"sha256:[0-9a-f]{64}"
REVISION = r"[0-9a-f]{40}"
VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
PLATFORMS = {"linux/amd64", "linux/arm64"}
PREFIX = "org.opencontainers.image."


API_TOKEN = "STORE_GITHUB_API_TOKEN"
MAX_RATE_LIMIT_WAIT = 75


class NoRedirects(HTTPRedirectHandler):
    """Keep the Authorization header on the configured HTTPS origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def run(*args, env=None, **kwargs):
    child_env = dict(os.environ if env is None else env)
    child_env.pop(API_TOKEN, None)
    return subprocess.check_output(args, text=True, env=child_env, **kwargs)


def rate_limit_wait(error):
    if error.code not in (403, 429):
        return None
    headers = error.headers
    primary = headers.get("X-RateLimit-Remaining") == "0"
    retry_after = headers.get("Retry-After", "")
    if (error.code == 403 and not primary and not retry_after
            and b"rate limit" not in error.read(8192).lower()):
        return None
    reset = headers.get("X-RateLimit-Reset", "")
    if primary and not reset.isdecimal():
        return MAX_RATE_LIMIT_WAIT + 1
    waits = [1]
    if primary:
        waits.append(int(reset) - time() + 1)
    if retry_after:
        waits.append(int(retry_after) if retry_after.isdecimal() else MAX_RATE_LIMIT_WAIT + 1)
    elif not primary:
        waits.append(60)
    return max(waits)


@cache
def api(upstream, endpoint):
    headers = {"Accept": "application/vnd.github+json"}
    if token := os.getenv(API_TOKEN):
        headers["Authorization"] = f"Bearer {token}"
    request = Request(f"https://api.github.com/repos/{upstream}/{endpoint}", headers=headers)
    opener = build_opener(NoRedirects())
    for attempt in range(2):
        try:
            with opener.open(request, timeout=30) as response:
                return json.load(response)
        except HTTPError as error:
            with error:
                delay = rate_limit_wait(error)
            if delay is None:
                raise
            if attempt or delay > MAX_RATE_LIMIT_WAIT:
                raise SystemExit("GitHub API rate limited; deferring to the next run.") from None
            print("::warning::GitHub API rate limited; retrying once after the required wait.")
            sleep(delay)


def version(value):
    if not re.fullmatch(VERSION, value):
        raise ValueError(f"Unsupported version: {value!r}")
    return tuple(map(int, value.split(".")))


def release_tag(releases, channel, current, ceiling):
    candidates = []
    for release in releases:
        tag = release["tag_name"]
        if (release["draft"] or release["prerelease"]
                or not re.fullmatch(re.escape(channel) + VERSION, tag)):
            continue
        candidate = tag.removeprefix(channel)
        if ceiling and version(candidate) > version(ceiling):
            print(f"::warning::Release {candidate} exceeds reviewed ceiling {ceiling}")
        elif version(candidate) > version(current):
            candidates.append(candidate)
    return max(candidates, key=version, default=None)


def provenance(configs, upstream):
    if not PLATFORMS <= configs.keys():
        raise ValueError("Required amd64/arm64 manifests missing")
    revisions = set()
    for platform in PLATFORMS:
        labels = configs[platform]["config"]["Labels"]
        if labels.get(PREFIX + "source", "").lower().rstrip("/") != (
            "https://github.com/" + upstream.lower()
        ):
            raise ValueError(f"Unexpected OCI source on {platform}")
        revision = labels.get(PREFIX + "revision", "")
        if not re.fullmatch(REVISION, revision):
            raise ValueError(f"Missing OCI revision on {platform}")
        revisions.add(revision)
    if len(revisions) != 1:
        raise ValueError("Platform revisions disagree")
    return revisions.pop()


def buildkit_revision(configs, attestations, upstream):
    if not PLATFORMS <= configs.keys() or not PLATFORMS <= attestations.keys():
        raise ValueError("Required image platforms or BuildKit attestations missing")
    labels = {}
    for platform in PLATFORMS:
        definition = attestations[platform]["SLSA"]["buildDefinition"]
        args = definition["externalParameters"]["request"]["root"]["request"]["args"]
        labels[platform] = {"config": {"Labels": {
            PREFIX + "source": args["vcs:source"],
            PREFIX + "revision": args["vcs:revision"],
        }}}
    return provenance(labels, upstream)


def image_digest(ref):
    output = run("docker", "buildx", "imagetools", "inspect", ref)
    matches = re.findall(rf"^Digest:\s+({DIGEST})$", output, re.MULTILINE)
    if len(matches) != 1:
        raise ValueError("Could not resolve OCI image index")
    return matches[0]


def inspect(ref):
    digest = image_digest(ref)
    # Inspect metadata by digest so a moving tag cannot mix two builds.
    pinned = ref.split("@", 1)[0] + "@" + digest
    configs = json.loads(run("docker", "buildx", "imagetools", "inspect", pinned,
                             "--format", "{{json .Image}}"))
    return digest, configs


def release_arch_tags(image, tag):
    """Match the official versioned index to the upstream per-architecture tags."""
    digest = image_digest(f"{image}:{tag}")
    manifest = json.loads(run("docker", "buildx", "imagetools", "inspect",
                              f"{image}@{digest}", "--raw"))
    for platform in sorted(PLATFORMS):
        os_name, arch = platform.split("/")
        matches = [entry["digest"] for entry in manifest["manifests"]
                   if entry.get("platform", {}).get("os") == os_name
                   and entry.get("platform", {}).get("architecture") == arch]
        if len(matches) != 1 or matches[0] != image_digest(f"{image}:{tag}-{arch}"):
            raise ValueError(f"Official release architecture digest mismatch: {platform}")
    return digest


def caddy_release(recipe, current):
    """Choose the newest versioned Alpine tag from Docker Official Images."""
    selected = {}
    for stanza in re.split(r"\n\s*\n", recipe):
        fields = {}
        for line in stanza.splitlines():
            if match := re.match(r"^(Tags|GitRepo|GitCommit|Directory|Architectures):\s*(.+)$", line):
                fields[match[1]] = match[2].strip()
        if fields.get("GitRepo", "").rstrip("/").removesuffix(".git") != "https://github.com/caddyserver/caddy-docker":
            continue
        if not re.fullmatch(REVISION, fields.get("GitCommit", "")):
            continue
        if not re.fullmatch(r"[0-9]+\.[0-9]+/alpine", fields.get("Directory", "")):
            continue
        if not {"amd64", "arm64v8"} <= {a.strip() for a in fields.get("Architectures", "").split(",")}:
            continue
        for tag in fields.get("Tags", "").split(","):
            match = re.fullmatch(rf"({VERSION})-alpine", tag.strip())
            if match and version(match[1]) > version(current.removesuffix("-alpine")):
                selected[match[1]] = (fields["GitCommit"], fields["Directory"])
    if not selected:
        return None
    latest = max(selected, key=version)
    return (latest + "-alpine", *selected[latest])


def caddy_platforms(index, tag, revision, directory):
    expected_source = f"https://github.com/caddyserver/caddy-docker.git#{revision}:{directory}"
    valid = set()
    for entry in index["manifests"]:
        platform = entry.get("platform", {})
        name = f"{platform.get('os')}/{platform.get('architecture')}"
        if name not in PLATFORMS:
            continue
        labels = entry.get("annotations", {})
        if (name in valid or labels.get(PREFIX + "source") != expected_source
                or labels.get(PREFIX + "revision") != revision
                or labels.get(PREFIX + "version") != tag):
            raise ValueError(f"Unexpected official Caddy image provenance for {name}")
        valid.add(name)
    if not PLATFORMS <= valid:
        raise ValueError("Required official Caddy image platforms missing")


def candidate(policy, current):
    upstream, image, channel = (policy[key] for key in ("upstream", "image", "channel"))
    tag, old_digest = current.split("@")
    if channel == "dockerhub-release":
        if (upstream, image) != ("cloudwerxlabs/x-tracks", "docker.io/cloudwerxlabs/x-tracks"):
            raise ValueError("Unexpected Docker Hub release source")
        target = dockerhub_release(upstream, tag)
        if target is None:
            return None
        new_tag, advertised_digest = target
        digest = image_digest(f"{image}:{new_tag}")
        if digest != advertised_digest:
            raise ValueError("Docker Hub index digest changed during verification")
        index = json.loads(run("docker", "buildx", "imagetools", "inspect",
                               f"{image}@{digest}", "--raw"))
        platforms = {f"{m.get('platform', {}).get('os')}/{m.get('platform', {}).get('architecture')}"
                     for m in index.get("manifests", [])}
        if not PLATFORMS <= platforms:
            raise ValueError("Required amd64/arm64 image platforms missing")
        patch = Path('mrrioes-xtracks/patch-recording.cjs').resolve()
        run('docker', 'run', '--rm', '--network', 'none', '--entrypoint', 'node',
            '--mount', f'type=bind,src={patch},dst=/opt/umbrel/patch-recording.cjs,readonly',
            f'{image}@{digest}', '/opt/umbrel/patch-recording.cjs', '--check')
        return f"{new_tag}@{digest}", new_tag
    if channel == "official-caddy-alpine":
        if (upstream, image) != ("docker-library/official-images", "docker.io/library/caddy"):
            raise ValueError("Unexpected Caddy official image source")
        recipe = api(upstream, "contents/library/caddy")
        if recipe["encoding"] != "base64":
            raise ValueError("Unexpected Caddy official recipe encoding")
        release = caddy_release(b64decode(recipe["content"]).decode(), tag)
        if release is None:
            return None
        target, revision, directory = release
        digest = image_digest(f"{image}:{target}")
        index = json.loads(run("docker", "buildx", "imagetools", "inspect",
                               f"{image}@{digest}", "--raw"))
        caddy_platforms(index, target, revision, directory)
        return f"{target}@{digest}", target.removesuffix("-alpine")
    if channel == "rolling":
        if tag != "latest":
            raise ValueError("Unexpected rolling tag")
        digest, configs = inspect(image + ":latest")
        revision = provenance(configs, upstream)
        if digest == old_digest:
            return None
        branch = api(upstream, "branches/main")["commit"]["sha"]
        if revision != branch or any(
            configs[p]["config"]["Labels"].get(PREFIX + "version") != "main"
            for p in PLATFORMS
        ):
            raise ValueError("Rolling image is not the current upstream main build")
        _, previous = inspect(f"{image}:{current}")
        old_revision = provenance(previous, upstream)
        comparison = api(upstream, f"compare/{old_revision}...{revision}")
        if old_revision != revision and comparison["status"] != "ahead":
            raise ValueError("Rolling build is not a forward update")
        return f"latest@{digest}", f"Main {revision[:12]}"

    tag = release_tag(api(upstream, "releases?per_page=100"), channel, tag,
                      policy.get("max_release"))
    if tag is None:
        return None
    if policy.get("provenance") == "release-arch-tags":
        digest = release_arch_tags(image, tag)
        return f"{tag}@{digest}", tag
    digest, configs = inspect(f"{image}:{tag}")
    if policy.get("provenance") == "buildkit":
        pinned = f"{image}:{tag}@{digest}"
        attestations = json.loads(run("docker", "buildx", "imagetools", "inspect",
                                      pinned, "--format", "{{json .Provenance}}"))
        revision = buildkit_revision(configs, attestations, upstream)
    else:
        revision = provenance(configs, upstream)
    source = api(upstream, f"commits/{channel}{tag}")["sha"]
    reviewed = policy.get("reviewed_builds", {}).get(tag)
    if revision != source and reviewed != {"revision": revision, "digest": digest}:
        raise ValueError("Image revision differs from official release tag")
    return f"{tag}@{digest}", tag


def dockerhub_release(upstream, current):
    """Use numbered Docker Hub releases; never follow untrusted next URLs."""
    version(current)
    releases = []
    for page in range(1, 11):
        url = f"https://hub.docker.com/v2/repositories/{upstream}/tags?page_size=100&page={page}"
        with build_opener(NoRedirects()).open(Request(url), timeout=30) as response:
            data = json.load(response)
        for item in data["results"]:
            name, digest = item.get("name", ""), item.get("digest", "")
            if re.fullmatch(VERSION, name) and version(name) > version(current):
                if not re.fullmatch(DIGEST, digest):
                    raise ValueError(f"Missing index digest for {name}")
                releases.append((name, digest))
        if not data.get("next"):
            return max(releases, key=lambda item: version(item[0]), default=None)
    raise ValueError("Docker Hub tag listing exceeds page limit")


def update(package, policy):
    compose_path = package / "docker-compose.yml"
    manifest_path = package / "umbrel-app.yml"
    compose_text = compose_path.read_text()
    manifest_text = manifest_path.read_text()
    compose = yaml.safe_load(compose_text)
    manifest = yaml.safe_load(manifest_text)
    if manifest["id"] != package.name:
        raise ValueError("Unexpected package ID")
    image = policy["image"]
    services = compose["services"]
    coupled = {name for name, service in services.items()
               if service.get("image", "").startswith(image + ":")}
    if coupled != set(policy["services"]):
        raise ValueError("Unexpected coupled services")
    pins = {services[name]["image"] for name in coupled}
    if len(pins) != 1:
        raise ValueError("Coupled images disagree")
    old = pins.pop()
    current = old.removeprefix(image + ":")
    valid_tag = rf"{VERSION}-alpine" if policy.get("channel") == "official-caddy-alpine" else rf"(?:latest|{VERSION})"
    if not re.fullmatch(rf"{valid_tag}@{DIGEST}", current):
        raise ValueError("Current image is not pinned")
    result = candidate(policy, current)
    if result is None:
        return
    pin, label = result
    updated = compose_text.replace(old, f"{image}:{pin}")
    expected = yaml.safe_load(compose_text)
    for name in coupled:
        expected["services"][name]["image"] = f"{image}:{pin}"
    if yaml.safe_load(updated) != expected:
        raise ValueError("Unexpected Compose changes")

    major, minor, patch = version(manifest["version"])
    new_version = f"{major}.{minor}.{patch + 1}"
    notes = f"Offizielles Container-Update: {label}."
    new_manifest = re.sub(r"^version:.*$", f"version: '{new_version}'",
                          manifest_text, flags=re.MULTILINE)
    new_manifest = re.sub(r"^releaseNotes:.*$", f"releaseNotes: '{notes}'",
                          new_manifest, flags=re.MULTILINE)
    if yaml.safe_load(new_manifest) != dict(manifest, version=new_version, releaseNotes=notes):
        raise ValueError("Unexpected Umbrel manifest changes")
    compose_path.write_text(updated)
    manifest_path.write_text(new_manifest)


def validate(package):
    with TemporaryDirectory() as tmp:
        if package.name == "mrrioes-tessera":
            # Umbrel's exports.sh creates this file at runtime. Simulate its
            # default in a throwaway package copy, never in the checkout.
            package = copytree(package, Path(tmp) / package.name)
            (package / "media-runtime.env").write_text("SCREEN_CAMERA_URL=\n")
        override = Path(tmp) / "proxy.yml"
        override.write_text("services:\n  app_proxy:\n    image: app-proxy-config-only\n")
        env = dict(os.environ, APP_DATA_DIR=str(package.resolve()), APP_DATA_ROOT=tmp,
                   APP_PASSWORD="synthetic-test-password")
        path = package / "docker-compose.yml"
        args = ["docker", "compose", "-f", str(path)]
        if "app_proxy" in yaml.safe_load(path.read_text())["services"]:
            args.extend(("-f", str(override)))
        run(*args, "config", "--quiet", env=env)


def main():
    policies = json.loads(Path("scripts/store-updates.json").read_text())
    packages = {p.parent for p in Path(".").glob("*/umbrel-app.yml")}
    for package in sorted(packages):
        if package.name not in policies:
            print(f"::warning::No update policy for {package}")
            continue
        update(package, policies[package.name])
        validate(package)
    run("git", "diff", "--check")
    diff = run("git", "diff", "--binary", "HEAD")
    fingerprint = hashlib.sha256(diff.encode()).hexdigest() if diff else "none"
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            print(f"fingerprint={fingerprint}", file=output)
    print(f"Update fingerprint: {fingerprint}")


if __name__ == "__main__":
    main()
