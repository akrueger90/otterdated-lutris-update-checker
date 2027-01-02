import asyncio
import json
import logging
import os
import re
import sqlite3
import struct
import subprocess
import sys
import threading
import time
import types
import urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "py_modules")]
decky = types.ModuleType("decky")
decky.logger = logging.getLogger("decky")


async def _emit(*_):
    pass
decky.emit = _emit
sys.modules["decky"] = decky

import checker  # noqa: E402
import game_files  # noqa: E402
import game_records  # noqa: E402
import lutris_library  # noqa: E402
import main  # noqa: E402
import pe_version  # noqa: E402
import stores  # noqa: E402
import update_service  # noqa: E402

DAY = 86400
NOW = 1_790_000_000


def exe(version="1.2.3", built=NOW - 100 * DAY):
    """A minimal 64-bit program with a version resource."""
    key = "ProductVersion\0".encode("utf-16-le")
    blob = b"\0" * 6 + key + b"\0" * (-(6 + len(key)) % 4) + f"{version}\0".encode("utf-16-le")
    rva = 0x1000
    rsrc = b"".join(struct.pack("<IIHHHHII", 0, 0, 0, 0, 0, 1, name, target) for name, target in
                    ((16, 0x80000018), (1, 0x80000030), (1033, 0x48)))
    rsrc += struct.pack("<IIII", rva + 0x58, len(blob), 0, 0) + blob
    head = bytearray(0x200)
    head[:2] = b"MZ"
    struct.pack_into("<I", head, 0x3C, 0x40)
    struct.pack_into("<4sHHIIIHH", head, 0x40, b"PE\0\0", 0x8664, 1, built, 0, 0, 240, 0)
    struct.pack_into("<H", head, 0x58, 0x20B)
    struct.pack_into("<I", head, 0x58 + 112 + 16, rva)
    struct.pack_into("<8sIIII", head, 0x58 + 240, b".rsrc", len(rsrc), rva, len(rsrc), 0x200)
    return bytes(head) + rsrc


@pytest.fixture
def add(tmp_path):
    def make(name="Quest", folder=None, age=50, **kw):
        folder = folder or tmp_path / "Games" / name
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "game.exe"
        path.write_bytes(exe(**kw))
        os.utime(path, (NOW - age * DAY,) * 2)
        return {"key": "native:1", "name": name, "exe": str(path), "prefix": ""}
    return make


class Web:
    """Answers like the stores do."""

    def __init__(self, build_age=10, dlcs=(), build="100"):
        self.build_age, self.dlcs, self.build, self.calls = build_age, list(dlcs), build, []
        self.search = [{"type": "app", "id": 7, "name": "Quest™"}, {"type": "app", "id": 8, "name": "Quest 2"}]
        self.soon, self.music = set(), set()
        self.down = ""  # a part of the addresses that don't work

    def __call__(self, url):
        self.calls.append(url)
        if self.down and self.down in url:
            raise stores.StoreError("HTTP 500")
        if "storesearch" in url:
            return {"items": self.search}
        if "steamcmd" in url:
            return {"data": {"7": {"depots": {"branches": {"public": {
                "buildid": self.build, "timeupdated": str(NOW - self.build_age * DAY)}}}}}}
        if "GetNews" in url:
            return {"appnews": {"newsitems": [{"title": "Sale!", "date": NOW}, {"title": "Patch 1.3", "date": NOW, "tags": ["patchnotes"]}]}}
        if "appids=7&" in url:
            return {"7": {"success": True, "data": {"name": "Quest", "type": "game", "dlc": self.dlcs}}}
        if "appdetails" in url:
            return {url.split("appids=")[1].split("&")[0]: {"success": False}}
        if "GetItems" in url:
            ids = [i["appid"] for i in json.loads(urllib.parse.unquote(url.split("input_json=")[1]))["ids"]]
            return {"response": {"store_items": [
                {"id": i, "success": 1, "type": 11 if i in self.music else 4, "name": f"DLC {i}",
                 "release": {"is_coming_soon": True} if i in self.soon else {}} for i in ids]}}
        raise AssertionError(url)


def check(game, entry, web):
    return checker.check(game, entry, stores.Steam(web), NOW)


def test_reads_version_and_date_from_exe(add):
    assert pe_version.read(add()["exe"]) == {"version": "1.2.3", "built": NOW - 100 * DAY}


