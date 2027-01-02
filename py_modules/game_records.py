"""What is known about each game, the news about them, and what the user has decided. Saved in one file."""
import copy
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List
from uuid import uuid4

import decky

from checker import NO_FILES, Entry, News
from lutris_library import Game

RECENT = 20 * 3600  # a check that was cut short goes on with the games it is still missing
_NO_FILES_BEFORE = "The game's files can't be reached. Is the drive connected?"  # what 0.1.0 saved instead
_SHOWN = ("steam_id", "candidates", "ignored", "problem", "exe", "result")


def within(seconds: float, stamp: float) -> bool:
    return 0 <= time.time() - stamp < seconds  # a stamp from the future comes from a wrong clock


def group_of(entry: Entry) -> str:
    """The group in which the panel shows a game."""
    result = entry.get("result")
    if entry.get("ignored"):
        return "ignored"
    if entry.get("problem") == NO_FILES and not result:
        return "no_files"
    if result and not result.get("source"):
        return "unassigned"
    status = (result or {}).get("status")
    return status if status in ("update", "maybe", "current") else "no_result"


class GameRecords:
    """Every change is saved at once, except for those of recognise."""

    def __init__(self, file: Path):
        self._file = file
        self._games: Dict[str, Entry] = {}
        self._news: List[News] = []
        self._last_check = 0.0
        self._load()

    def _load(self) -> None:
        try:
            state = json.loads(self._file.read_text("utf-8"))
            games = {k: dict(v) for k, v in state["games"].items()}
            last_check = float(state["last_check"])
            news = [{"id": uuid4().hex, **n} for n in state["news"]]
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            decky.logger.exception("Can't read %s, starting afresh", self._file)
            try:  # it has the user's choices in it
                os.replace(self._file, self._file.with_suffix(".broken"))
            except OSError:
                pass
            return
        for entry in games.values():
            if entry.get("problem") == _NO_FILES_BEFORE:
                entry["problem"] = NO_FILES
        self._games, self._last_check, self._news = games, last_check, news

    def save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"games": self._games, "last_check": self._last_check, "news": self._news}), "utf-8")
        os.replace(tmp, self._file)

    def _entry(self, key: str) -> Entry:
        return self._games.setdefault(key, {})

    # Reading

    def get(self, key: str) -> Entry:
        """A copy of what is known about a game."""
        return copy.deepcopy(self._games.get(key, {}))

    def shown(self, key: str) -> Dict[str, Any]:
        """What the panel shows of a game."""
        entry = self._games.get(key, {})
        return {**{k: v for k, v in entry.items() if k in _SHOWN}, "group": group_of(entry)}

    @property
    def last_check(self) -> float:
        return self._last_check

    @property
    def news(self) -> List[News]:
        return self._news

    def is_recent(self, game: Game) -> bool:
        """Whether this very game was checked not long ago."""
        entry = self._games.get(game["key"], {})
        return self._is_same(game, entry) and self._has_recent_result(entry)

    @staticmethod
    def _has_recent_result(entry: Entry) -> bool:
        return within(RECENT, (entry.get("result") or {}).get("checked", 0))

    @staticmethod
    def _is_same(game: Game, entry: Entry) -> bool:
        """Lutris gives the number of a removed game to a new one. A renamed game keeps its .exe."""
        return entry.get("name") in (None, game["name"]) or entry.get("exe") == game["exe"]

    # What a check finds out

    def recognise(self, game: Game) -> None:
        """Forget everything if the number belongs to another game now."""
        entry = self._entry(game["key"])
        if not self._is_same(game, entry):
            entry.clear()
        if entry.get("exe") != game["exe"]:
            entry.pop("known_files", None)  # installed anew somewhere else, perhaps in another version
        entry.update(name=game["name"], exe=game["exe"])

    def answer(self, key: str, before: Entry, after: Entry, news: List[News]) -> bool:
        """Take over what a check made of the entry it got.

        False if the user has decided something in the meantime, so that the answer may be wrong now.
        """
        if self._games.get(key, {}) != before:
            return False
        self._games[key] = after
        self._news += [{"id": uuid4().hex, **n} for n in news]
        self.save()
        return True

    def failed(self, key: str, problem: str) -> None:
        self._entry(key)["problem"] = problem
        self.save()

    def all_checked(self) -> None:
        self._last_check = time.time()
        self.save()

    # What the user decides

    def confirm(self, key: str, build: str) -> None:
        """This build is the installed one."""
        entry = self._entry(key)
        entry["confirmed"] = build
        result = entry.get("result")
        if result and result.get("build") == build:
            result["status"] = "current"
        self.save()

    def ignore(self, key: str, ignored: bool) -> bool:
        """Whether to leave a game out. True if it has to be checked now."""
        entry = self._entry(key)
        entry["ignored"] = ignored
        if ignored:
            self._drop_news(key)
        self.save()
        return not ignored and not self._has_recent_result(entry)

    def choose(self, key: str, appid: int) -> None:
        """This is the game on Steam. What was found out about another one doesn't count any more."""
        entry = self._entry(key)
        for old in ("confirmed", "seen", "known_dlcs", "told_build", "problem", "result"):
            entry.pop(old, None)
        entry["steam_id"] = int(appid)
        self._drop_news(key)
        self.save()

    def news_shown(self, ids: List[str]) -> None:
        self._news = [n for n in self._news if n["id"] not in ids]
        self.save()

    def _drop_news(self, key: str) -> None:
        self._news = [n for n in self._news if n["key"] != key]
