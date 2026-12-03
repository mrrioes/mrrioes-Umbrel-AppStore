# HA-MCP für Umbrel

Eigenständiges Umbrel-Paket für das [Originalprojekt](https://github.com/homeassistant-ai/ha-mcp).
Kein Home-Assistant-OS und kein Add-on nötig. Das Paket nutzt zunächst [9.3.0](https://github.com/homeassistant-ai/ha-mcp/releases/tag/v9.3.0) für Home Assistant 2026.11. Upstream 9.4.0 setzt Home Assistant 2026.12 voraus.

## Einrichtung

1. **HA-MCP** aus dem Store installieren. Die Umbrel-Kachel auf Port **18586** zeigt zunächst einen Einrichtungshinweis. Haus und Zima werden dadurch nicht verbunden.
2. Im App-Datenordner `data` (`APP_DATA_ROOT`) der App `mrrioes-ha-mcp` die Datei `app.env` lokal mit Dateimodus 0600 anlegen. Keinen vorhandenen Token aus GitHub oder dem Chat übernehmen. Für das letzte Feld 64 zufällige Hexzeichen mit `openssl rand -hex 32` erzeugen und an `/private_` anhängen. Die Platzhalter vollständig ersetzen.

   ```dotenv
   HOMEASSISTANT_URL=https://<HA-ADRESSE>
   HOMEASSISTANT_TOKEN=<LANGLEBIGER-HA-TOKEN>
   MCP_SECRET_PATH=/private_<64-ZUFÄLLIGE-HEXZEICHEN>
   ```

3. App über Umbrel stoppen und neu starten, damit der Container mit der neuen Umgebung angelegt wird. Zeigt die Kachel weiterhin den Einrichtungshinweis, App-Startprotokoll und Dateipfad lokal prüfen; bei einem unverändert bestehenden Container ist eine Neuerstellung des Containers nötig, keine Neuinstallation oder Datenlöschung.
4. MCP-Client auf Streamable HTTP mit `http://<UMBREL-HOST>:18586/private_<…>` einstellen. Nur im vertrauenswürdigen LAN oder über einen verschlüsselten Netzzugang nutzen; für andere Netze HTTPS mit Zugriffsbegrenzung einsetzen. Nicht per Routerfreigabe ins Internet stellen. Einstellungen: denselben Pfad um `/settings` ergänzen. Ein Browser-GET am reinen MCP-Endpunkt kann mit 405 antworten; für den Funktionstest einen MCP-Client verwenden.

Der Umbrel-Login schützt die Kachel. Anfragen auf `/private_…` dürfen den Umbrel-Login passieren, damit MCP-Clients ohne Browser-Cookie arbeiten; dort schützt der zufällige URL-Pfad des Originalservers. Die vollständige URL wie ein Passwort behandeln, auch in Protokollen. Der HA-Token bestimmt, welche Rechte MCP in HA hat. Ohne gültig formatierte lokale Konfiguration startet nur der Hinweis, kein MCP-Server. Es wird kein Docker-Port am Backend direkt veröffentlicht.

Der Serverzustand liegt im Docker-Volume `state` dieses Compose-Projekts. Für Migration oder Rollback die lokalen Einstellungen über die HA-MCP-Oberfläche exportieren bzw. das Volume separat sichern und `app.env` privat sichern. Eine Umbrel-Sicherung von `data` allein deckt das Docker-Volume nicht verlässlich ab. Beim Umzug nicht beide Server gleichzeitig gegen dieselbe Home-Assistant-Instanz betreiben. Erst einen lesenden Client-Test ausführen. Für native Update-Hinweise das Upstream-Image und die Paketversion gemeinsam aktualisieren.