@pytest.mark.parametrize("content", [b"", b"MZ", b"MZ" + b"\xff" * 200, b"#!/bin/sh\n" * 30, exe()[:0x210], exe()[:0x160]])
def test_damaged_exe_is_no_problem(tmp_path, content):
    path = tmp_path / "x.exe"
    path.write_bytes(content)
    assert pe_version.read(str(path))["version"] is None


def test_update_is_told_once(add):
    game, entry, web = add(), {}, Web()
    assert [n["kind"] for n in check(game, entry, web)] == ["update"]
    assert entry["result"]["status"] == "update" and entry["result"]["notes"]["title"] == "Patch 1.3"
    assert check(game, entry, web) == []
    web.build, web.build_age = "101", 1
    assert len(check(game, entry, web)) == 1


def test_recently_installed_is_current(add):
    entry = {}
    assert check(add(age=5, built=NOW - 30 * DAY), entry, Web()) == []
    assert entry["result"]["status"] == "current"


def test_old_program_installed_recently_is_only_maybe(add):
    entry = {}
    assert check(add(age=5, built=NOW - 400 * DAY), entry, Web()) == []
    assert entry["result"]["status"] == "maybe"


def test_confirmed_build_is_current_until_the_next(add):
    game, entry, web = add(), {"confirmed": "100"}, Web()
    assert check(game, entry, web) == [] and entry["result"]["status"] == "current"
    web.build = "101"
    assert len(check(game, entry, web)) == 1


def test_new_dlc_only_after_first_look_and_release(add):
    game, entry, web = add(age=5), {}, Web(dlcs=[11])
    assert check(game, entry, web) == []
    web.dlcs, web.soon, web.music = [11, 12, 13, 14], {13}, {14}
    assert [n["text"] for n in check(game, entry, web)] == ["DLC 12"]
    web.soon = set()
    assert [n["text"] for n in check(game, entry, web)] == ["DLC 13"]
    assert check(game, entry, web) == []


def test_ambiguous_name_is_left_to_the_user(add):
    entry, web = {}, Web()
    web.search = [{"type": "app", "id": 8, "name": "Quest 2"}]
    assert check(add(), entry, web) == []
    assert entry["result"]["status"] == "unknown" and entry["candidates"][0]["id"] == 8


def test_steam_appid_file_wins_over_search(add):
    game = add()
    (Path(game["exe"]).parent / "steam_appid.txt").write_text("7\n")
    assert game_files.inspect(game["exe"])["steam_id"] is None  # too short to be one
    (Path(game["exe"]).parent / "steam_appid.txt").write_text("1234\n")
    assert game_files.inspect(game["exe"])["steam_id"] == 1234


def test_missing_drive_keeps_last_answer(add, serve, save):
    game, entry = add(), {"result": {"source": "steam", "status": "update"}}
    os.unlink(game["exe"])
    with pytest.raises(OSError):
        check(game, entry, Web())

    save({"native:1": entry})

    async def go(service):
        await service.check_all()
        shown = (await service.get_overview())["games"][0]
        assert shown["result"] == entry["result"] and shown["problem"] == game_records.NO_FILES and shown["group"] == "update"
        add()
        await service._check_what_is_due()  # the drive is back
        shown = (await service.get_overview())["games"][0]
        assert "problem" not in shown and shown["result"]["source"] == "steam"
    serve([game], Web(), go)


def test_missing_drive_doesnt_hide_a_new_build(add, serve):
    game, web = add(age=5, built=NOW - 30 * DAY), Web(dlcs=[11])

    async def go(service):
        async def check_all():
            await service.check_all()
            return (await service.get_overview())["games"][0]

        before = (await check_all())["result"]
        assert before["status"] == "current"
        os.unlink(game["exe"])
        shown = await check_all()
        assert shown["group"] == "current" and shown["problem"] == game_records.NO_FILES
        assert shown["result"]["files_read"] == before["files_read"]
        web.build, web.build_age, web.dlcs = "101", 1, [11, 12]
        assert (await check_all())["group"] == "update"
        assert [n["kind"] for n in await service.get_news()] == ["update", "dlc"]
        add(age=0, built=NOW)
        await service._check_what_is_due()  # the drive is back, with the update installed
        shown = (await service.get_overview())["games"][0]
        assert "problem" not in shown and shown["group"] == "current"
    serve([game], web, go)


