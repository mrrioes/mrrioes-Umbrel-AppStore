# Tessera

Umbrel-Paket für [Tessera Screen Manager von MaxGramser](https://github.com/MaxGramser/homeassistant_espscreen). Das Paket baut kein eigenes Tessera-Image. Es startet das unveränderte Image aus dem offiziellen Registry.

## Installieren und Home Assistant verbinden

1. Im mrrioes Umbrel AppStore **Tessera** installieren. Die Kachel ist für Umbrels App-Gateway auf Port 18499 eingerichtet. Der Editor-Port wird nicht direkt veröffentlicht; der Medienport ist standardmäßig nur über Loopback erreichbar.
2. Für die Home-Assistant-Anbindung Tessera stoppen. Im App-Datenverzeichnis (intern normalerweise `/home/umbrel/umbrel/app-data/mrrioes-tessera/data`) in `app.env` den erreichten API-Endpunkt als `HA_API=https://<HA-HOST>/api` eintragen. Für eine rein interne HTTP-Installation die tatsächliche lokale URL inklusive Port und `/api` verwenden.
3. Den lokal angelegten Platzhalter in `token/ha_token` durch einen gültigen Home-Assistant-Token ersetzen. Beide Dateien privat halten, nicht ins Repo übernehmen. Tessera wieder starten.

Tessera speichert seinen Zustand unter `state/`, ESPHome-Profile unter `esphome/`. Bei einer Migration zuerst diese Daten und die private Konfiguration sichern; nicht zwei Installationen gleichzeitig dieselben produktiven Geräte verwalten lassen. USB-Durchreichung und automatische LAN-Erkennung sind nicht eingerichtet.

## Bilder für Displays: einmalige LAN-Freigabe

Standardmäßig bindet der Medienport nur an Host-Loopback 127.0.0.1 mit einem automatisch vergebenen Port. Für Displays Tessera stoppen und im persistenten App-Datenverzeichnis `data/media-bind.conf` eine einzige Zeile mit der tatsächlichen privaten IPv4-Adresse des Umbrel-LAN-Interfaces und einem freien TCP-Port speichern, getrennt durch ein Leerzeichen, beispielsweise `192.168.1.10 8098`. Die Beispieladresse ersetzen. Tessera neu starten; die Adresse muss auf dem Host vorhanden und vom Display erreichbar sein. Das Paket bindet genau diese Adresse und meldet dieselbe URL an Tessera. Ungültige Eingaben verhindern den Start. Existiert der Port bereits, scheitert der Start; einen freien Port wählen. Für abweichende NAT- oder DNS-Setups kann `SCREEN_CAMERA_URL` in `data/app.env` die gemeldete URL überschreiben; die Bindung bleibt an die konfigurierte lokale IPv4-Adresse gebunden.

Der separate Medienport ist nicht durch Umbrels Gateway-Login geschützt: Tessera nutzt für Bilder kurzlebige zufällige Links; weitere Medienpfade können erreichbar sein. Nur in einem vertrauenswürdigen LAN verwenden und keinen Router-Port ins Internet weiterleiten. Rückgängig: Datei `media-bind.conf` entfernen und Tessera neu starten. `app.env` und andere Daten bleiben erhalten.

Beim Upgrade bleibt ein bestehendes `SCREEN_CAMERA_URL` in `data/app.env` vorrangig. Prüfe, ob diese URL weiterhin zum konfigurierten Medienport passt. Eine bisher manuell in der Compose-Datei eingetragene Portfreigabe wird bei einem App-Update ersetzt; lege stattdessen `data/media-bind.conf` wie oben beschrieben an.

## Updates

Tessera-Versionen und Images kommen aus dem [Originalprojekt](https://github.com/MaxGramser/homeassistant_espscreen/releases). Für ein Store-Update den offiziellen Image-Tag und Digest prüfen, die Paketversion in `umbrel-app.yml` erhöhen und den geprüften Stand veröffentlichen. Renovate ist für Vorschläge vorbereitet, aber es wird nichts automatisch installiert.
