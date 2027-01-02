# Otterdated

<img src="assets/icon.png" width="128" height="128" alt="An otter in the water with an update arrow">

[English](#english) · [Deutsch](#deutsch)

## English

A Decky plugin that tells you in Steam when a Windows game you start with Lutris has an update or a new DLC. It only reads. You install the updates yourself.

### Install

The easiest way is [DeckyHub](https://github.com/mazillka/deckyhub-plugin#installing-deckyhub), an unofficial plugin store for Decky: search for **Otterdated** there. It also tells you about new versions.

Without DeckyHub:

1. Turn on **Developer mode** in Decky's settings.
2. Under **Developer**, enter this address at **Install Plugin from URL**. It always leads to the newest version:

   ```
   github.com/akrueger90/otterdated-lutris-update-checker/releases/latest/download/Otterdated.zip
   ```

To update without DeckyHub, install it from the same address again. Your settings stay.

### How it works

- Once a day, or when you press **Check now**, the plugin looks up every Windows game in Lutris on Steam.
- Steam doesn't give a version number, only a build number and a date. If all files of a game are older than the build on Steam, the plugin reports an update. The same goes for a new build that comes out while the files stay the same.
- If the files are newer but the program itself is much older, the game is listed under **Maybe outdated**, without a notification.
- **I have the newest version** remembers the current build. Only the next one is reported then.
- New DLCs are reported from the second check on, announced ones only once they are out. Steam doesn't tell which ones you already have.
- If the drive with a game isn't connected, the game keeps its result. The plugin remembers how new the files were and goes on looking for updates and DLCs. Only games whose files it has never seen are listed under **Files not reachable**.
- If a game can't be checked, the reason is shown with the game, and the plugin tries again later.
- If the plugin can't find a game for certain, you choose it yourself. You can search for another title or the number on Steam. For games the comparison doesn't suit, such as old DVD editions, press **Don't check this game**.

For this, the names and Steam numbers of your games are sent to Steam and the unofficial service [api.steamcmd.net](https://www.steamcmd.net).

## Deutsch

Ein Decky-Plugin, das in Steam Bescheid gibt, wenn es für Windows-Spiele aus Lutris ein Update oder einen neuen DLC gibt. Es liest nur. Updates installierst du selbst.

### Installieren

Am einfachsten geht es mit [DeckyHub](https://github.com/mazillka/deckyhub-plugin#installing-deckyhub), einem inoffiziellen Plugin-Store für Decky: Suche dort nach **Otterdated**. DeckyHub sagt dir auch bei neuen Versionen Bescheid.

Ohne DeckyHub:

1. In den Decky-Einstellungen den **Entwicklermodus** einschalten.
2. Unter **Entwickler** bei **Plugin von URL installieren** diese Adresse eingeben. Sie führt immer zur neuesten Version:

   ```
   github.com/akrueger90/otterdated-lutris-update-checker/releases/latest/download/Otterdated.zip
   ```

Zum Aktualisieren ohne DeckyHub installierst du es noch einmal von derselben Adresse. Deine Einstellungen bleiben erhalten.

### So funktioniert es

- Einmal am Tag, oder mit **Jetzt prüfen**, sucht das Plugin jedes Windows-Spiel aus Lutris auf Steam.
- Steam nennt keine Versionsnummer, nur eine Build-Nummer und ein Datum. Sind alle Spieldateien älter als der Build auf Steam, meldet das Plugin ein Update. Dasselbe gilt, wenn ein neuer Build erscheint, während die Dateien gleich bleiben.
- Sind die Dateien neuer, das Programm selbst aber viel älter, steht das Spiel unter **Vielleicht veraltet**, ohne Benachrichtigung.
- **Ich habe die neueste Version** merkt sich den aktuellen Build. Gemeldet wird dann erst der nächste.
- Neue DLCs werden ab der zweiten Prüfung gemeldet, angekündigte erst, wenn sie erschienen sind. Welche du schon hast, ist über Steam nicht erkennbar.
- Ist das Laufwerk mit einem Spiel nicht angeschlossen, behält das Spiel sein Ergebnis. Das Plugin merkt sich den Stand der Dateien und sucht weiter nach Updates und DLCs. Nur Spiele, deren Dateien es noch nie gesehen hat, stehen unter **Dateien nicht erreichbar**.
- Klappt die Prüfung bei einzelnen Spielen nicht, steht der Grund beim Spiel, und das Plugin versucht es später noch einmal.
- Findet das Plugin ein Spiel nicht eindeutig, wählst du es selbst aus. Dafür kannst du nach einem anderen Titel oder der Steam-Nummer suchen. Spiele, für die der Vergleich nicht passt, etwa alte DVD-Fassungen, lassen sich mit **Dieses Spiel nicht prüfen** abschalten.

Dafür gehen die Namen und Steam-Nummern der Spiele an Steam und den inoffiziellen Dienst [api.steamcmd.net](https://www.steamcmd.net).
