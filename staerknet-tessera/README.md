# Tessera

Umbrel-Paket für [Tessera Screen Manager von MaxGramser](https://github.com/MaxGramser/homeassistant_espscreen). Das Paket baut kein eigenes Tessera-Image. Es startet das unveränderte Image aus dem offiziellen Registry.

## Installieren und Home Assistant verbinden

1. Im mrrioes Umbrel AppStore **Tessera** installieren. Die Kachel ist für Umbrels App-Gateway auf Port 18499 eingerichtet. Das Paket veröffentlicht weder den Editor- noch den Kamera-Port direkt.
2. Für die Home-Assistant-Anbindung Tessera stoppen. Im App-Datenverzeichnis (intern normalerweise `/home/umbrel/umbrel/app-data/staerknet-tessera/data`) in `app.env` den erreichten API-Endpunkt als `HA_API=https://<HA-HOST>/api` eintragen. Für eine rein interne HTTP-Installation die tatsächliche lokale URL inklusive Port und `/api` verwenden.
3. Den lokal angelegten Platzhalter in `token/ha_token` durch einen gültigen Home-Assistant-Token ersetzen. Beide Dateien privat halten, nicht ins Repo übernehmen. Tessera wieder starten.

Tessera speichert seinen Zustand unter `state/`, ESPHome-Profile unter `esphome/`. Bei einer Migration zuerst diese Daten und die private Konfiguration sichern; nicht zwei Installationen gleichzeitig dieselben produktiven Geräte verwalten lassen. Direkte Bildabrufe von Displays (Port 8098), USB-Durchreichung und LAN-Erkennung sind in diesem Paket nicht eingerichtet.

## Updates

Tessera-Versionen und Images kommen aus dem [Originalprojekt](https://github.com/MaxGramser/homeassistant_espscreen/releases). Für ein Store-Update den offiziellen Image-Tag und Digest prüfen, die Paketversion in `umbrel-app.yml` erhöhen und den geprüften Stand veröffentlichen. Renovate ist für Vorschläge vorbereitet, aber es wird nichts automatisch installiert.