def test_missing_drive_and_no_answer_from_steam_keep_the_result(add, serve):
    game, web = add(), Web()

    async def go(service):
        await service.check_all()
        os.unlink(game["exe"])
        web.down = "steamcmd"
        await service.check_all()
        shown = (await service.get_overview())["games"][0]
        assert shown["group"] == "update" and "500" in shown["problem"]
    serve([game], web, go)


def test_known_files_dont_count_for_a_game_installed_somewhere_else(tmp_path):
    records = game_records.GameRecords(tmp_path / "games.json")
    game = {"key": "1", "name": "Quest", "exe": "/a/game.exe", "prefix": ""}
    records.recognise(game)
    before = records.get("1")
    records.answer("1", before, {**before, "known_files": {}}, [])
    records.recognise(game)
    assert "known_files" in records.get("1")
    records.recognise({**game, "exe": "/b/game.exe"})
    assert "known_files" not in records.get("1")


def test_unreal_layout_uses_whole_folder(add, tmp_path):
    root = tmp_path / "Games" / "Quest"
    (root / "Engine").mkdir(parents=True)
    game = add(folder=root / "Quest" / "Binaries" / "Win64")
    assert game_files.game_folder(game["exe"], "") == root


def test_titles():
    assert stores.normal("The Witcher® III: Wild Hunt") == stores.normal("the witcher 3 - wild hunt")
    assert stores.normal("Quest") != stores.normal("Quest Deluxe Edition")


def test_plugin_from_lutris_to_news(add, tmp_path):
    game = add()
    data = tmp_path / ".local" / "share" / "lutris"
    (data / "games").mkdir(parents=True)
    with sqlite3.connect(data / "pga.db") as con:
        con.execute("CREATE TABLE games (id INTEGER PRIMARY KEY, name TEXT, slug TEXT, runner TEXT, directory TEXT, installed INTEGER, configpath TEXT)")
        con.execute("INSERT INTO games VALUES (1,'Quest','quest','wine','',1,'quest-1'),(2,'Native','native','linux','',1,'native-1')")
    (data / "games" / "quest-1.yml").write_text(f"game:\n  exe: {game['exe']}\n")
    decky.DECKY_USER_HOME, decky.DECKY_PLUGIN_SETTINGS_DIR = str(tmp_path), str(tmp_path / "settings")
    steam = stores.Steam(Web())

    async def go():
        plugin = update_service.Service(steam)
        await plugin.start()
        await plugin.check_all()
        overview = await plugin.get_overview()
        assert [g["name"] for g in overview["games"]] == ["Quest"] and overview["last_check"]
        await plugin.stop()
        again = update_service.Service(steam)  # news survive a restart, and are handed out once
        await again.start()
        assert len(await again.get_news()) == 1
        await again.news_shown([n["id"] for n in await again.get_news()])
        assert await again.get_news() == []
        await again.confirm_current("native:1", "100")
        assert (await again.get_overview())["games"][0]["result"]["status"] == "current"
        await again.stop()
    asyncio.run(go())
    assert json.loads((tmp_path / "settings" / "games.json").read_text())["games"]["native:1"]["steam_id"] == 7


def test_patch_notes_without_the_tag_and_no_previews():
    titles = [("REDstreams: Update 2.6 is coming!", None), ("Check out what's coming", ["patchnotes"]),
              ("A new keycap has arrived!", None), ("Patch 2.51 hits Quest!", ["mod_reviewed"])]
    items = [{"title": t, "date": 1, "tags": tags} for t, tags in titles]
    steam = stores.Steam(lambda _: {"appnews": {"newsitems": items}})
    assert steam.patch_notes(7)["title"] == "Patch 2.51 hits Quest!"


def test_dlc_announced_before_the_first_look_is_told_when_it_is_out(add):
    game, entry, web = add(age=5), {}, Web(dlcs=[11])
    web.soon = {11}
    assert check(game, entry, web) == []
    web.soon = set()
    assert [n["text"] for n in check(game, entry, web)] == ["DLC 11"]


def test_known_dlc_that_is_withdrawn_and_announced_again_is_told(add):
    game, entry, web = add(age=5), {"known_dlcs": ["11"]}, Web(dlcs=[11])
    web.soon = {11}
    check(game, entry, web)
    web.soon = set()
    assert len(check(game, entry, web)) == 1


@pytest.mark.parametrize("down", ["GetItems", "appdetails", "GetNews"])
def test_failing_extras_dont_lose_the_update(add, down):
    game, entry, web = add(), {}, Web(dlcs=[11])
    web.down = down
    assert [n["kind"] for n in check(game, entry, web)] == ["update"]
    web.down = ""
    assert check(game, entry, web) == []


