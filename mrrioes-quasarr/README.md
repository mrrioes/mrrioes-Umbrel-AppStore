# Quasarr für Umbrel

Dieses Paket nutzt das unveränderte [Original-Image](https://github.com/rix1337/Quasarr/pkgs/container/quasarr) für amd64/arm64. JDownloader 2 und die anderen Dienste werden separat eingerichtet. Keine Zugangsdaten und keine Quellen sind im Paket enthalten. Verwende nur Quellen, deren Inhalte du herunterladen darfst.

1. Quasarr über die Kachel in Umbrel öffnen (Port 18580).
2. Im Quasarr-Assistenten MyJDownloader und eine unterstützte Quelle einrichten. Quasarr kann dabei Einstellungen in JDownloader ändern. Der Hersteller empfiehlt, dafür eine frische JDownloader-Instanz zu erwägen.
3. Quasarr in Radarr/Sonarr als Newznab-Indexer und als SABnzbd-kompatiblen Download-Client eintragen, jeweils mit dem Quasarr-API-Schlüssel. Ein separater SABnzbd-Container ist dafür nicht nötig. Für Apps im selben Umbrel-Docker-Netz lautet die interne Adresse `http://mrrioes-quasarr_server_1:8080`. Die Kachel-URL ist für den Browser und durch den Umbrel-Login geschützt.
4. Bei Docker müssen die fertigen JDownloader-Dateien für Radarr/Sonarr unter einem passenden gemeinsamen Pfad sichtbar sein. Jellyfin liest nur den fertigen Medienordner.

Quasarr speichert seine Konfiguration unter `/config` im persistenten App-Datenordner. Die App hat keinen separaten Host-Port am Backend; keine Portweiterleitung ins Internet einrichten. API-Schlüssel und Anmeldedaten nicht ins Repository übernehmen.

Der Store-Updater prüft stabile GitHub-Releases und den zugehörigen offiziellen GHCR-Index gegen die von Upstream veröffentlichten amd64- und arm64-Tags. Der geprüfte Digest bleibt fest gepinnt. Updates werden im Store veröffentlicht, nicht automatisch auf Umbrel installiert.
