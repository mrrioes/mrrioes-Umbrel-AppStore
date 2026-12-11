# Ankerctl NG

Die dauerhafte App-ID lautet `mrrioes-ankerctl`. Umbrel ordnet App-Daten der ID zu; Installationen mit abweichenden App-IDs werden deshalb nicht automatisch übernommen. Vor dem Wechsel die vorhandenen Daten sichern und gezielt in das neue App-Datenverzeichnis übernehmen. Die alte Installation bis zur Abnahme als Rückweg behalten. Der sichtbare Name ist **Ankerctl NG**. Umbrels authentifizierter Gateway nutzt Port 18470; der Backend-Port 4470 wird nicht am Host veröffentlicht.

## Voraussetzungen auf dem Host

Eine leere Erstinstallation benötigt keine private `app.env`. Umbrel liefert über `APP_PASSWORD` auf dem Host einen individuellen API-Schlüssel. Erst bei der Migration die private Datei `app.env` unter `APP_DATA_ROOT` bereitstellen; sie überschreibt den Standard. Die vorhandene Ankerctl-Konfiguration und Datenbank bleiben unter `config/`. Umbrel legt bei der Erstinstallation die drei Mount-Verzeichnisse `config/`, `captures/` und `logs/` an. Ein kurzlebiger Vorbereitungsdienst setzt den Eigentümer dieser drei Verzeichnisse und ihres Inhalts auf UID/GID 1000, auch bei Updates. Der App-Prozess läuft anschließend unprivilegiert. Bei der Übernahme die vorhandenen Daten zuerst sichern und den Zielpfad prüfen.

Zusätzlich für die Kamera:
- `camera-bridge/config/bridge.json` privat bereitstellen; Snapshot-Ziel über Loopback auf Port 4470. Der API-Schlüssel der Bridge muss mit Ankerctl übereinstimmen.
- `camera-bridge/status/` als beschreibbares Verzeichnis bereitstellen. Bridge-Konfiguration und Verzeichnisse nicht für andere Konten freigeben.
- Lokales amd64-Image `local/anker-camera-bridge:1` separat aus dem geprüften privaten Docker-Archiv importieren. Erwartete Image-ID: `sha256:31875ef653a8cd5038f0166a2564b0e6133cd44b049a354a2300f350a07cbb1d`. Archiv-SHA-256: `0f8cd2073bfd0500d7de55f8fb77c376813817b59fe4cb6696d49ca832363753`.
- `compose.camera.yml` ist eine Ergänzung zum Basispaket, **kein** von Umbrel automatisch geladenes Override. Den zusätzlichen Dienst bei gestoppter App in die tatsächlich von Umbrel verwendete Compose-Konfiguration übernehmen und die resultierende Konfiguration kontrollieren, bevor die App gestartet wird.

Die Bridge ist absichtlich nicht Teil der Basisdatei, weil der Store lokale Images beim Installieren oder Aktualisieren nicht zuverlässig wie normale Compose-Starts behandelt. Nach einem Store-Update prüfen, ob die Bridge-Konfiguration erhalten geblieben ist. Nicht davon ausgehen, dass ein Update eine gestoppte App gestoppt lässt. Vor einem Live-Test, der den Drucker erreichen darf, die andere Ankerctl-Instanz ausschließen.

## Kamera-Bridge im App-Lifecycle (Entwurf)

Eine veröffentlichbare Bridge gehört als Dienst in die normale
`docker-compose.yml`. Umbrel verwendet diese Datei für Installation,
Start, Stopp und Update. Die separate `compose.camera.yml` ist das
bestehende lokale Override. Umbrels Image-Inventar wertet auch
deaktivierte Compose-Profile aus, daher ist ein Profil mit lokalem
Image keine Lösung für ein öffentliches Paket.

Für den regulären Dienst wird ein verteilbares, per Digest fixiertes
Registry-Image benötigt. Der Dienst teilt das Netzwerk mit `server`,
veröffentlicht keinen Host-Port und liest private Konfiguration aus dem
bestehenden App-Datenpfad. Fehlt die Konfiguration, bleibt der Dienst
ohne Druckerzugriff im Leerlauf. Eine vorhandene Konfiguration muss
weiterhin lokal bleiben. Startkommando, erforderliche Berechtigungen,
Schreibpfade und unterstützte Architekturen sind am tatsächlichen
Bridge-Image zu prüfen.

Vor Freigabe mit leerem App-Datenverzeichnis und mit synthetischer
Konfiguration über den Umbrel-Startpfad testen. Der Test umfasst den
Ankerctl-Healthcheck, den Snapshot-Upload gegen einen lokalen Stub sowie
Stoppen und Aktualisieren beider Dienste. Der öffentliche Basisdienst
muss beim Fehlen einer privaten Konfiguration normal starten.

Der unabhängige Entwurf unter `camera-relay/` verwendet den öffentlichen
Ankerctl-Endpunkt `/api/camera/frame` im App-Netzwerk und veröffentlicht
JPEG-Bytes mit QoS 1 an einen TLS-gesicherten MQTT-Broker. Die private
Datei `camera-bridge/config/mqtt-relay.json` enthält `broker`, optional
`port` (Standard 8883), `topic`, `username` und `password`. Ohne diese
Datei wartet der Worker. Die Datei muss mit Modus 0600 für UID 1000 lesbar sein. Der lokale Status meldet `idle`, `published`
oder `error`. Das neue Format lässt die bisherige Konfiguration und
deren Statusdateien unangetastet. Der lokale Image-Tag im Entwurf muss
vor einer Store-Freigabe durch einen abrufbaren Digest ersetzt werden.