def test_build_published_right_after_the_installation_is_an_update(add):
    """By date alone it would be close enough to pass as the installed one."""
    game, entry, web = add(age=10, built=NOW - 12 * DAY), {}, Web(build_age=11)
    assert check(game, entry, web) == [] and entry["result"]["status"] == "current"
    web.build, web.build_age = "101", 9
    assert [n["kind"] for n in check(game, entry, web)] == ["update"]
    entry["confirmed"] = "101"
    check(game, entry, web)
    assert entry["result"]["status"] == "current"


def test_too_many_questions_are_noticed():
    with pytest.raises(stores.RateLimited):
        stores.Steam(lambda _: None).details(7)


@pytest.fixture
def serve(tmp_path):
    """Runs a coroutine function with a service that has these games and stores."""
    def run(games, web, work):
        decky.DECKY_USER_HOME, decky.DECKY_PLUGIN_SETTINGS_DIR = str(tmp_path), str(tmp_path / "s")

        async def go():
            service = update_service.Service(stores.Steam(web), lambda: list(games), pause=0)
            await service.start()
            try:
                await work(service)
            finally:
                await service.stop()
        asyncio.run(go())
    return run


@pytest.fixture
def save(tmp_path):
    """Writes the file that the service of serve starts with."""
    def write(games, **other):
        (tmp_path / "s").mkdir()
        (tmp_path / "s" / "games.json").write_text(json.dumps({"games": games, "last_check": 0, "news": [], **other}))
    return write


async def finished(service):
    while service._checks:
        await asyncio.sleep(0.01)


def test_users_choice_during_a_check_wins(add, serve):
    web, started, go_on = Web(), threading.Event(), threading.Event()

    def slow(url):
        started.set()
        assert go_on.wait(5)
        return web(url)

    async def go(service):
        await service.start_check()
        await asyncio.to_thread(started.wait, 5)
        await service.confirm_current("native:1", "100")
        go_on.set()
        await finished(service)
        assert (await service.get_overview())["games"][0]["result"]["status"] == "current"
        assert await service.get_news() == []

        started.clear(), go_on.clear()
        service._records.choose("native:1", 8)
        await service.start_check()
        await asyncio.to_thread(started.wait, 5)
        await service.set_steam_id("native:1", 7)
        await service.set_steam_id("native:1", 7)  # the panel asks twice if the answer got lost
        assert len(service._checks) == 2
        go_on.set()
        await finished(service)
        assert (await service.get_overview())["games"][0]["result"]["status"] == "update"

        await service.set_ignored("native:1", True)
        assert await service.get_news() == []
    serve([add()], slow, go)


def test_one_failing_game_doesnt_stop_the_others(serve, monkeypatch):
    games = [{"key": str(i), "name": f"G{i}", "exe": "", "prefix": ""} for i in range(5)]
    broken, asked = {"G1": stores.StoreError("HTTP 500"), "G2": ValueError("odd answer")}, []

    def fake(game, entry, *_):
        asked.append(game["name"])
        if game["name"] in broken:
            raise broken[game["name"]]
        entry["result"] = {"checked": time.time()}
        return []
    monkeypatch.setattr(update_service.checker, "check", fake)

    async def go(service):
        await service.check_all()
        overview = await service.get_overview()
        assert overview["last_check"] and not overview["error"] and len(asked) == 5
        assert overview["games"][2]["problem"] == "odd answer"
        asked.clear()
        for _ in range(5):
            await service._check_what_is_due()
        assert asked == ["G1", "G2"] * update_service.RETRIES

        asked.clear()
        broken.update({g["name"]: stores.StoreError("offline") for g in games})
        await service.check_all()
        assert (await service.get_overview())["error"] == "offline" and len(asked) == update_service.GIVE_UP
    serve(games, Web(), go)


def test_renamed_game_keeps_the_choices_but_a_new_one_doesnt(add, serve):
    games = [add()]

    async def go(service):
        await service.check_all()
        await service.set_ignored("native:1", True)
        games[0] = {**games[0], "name": "Quest, my favourite"}
        await service.check_all()
        assert (await service.get_overview())["games"][0]["ignored"]
        games[0] = add("Other")
        await service.check_all()
        assert "ignored" not in (await service.get_overview())["games"][0]
    serve(games, Web(), go)


