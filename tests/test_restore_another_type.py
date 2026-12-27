"""A backup of a Fabric server restored into a new server of another type: that server is the backup's type from then on,
with its mods. It said that it failed, with everything replaced, and the next Start took the mods off (#766)."""

import errno
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from craft_conductor import backup, cli, config as configmod, lock as lockmod, manager as managermod, private, setup as setupmod, snapshots, wholeback
from craft_conductor.daemon import Daemon
from craft_conductor.loaders.base import Runtime
from craft_conductor.manager import Manager, UpgradeError
from craft_conductor.mods import providers_for

from conftest import FAKE_SERVER, FakeLoader, FakeMojang
from test_hub import login
from test_restore_cut_off import Off
from test_roll_back_cut_off import DONE, beside, is_now
from test_web import wait_for

OTHERS = ["vanilla", "paper", "neoforge"]
NAMES = {"vanilla": "Vanilla", "paper": "Paper", "neoforge": "NeoForge", "fabric": "Fabric"}
MODS = ["AAA-1.0.jar", "FAPI-1.0.jar"]


def loader(name, http, mojang):
    """A stand-in for each type, with its own files and its own folder for mods."""
    class Kind(FakeLoader):
        def latest_version(self, minecraft):
            return minecraft if name == "vanilla" else f"{name}-{minecraft}"

        def install(self, minecraft, version, dest, java):
            (dest / f"{name}_server.py").write_text(FAKE_SERVER)
            return Runtime(files=[f"{name}_server.py"], launch=[f"{name}_server.py"])
    Kind.name, Kind.mod_loaders, Kind.mods_folder = name, () if name == "vanilla" else (name,), "plugins" if name == "paper" else "mods"
    return Kind(http, mojang)


@pytest.fixture
def kinds(http, modrinth, fake_template, monkeypatch):
    """A Manager with the stand-in for its settings' type."""
    for pid, slug in (("FAPI", "fabric-api"), ("AAA", "goodmod")):
        modrinth.project(pid, slug, slug)
        modrinth.version(pid, "1.0", ["1.21.1"])
    monkeypatch.setattr(managermod, "get_loader", loader)

    def make(cfg):
        mojang = FakeMojang(http, ["1.21.1"])
        return Manager(cfg, http=http, mojang=mojang, loader=loader(cfg.server.loader, http, mojang),
                       providers=providers_for(cfg, http), echo=False, sleep=lambda s: None)
    return make


def world(m, text: str) -> None:
    (m.server_dir / "world").mkdir(exist_ok=True)
    (m.server_dir / "world" / "mark.txt").write_text(text)


def is_a(m, kind: str, mods=(), files=None) -> None:
    """On disk and in memory, and the page can save its settings."""
    root = m.config.root
    lk = lockmod.load(root)
    assert (configmod.load(root).server.loader, lk.loader, m.config.server.loader, m.loader.name) == (kind,) * 4
    assert m.lock.to_dict() == lk.to_dict() and sorted(x.filename for x in lk.mods) == sorted(mods)
    assert [p.name for p in m.server_dir.glob("*_server.py")] == [f"{kind}_server.py"]
    assert sorted(p.name for p in (m.server_dir / "mods").glob("*.jar")) == sorted(mods if files is None else files)
    configmod.set_value(m.config.path, "server", "memory", '"3G"')
    m.reload_config()
    assert m.config.server.memory == "3G"


# ------------------------------------------------------------------- the page
def job(hub, c, sid: str, path: str, body=None) -> dict:
    d = hub.get(sid)
    before = d.last_job
    status, said, _ = c.post(f"/api/servers/{sid}{path}", body or {})
    assert status == 200, said
    wait_for(lambda: d.last_job is not before and not d.job, 40)
    return d.last_job


def created(hub, c, kind: str, name: str, mods=()) -> str:
    status, said, _ = c.post("/api/hub/create", {"loader": kind, "minecraft": "1.21.1", "mods": list(mods), "motd": name, "accept_eula": True})
    assert status == 200, said
    d = hub.get(said["id"])
    wait_for(lambda: d.last_job and d.last_job["name"] == "set up server" and not d.job, 40)
    assert d.last_job["ok"], d.last_job
    return said["id"]


