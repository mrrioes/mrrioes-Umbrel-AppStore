# Ankerctl NG

The Umbrel app ID is `mrrioes-ankerctl`; its persistent app data remains under `data/`. The authenticated Umbrel gateway continues to use port 18470 and does not expose the backend port 4470. The upstream Ankerctl server remains pinned and is updated by the existing daily updater.

## Optional camera-to-MQTT bridge

The app now starts a separate, restricted `camera-relay` service as part of the normal Compose lifecycle. It requests JPEG frames from Ankerctl's authenticated `/api/camera/frame` endpoint over the private app network and publishes them with QoS 1 to a configured MQTT broker over TLS. It does not access the printer directly, use raw sockets, publish a host port, or provide a web UI.

The bridge is idle when `camera-bridge/config/mqtt-relay.json` is absent, so a regular install needs no camera or MQTT configuration. To enable it, place this private JSON file under the app's data directory and make it readable by UID 1000 (mode `0600`):

```json
{
  "broker": "mqtt.example.lan",
  "port": 8883,
  "topic": "camera/ankerctl/frame",
  "username": "mqtt-user",
  "password": "replace-with-a-private-password"
}
```

The bridge uses the container's system CA store for MQTT TLS and requires a broker certificate trusted by that store. Configure the broker name so it matches the certificate. The broker must be reachable from the app network. It publishes only the JPEG payload to the configured topic, without retain, and reports only `idle`, `published`, or generic `error` state in `camera-bridge/status/mqtt-relay-status.json`; credentials and exception details are not logged. The app key is provided internally from Umbrel's generated `APP_PASSWORD` and is not written to the public package.

The image is pinned by immutable OCI index digest and contains amd64 and arm64 builds. The app starts the bridge after the Ankerctl service starts; the worker retries on later intervals if the API is not ready yet. The first enabled run downloads no models and does not require an external bridge image. Existing Ankerctl `config/`, `captures/`, and `logs/` data is retained. The initializer also prepares the two bridge directories for UID/GID 1000 on install and update.

Back up the Umbrel app data directory before upgrades as usual. Keep MQTT credentials local and never commit `app.env` or `mqtt-relay.json` to a public repository.
