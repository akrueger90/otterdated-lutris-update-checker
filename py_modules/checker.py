"""Decides whether a game has an update or a new DLC."""
import time
from typing import Any, Dict, List, Optional, TypedDict

import game_files
from game_files import Files
from lutris_library import Game
from stores import Dlc, RateLimited, Steam, StoreError, normal

# Stands for a problem that the panel has its own text for, see backend.ts
NO_FILES = "no_files"
# Files are often packed some time before Steam publishes them
GRACE = 2 * 86400
# So much older than Steam's build that the version may be old although the files were written later
OLD_PROGRAM = 60 * 86400


class Result(TypedDict, total=False):
    """The last answer about a game. The panel shows it."""
    status: str  # "update", "maybe", "current" or "unknown"
    source: Optional[str]  # "steam", or None if the game wasn't found
    checked: int
    installed: Optional[str]
    files_date: int
    files_read: int  # longer ago than "checked" if the drive wasn't connected then
    build: Optional[str]
    latest_date: Optional[int]
    notes: Optional[Dict[str, Any]]
    steam_name: Optional[str]
    dlc_count: int
    dlc_problem: str


class KnownFiles(TypedDict):
    """What the files said when they could last be reached."""
    read: int
    files: Files


class Entry(TypedDict, total=False):
    """What is known about a game."""
    name: str  # in Lutris, to notice when its number belongs to another game
    exe: str
    steam_id: Optional[int]  # None as long as it isn't certain
    candidates: List[Dict[str, Any]]  # what the search found, for the user to choose from
    known_files: KnownFiles
    ignored: bool  # the user doesn't want this game checked
    confirmed: str  # the build the user has said is the installed one
    seen: Dict[str, int]  # the build that was the newest one when these files were first checked
    known_dlcs: List[str]  # released DLCs that were there already, or that the user was told about
    told_build: str  # the build the user was told about
    problem: str  # why the last check failed
    result: Result


class News(TypedDict, total=False):
    id: str
    key: str
    name: str
    kind: str  # "update" or "dlc"
    text: str


def match_steam(name: str, found: List[Dict[str, Any]]) -> Optional[int]:
    """The search result with the same title, if there is exactly one."""
    title = normal(name)
    same = [f["id"] for f in found if title and normal(f["name"]) == title]
    return same[0] if len(same) == 1 else None


def judge(files: Files, build: Dict[str, Any], entry: Entry, now: float) -> str:
    """"update", "maybe" or "current" for a game compared by date.

    If every file is older than Steam's build, a newer one is out for certain.
    The other way round proves less: files can get the date of the installation,
    so an old version installed recently looks new. Two things help there. A build
    that came out while the files stayed the same is newer than them. And the
    date inside of the .exe may be old, but an update doesn't have to change the .exe.
    """
    if build["id"] == entry.get("confirmed"):
        return "current"
    seen = entry.get("seen")
    if seen and seen["files_date"] == files["files_date"] and build["date"] > seen["build_date"]:
        return "update"
    if build["date"] > files["files_date"] + GRACE:
        return "update"
    built = files["built"] or 0
    # Some compilers fill in a random number instead of a date
    if 946684800 < built < now and build["date"] > built + OLD_PROGRAM:
        return "maybe"
    return "current"


def check(game: Game, entry: Entry, steam: Steam, now: Optional[float] = None) -> List[News]:
    """Look up one game, update its entry, and return what to tell the user.

    If the game's files can't be reached, this goes by what they said before and leaves NO_FILES as the problem.
    Raises OSError if nothing is known about them, and StoreError if Steam doesn't answer.
    The entry may be half updated then, so give it a copy.
    """
    now = now or time.time()
    try:
        entry["known_files"] = {"read": int(now), "files": game_files.inspect(game["exe"], game["prefix"])}
    except OSError:
        if "known_files" not in entry:
            raise
        entry["problem"] = NO_FILES
    files = entry["known_files"]["files"]
    result: Result = {
        "installed": None if files["version_is_engine"] else files["version"],
        "files_date": files["files_date"], "files_read": entry["known_files"]["read"], "checked": int(now),
    }
    dlcs = _ask_steam(game, files, entry, result, steam, now)
    entry["result"] = result
    news = _update_news(entry, result) + _dlc_news(entry, dlcs)
    return [{"key": game["key"], "name": game["name"], **n} for n in news]


def _update_news(entry: Entry, result: Result) -> List[News]:
    if result["status"] != "update" or entry.get("told_build") == result["build"]:
        return []
    entry["told_build"] = result["build"]
    notes = result.get("notes")
    if notes and notes["date"] < result["files_date"]:
        notes = None  # about a version that is installed already
    return [{"kind": "update", "text": notes["title"] if notes else ""}]


def _dlc_news(entry: Entry, dlcs: Optional[List[Dlc]]) -> List[News]:
    """DLCs that came out since the last look. The first look only remembers them."""
    if dlcs is None:
        return []
    before = entry.get("known_dlcs")
    first = not isinstance(before, list)  # the test versions saved something else here
    # An announced DLC is told about once it is out
    known = set([] if first else before) - {d["id"] for d in dlcs if not d["released"]}
    out = [d for d in dlcs if d["released"]]
    entry["known_dlcs"] = sorted(known | {d["id"] for d in out})
    if first:
        return []
    return [{"kind": "dlc", "text": d["name"]} for d in out if d["id"] not in known]


def _ask_steam(game: Game, files: Files, entry: Entry, result: Result, steam: Steam, now: float) -> Optional[List[Dlc]]:
    """Fill in the result. Returns the DLCs, or None if nobody knows them."""
    if not entry.get("steam_id"):
        entry["steam_id"] = files["steam_id"]
    if not entry["steam_id"]:
        found = steam.search(game["name"])
        entry["steam_id"] = match_steam(game["name"], found)
        entry["candidates"] = found
    appid = entry["steam_id"]
    if not appid:
        result.update(source=None, status="unknown")
        return None
    result.update(source="steam", status="unknown", build=None, latest_date=None)
    build = steam.build(appid)
    if build:
        result.update(build=build["id"], latest_date=build["date"], status=judge(files, build, entry, now))
        if (entry.get("seen") or {}).get("files_date") != files["files_date"]:
            entry["seen"] = {"files_date": files["files_date"], "build_date": build["date"]}
    try:
        result["notes"] = steam.patch_notes(appid)
    except StoreError:
        pass  # only an extra
    try:
        details = steam.details(appid)
        result["steam_name"] = details.get("name")
        dlcs = steam.dlcs(details)
    except RateLimited:
        raise
    except StoreError as e:
        result["dlc_problem"] = str(e)
        return None
    if dlcs is not None:
        result["dlc_count"] = sum(d["released"] for d in dlcs)
    return dlcs