def test_unknown_game_is_found_by_other_title_or_number(add, serve):
    web = Web()
    web.search = []

    async def go(service):
        await service.check_all()
        assert (await service.get_overview())["games"][0]["candidates"] == []
        assert await service.search_steam("7") == [{"id": 7, "name": "Quest"}]
        assert await service.search_steam(" ") == []
        await service.set_steam_id("native:1", 7)
        await finished(service)
        assert (await service.get_overview())["games"][0]["result"]["steam_name"] == "Quest"
    serve([add()], web, go)


def test_damaged_state_is_kept_aside(tmp_path, serve):
    (tmp_path / "s").mkdir()
    (tmp_path / "s" / "games.json").write_text('{"games": ')

    async def go(service):
        assert (await service.get_overview())["games"] == []
    serve([], Web(), go)
    assert (tmp_path / "s" / "games.broken").read_text() == '{"games": '


def test_panel_knows_the_groups_and_the_missing_files():
    panel = (ROOT / "src" / "backend.ts").read_text("utf-8")
    groups = set(re.findall(r'"(\w+)"', re.search(r"GROUPS = \[(.*?)\]", panel)[1]))
    steam = {"source": "steam"}
    entries = [{}, {"ignored": True}, {"problem": game_records.NO_FILES}, {"result": {"source": None, "status": "unknown"}},
               *({"result": {**steam, "status": status}} for status in ("update", "maybe", "current"))]
    assert {game_records.group_of(e) for e in entries} == groups
    assert f'NO_FILES = "{game_records.NO_FILES}"' in panel


@pytest.mark.parametrize("entry, group", [
    ({"ignored": True, "problem": game_records.NO_FILES}, "ignored"),
    ({"problem": game_records.NO_FILES, "result": {"source": "steam", "status": "update"}}, "update"),
    ({"problem": game_records.NO_FILES, "result": {"source": None, "status": "unknown"}}, "unassigned"),
    ({"problem": game_records.NO_FILES}, "no_files"),
    ({"problem": "HTTP 500", "result": {"source": "steam", "status": "update"}}, "update"),
    ({"problem": "HTTP 500"}, "no_result"),
    ({"result": {"source": "steam", "status": "unknown"}}, "no_result"),
])
def test_group_of_a_game_that_fits_several(entry, group):
    assert game_records.group_of(entry) == group


def test_state_of_older_versions_can_be_read(save, serve):
    save({"native:1": {"name": "Quest", "steam_id": 7, "problem": "The game's files can't be reached. Is the drive connected?"}},
         news=[{"key": "native:1", "name": "Quest", "kind": "update", "text": ""}])

    async def go(service):
        assert (await service.get_news())[0]["id"]
        assert (await service.get_overview())["games"][0]["group"] == "no_files"
    serve([{"key": "native:1", "name": "Quest", "exe": "", "prefix": ""}], Web(), go)


def test_choosing_another_game_forgets_what_belonged_to_the_old_one(tmp_path):
    records = game_records.GameRecords(tmp_path / "games.json")
    before = records.get("1")
    after = {"steam_id": 7, "candidates": [{"id": 8}], "confirmed": "100", "seen": {}, "known_dlcs": ["1"], "told_build": "100",
             "problem": "?", "result": {"source": "steam"}}
    assert records.answer("1", before, after, [{"key": "1"}, {"key": "2"}])
    records.choose("1", 8)
    again = game_records.GameRecords(tmp_path / "games.json")
    assert again.get("1") == {"steam_id": 8, "candidates": [{"id": 8}]} and [n["key"] for n in again.news] == ["2"]


def test_answer_from_before_a_decision_is_refused(tmp_path):
    records = game_records.GameRecords(tmp_path / "games.json")
    before = records.get("1")
    records.confirm("1", "100")
    assert not records.answer("1", before, {"steam_id": 7}, [{"key": "1"}])
    assert records.get("1") == {"confirmed": "100"} and records.news == []


