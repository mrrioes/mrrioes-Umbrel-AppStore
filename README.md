# mrrioes Umbrel AppStore

Eigene App-Pakete für umbrelOS. Es werden keine Zugangsdaten, produktiven Konfigurationsdateien, App-Daten oder lokalen Docker-Archive eingecheckt.

## Pakete

- **HA-MCP**: [Umbrel-Paket und Einrichtung](./mrrioes-ha-mcp/README.md). Nutzt das Original-Image von homeassistant-ai.

- **Tessera**: [Umbrel-Paket und Home-Assistant-Anbindung](./mrrioes-tessera/README.md). Verwendet das unveränderte Original-Image von MaxGramser.

- **Ankerctl NG**: [Paket und Einbauhinweise](./mrrioes-ankerctl/README.md). 
- **Kamera-Bridge**: optionaler lokaler Begleitcontainer. Die Compose-Ergänzung gehört zum Ankerctl-Paket; das Image und die Konfiguration werden separat auf dem Host bereitgestellt.

## Updates

Die Basis referenziert das Original-Image als `ghcr.io/fabianringel/ankerctl-ng:latest@sha256:…`. Der Digest legt den freigegebenen Stand fest; der Tag ist die Quelle für die Suche nach neueren Builds. Die Renovate-Konfiguration ist vorbereitet, aber ohne laufenden Renovate-Dienst noch nicht aktiv. Wenn aktiviert, schlägt Renovate Digest-Änderungen als PR vor, ohne sie zu mergen. Für einen nativen Umbrel-Hinweis die Änderung prüfen, die Paketversion in `umbrel-app.yml` erhöhen, Release Notes ergänzen und den geprüften Stand freigeben. Weder das Repo noch Renovate installieren etwas auf Umbrel.

Vor dem ersten Setup: Store-Zugriff, Wiedererkennung der App-ID, Kamera-Ergänzung sowie das Update-Verhalten mit einer Wegwerf-App testen. Kein Produktions-Update während eines Drucks oder parallel zu einer zweiten aktiven Instanz.
