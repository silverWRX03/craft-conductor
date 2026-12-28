"""Remove them and update: the mods are back on the list when the update isn't done, however it ends (#703)."""

import pytest

from craft_conductor import backup, cli, config as configmod, modsets, snapshots
from craft_conductor.config import ModSpec
from craft_conductor.daemon import Daemon
from craft_conductor.http import HttpError
from craft_conductor.manager import UpgradeError

from test_manager import manager, update


LEAVING = "leaving-for-update.json"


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


@pytest.mark.parametrize("when", ["before", "during", "after"])
def test_closed_in_the_middle_it_goes_by_whether_the_update_is_in(when, server, http, modrinth, monkeypatch):
    d, m = server, server.m
    before = sorted(listed(m))
    new_version(modrinth)

    def off(*a, **k):
        raise PowerCut
    monkeypatch.setattr(m, {"before": "check", "during": "_swap", "after": "_journal_end"}[when], off)
    with pytest.raises(PowerCut):
        remove_and_update(d)
    leaving = m.config.state_dir / LEAVING
    if not leaving.exists():  # (the power went before anything could be put right)
        pytest.fail("no note of the mods that were taken off")
    now = manager(configmod.load(m.config.root), http, ["1.21.1", "1.21.4"])
    now.recover()
    done = when == "after"
    assert now.lock.minecraft == ("1.21.4" if done else "1.21.1") and not leaving.exists()
    assert sorted(listed(now)) == sorted(s.id for s in now.config.mods) == (["goodmod"] if done else before)
    assert jars(now) == (["AAA-2.0.jar"] if done else ["AAA-1.0.jar", "SLO-1.0.jar"])


def test_nothing_goes_while_it_waits_for_a_download_by_hand(server, modrinth, monkeypatch):
    d, m = server, server.m
    before = m.config.path.read_text()
    new_version(modrinth)
    d.check_only()
    with monkeypatch.context() as now:
        now.setattr(m, "missing_manual", lambda plan: plan.mods[:1] if plan.minecraft == "1.21.4" else [])
        now.setattr("craft_conductor.daemon.ManualDownloadRequired", lambda *a: "download them")
        said = remove_and_update(d)
    assert said.splitlines() == ["waiting for 1 manual download(s)",
                                 "Nothing was removed yet: once the files are in, choose to remove and update again."]
    assert m.config.path.read_text() == before and [x["config"] for x in d.last_check["lagging"]["mods"]] == ["modrinth:slowmod"]
    d.start_server()
    d.stop_server()
    assert jars(m) == ["AAA-1.0.jar", "SLO-1.0.jar"]
    remove_and_update(d)
    assert m.lock.minecraft == "1.21.4" and listed(m) == ["goodmod"] and jars(m) == ["AAA-2.0.jar"]


def test_one_that_cant_be_updated_to_after_all_leaves_the_list(server, modrinth, monkeypatch):
    d, m = server, server.m
    before = m.config.path.read_text()
    remove_and_update(d)  # (Good Mod isn't ready either)
    assert m.lock.minecraft == "1.21.1" and m.config.path.read_text() == before and m.leaving is None
    monkeypatch.setattr(m, "check", lambda *a, **k: (_ for _ in ()).throw(HttpError("https://x", 503, "HTTP 503")))
    with pytest.raises(HttpError):
        remove_and_update(d)
    assert m.config.path.read_text() == before


def by_hand(m):
    """Its block cut out of the file and pasted at the end, in one go."""
    path = m.config.path
    text = path.read_text()
    path.write_text(configmod.with_mod(configmod.without_mod(text, "modrinth", "slowmod"), '\n[[mods]]\nid = "slowmod"\n'))


def on_the_page(m):
    configmod.append_mod(m.config.path, ModSpec("modrinth", "slowmod"))
    m.reload_config()


def by_a_command(m):
    assert cli.main(["-C", str(m.config.root), "add", "slowmod"]) == 0


def by_a_saved_list(m):
    modsets.restore(m.config, "Mine", "1.21.1")


@pytest.mark.parametrize("ends", ["in", "failed", "cut off"])
@pytest.mark.parametrize("again", [on_the_page, by_hand, by_a_command, by_a_saved_list])
def test_one_added_again_while_the_update_runs_stays_on_the_list(again, ends, server, http, modrinth, monkeypatch):
    d, m = server, server.m
    monkeypatch.setattr(cli, "HttpClient", lambda: http)
    modsets.save(m.config, "Mine", "1.21.1")
    new_version(modrinth, crashes=ends == "failed")
    swap = m._swap

    def meanwhile(*a):
        again(m)
        if ends == "cut off":
            raise PowerCut
        return swap(*a)
    monkeypatch.setattr(m, "_swap", meanwhile)
    if ends == "in":
        remove_and_update(d)
    else:
        with pytest.raises(PowerCut if ends == "cut off" else RuntimeError):
            remove_and_update(d)
        m = manager(configmod.load(m.config.root), http, ["1.21.1", "1.21.4"])
        m.recover()
    assert m.lock.minecraft == ("1.21.4" if ends == "in" else "1.21.1")
    assert sorted(listed(m)) == ["goodmod", "slowmod"]  # (once)


@pytest.mark.parametrize("fails", [False, True])
def test_a_mistake_in_the_file_as_the_update_ends_loses_nothing(fails, server, modrinth, monkeypatch):
    d, m = server, server.m
    new_version(modrinth, crashes=fails)
    swap = m._swap

    def meanwhile(*a):
        path = m.config.path
        path.write_text(path.read_text().replace("[server]", "[server", 1))
        return swap(*a)
    monkeypatch.setattr(m, "_swap", meanwhile)
    try:
        remove_and_update(d)
    except RuntimeError:
        assert fails
    assert m.lock.minecraft == ("1.21.1" if fails else "1.21.4")
    m.config.path.write_text(m.config.path.read_text().replace("[server\n", "[server]\n", 1))
    m.reload_config()
    m.recover()  # (as the next start does)
    assert sorted(listed(m)) == (["goodmod", "slowmod"] if fails else ["goodmod"])


def test_a_damaged_note_is_removed(server):
    m = server.m
    (m.config.state_dir / LEAVING).write_text("{")
    before = m.config.path.read_text()
    m.recover()
    assert m.config.path.read_text() == before and not (m.config.state_dir / LEAVING).exists()


def test_rolling_back_to_an_older_backup_brings_its_own_mod_list(server, http, modrinth, monkeypatch):
    """The update was cut off, and the next thing isn't a start but a roll back to before the mod was ever added."""
    m = server.m
    text = m.config.path.read_text()
    m.config.path.write_text(configmod.without_mod(text, "modrinth", "slowmod"))
    m.reload_config()
    older = backup.create(m.server_dir, m.config.backups.dir, "older", m.config.backups.exclude)
    snapshots.record(older, m)
    m.config.path.write_text(text)
    m.reload_config()
    new_version(modrinth)

    def off(*a):
        raise PowerCut
    monkeypatch.setattr(m, "_swap", off)
    with pytest.raises(PowerCut):
        remove_and_update(server)
    now = manager(configmod.load(m.config.root), http, ["1.21.1", "1.21.4"])
    snapshots.roll_back(older, now)
    now.recover()  # (as the next start does)
    assert listed(now) == ["goodmod"]