def test_broken_second_lutris_install_doesnt_hide_the_games(tmp_path):
    good = tmp_path / ".local" / "share" / "lutris"
    bad = tmp_path / ".var" / "app" / "net.lutris.Lutris" / "data" / "lutris"
    (good / "games").mkdir(parents=True)
    bad.mkdir(parents=True)
    sqlite3.connect(bad / "pga.db").execute("CREATE TABLE other (id)")
    with pytest.raises(sqlite3.Error):  # nothing readable at all is worth a message
        lutris_library.installed_games(tmp_path)
    with sqlite3.connect(good / "pga.db") as con:
        con.execute("CREATE TABLE games (id INTEGER, name TEXT, slug TEXT, runner TEXT, directory TEXT, installed INTEGER, configpath TEXT)")
        con.execute("INSERT INTO games VALUES (1,'Quest','quest','wine','',1,'quest-1')")
    (good / "games" / "quest-1.yml").write_text("game:\n  exe: /x/game.exe\n")
    assert [g["name"] for g in lutris_library.installed_games(tmp_path)] == ["Quest"]


def test_interrupted_check_goes_on_where_it_stopped(tmp_path, monkeypatch):
    decky.DECKY_USER_HOME, decky.DECKY_PLUGIN_SETTINGS_DIR = str(tmp_path), str(tmp_path / "s")
    games = [{"key": str(i), "name": f"G{i}", "exe": "", "prefix": ""} for i in range(3)]
    asked, limited = [], {"G1"}

    def fake(game, entry, *_):
        if game["name"] in limited:
            raise stores.RateLimited("HTTP 429")
        asked.append(game["name"])
        entry["result"] = {"checked": time.time()}
        return []
    monkeypatch.setattr(update_service.checker, "check", fake)

    async def go():
        plugin = update_service.Service(games=lambda: list(games), pause=0)
        await plugin.start()
        await plugin.check_all(skip_recent=True)
        first = await plugin.get_overview()
        assert first["error"] and not first["last_check"] and not first["checking"]
        limited.clear()
        await plugin.check_all(skip_recent=True)
        assert sorted(asked) == ["G0", "G1", "G2"] and (await plugin.get_overview())["last_check"]
        await plugin.stop()
    asyncio.run(go())


def ask(method="get_overview"):
    async def go():
        plugin = main.Plugin()
        await plugin._main()
        try:
            answer = await plugin.ask("t1", method)
            assert answer["token"] == "t1"
            return answer
        finally:
            await plugin._unload()
    return asyncio.run(go())


def test_plugin_says_why_it_cant_start(monkeypatch):
    def broken(_):
        raise ImportError("no module named ssl")
    monkeypatch.setattr(main.importlib, "import_module", broken)
    assert "no module named ssl" in ask()["problem"]


def test_plugin_tries_to_start_again(tmp_path, monkeypatch):
    decky.DECKY_USER_HOME, decky.DECKY_PLUGIN_SETTINGS_DIR = str(tmp_path), str(tmp_path / "s")

    async def go():
        plugin = main.Plugin()
        with monkeypatch.context() as m:
            m.setattr(main.importlib, "import_module", lambda _: 1 / 0)
            await plugin._main()
            assert "problem" in await plugin.ask("t", "get_overview")
        assert "value" in await plugin.ask("t", "get_overview")
        await plugin._unload()
    asyncio.run(go())


def test_plugin_says_where_it_hangs(tmp_path, monkeypatch):
    decky.DECKY_USER_HOME, decky.DECKY_PLUGIN_SETTINGS_DIR = str(tmp_path), str(tmp_path / "s")
    assert ask()["value"]["games"] == [] and "Unknown" in ask("stop")["problem"]
    monkeypatch.setattr(main, "ANSWER_TIME", 0.1)
    monkeypatch.setattr(update_service.lutris_library, "installed_games", lambda _: time.sleep(0.5))
    assert "sleep" in ask()["problem"]


def test_installed_programs_dont_replace_the_plugins_modules(tmp_path):
    """Bazzite has Lutris installed as a Python package, which Decky's Python finds as well."""
    names = [p.stem for p in (ROOT / "py_modules").iterdir() if p.name != "__pycache__"]
    assert "lutris" not in names
    for name in names:
        (tmp_path / f"{name}.py").write_text("raise ImportError('the wrong one')")
    (tmp_path / "decky.py").write_text("import logging\nlogger = logging.getLogger()")
    code = (f"import sys; sys.path[:0] = [{str(tmp_path)!r}]; sys.path.append({str(ROOT / 'py_modules')!r})\n"
            f"import importlib.util as u; s = u.spec_from_file_location('_', {str(ROOT / 'main.py')!r})\n"
            "m = u.module_from_spec(s); s.loader.exec_module(m); import update_service, yaml; print(yaml.__file__)")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert str(ROOT) in done.stdout, done.stderr
