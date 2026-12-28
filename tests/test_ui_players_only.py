"""A mod that reached for parts only players' computers have: the Dashboard says why the server stopped and what each
button does, in a real browser (optional, like test_ui_browser.py).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_players_only.py

With CRAFT_UI_SHOTS=<folder> it saves pictures.
"""
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

import craft_conductor
from test_right_reason import GOOD, PLAYERS_ONLY, WHILE_RUNNING, server  # noqa: F401 (server: a fixture)

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")


@pytest.mark.parametrize("lang", ["en", "de"])
@pytest.mark.parametrize("kind", ["start", "crash"])
def test_the_person_is_told_why_and_decides(server, kind, lang):  # noqa: F811
    words = {} if lang == "en" else json.loads(
        (Path(craft_conductor.__file__).parent / "webui" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    if kind == "start":
        server.says(f"if there:\n    print({PLAYERS_ONLY!r}, flush=True)\n    sys.exit(1)\n")
        assert server.start()["problem"]
    else:  # (it crashed, and runs again)
        assert server.start()["state"] == "running"
        server.d._explain(WHILE_RUNNING.split("\n"), "crash")
    meanwhile = {"start": "The server stays off until you choose.", "crash": "The server is running again, with all of its mods."}[kind]
    said = [words.get(x, x) for x in (
        meanwhile, "Nothing has been changed, so you decide.", "Off the server from the next start, and still in your friends' download.",
        "Off the server from the next start, and out of your friends' download.",
        "Either way, blocks and items it added to the world go too (a backup is made first).")]
    move = words.get("Move {name} to players' mods", "Move {name} to players' mods").replace("{name}", "Good Mod")
    try:
        result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_players_only.cjs")), server.c.base, lang, kind,
                                 move, json.dumps(said), os.environ.get("CRAFT_UI_SHOTS", "")],
                                capture_output=True, text=True, encoding="utf-8", timeout=120,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        assert result.returncode == 0, result.stdout + result.stderr
        assert server.d.m.config.client.only and (server.dir / "mods" / GOOD).exists()  # (off from the next start)
    finally:
        server.d.stop_server()


@pytest.mark.parametrize("lang", ["en", "de"])
def test_a_file_of_your_own_needs_the_server_stopped_first(server, lang):  # noqa: F811
    """Windows doesn't let go of it while Minecraft runs: "from the next start" was all it said (#830)."""
    first = "Stop the server first."
    if lang != "en":
        first = json.loads((Path(craft_conductor.__file__).parent / "webui" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))[first]
    assert server.start()["state"] == "running"
    (server.dir / "mods" / "Mine.jar").write_bytes(b"mine")
    of = {"filename": "Mine.jar", "name": "Mine"}
    server.d.problem = {"kind": "crash", "time": time.time(), "cause": "players-only", "title": "Mine stopped the server", "words": "Why.", "note": "Both.",
                        "actions": [{"kind": "jar-to-players", **of, "label": "Move Mine to players' mods", "note": "It goes."},
                                    {"kind": "disable-jar", **of, "label": "Switch Mine off", "note": "It stays."}]}
    try:
        result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_own_file_in_use.cjs")), server.c.base, lang, first,
                                 os.environ.get("CRAFT_UI_SHOTS", "")],
                                capture_output=True, text=True, encoding="utf-8", timeout=120,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        assert result.returncode == 0, result.stdout + result.stderr
        assert not (server.dir / "mods" / "Mine.jar").exists()
    finally:
        server.d.stop_server()
