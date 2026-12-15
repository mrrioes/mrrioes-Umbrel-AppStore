# Downtify für MA

Diese eigenständige Umbrel-App installiert und verwaltet ausschließlich den [Downtify-Provider](https://github.com/maestrocanello67/downtify-music-provider). Die offizielle Music-Assistant-App und die offizielle Downtify-App sind Voraussetzungen. YouTube Music Free bleibt unabhängig davon installierbar und kann auch fehlen.

## Einrichtung

1. Music Assistant und Downtify starten. Dann **Downtify für MA** aus dem mrrioes Umbrel AppStore installieren. Der Einbau des Providers startet Music Assistant kurz neu.
2. Die eigene Kachel auf Port 18590 öffnen. Sobald dort „Installiert“ steht, in Music Assistant unter **Einstellungen → Musikquellen → Hinzufügen → Downtify** die Standardwerte übernehmen.
3. Der Alias `http://downtify:8000` wird über die automatisch ermittelte interne Containeradresse aufgelöst. Die offizielle Downtify-App schreibt nach `/downloads`. Music Assistant sieht denselben Ordner unter `/media/downtify`. Bei einem manuell gewählten anderen Server greift die automatische Adresswahl nicht.
4. Eine Suche über die Quelle Downtify prüft die Verbindung. Nur für freigegebene Inhalte verwenden. Abspielen und Hinzufügen lösen Downloads aus. Ein Titel aus einem geöffneten Album kann das ganze Album herunterladen.
5. Die zusätzliche Quelle „Lokale Dateien“ ist optional. Die App richtet keine Synchronisierung mit anderen Quellen ein. Music Assistant kann gleiche Titel verschiedener Quellen in seiner Bibliothek zusammenführen.

## Betrieb und Entfernung

Die Kachel prüft die erwarteten Container und ihre gemeinsamen Verzeichnisse jede Minute. Sie stellt nur ihren eigenen Provider nach einem Containerwechsel wieder her. Ein Wechsel der internen Downtify-Adresse erfordert keinen Neustart. Das Protokoll bestätigt den Einbau der Dateien. Die Suche und Wiedergabe in Music Assistant müssen separat geprüft werden.

Zuerst in Music Assistant die Downtify-Musikquelle entfernen, anschließend in der Kachel **Entfernen** wählen und die Bestätigung abwarten. Erst danach die Kachel in Umbrel deinstallieren. Die App verwaltet keine heruntergeladenen Musikdateien. Ein Stoppen der Kachel unterbricht die Überwachung. Die installierte Kopie bleibt bis zum Containerwechsel erhalten.

## Technische Hinweise

Die Kachel hat eigene Docker-Volumes für Status, Aufträge und Cache. Nur der Hintergrunddienst hat über den Docker-Socket weitreichende Administratorrechte auf dem Host. Die Weboberfläche läuft ohne Root hinter der Umbrel-Anmeldung. Keine zusätzlichen API-Ports werden veröffentlicht. Beide Dienste nutzen python:latest. Der Store-Updater hat dafür keine eigene Pin-Richtlinie.

Der Dienst lädt [Quellstand 9c332bd80](https://github.com/maestrocanello67/downtify-music-provider/tree/9c332bd80e1ff5c81cb843bc2606044ccb6f49b1) unter GPL-3.0-or-later. Die Funktion adapt in worker.py passt Adressauflösung, Standardordner und Pfadprüfung an. Änderungen am Hauptzweig werden täglich gemeldet. Neue Provider-Versionen werden nach Prüfung über ein Update der Kachel bereitgestellt.

Tests mit Python ab 3.12 über `python tests.py` ausführen. Für den optionalen Quelltest die Variable DOWNTIFY_FIXTURE auf den ausgecheckten Provider setzen. Docker-Zugriffe sind simuliert.
