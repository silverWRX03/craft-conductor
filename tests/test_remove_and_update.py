""""Remove them and update": the mods go from the list, and from the server, once the update is in and not before (#703)."""

import threading

import pytest

from craft_conductor import backup, cli, config as configmod, modsets, rehearsal, snapshots
from craft_conductor.config import ModSpec
from craft_conductor.daemon import Daemon
from craft_conductor.http import HttpError
from craft_conductor.manager import UpgradeError

from test_manager import manager, update


class PowerCut(BaseException):
    """The computer goes off: nothing gets to put anything right."""


@pytest.fixture
def server(make_config, http, modrinth):
    """A server on 1.21.1 with Good Mod, which is ready for 1.21.4, and Slow Mod, which isn't."""
    modrinth.project("AAA", "goodmod", "Good Mod")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    modrinth.project("SLO", "slowmod", "Slow Mod")
    modrinth.version("SLO", "1.0", ["1.21.1"])
    m = manager(make_config([ModSpec("modrinth", "goodmod"), ModSpec("modrinth", "slowmod")]), http, ["1.21.1"])
    assert update(m).ok
    m.mojang.set_releases(["1.21.1", "1.21.4"])
    d = Daemon(m, autostart=False)
    yield d
    if d.proc and d.proc.running:
        d.stop_server()


def new_version(modrinth, crashes=False):
    modrinth.version("AAA", "2.0", ["1.21.4"], filename="crash-2.0.jar" if crashes else None)


def remove_and_update(d):
    return d.remove_and_upgrade("1.21.4", ["modrinth:slowmod"])


def listed(m):
    return [s.id for s in configmod.load(m.config.root).mods]


def jars(m):
    return sorted(p.name for p in m.mods_dir.glob("*.jar"))


@pytest.mark.parametrize("auto", ["true", "false"])
@pytest.mark.parametrize("fails", ["another mod", "a download", "the port"])
def test_an_update_that_fails_leaves_the_mod_where_it_was(fails, auto, server, http, modrinth, monkeypatch):
    d, m = server, server.m
    configmod.set_value(m.config.path, "updates", "auto_upgrade", auto)
    m.reload_config()
    before = m.config.path.read_text()
    new_version(modrinth, crashes=fails == "another mod")
    start = m.start_server

    def port_taken(lock=None):
        if lock is None:
            return start()
        m.forget_last_start()
        m.last_start_cause = "port"
        raise UpgradeError("server did not finish starting. Another program uses the port")

    def site_down(url, *a, **k):
        raise HttpError(url, 503, "HTTP 503")
    with monkeypatch.context() as now:
        if fails == "the port":
            now.setattr(m, "start_server", port_taken)
            d.want_running = True
        elif fails == "a download":
            now.setattr(http, "download", site_down)
        with pytest.raises(RuntimeError) as e:
            remove_and_update(d)
    assert "Slow Mod" not in str(e.value)  # (it has no part in it)
    assert m.lock.minecraft == "1.21.1" and m.lock.needed == [] and m.config.path.read_text() == before
    assert [x["config"] for x in d.last_check["lagging"]["mods"]] == ["modrinth:slowmod"]  # (the page offers it again)
    for _ in range(2):
        if d.proc and d.proc.running:
            d.stop_server()
        d.start_server()
        assert m.lock.minecraft == "1.21.1" and "SLO-1.0.jar" in jars(m)


def test_an_update_that_works_takes_it_off_and_keeps_what_was_set_meanwhile(server, modrinth, monkeypatch):
    d, m = server, server.m
    new_version(modrinth)
    swap = m._swap

    def meanwhile(*a):
        configmod.set_value(m.config.path, "server", "memory", '"3G"')
        m.reload_config()
        return swap(*a)
    monkeypatch.setattr(m, "_swap", meanwhile)
    remove_and_update(d)
    assert m.lock.minecraft == "1.21.4" and jars(m) == ["AAA-2.0.jar"]
    assert listed(m) == ["goodmod"] and m.config.server.memory == "3G" and d.last_check["up_to_date"]
    # The backup made before it is of the server as it was, its mod list too.
    archive = backup.list_backups(m.config.backups.dir)[-1]
    assert "slowmod" in snapshots.load(archive)["toml"]