@pytest.mark.parametrize("updates", ["automatic", "by hand"])
@pytest.mark.parametrize("kind", [*OTHERS, "fabric"])
def test_restored_on_the_page_and_started(hub_env, kinds, kind, updates):
    hub, c = hub_env
    login(c)
    hub.make_manager = kinds
    old = created(hub, c, "fabric", "Old", ["goodmod"])
    if updates == "by hand":
        assert c.post(f"/api/servers/{old}/settings", {"auto_upgrade": False})[0] == 200
    world(hub.get(old).m, "the old one's")
    assert job(hub, c, old, "/backups/create")["ok"]
    archive = backup.list_backups(hub.get(old).m.config.backups.dir)[-1]

    sid = created(hub, c, kind, "New")
    d = hub.get(sid)
    m = d.m
    if updates == "by hand":
        assert c.post(f"/api/servers/{sid}/settings", {"auto_upgrade": False})[0] == 200
    world(m, "the new one's")
    m.config.backups.dir.mkdir(parents=True, exist_ok=True)
    for path in (archive, snapshots.note_path(archive)):
        shutil.copy2(path, m.config.backups.dir)
    asked = c.get(f"/api/servers/{sid}/backups/changes?name={archive.name}")[1]
    changes = [f"The server's type changes from {NAMES[kind]} to Fabric, as in this backup."] if kind != "fabric" else []
    assert asked["stays"] == changes and asked["undo"][0] == (f"Server type Fabric → {NAMES[kind]}" if changes else "− fabric-api 1.0")
    assert not any("fabric-1.21.1" in x for x in asked["undo"])

    done = job(hub, c, sid, "/backups/restore", {"name": archive.name})
    assert done["ok"], done["message"]
    assert done["message"].splitlines() == [f"rolled back to {archive.name}: Minecraft 1.21.1, 2 mod(s).", *changes]
    is_a(m, "fabric", MODS)
    page = c.get(f"/api/servers/{sid}/mods")[1]
    assert page["loader"] == "fabric" and sorted(x["filename"] for x in page["installed"]) == MODS
    assert c.post(f"/api/servers/{sid}/settings", {"memory": "4G"})[0] == 200

    assert job(hub, c, sid, "/server/start")["ok"]
    try:
        assert d.state == "running" and d.config_problem is None
        is_a(m, "fabric", MODS)
        assert (m.server_dir / "world" / "mark.txt").read_text() == "the old one's"
        assert not any(word in p.name for p in m.config.backups.dir.iterdir() for word in ("update", "before"))  # (nothing was put in or taken off)
    finally:
        job(hub, c, sid, "/server/stop")


# ---------------------------------------------------------------- without a panel
@pytest.fixture
def pair(tmp_path, kinds):
    """A new server of ``kind``, with the backup of a Fabric server beside its own (``holds``: what's in it)."""
    def make(kind: str, holds=None):
        servers = []
        for name, its in (("old", "fabric"), ("new", kind)):
            root = tmp_path / name
            setupmod.configure(root, setupmod.SetupSpec.from_dict({
                "loader": its, "minecraft": "1.21.1", "mods": ["goodmod"] if name == "old" else [], "motd": name, "accept_eula": True}))
            m = kinds(configmod.load(root))
            assert m.apply(m.check()[0].plan).ok
            world(m, f"the {name} one's")
            servers.append(m)
        old, new = servers
        archive = backup.create(old.server_dir, new.config.backups.dir, "then", [], holds)
        snapshots.record(archive, old, holds)
        return new, archive
    return make


def start(m) -> str:
    d = Daemon(m, autostart=False)
    said = d.start_server()
    d.stop_server()
    return said


@pytest.fixture
def command(monkeypatch, capsys):
    monkeypatch.setattr(cli, "running_pid", lambda m: None)
    monkeypatch.setattr(cli, "_server_port_open", lambda m: False)

    def run(m, archive) -> str:
        monkeypatch.setattr(cli, "_manager", lambda args: m)
        code = cli.cmd_restore(SimpleNamespace(archive=archive.name, yes=True))
        return f"{code}\n{capsys.readouterr().out}"
    return run


@pytest.mark.parametrize("kind", [*OTHERS, "fabric"])
def test_the_command_line(pair, command, kind):
    """It kept the settings, so the next start put the new server's type on the old world."""
    m, archive = pair(kind)
    said = command(m, archive)
    assert said.startswith("0\n") and ("craft-conductor.toml was not changed" in said) == (kind == "fabric")
    if kind != "fabric":
        assert f"The server's type changes from {NAMES[kind]} to Fabric, as in this backup." in said
        assert "the server's type, settings and mod list are the backup's now" in said
        assert [x.id for x in configmod.load(m.config.root).mods] == ["fabric-api", "goodmod"]
    is_a(m, "fabric", MODS if kind != "fabric" else [], files=MODS)  # (the same type: the settings stay, and list no mods)
    assert start(m) == "started"
    is_a(m, "fabric", MODS if kind != "fabric" else [], files=MODS)
    assert (m.server_dir / "world" / "mark.txt").read_text() == "the old one's"


