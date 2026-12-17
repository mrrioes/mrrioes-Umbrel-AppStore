# HyperHDR für Umbrel

Die Kachel öffnet den LAN-Port **18090**. Docker leitet ihn an den Standardport
**8090** im Container weiter. HTTP und WebSocket nutzen denselben direkten
Port. Das Paket öffnet keine Router-Portweiterleitung. Der direkte Port ist
nicht durch das Umbrel-App-Login geschützt; nur im vertrauenswürdigen LAN
oder per zugriffsbeschränktem VPN verwenden, nicht öffentlich freigeben.

## Port ändern

Im Store-Paket in `docker-compose.yml` nur die linke Seite von
`18090:8090` ändern und denselben Wert in `umbrel-app.yml` unter `port`
setzen. Für die Veröffentlichung die Umbrel-Paketversion erhöhen. Änderungen
nur im installierten Umbrel-App-Ordner werden beim Paketupdate überschrieben.

## Daten und Updates

Die Konfiguration liegt lokal in `app-data/mrrioes-hyperhdr/data`. Beim Umzug
das alte Paket und seine Daten als Rückweg behalten. Nicht zwei Instanzen mit
denselben LED-Geräten betreiben. Ein Umzug ersetzt keine Router-, Tessera- oder
Home-Assistant-Konfiguration.

Das erste Paket verwendet bitgleich das bisherige Image von Denny's
HyperHDR 21.0.0.0. Die tägliche Store-Prüfung beobachtet das Docker-Hub-Tag
`latest` und meldet einen neuen Digest zur Prüfung. Sie veröffentlicht kein
unverifiziertes Image. Geprüfte Folgepakete kommen über diesen Umbrel-Store.
