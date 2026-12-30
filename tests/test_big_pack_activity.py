"""What a server's activity keeps when there's a line for each mod of a big modpack (#857), and an update that meets a mod's
file that another program has open for a moment (#858)."""

import os
import threading
import time

import pytest

from craft_conductor.config import ModSpec
from craft_conductor.daemon import LogBuffer, set_current_server

from test_manager import manager, update


def test_a_line_for_each_mod_doesnt_push_the_others_out():
    said = LogBuffer(500)
    said.append(message="Secret Rooms isn't on CurseForge any more")
    for i in range(600):
        said.append(True, message=f"mod {i} was already downloaded")
    said.append(message="set up")
    kept, last = said.since(0, 200)
    assert last == 602 and len(kept) == LogBuffer.ROUTINE + 2
    assert (kept[0]["message"], kept[1]["message"], kept[-1]["message"]) == \
        ("Secret Rooms isn't on CurseForge any more", "mod 550 was already downloaded", "set up")
    assert "routine" not in kept[1]
    # a page that asks for what's new gets the newest, and what's gone from the start isn't looked for again
    assert [e["message"] for e in said.since(600)[0]] == ["mod 599 was already downloaded", "set up"]
    for i in range(600):
        said.append(message=str(i))
    said.append(True, message="one more")
    assert len(said.since(0)[0]) == 500


def test_the_lines_of_a_server_with_many_mods(hub_env, modrinth):
    hub, _ = hub_env
    daemon = hub.get("alpha")
    for i in range(60):
        modrinth.project(f"MANY{i}", f"many-{i}", f"Many {i}")
        modrinth.version(f"MANY{i}", "1.0", ["1.21.1"])
        daemon.m.config.mods.append(ModSpec("modrinth", f"many-{i}"))
    set_current_server("alpha")
    try:
        assert update(daemon.m).ok
    finally:
        set_current_server(None)
    lines = [e["message"] for e in daemon.events.since(0)[0] if e["message"].startswith("downloading Many")]
    assert len(lines) == LogBuffer.ROUTINE


@pytest.mark.skipif(os.name != "nt", reason="only Windows keeps a file that's open")
def test_an_update_waits_for_a_mod_file_that_is_open_for_a_moment(make_config, http, modrinth):
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    m = manager(make_config([ModSpec("modrinth", "goodmod")]), http, ["1.21.1"])
    assert update(m).ok
    old = m.mod_path(m.lock.mods[0])
    modrinth.version("AAA", "2.0", ["1.21.1"])
    swap, readers = m._swap, []

    def another_program_reads_it(*args):
        f = open(old, "rb")
        readers.append(threading.Thread(target=lambda: (time.sleep(1.2), f.close())))
        readers[0].start()
        return swap(*args)
    m._swap = another_program_reads_it
    result = update(m)
    readers[0].join()
    assert result.ok, result.message
    assert not old.exists() and m.lock.mods[0].version_number == "2.0"