@pytest.mark.parametrize("kind", ["paper", "neoforge"])
def test_back_to_what_it_was(pair, kind):
    """The new server's own backup turns it into its own type again; its own plugin or mod is there too."""
    m, archive = pair(kind)
    mine = m.mods_dir / "Mine.jar"
    mine.parent.mkdir(exist_ok=True)
    mine.write_bytes(b"mine")
    own = backup.create(m.server_dir, m.config.backups.dir, "own", [])
    snapshots.record(own, m)
    assert "kept but switched off: Mine.jar" in snapshots.roll_back(archive, m)
    is_a(m, "fabric", MODS)
    snapshots.roll_back(own, m)
    assert mine.read_bytes() == b"mine" and m.mods_dir == mine.parent
    mine.unlink()
    is_a(m, kind)


@pytest.mark.parametrize("kind", OTHERS)
def test_a_backup_without_its_mods(pair, kind):
    m, archive = pair(kind, holds=["world", "configs", "players", "maps"])
    said = snapshots.roll_back(archive, m).splitlines()[1:]
    assert said == [f"The server's type changes from {NAMES[kind]} to Fabric, as in this backup.", *(
        [f"The mods aren't in this backup: they stay the ones for {NAMES[kind]}, so the server may not start."] if kind != "vanilla" else [])]
    assert (m.config.server.loader, m.loader.name, m.lock.loader) == ("fabric",) * 3


# ------------------------------------------------------------ when it goes wrong
def fails_at(mp, name: str, error) -> None:
    real = private.replace
    mp.setattr(private, "replace", lambda a, b: (_ for _ in ()).throw(error) if Path(b).name == name else real(a, b))


@pytest.mark.parametrize("what", ["the settings can't be used", "the last step fails"])
@pytest.mark.parametrize("kind", OTHERS)
def test_one_that_fails_leaves_the_server_as_it_was(pair, monkeypatch, kind, what):
    m, archive = pair(kind)
    path, before = snapshots.note_path(archive), is_now(m.config.root)
    good = path.read_text(encoding="utf-8")
    with monkeypatch.context() as mp:
        if what == "the last step fails":
            fails_at(mp, DONE, OSError(errno.ENOSPC, "No space left on device"))
        else:
            note = json.loads(good)
            note["toml"] = configmod.with_value(note["toml"], "server", "memory", '"a lot"')
            path.write_text(json.dumps(note), encoding="utf-8")
        with pytest.raises(backup.RestoreError, match=r"The server was left as it was$"):
            snapshots.roll_back(archive, m)
    assert is_now(m.config.root) == before and not beside(m.config.root)
    is_a(m, kind)
    assert start(m) == "started"
    path.write_text(good, encoding="utf-8")
    snapshots.roll_back(archive, m)
    is_a(m, "fabric", MODS)


@pytest.mark.parametrize("at", [configmod.CONFIG_NAME, lockmod.LOCK_NAME, DONE, "after it"])
@pytest.mark.parametrize("kind", OTHERS)
def test_the_power_goes(pair, kinds, monkeypatch, kind, at):
    """Before the settings are in, between them and the list, before it's done and once it is: at the next start it's all
    the one type or all the other."""
    m, archive = pair(kind)
    root, before = m.config.root, is_now(m.config.root)
    with monkeypatch.context() as mp:
        if at == "after it":
            real = wholeback.rmtree
            mp.setattr(backup, "rmtree", lambda p, *a, **k: (_ for _ in ()).throw(Off) if (root / configmod.STATE_DIR / "roll-back" / DONE).is_file() else real(p, *a, **k))
        else:
            fails_at(mp, at, Off)
        with pytest.raises(Off):
            snapshots.roll_back(archive, m)
    m = kinds(configmod.load(root))
    said = m.recover()
    if at == "after it":
        assert "had finished" in said
        is_a(m, "fabric", MODS)
    else:
        assert "everything was put back as it was before it" in said and is_now(root) == before
        is_a(m, kind)
    assert not beside(root) and start(m) == "started"


def test_the_type_is_said_in_plain_words_whatever_the_minecraft():
    """It said "vanilla fabric-1.21.1 → 1.21.1", and nothing at all when the Minecraft versions differ."""
    then = {"minecraft": "1.21.1", "loader": "fabric", "loader_version": "0.16.5"}
    assert snapshots.changes(then, {**then, "loader": "vanilla", "loader_version": "1.21.1"}) == ["Server type Fabric → Vanilla"]
    assert snapshots.changes(then, {"minecraft": "1.21.4", "loader": "neoforge", "loader_version": "21.4.1"}) == [
        "Server type Fabric → NeoForge", "Minecraft 1.21.1 → 1.21.4"]
    assert snapshots.changes(then, {**then, "loader_version": "0.16.9"}) == ["fabric 0.16.5 → 0.16.9"]


def test_a_type_changed_by_hand_is_still_refused(pair):
    m, _ = pair("vanilla")
    configmod.set_value(m.config.path, "server", "loader", '"fabric"')
    with pytest.raises(UpgradeError, match="isn't supported"):
        m.reload_config()
