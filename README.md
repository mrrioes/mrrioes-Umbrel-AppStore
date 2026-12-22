# mrrioes Umbrel AppStore

Eigene App-Pakete für umbrelOS. Es werden keine Zugangsdaten, produktiven Konfigurationsdateien, App-Daten oder lokalen Docker-Archive eingecheckt.

## Pakete

- **HyperHDR**: [Umbrel-Paket mit separatem Web-Port](./mrrioes-hyperhdr/README.md).

- **YouTube Music Free** – [Musikquelle für die offizielle Music-Assistant-App](./mrrioes-ytmusic/README.md).

- **Caddy**: [Umbrel-Paket und Umzug eines vorhandenen Reverse-Proxys](./mrrioes-caddy/README.md).

- **Quasarr**: [Umbrel-Paket und Einrichtung](./mrrioes-quasarr/README.md). Nutzt das offizielle Image von rix1337.

- **HA-MCP**: [Umbrel-Paket und Einrichtung](./mrrioes-ha-mcp/README.md). Nutzt das Original-Image von homeassistant-ai.

- **Tessera**: [Umbrel-Paket und Home-Assistant-Anbindung](./mrrioes-tessera/README.md). Verwendet das unveränderte Original-Image von MaxGramser.

- **Ankerctl NG**: [Paket und Einbauhinweise](./mrrioes-ankerctl/README.md). 
- **Kamera-Bridge**: optionaler lokaler Begleitcontainer. Die Compose-Ergänzung gehört zum Ankerctl-Paket; das Image und die Konfiguration werden separat auf dem Host bereitgestellt.

- **Umbrel Native App Bridge**: [Statusanzeige nativer Umbrel-Apps in Home Assistant](./mrrioes-native-app-bridge/README.md).

## Updates

Die Basis referenziert das Original-Image als `ghcr.io/fabianringel/ankerctl-ng:latest@sha256:…`. Der Digest legt den freigegebenen Stand fest; der Tag ist die Quelle für die Suche nach neueren Builds. Die Renovate-Konfiguration ist vorbereitet, aber ohne laufenden Renovate-Dienst noch nicht aktiv. Wenn aktiviert, schlägt Renovate Digest-Änderungen als PR vor, ohne sie zu mergen. Für einen nativen Umbrel-Hinweis die Änderung prüfen, die Paketversion in `umbrel-app.yml` erhöhen, Release Notes ergänzen und den geprüften Stand freigeben. Weder das Repo noch Renovate installieren etwas auf Umbrel.

Vor dem ersten Setup: Store-Zugriff, Wiedererkennung der App-ID, Kamera-Ergänzung sowie das Update-Verhalten mit einer Wegwerf-App testen. Kein Produktions-Update während eines Drucks oder parallel zu einer zweiten aktiven Instanz.

## Automatische Container-Updates

Ein neues Store-Paket braucht vor der Aufnahme eine maschinell prüfbare
Originalquelle und einen Updatepfad, der eine neue Umbrel-Paketversion
veröffentlicht. Bevorzugt wird das unveränderte Maintainer-Image. GitHub Actions installiert dabei nichts auf dem Homeserver. Das Anwenden
des Update-Angebots erfolgt weiterhin manuell in Umbrel.

GitHub Actions prüft täglich um 06:23 UTC. Unter **Actions → Weekly Store updates**
lässt sich die Prüfung manuell starten. Der manuelle Start ist standardmäßig
ein Trockenlauf. Ein erfolgreicher Veröffentlichungslauf aktualisiert die Pins
und erhöht die Umbrel-Paketversion. Umbrel kann das Paket danach als Update
anzeigen. Die Installation erfolgt weiterhin in Umbrel.

