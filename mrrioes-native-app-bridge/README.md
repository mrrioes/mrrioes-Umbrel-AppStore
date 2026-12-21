# mrrioes Umbrel native app bridge — Store-Paket

Version `0.3.0`, app ID `mrrioes-native-app-bridge`. The package lists whole
native Umbrel apps, not individual Docker containers. Its image is built and
published by the pinned multi-architecture workflow in this repository. For a
release, advance `VERSION` in that workflow. The workflow rejects a version
that is not newer, runs the architecture and integration tests, publishes the
index, then anonymously verifies it before updating this app's Compose digest,
manifest version, and release notes. If verification fails, it does not change
the Store files. An identical version and digest is a no-op. The update job
uses its short-lived `GITHUB_TOKEN`; it adds no user-managed credential.

## Read-only default

`ENABLE_SWITCHES` defaults to `false` and `SWITCHABLE_APP_ID` defaults blank.
The generic package therefore has no app switch target preset. In this mode
the bridge publishes sensors only, does not subscribe to command topics, and
the handler rejects commands even if called directly. A future operator must
explicitly set both Umbrel app settings; production startup fails closed unless
the selected ID is exactly `mrrioes-ankerctl`. It is not broker-configurable.
Tests use only synthetic IDs. Status always comes from Umbrel readback when a
switch pilot is enabled. Retained commands are ignored.

The app has an Umbrel `app_proxy` only; Compose declares no host `ports`, host
network, Docker socket, capabilities, privileged mode, or additional host
mount. The proxy is configured with `PROXY_AUTH_ADD: "true"` and no auth
whitelist. The proxied tile is status-only: it has no credential form and no
configuration POST route. This follows the store's existing HA-MCP pattern of
local app environment settings. The actual proxy/auth behavior still needs
confirmation on the target Umbrel.

The MCP token and broker host/port/user/password are entered in Umbrel's app
settings via the manifest's environment fields. They are passed to the
container as environment variables; the package makes no claim that Umbrel
encrypts those settings at rest. The bridge persists only the app-ID manifest
in its own named Docker volume. Use a dedicated MQTT account with ACLs limited
to `homeassistant/{sensor,switch}/umbrel_native_apps_*/config` and
`umbrel/#`; no broker settings are changed. The native MCP token's scope is
whatever Umbrel grants its account, so the local exact-ID allowlist does not
reduce the token's server-side permissions.

### First setup in status-only mode

Set `UMBREL_MCP_URL` to Umbrel's native MCP `/mcp` endpoint and enter the
existing MCP token. Set `MQTT_HOST`, `MQTT_PORT` (normally `1883`),
`MQTT_ALLOW_ANONYMOUS=true` for an existing broker that accepts anonymous
clients. In anonymous mode, leave both `MQTT_USERNAME` and `MQTT_PASSWORD`
empty; the app rejects any mixed configuration, switch enablement, or target
ID before opening an MQTT connection. Anonymous mode cannot subscribe to
commands or create switch entities. The default remains authenticated mode,
which requires both username and password; it never silently falls back to
anonymous access. Keep `ENABLE_SWITCHES=false` and `SWITCHABLE_APP_ID` empty.
The package itself needs no GitHub or registry token at runtime; only the
existing Umbrel MCP token is required. No new broker account or ACL is created
by the app.

### Rollback

Uninstall the app in Umbrel and remove only its discovery device/entities from
Home Assistant if they remain. The app does not run an uninstall cleanup hook;
retained Home Assistant config topics under
`homeassistant/sensor/umbrel_native_apps_<app-id>/config`, retained state under
`umbrel/apps/<app-id>/state`, and retained `umbrel/availability` can remain in
the existing broker. Clear only these bridge-owned retained topics if a full
rollback is wanted. Compose's named `bridge-state` volume can also remain after
container removal; it contains the cached app inventory only, not service
credentials. Umbrel's retention/removal behavior for app environment settings
was not verified, so remove the MCP token and MQTT credentials from those
settings if they remain. No broker settings or other apps are changed by the
package.

## Store match and update limitations

The public root `umbrel-app-store.yml` declares store ID `mrrioes`; therefore
the new folder and app ID use `mrrioes-native-app-bridge`. The manifest provides
an app tile icon path and metadata. No `APP_DATA_ROOT` host bind is required:
the ID manifest uses an app-specific Docker named volume, matching the store's
existing HA-MCP persistent-state pattern. New volumes inherit UID 1000
ownership from the image. If an older volume is already root-owned, the bridge
still publishes valid status and stays online, logs that its inventory cache
is unavailable, and skips discovery removals until the cache is writable. It
does not change volume ownership or delete stored data.

The current store updater does not manage this self-authored image. The
dedicated repository workflow builds and tests amd64 and arm64 images, then
publishes a version tag and a `latest` tag. After anonymous architecture and
digest verification, its final job updates only this package's Compose pin,
manifest version, and release notes. No private-store or local-import path was
verified on Stephan's Umbrel.

## Local tests

```sh
python -m unittest -v
docker compose -f test-compose.yml up --abort-on-container-exit --exit-code-from paho-test paho-test
docker compose -f test-compose.yml down --remove-orphans
./test-restart.sh
```

The disposable Paho/Mosquitto test network is Docker-internal and uses no host
port or production credential. Tests verify default read-only discovery,
command rejection, opt-in switch command flow, real status readback, retained
command rejection, offline availability, and no deletion after simulated
authentication/timeout failures. The Umbrel MCP URL is entered in Umbrel app
settings, constrained to an HTTP(S) `/mcp` endpoint without embedded
credentials, query or fragment; redirects are rejected. No private host
address is in the public source. Do not use the integration-test broker for
production.

The separate `restart-probe` service uses only synthetic app IDs and a
disposable internal broker. It is intended to be orchestrated by starting the
probe, restarting only the temporary broker container, then restarting only
the temporary probe container. `PROBE_READY`, `RECONNECTED_NO_ACTION`, a
second `PROBE_READY`, and absence of `UNEXPECTED_ACTION` are the expected
observations. This does not emulate an Umbrel manager or a host/daemon reboot.

## Sources read

- Store root metadata and package/update conventions: `umbrel-app-store.yml`,
  `mrrioes-ha-mcp`, Wyoming background services and
  `.github/workflows/store-updates.yml` in the public store's `main` branch.
- Existing app settings example: the store's HA-MCP manifest/README uses
  Umbrel environment fields for local configuration and has an authenticated
  `app_proxy` with no whitelist.
- Existing state persistence example: HA-MCP uses a named Docker volume.
- Umbrel installation and live switching are not part of this package release.
