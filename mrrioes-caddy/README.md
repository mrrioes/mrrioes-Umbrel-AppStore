# Caddy für Umbrel

Nutzt direkt das [offizielle Caddy-Image](https://hub.docker.com/_/caddy). Die Kachel öffnet eine statische Anleitung über Umbrels App-Proxy mit Login (18443). Sie ist kein Caddy-Admin-Panel. Der Reverse-Proxy hat ohne Konfiguration keinen Listener und verändert weder Routerfreigaben noch andere Apps.

## Einrichtung ohne Datei

Unter **Caddy → App-Einstellungen → Erweitert → Umgebungsvariablen** eintragen, dann **Anwenden und neu starten**.

| Variable | Wert |
|---|---|
| `CADDY_DOMAIN` | DNS-Name ohne Schema, Port oder Pfad |
| `CADDY_BIND_IP` | Private IPv4-Adresse des Umbrel-LAN-Anschlusses |
| `CADDY_HTTPS_PORT` | Freier interner HTTPS-Port, Standard `8443` |
| `CADDY_UPSTREAM` | HTTP-Ziel als `Host:Port`, Standard `127.0.0.1:8123` für lokalen Home Assistant |

Der Modus leitet genau einen Hostnamen weiter, öffnet keinen HTTP-Port und verwendet für Let's Encrypt TLS-ALPN-01. Eine vorhandene eigene Caddyfile hat Vorrang. Für mehrere Hosts, bestehende Spezialregeln oder andere ACME-Verfahren verwende eine eigene Caddyfile.

## Konfiguration und Backup

- Lege deine bestehende Caddyfile in `app-data/mrrioes-caddy/data/conf/Caddyfile` ab. Relative Includes und referenzierte Dateien gehören ebenfalls nach `conf/` und sind im Container unter `/etc/caddy/` erreichbar. Bearbeite diese Dateien nur lokal.
- Der Reverse-Proxy nutzt Host-Netzwerk, damit ein lokaler Backend-Dienst über `127.0.0.1` erreichbar bleibt. Wähle eine LAN-IP und einen freien Host-Port oberhalb 1023, etwa 8443. Verwende nicht Umbrels 80/443 und veröffentliche nicht die Admin-API. Externe Proxy-Routen sind nicht durch Umbrels Login geschützt; das Backend muss selbst authentifizieren.
- `data/conf` (Caddyfile), `data/data` (Zertifikate/ACME) und `data/config` (Caddy-Konfigurationsdaten) liegen unter Umbrels persistentem App-Datenordner. Die App-Daten beim Umbrel-Backup nicht ausschließen. TLS-Schlüssel und private Konfiguration ausschließlich lokal bzw. verschlüsselt sichern. Nichts davon gehört ins GitHub-Repo.
- Lokale Caddyfile-Änderungen werden bei einem App-Neustart geladen; Paketupdates ersetzen die App-Daten nicht.

## Beispiel: Home Assistant hinter einer vorhandenen Routerfreigabe

Beispiel-IP und -Domain ersetzen. Externes TCP 443 kann der Router auf internes TCP 8443 leiten; für TLS-ALPN-01 muss externer Port 443 den Proxy erreichen. Home Assistant muss den tatsächlich verwendeten lokalen Proxy als vertrauenswürdig akzeptieren. Umbrels eigene Weboberfläche bleibt auf ihren bestehenden Ports.

```caddyfile
{
    admin off
    https_port 8443
    auto_https disable_redirects
}
https://ha.example.org:8443 {
    bind 192.168.1.10
    tls {
        issuer acme {
            disable_http_challenge
            alt_tlsalpn_port 8443
        }
    }
    reverse_proxy 127.0.0.1:8123
}
```

## Bestehenden Docker-Caddy übernehmen

1. App installieren und stoppen. Den alten Container und seine Daten als Rückweg behalten.
2. Lokal die alte Caddyfile nach `data/conf/Caddyfile` und bei Bedarf den Inhalt der alten `/data`- und `/config`-Mounts nach `data/data/` bzw. `data/config/` kopieren. Für eine konsistente Kopie der TLS-Daten den alten Caddy vorher stoppen.
3. Nie zwei Caddy-Instanzen auf derselben Adresse und demselben Port starten. Den alten Dienst gestoppt lassen, App starten und HTTPS testen. Rückweg: App stoppen, alten Container starten.
