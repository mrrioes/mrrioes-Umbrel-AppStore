# HA-MCP für Umbrel

Der Store folgt stabilen Releases von [homeassistant-ai](https://github.com/homeassistant-ai/ha-mcp/releases). Ab HA-MCP 9.4.0 ist Home Assistant 2026.12 erforderlich. Für [HA-MCP 9.5.0](https://github.com/homeassistant-ai/ha-mcp/releases/tag/v9.5.0) nennt das Upstream-Add-on-Manifest Home Assistant 2026.12.1. Vor dem Update die Home-Assistant-Version prüfen.

## Einrichtung

1. **HA-MCP** installieren oder auf **0.1.1** aktualisieren.
2. Rechtsklick auf die Kachel → **Einstellungen → Erweitert → Umgebungsvariablen**. Unter den von der App vorgeschlagenen Variablen `HOMEASSISTANT_URL` (Basisadresse, ohne `/api`) und `HOMEASSISTANT_TOKEN` (langlebiger Home-Assistant-Token) eintragen. Beide sind bei Neuinstallation leer. Falls eine ältere Umbrel-Version keine Vorschläge anzeigt, lassen sich die beiden Einträge unter **Benutzerdefinierte Variablen** für den Dienst `server` hinzufügen.
3. **Anwenden und neu starten**. Es ist keine `app.env` nötig. Die App erzeugt einen privaten, nach Neustarts stabilen MCP-Pfad.
4. Zum Verbinden eines Clients den automatisch erzeugten Pfad privat im Umbrel-App-Terminal (Dienst `server`) mit `cat ~/.ha-mcp/umbrel-mcp-path` anzeigen. Die MCP-URL lautet `http://<UMBREL-HOST>:18586<PFAD>`; HTTPS verwenden, wenn dein Umbrel-Zugang es anbietet. Ein früher ausdrücklich in `app.env` gesetzter MCP-Pfad bleibt gültig und wird nicht überschrieben; in diesem Fall gibt es keine neu erzeugte Pfaddatei. Mit `/settings` am Ende des privaten Pfads öffnet sich die HA-MCP-Einstellungsseite.

Die App-Kachel nutzt Umbrels Anmeldung. MCP-Clients verwenden den privaten URL-Pfad als Zugangsschlüssel; die vollständige URL wie ein Passwort behandeln. Nur im vertrauenswürdigen LAN oder über einen verschlüsselten Netzzugang nutzen, nicht per Router-Portfreigabe veröffentlichen. Ohne Home-Assistant-Adresse und Token läuft nur die Hinweisseite. Der Token bestimmt die Rechte des Servers in Home Assistant.

Einstellungen und der automatisch erzeugte Pfad liegen im Docker-Volume `state` dieses Compose-Projekts. Das Volume für Migration und Rollback separat sichern; eine Sicherung des App-Datenordners allein deckt es nicht verlässlich ab. Bestehende `app.env`-Konfigurationen aus 0.1.0 bleiben als Rückfall erhalten; in Umbrel gespeicherte Variablen haben Vorrang. Beim Umzug nicht zwei HA-MCP-Server gleichzeitig gegen dieselbe Home-Assistant-Instanz betreiben.