@pytest.mark.parametrize("done", [False, True])
def test_closed_in_the_middle_it_goes_by_whether_the_update_is_in(done, server, http, modrinth, monkeypatch):
    d, m = server, server.m
    new_version(modrinth)

    def off(*a):
        raise PowerCut
    monkeypatch.setattr(m, "_off_the_list" if done else "_swap", off)
    with pytest.raises(PowerCut):
        remove_and_update(d)
    now = manager(configmod.load(m.config.root), http, ["1.21.1", "1.21.4"])
    assert now.recover()
    assert now.lock.minecraft == ("1.21.4" if done else "1.21.1")
    assert listed(now) == [s.id for s in now.config.mods] == (["goodmod"] if done else ["goodmod", "slowmod"])
    assert jars(now) == (["AAA-2.0.jar"] if done else ["AAA-1.0.jar", "SLO-1.0.jar"])


def test_update_now_goes_on_with_it_once_the_files_are_downloaded_by_hand(server, modrinth, monkeypatch):
    d, m = server, server.m
    new_version(modrinth)
    with monkeypatch.context() as now:
        now.setattr(m, "missing_manual", lambda plan: plan.mods[:1] if plan.minecraft == "1.21.4" else [])
        assert remove_and_update(d) == "waiting for 1 manual download(s)"
    assert listed(m) == ["goodmod", "slowmod"]
    made = []
    monkeypatch.setattr(rehearsal, "Rehearsal", lambda d, make, **k: made.append(make(m.config)) or rehearsal_stub())
    monkeypatch.setattr(d, "make_manager", lambda: lambda cfg: manager(cfg, m.http, ["1.21.1", "1.21.4"]))
    d.start_rehearsal("1.21.4")  # (tried on a copy, it goes without it as well)
    assert made[0].check("1.21.4")[0].plan is not None and made[0]._going == ["modrinth:slowmod"]
    d.check_for_updates(True, "1.21.4")
    assert m.lock.minecraft == "1.21.4" and listed(m) == ["goodmod"] and m.leaving is None


def test_check_now_looks_with_every_mod_on_the_list(server, modrinth, monkeypatch):
    d, m = server, server.m
    new_version(modrinth)
    with monkeypatch.context() as now:
        now.setattr(m, "missing_manual", lambda plan: plan.mods[:1] if plan.minecraft == "1.21.4" else [])
        remove_and_update(d)
    assert "waits for 1 mod(s)" in d.check_only()
    d.check_for_updates(True)
    assert m.lock.minecraft == "1.21.1" and listed(m) == ["goodmod", "slowmod"]


def by_hand(m):
    """Its block cut out of the file and pasted at the end, in one go."""
    path = m.config.path
    text = path.read_text()
    path.write_text(configmod.with_mod(configmod.without_mod(text, "modrinth", "slowmod"), '\n[[mods]]\nid = "slowmod"\n'))


def on_the_page(m):
    configmod.remove_mod(m.config.path, "modrinth", "slowmod")
    m.reload_config()
    configmod.append_mod(m.config.path, ModSpec("modrinth", "slowmod"))
    m.reload_config()


def by_commands(m):
    root = str(m.config.root)
    assert cli.main(["-C", root, "remove", "slowmod"]) == 0
    assert cli.main(["-C", root, "add", "slowmod"]) == 0


def one_command_at_a_time(m):
    """The mod is the last one on the list: only a look between the two tells."""
    configmod.set_mods(m.config.path, [ModSpec("modrinth", "goodmod"), ModSpec("modrinth", "slowmod")])
    m.go_without("1.21.4", ["modrinth:slowmod"]) if m.leaving else None
    configmod.remove_mod(m.config.path, "modrinth", "slowmod")
    m.watch_list()
    configmod.append_mod(m.config.path, ModSpec("modrinth", "slowmod"))