`scripts/store-updates.json` definiert je Paket das offizielle GitHub-Projekt,
das Registry-Image, den Release-Kanal und die gemeinsam zu aktualisierenden
Dienstnamen. Jeder App-Ordner mit `umbrel-app.yml` wird automatisch erkannt
und seine Compose-Datei geprüft. Fehlt eine geprüfte Update-Richtlinie, nennt
der Verify-Lauf die App als Workflow-Warnung und in der Job-Zusammenfassung;
das Paket wird bis zur Prüfung von Manifest, Compose-Images und Upstream nicht
automatisch aktualisiert. Andere geprüfte Apps werden weiter berücksichtigt.
Für neue Pakete kann die geprüfte Richtlinie als `store-update.json` direkt
im App-Ordner liegen; sie hat dasselbe Objektformat wie ein einzelner Eintrag
in `scripts/store-updates.json` (ohne den äußeren App-ID-Schlüssel). Dieselbe
App darf nicht gleichzeitig in beiden Quellen stehen. Der netzwerkfreie Check
`python3 scripts/store_updates.py --check-coverage` läuft bei Pull Requests und
Pushes auf `main` und schlägt bei fehlender, doppelter oder ungültiger
Richtlinie fehl; er veröffentlicht nichts. Die reguläre Store-Prüfung meldet
fehlende Richtlinien weiterhin und prüft andere Pakete weiter.
Die Native App Bridge wird durch ihren eigenen Build- und Release-Workflow
versorgt; die wöchentliche Prüfung validiert ihren gepinnten Store-Eintrag,
veröffentlicht aber keine eigenen Bridge-Images. Für eine neue Bridge-Version
muss `VERSION` im Bridge-Workflow vor einem Release über der bestehenden
Store-Version liegen. Der Workflow baut und testet beide Architekturen,
veröffentlicht das Image und aktualisiert anschließend Manifest und Pin. Ein
Quellcode-Push ohne erhöhte Version schlägt beim Release-Check fehl; nur
Änderungen an den im Workflow aufgeführten Pfaden starten ihn automatisch.
HA-MCP folgt
stabilen Upstream-Releases ohne feste Versionsobergrenze. Vor der Installation
die Home-Assistant-Anforderung in den Release-Hinweisen prüfen. HA-MCP 9.4.0
setzt Home Assistant 2026.12 voraus. Für 9.5.0 gibt Upstream im Add-on-Manifest
Home Assistant 2026.12.1 an. Weicht die OCI-Revision vom Git-Release-Tag ab,
muss das konkrete Paar aus Revision und Digest separat verifiziert sein.

Ankerctl verwendet den offiziellen Main-Build mit festem Digest und prüft
Kaltstart und Upgrade mit synthetischen Daten in einem internen Docker-Netz.
Für die optionale private Kamera-Bridge fehlt eine verifizierbare öffentliche
Upstream-Registry samt Testdaten. Ihr lokaler Pin bleibt manueller Bestandteil
des Kamera-Overrides. Renovate ist für diesen Store deaktiviert.

Der Veröffentlichungsjob verwendet den GitHub-Bordtoken und einen regulären
Fast-forward-Push. Verweigert eine Branch-Regel den Push, schlägt der Lauf
sichtbar fehl. Der Smoke-Test prüft das Backend direkt. Der authentifizierte
Umbrel-Gateway ist Teil der Prüfung auf einer separaten Umbrel-Instanz.

## Wyoming für Home Assistant

| Umbrel-App | TCP-Port | Voreinstellung |
| --- | --- | --- |
| Wyoming Faster Whisper | 10300 | `small-int8`, Deutsch (`de`), CPU |
| Wyoming Piper | 10200 | `de_DE-thorsten-medium` |

Beide Kacheln stehen für Hintergrunddienste und haben keine Weboberfläche.
In Home Assistant unter **Einstellungen → Geräte & Dienste → Integration
hinzufügen → Wyoming Protocol** jeweils die LAN-IP des Umbrel und den
entsprechenden Port eintragen. Danach Whisper für Sprache-zu-Text und Piper
für Text-zu-Sprache in der gewünschten Assist-Pipeline auswählen.

Wyoming TCP ist unverschlüsselt und unauthentifiziert. Die Ports nur im
vertrauenswürdigen LAN bzw. per Firewall gezielt für Home Assistant freigeben.
Docker veröffentlicht die Ports auf den Host-Schnittstellen. Keine
Router-Portweiterleitung oder öffentliche Freigabe einrichten.

Beim ersten Start laden die Dienste ihre Modelle aus dem Internet in
`models/` unter dem jeweiligen App-Datenverzeichnis. Vor dem Verbinden
den Download abwarten. Für die beiden Modelle und Container mehrere GB
freien Speicher einplanen. Die Modellwahl steht in den Compose-Argumenten
`--model`, `--language` bzw. `--voice`. Die tägliche Store-Prüfung verwendet
stabile OHF-Voice-Releases, offizielle Docker-Hub-Images und deren
BuildKit-Provenienz für amd64 und arm64.
