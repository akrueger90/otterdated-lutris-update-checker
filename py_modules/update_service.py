"""Decides when to check which game, and answers the panel."""
import asyncio
import copy
import os
from pathlib import Path
from typing import Any, Callable, Coroutine, Dict, List, Optional

import decky

import checker
import lutris_library
from checker import NO_FILES, News
from game_records import GameRecords, within
from lutris_library import Game
from stores import RateLimited, Steam

INTERVAL = 24 * 3600
WAKE = 1800  # how often to look whether something is due. Short, because a sleeping Deck doesn't count the time.
RETRIES = 3  # for single games that failed, until the next daily check
GIVE_UP = 3  # so many failures in a row mean that the network or a store is down
ALL, FAILED = "all", "failed"
PAUSE = 2.0  # seconds between games, to go easy on the stores


def _installed_games() -> List[Game]:
    return lutris_library.installed_games(Path(decky.DECKY_USER_HOME))


class Service:
    def __init__(self, steam: Optional[Steam] = None, games: Callable[[], List[Game]] = _installed_games,
                 pause: float = PAUSE):
        self._steam = steam or Steam()
        self._games = games
        self._pause = pause

    async def start(self) -> None:
        self._records = GameRecords(Path(decky.DECKY_PLUGIN_SETTINGS_DIR) / "games.json")
        self._error = ""  # why the last check stopped early
        self._retries = 0
        self._progress: Dict[str, Any] = {}
        self._checks: Dict[asyncio.Task, str] = {}  # running and waiting ones: ALL, FAILED or the key of a game
        self._one_at_a_time = asyncio.Lock()
        self._loop_task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        for task in (self._loop_task, *self._checks):
            task.cancel()

    # When to check

    async def _loop(self) -> None:
        await asyncio.sleep(60)  # let Steam start and the network connect
        while True:
            try:
                await self._check_what_is_due()
            except Exception:
                decky.logger.exception("The daily check failed")
            await asyncio.sleep(WAKE)

    async def _check_what_is_due(self) -> None:
        if not within(INTERVAL, self._records.last_check):
            await self._start(self.check_all(skip_recent=True), ALL)
        elif self._retries:
            self._retries -= 1
            await self._start(self._check_failed(), FAILED)
        else:
            await self._start(self._check_failed(only_reconnected=True), FAILED)

    def _start(self, check: Coroutine, what: str) -> asyncio.Task:
        """Run a check in the background, or let it wait for the one that is running."""
        async def run() -> None:
            try:
                await check
            except Exception:
                decky.logger.exception("A check failed")
            finally:
                self._checks.pop(task, None)
            await decky.emit("check_finished")
        task = asyncio.create_task(run())
        self._checks[task] = what
        return task

    def _start_game(self, key: str) -> None:
        if key not in self._checks.values():
            self._start(self._check_game(key), key)

    # Checking

    async def check_all(self, skip_recent: bool = False) -> None:
        async with self._one_at_a_time:
            self._error = ""
            games = await asyncio.to_thread(self._games)
            if skip_recent:
                games = [g for g in games if not self._records.is_recent(g)]
            # So that a few games that always fail can't keep the others from being checked
            games.sort(key=lambda g: "problem" in self._records.get(g["key"]))
            self._error = await self._check(games)
            if not self._error:
                self._retries = RETRIES
                self._records.all_checked()

    async def _check_failed(self, only_reconnected: bool = False) -> None:
        async with self._one_at_a_time:
            failed = []
            for game in await asyncio.to_thread(self._games):
                problem = self._records.get(game["key"]).get("problem")
                if problem == NO_FILES and os.path.exists(game["exe"]) or \
                        problem and problem != NO_FILES and not only_reconnected:
                    failed.append(game)
            await self._check(failed)

    async def _check_game(self, key: str) -> None:
        async with self._one_at_a_time:
            games = await asyncio.to_thread(self._games)
            # A check that was running already may have included it
            await self._check([g for g in games if g["key"] == key and not self._records.is_recent(g)])

    async def _check(self, games: List[Game]) -> str:
        """Check games one after the other. Returns why, if the stores can't be asked at the moment."""
        problem = ""
        asked = failures = in_a_row = 0
        try:
            for i, game in enumerate(games):
                self._records.recognise(game)
                if self._records.get(game["key"]).get("ignored"):
                    continue
                self._progress = {"done": i, "total": len(games), "name": game["name"]}
                await decky.emit("overview_changed")
                if asked:
                    await asyncio.sleep(self._pause)
                asked += 1
                try:
                    await self._check_one(game)
                    in_a_row = 0
                    continue
                except Exception as e:
                    decky.logger.warning("Checking %s failed", game["name"], exc_info=True)
                    problem = str(e) or type(e).__name__
                    limited = isinstance(e, RateLimited)
                self._records.failed(game["key"], problem)
                failures += 1
                in_a_row += 1
                if limited or in_a_row == GIVE_UP:
                    return problem
            return problem if failures == asked else ""
        finally:
            self._progress = {}
            self._records.save()

    async def _check_one(self, game: Game) -> None:
        while True:
            before = self._records.get(game["key"])
            if before.get("ignored"):
                return
            entry = copy.deepcopy(before)
            entry.pop("problem", None)
            news: List[News] = []
            try:
                news = await asyncio.to_thread(checker.check, game, entry, self._steam)
            except OSError:
                # Nothing to compare with. Keep the last answer, if there is one.
                entry = {**before, "problem": NO_FILES}
            if self._records.answer(game["key"], before, entry, news):
                return

    # What the panel asks for

    async def start_check(self) -> None:
        """Check now, without making the panel wait for it."""
        if ALL not in self._checks.values():
            self._start(self.check_all(), ALL)

    async def get_overview(self) -> Dict[str, Any]:
        games = await asyncio.to_thread(self._games)
        return {
            "checking": bool(self._checks), "error": self._error, "progress": self._progress,
            "last_check": self._records.last_check,
            "games": [{**self._records.shown(g["key"]), "key": g["key"], "name": g["name"]} for g in games],
        }

    async def get_news(self) -> List[News]:
        """What to notify the user about. Kept until news_shown, in case the answer gets lost."""
        return self._records.news

    async def news_shown(self, ids: List[str]) -> None:
        self._records.news_shown(ids)

    async def confirm_current(self, key: str, build: str) -> None:
        """The user says that this build is the installed one."""
        self._records.confirm(key, build)

    async def set_ignored(self, key: str, ignored: bool) -> None:
        if self._records.ignore(key, ignored):
            self._start_game(key)

    async def search_steam(self, text: str) -> List[Dict[str, Any]]:
        """Games on Steam with this title, or with this number."""
        text = text.strip()
        found = await asyncio.to_thread(self._steam.search, text) if text else []
        if text.isdecimal():
            details = await asyncio.to_thread(self._steam.details, int(text))
            if details:
                found.insert(0, {"id": int(text), "name": details["name"]})
        return found

    async def set_steam_id(self, key: str, appid: int) -> None:
        """The user has chosen which game on Steam this is."""
        entry = self._records.get(key)
        if entry.get("steam_id") == appid and ("result" in entry or key in self._checks.values()):
            return
        self._records.choose(key, appid)
        self._start_game(key)
