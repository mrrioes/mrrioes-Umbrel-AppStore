# X-Tracks für Umbrel

Die Kachel startet das originale X-Tracks-Image hinter Umbrels App-Gateway.
Nach dem Umbrel-Login fragt X-Tracks beim ersten Öffnen nach dem automatisch
erzeugten App-Passwort. Umbrel zeigt es in den App-Details an.
Das X-Tracks-Sitzungscookie ist für die HTTP-Kachel im privaten Heimnetz nicht
als `Secure` markiert. Umbrels Gateway-Login bleibt eingeschaltet. Bei Zugang
über ein öffentliches Netz HTTPS und entsprechend sichere Cookie-Einstellungen
verwenden.

Radiomitschnitte und sonstige importierte Medien liegen getrennt von anderen
Musikbibliotheken unter `data/media/`; die geschnittenen Radiodateien liegen
in `data/media/radio-recordings/`. Die X-Tracks-Datenbank und Einstellungen
liegen unter `data/state/`. Diese Pfade liegen unter Umbrels persistentem
App-Datenverzeichnis und bleiben bei App-Updates erhalten. Bei einer
Deinstallation kann Umbrel App-Daten löschen: vorher sichern.

Sender in X-Tracks unter Radio auswählen und beim Aufnehmen den Track Ripper
aktivieren. Der Sender muss ICY-Titelinformationen übertragen. Dateinamen,
Schnitt und Tags vor der Übernahme in Jellyfin oder Music Assistant prüfen:
Senderkennungen können als Titel gespeichert werden und Übergänge ungenau sein.
Der Ripper kodiert Aufnahmen erneut als MP3 mit 192 kbit/s.

Das Paket korrigiert beim Containerstart einen Fehler in X-Tracks 0.13.0:
Der Track Ripper legt zunächst den Sender an, wie es die normale Aufnahme tut.
Die Änderung erfolgt nur im Container; Daten und Original-Image bleiben erhalten.

## Updates

Der Store überprüft nummerierte Versionen des offiziellen Docker-Hub-Images
`cloudwerxlabs/x-tracks`. Ein Update pinnt dessen Index-Digest, prüft die
Plattformen amd64 und arm64, prüft die Kompatibilität der Track-Ripper-Korrektur
und erhöht die Umbrel-Paketversion. Die Herkunft
wird dabei über das Docker-Hub-Konto geprüft; ein öffentlicher Upstream-Git-Tag
oder reproduzierbarer Quellcode wurde für diese Anwendung nicht verifiziert.
Umbrel zeigt freigegebene Paketupdates an; die Installation wird dort gestartet.
Vor Updates Datenbank und Medien gemeinsam sichern.
