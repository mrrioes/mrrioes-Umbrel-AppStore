# mrrioes Umbrel native app bridge

The app publishes whole native Umbrel app status to Home Assistant through MQTT.
Switches remain disabled by default and require explicit local opt-ins. It
controls whole Umbrel apps, not individual Docker containers.

## Policy and discovery

The default remains status-only (`AUTO_SWITCHES=false`, `ENABLE_SWITCHES=false`).
An explicit `AUTO_SWITCHES=true` mode derives switch targets only from the most
recent complete, validated Umbrel `list_apps` inventory. It creates switch
entities for stopped apps too. A later complete inventory removes only this
bridge's retained HA discovery configs and its exact retained app state topic
for IDs that disappeared. Empty, malformed, partial, failed, or timed-out lists
never trigger removal. The bridge itself is protected by default. Built-in
infrastructure IDs are status-only unless the separate high-risk
`ALLOW_PROTECTED_SWITCHES=true` option is explicitly selected; exact IDs in
`PROTECTED_APP_IDS` remain protected in all modes. With that opt-in, the Bridge
itself can also be switched. Self-stop cannot be confirmed by the same Bridge:
it returns no success or guessed stopped state and relies on MQTT Last Will for
unavailability. Self-start cannot work after it is stopped because it is no
longer subscribed; use Umbrel's dashboard. This option can also make HA, MQTT,
or Tailscale unavailable and is not appropriate for a live test.
The requested LAN-wide profile is the explicit combination
`AUTO_SWITCHES=true`, `MQTT_ALLOW_ANONYMOUS=true`, and
`ALLOW_UNPROTECTED_COMMANDS=true`; add `ALLOW_PROTECTED_SWITCHES=true` only to
include the built-in critical apps. Those switches do not publish directly to
the WAN and create no host port; commands still require access to the existing
MQTT broker. Any client with that broker access can issue them in this mode.

Commands are accepted only for IDs in the last complete inventory and current
target set. Retained/replayed commands, unknown IDs, protected IDs, overlap,
and unknown/transitional status are rejected. Lifecycle changes are serialized,
based on a fresh status read, and verified by readback; timeout never triggers
a blind retry. Startup and MQTT reconnect only subscribe/poll/publish status.

MQTT anonymous mode (`MQTT_ALLOW_ANONYMOUS=true`) sends no username/password
and hard-disables switch discovery and commands by default. The separate
`ALLOW_UNPROTECTED_COMMANDS=true` setting opts into LAN-wide command trust:
any MQTT client accepted by the anonymous broker may start/stop every exposed
app. It adds no authentication or ACL, opens no port, and assumes MQTT
reachability is limited to a trusted private network. It is off by default.
Authenticated MQTT is also insufficient by itself: `COMMAND_ACL_CONFIRMED` is
a manual assertion only, not
a broker ACL probe. The secure live prerequisite is a dedicated MQTT identity
whose ACL allows this bridge the required HA discovery/state/availability
writes and command-topic subscription, while denying anonymous and unrelated
publishers write access to `umbrel/apps/+/command`. Do not set the assertion
until that exact effective ACL has been verified. On a standard Mosquitto setup
with anonymous publishing enabled, this requires broker-side authorization
work; simply entering bridge credentials does not protect the command topic.
No ACL or broker change is included here.

For infrastructure opt-in, the app setting carries a visible warning. Stopping
HA, MQTT, MCP, or Tailscale can cut the control path or remote access. Recovery
may require starting the app from Umbrel's own dashboard. That is unavailable
when Umbrel/MCP or the Bridge itself is down; HA cannot restart itself while
HA is offline.

## Rollback

The safest immediate rollback is status-only in 0.4.0: set
`AUTO_SWITCHES=false`, `ENABLE_SWITCHES=false`, `ALLOW_PROTECTED_SWITCHES=false`,
and `ALLOW_UNPROTECTED_COMMANDS=false`. On the next complete inventory the
Bridge republishes sensor discovery, clears each current app's retained switch
config, and remains online. The fake-MCP test verifies this transition. A full
Umbrel image downgrade to 0.3.2 was not exercised here; do not remove either
state volume during rollback. Other Umbrel apps are not modified.

## State volume and removal

The Compose file uses a new app-owned named volume `bridge-state-v2`
and the image creates `/data` owned by UID 1000 before dropping privileges.
This leaves the legacy volume untouched. The old root-owned volume from 0.3.1
is not migrated, chowned, or deleted. If its cache is unwritable, valid status
remains online and removal cleanup is skipped. Switching to the new volume
starts a fresh manifest; it cannot identify old removed IDs whose discovery
records were never recorded in a readable manifest. Future removals are
tracked and cleaned once the new volume is in use. Keep the old volume for
rollback; do not promise cleanup of historical stale entities from the legacy
volume without an exact known-ID cleanup plan.

The app has an Umbrel `app_proxy` only; Compose declares no host `ports`, host
network, Docker socket, capabilities, privileged mode, or additional host
mount. The proxy is configured with `PROXY_AUTH_ADD: "true"` and no auth
whitelist. The proxied tile is status-only: it has no credential form and no
configuration POST route. This follows the store's existing HA-MCP pattern of
local app environment settings. The actual proxy/auth behavior still needs
confirmation on the target Umbrel.

The MCP token and broker settings are entered in Umbrel's app settings via
manifest environment fields. They are passed to the container as environment
variables; at-rest encryption is not assumed. The native MCP token retains the
scope Umbrel grants it. The Bridge does not change broker settings.

## Store match and update limitations

The public root `umbrel-app-store.yml` declares store ID `mrrioes`; therefore
the new folder and app ID use `mrrioes-native-app-bridge`. The manifest provides
an app tile icon path and metadata. No `APP_DATA_ROOT` host bind is required:
the ID manifest uses an app-specific Docker named volume, matching the store's
existing HA-MCP persistent-state pattern.

The Store release workflow builds and tests the Bridge image for amd64 and arm64.
After those checks pass, it publishes the multi-architecture image, verifies the
digest, and updates only this app manifest and its Compose image pin.

## Local tests

```sh
python -m unittest -v
docker compose -f test-compose.yml up --abort-on-container-exit --exit-code-from paho-test paho-test
docker compose -f test-compose.yml down --remove-orphans
```

The disposable Paho/Mosquitto test network is Docker-internal and uses no host
port or production credential. Tests verify default read-only discovery,
inventory-bound synthetic switch planning, hard protections, anonymous/ACL
fail-closed behavior, retained and foreign target rejection, no lifecycle
action at startup, and exact removal after complete inventory. The Umbrel MCP URL is entered in Umbrel app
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
- The public Store workflow and app metadata define the release path.
