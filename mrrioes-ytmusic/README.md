# YouTube Music Free für Umbrel

Diese Kachel verwaltet ausschließlich [sprofts Musikquelle](https://github.com/sproft/ytmusic-free-provider) in der offiziellen Umbrel-App Music Assistant. Sie ersetzt weder deren Image noch deren Compose-Datei. Ein separater Videoprovider ist nicht enthalten.

## Einrichtung

1. Die offizielle Music-Assistant-App starten. Laufende Wiedergabe vorher beenden.
2. Im mrrioes Umbrel AppStore **YouTube Music Free** installieren. Beim ersten Start lädt der Dienst v1.2.5 vom festgelegten Git-Commit, kopiert die Musikquelle in den Container und startet Music Assistant neu.
3. In der Kachel auf „Provider installiert“ warten. Diese Meldung bestätigt die Dateien im Container. Die Funktion der Musikquelle muss in Music Assistant geprüft werden.
4. In Music Assistant unter **Einstellungen → Musikquellen → Hinzufügen → YouTube Music (Free)** die Anmeldung überspringen. Einen Song suchen und anschließend ein Album mit mehreren Titeln abspielen.

## Betrieb und Entfernen

Der Dienst prüft den Container einmal pro Minute und stellt die zuletzt gewählte Version aus seinem lokalen Cache wieder her. Nach jedem Einbau startet Music Assistant neu. Die tägliche GitHub-Prüfung meldet neuere stabile Releases. Erst „Aktualisieren“ gibt die Installation frei. Die Prüfung ist unabhängig von der Store-Automatisierung. Für dieses Paket gibt es keine eigene Image-Pin-Richtlinie in scripts/store-updates.json. Beide Dienste nutzen python:latest.

Zum Entfernen zunächst die Musikquelle in Music Assistant löschen. Dann in der Kachel **Entfernen** wählen, die Bestätigung im Protokoll abwarten und erst danach die Kachel in Umbrel deinstallieren. Bloßes Stoppen der Kachel beendet die Überwachung. Die installierte Kopie bleibt bis zum Containerwechsel erhalten.

## Berechtigungen und Grenzen

Nur der Hintergrunddienst hat den Docker-Socket. Dieser Zugriff entspricht weitreichenden Administratorrechten auf dem Host. Die Weboberfläche läuft ohne Root und kommuniziert über vier feste Aufträge. Die App ausschließlich hinter der Umbrel-Anmeldung im vertrauten Netz betreiben. Der Dienst wählt genau einen laufenden Container mit Compose-Projekt music-assistant, Dienst web und offiziellem Server-Image aus. Andere Installationen werden nicht verwaltet.

Eine vorhandene Kopie ohne Markierung bleibt unangetastet. Bei abweichenden Containerkennungen wartet der Dienst. Bei Fehlern zuerst das Kachelprotokoll und danach die Music-Assistant-Logs prüfen. Docker-Zugriff, Python-Pfad und die interne Provider-Struktur können sich mit Updates ändern. Der Dienst prüft keine laufende Audiowiedergabe. Die inoffizielle Quelle kann durch YouTube-Änderungen ausfallen. Die Nutzung kann mit den Bedingungen von YouTube kollidieren.

Lokale Tests mit Python 3.12 oder neuer über `python tests.py` ausführen. Docker und GitHub werden simuliert.