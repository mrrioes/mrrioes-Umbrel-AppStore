# Music Assistant Extensions

Die Kachel verwaltet [YouTube Music Free](https://github.com/sproft/ytmusic-free-provider) und den [Downtify-Provider](https://github.com/maestrocanello67/downtify-music-provider) für die offizielle Umbrel-App Music Assistant. Sie behält die bisherige App-ID mrrioes-ytmusic und Port 18589. Beim Update von 0.1.0 bleiben Einstellungen und Cache der ersten Quelle erhalten. Downtify wird separat aktiviert.

## Einrichtung

1. Music Assistant und Downtify aus dem offiziellen Umbrel Store starten. Die vorhandene YouTube-Music-Free-Kachel auf Music Assistant Extensions aktualisieren. Eine Neuinstallation ist nicht erforderlich.
2. In der Kachel bei **Downtify → Installieren** bestätigen. Das Einspielen der Provider-Dateien startet Music Assistant kurz neu. Die Kachel erkennt den laufenden Downtify-Container und prüft, ob die beiden Apps denselben Musikordner verwenden.
3. In Music Assistant unter **Einstellungen → Musikquellen → Hinzufügen → Downtify** die Standardwerte übernehmen. Der interne Alias `http://downtify:8000` folgt der Container-IP automatisch. Das Downloadverzeichnis in Music Assistant lautet `/media/downtify`. Bei einem selbst gesetzten anderen Server greift die automatische Adresswahl nicht.
4. Zum Probehören ausdrücklich die Quelle YouTube Music Free auswählen. Über Downtify lösen sowohl Abspielen als auch Hinzufügen zur Bibliothek einen Download aus. Beim Abspielen aus einem geöffneten Album kann das ganze Album heruntergeladen werden. Nur für Inhalte mit entsprechender Erlaubnis verwenden.
5. Optional unter **Lokale Dateien** denselben Ordner einbinden, wenn er noch nicht von einer bestehenden Quelle erfasst wird. Für eine erneute Suche nach jedem Download die lokale Quelle im Downtify-Provider als Synchronisierungsziel wählen. Alternativ funktioniert diese Ordneranbindung auch ohne den Community-Provider mit Dateien aus der normalen Downtify-Oberfläche.

Die offizielle Downtify-App schreibt nach `/downloads`, auf dem Host unter `data/storage/downloads/downtify`. Music Assistant verwendet das übergeordnete Verzeichnis als `/media`. Die Kachel ändert weder die Compose-Dateien der offiziellen Apps noch die Zugriffsrechte der Musikdateien. Es wird kein zusätzlicher Port für die Downtify-API geöffnet. Eine separate Anmeldung innerhalb der Downtify-API unterstützt der Provider nicht.

## Betrieb

Der Dienst prüft jede Minute die Container, stellt aktivierte Provider nach einem Containerwechsel wieder her und bündelt Änderungen eines Durchlaufs in einem Neustart. Das Protokoll bestätigt die Installation der Dateien. Ob Music Assistant die Quelle geladen hat und die Downtify-API erreichbar ist, zeigt erst die Suche in Music Assistant. Nach einer Änderung der internen IP kann die Erkennung bis zu einer Minute dauern.

YouTube Music Free startet bei einer Neuinstallation mit v1.2.5. Die tägliche Prüfung meldet neuere stabile Releases zur manuellen Installation. Der Downtify-Provider verwendet den geprüften Quellstand [9c332bd80](https://github.com/maestrocanello67/downtify-music-provider/tree/9c332bd80e1ff5c81cb843bc2606044ccb6f49b1). Die Kachel meldet Änderungen am Hauptzweig. Eine neue Fassung des Adapters wird mit dem Kachel-Update ausgeliefert. Die Funktion adapt in worker.py passt den Downloadpfad, die Adressauflösung und die Pfadprüfung an. Der Provider steht unter GPL-3.0-or-later. Die Archivkopie enthält die Upstream-Lizenz.

Vor dem Entfernen einer Erweiterung zunächst die entsprechende Musikquelle in Music Assistant entfernen. Dann in der Kachel **Entfernen** wählen und die Bestätigung abwarten. Die Kachel löscht keine Musiktitel. Beim Deinstallieren der gesamten Kachel beide Provider vorher entfernen. Das Stoppen der Kachel beendet die laufende Überwachung.

## Berechtigungen und Tests

Nur der Hintergrunddienst hat den Docker-Socket und damit weitreichende Administratorrechte auf dem Host. Die Weboberfläche läuft ohne Root und kommuniziert über feste Aufträge. Nur im vertrauten Netz hinter der Umbrel-Anmeldung betreiben. Der Dienst arbeitet ausschließlich mit den erwarteten Compose-Kennungen und Images. Vorhandene Provider ohne eigene Markierung bleiben erhalten. Bei geänderten internen APIs oder Containerpfaden kann eine Anpassung nötig werden. Beide Dienste nutzen python:latest ohne gesonderte Pin-Richtlinie im Store-Updater.

Tests mit Python ab 3.12 über `python tests.py` ausführen. Für den zusätzlichen Quelltest die Umgebungsvariable `DOWNTIFY_FIXTURE` auf das ausgecheckte Provider-Verzeichnis setzen. Docker und GitHub werden simuliert.