def by_a_saved_list(m):
    modsets.save(m.config, "Mine", "1.21.1")
    configmod.remove_mod(m.config.path, "modrinth", "slowmod")
    m.reload_config()
    modsets.restore(m.config, "Mine", "1.21.1")


AGAIN = [on_the_page, by_hand, by_commands, by_a_saved_list]


@pytest.fixture
def slow_first(server, http, modrinth, monkeypatch):
    monkeypatch.setattr(cli, "HttpClient", lambda: http)
    configmod.set_mods(server.m.config.path, [ModSpec("modrinth", "slowmod"), ModSpec("modrinth", "goodmod")])
    server.m.reload_config()
    new_version(modrinth)
    return server


@pytest.mark.parametrize("again", AGAIN)
def test_one_added_again_while_it_waits_for_a_download_is_updated_with_the_rest(again, slow_first, modrinth, monkeypatch):
    d, m = slow_first, slow_first.m
    with monkeypatch.context() as now:
        now.setattr(m, "missing_manual", lambda plan: plan.mods[:1] if plan.minecraft == "1.21.4" else [])
        assert remove_and_update(d) == "waiting for 1 manual download(s)"
    again(m)
    m.reload_config()  # (as Craft Conductor's own look at a changed file does)
    modrinth.version("SLO", "2.0", ["1.21.4"])
    d.check_for_updates(True)
    assert m.lock.minecraft == "1.21.4" and jars(m) == ["AAA-2.0.jar", "SLO-2.0.jar"] and sorted(listed(m)) == ["goodmod", "slowmod"]


@pytest.mark.parametrize("cut", [False, True], ids=["done", "cut off"])
@pytest.mark.parametrize("again", [*AGAIN, one_command_at_a_time])
def test_one_added_again_while_the_update_runs_stays_on_the_list(again, cut, slow_first, http, modrinth, monkeypatch):
    d, m = slow_first, slow_first.m
    swap, off = m._swap, m._off_the_list

    def meanwhile(*a):
        again(m)
        return swap(*a)

    def power_cut(*a):
        raise PowerCut
    monkeypatch.setattr(m, "_swap", meanwhile)
    if cut:
        monkeypatch.setattr(m, "_off_the_list", power_cut)
        with pytest.raises(PowerCut):
            remove_and_update(d)
        m = manager(configmod.load(m.config.root), http, ["1.21.1", "1.21.4"])
        assert m.recover()
    else:
        remove_and_update(d)
    assert m.lock.minecraft == "1.21.4" and sorted(listed(m)) == ["goodmod", "slowmod"] and jars(m) == ["AAA-2.0.jar"]
    modrinth.version("SLO", "2.0", ["1.21.4"])
    m.reload_config()  # (as Craft Conductor's own look at a changed file does)
    assert update(m).ok and jars(m) == ["AAA-2.0.jar", "SLO-2.0.jar"]


def test_the_list_is_looked_at_while_an_update_runs(server, monkeypatch):
    d = Daemon(server.m, tick=0.01, autostart=False, hub_managed=True)
    monkeypatch.setattr(d, "_notice_accepted", lambda: True)
    monkeypatch.setattr(d.m, "watch_list", d.stop_requested.set)
    late = threading.Timer(20, d.stop_requested.set)
    late.start()
    with d.ops:
        d._loop()
    assert late.is_alive()
    late.cancel()


def test_one_taken_off_by_hand_while_the_update_runs_is_off(slow_first, monkeypatch):
    d, m = slow_first, slow_first.m
    swap = m._swap

    def meanwhile(*a):
        configmod.remove_mod(m.config.path, "modrinth", "slowmod")
        m.reload_config()
        return swap(*a)
    monkeypatch.setattr(m, "_swap", meanwhile)
    remove_and_update(d)
    assert m.lock.minecraft == "1.21.4" and listed(m) == ["goodmod"] and jars(m) == ["AAA-2.0.jar"]


def rehearsal_stub():
    from types import SimpleNamespace
    return SimpleNamespace(id="x", run=lambda: None, state="done")
