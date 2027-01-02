// The plugin follows Steam's language. English texts are the keys.
const german: Record<string, string> = {
  "News for {n} games": "Neues bei {n} Spielen",
  "New DLC": "Neuer DLC",
  "Update available": "Update verfügbar",
  "Maybe outdated": "Vielleicht veraltet",
  "Not assigned": "Nicht zugeordnet",
  "Up to date": "Aktuell",
  "Not checked": "Wird nicht geprüft",
  "Not checked yet": "Noch nicht geprüft",
  "Not found on Steam for certain. Choose the game yourself.": "Auf Steam nicht eindeutig gefunden. Wähle das Spiel selbst aus.",
  "Without a result": "Ohne Ergebnis",
  "Steam doesn't say how new this game is.": "Steam verrät für dieses Spiel keinen Stand.",
  "Files not reachable": "Dateien nicht erreichbar",
  "Is the drive with these games connected?": "Ist das Laufwerk mit diesen Spielen angeschlossen?",
  "Drive not connected": "Laufwerk nicht angeschlossen",
  "Drive not connected. Compared with the files as they were on": "Laufwerk nicht angeschlossen. Verglichen mit dem Stand der Dateien vom",
  "Expected at": "Erwartet unter",
  "The game's files can't be reached. Is the drive connected?": "Die Dateien des Spiels sind nicht erreichbar. Ist das Laufwerk angeschlossen?",
  "The last check failed": "Die letzte Prüfung ist fehlgeschlagen",
  "Its DLCs couldn't be looked up": "Die DLCs ließen sich nicht abfragen",
  "Title or number on Steam": "Titel oder Nummer auf Steam",
  "Search on Steam": "Auf Steam suchen",
  "Searching…": "Suche …",
  "Nothing found. Try another title.": "Nichts gefunden. Versuche einen anderen Titel.",
  "Choose…": "Auswählen …",
  "That didn't work": "Das hat nicht geklappt",
  "The check can't be started": "Die Prüfung lässt sich nicht starten",
  "Installed": "Installiert",
  "files from": "Dateien vom",
  "build from": "Stand vom",
  "The program is much older than the build on Steam. Better have a look.": "Das Programm ist viel älter als der Stand auf Steam. Schau lieber nach.",
  "DLCs on Steam": "DLCs auf Steam",
  "Latest patch notes": "Letzte Patchnotes",
  "Close": "Schließen",
  "I have the newest version": "Ich habe die neueste Version",
  "Game on Steam": "Spiel auf Steam",
  "Check this game again": "Dieses Spiel wieder prüfen",
  "Don't check this game": "Dieses Spiel nicht prüfen",
  "Not all games could be checked. The plugin tries again later": "Nicht alle Spiele konnten geprüft werden. Das Plugin versucht es später noch einmal",
  "Last check": "Letzte Prüfung",
  "Checking…": "Prüfe …",
  "Try again": "Erneut versuchen",
  "Loading games…": "Lade Spiele …",
  "The game list can't be loaded": "Die Spieleliste lässt sich nicht laden",
  "The plugin's background service doesn't answer.": "Der Hintergrunddienst des Plugins antwortet nicht.",
  "Instead came": "Stattdessen kam",
  "No Windows games found in Lutris.": "Keine Windows-Spiele in Lutris gefunden.",
  "Check now": "Jetzt prüfen",
};

export function locale(): string {
  const steam = (window as unknown as { LocalizationManager?: { m_rgLocalesToUse?: string[] } }).LocalizationManager;
  return steam?.m_rgLocalesToUse?.[0] ?? navigator.language;
}

export function t(text: string): string {
  return locale().toLowerCase().startsWith("de") ? german[text] ?? text : text;
}
