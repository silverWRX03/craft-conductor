"""A backup without its details file, of a server of another type: it's refused before anything is changed, as the settings
would stay this type's and the next Start would put that on the backup's world. A server's own backup never is (#782)."""

import json
import shutil
from pathlib import Path

import pytest

from craft_conductor import backup, lock as lockmod, snapshots
from craft_conductor.loaders import LOADERS, paper, purpur

from test_hub import login
from test_manager import manager
from test_restore_another_type import command, job  # noqa: F401 (command: the fixture)
from test_roll_back_cut_off import beside, is_now

# What each type's install leaves in the server's folder.
FILES = {"fabric": ["fabric-server-launch.jar", "libraries/net/fabricmc/x.jar"],
         "quilt": ["quilt-server-launch.jar", "server.jar", "libraries/org/quiltmc/x.jar"],
         "neoforge": ["libraries/net/neoforged/neoforge/21.1.1/win_args.txt", "run.bat"],
         "forge": ["libraries/net/minecraftforge/forge/1.21.1-52.0.1/win_args.txt", "libraries/net/minecraftforge/srgutils/x.jar", "run.bat"],
         "paper": ["paper.jar", "cache/mojang_1.21.1.jar"], "purpur": ["purpur.jar", "cache/mojang_1.21.1.jar"], "vanilla": ["server.jar"]}
NAMES = {"fabric": "Fabric", "quilt": "Quilt", "neoforge": "NeoForge", "forge": "Forge", "paper": "Paper", "purpur": "Purpur", "vanilla": "Vanilla"}
TOLD = [x for x in FILES if x != "vanilla"]


def put(folder: Path, files) -> None:
    for name in files:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(b"x")


@pytest.fixture
def server(make_config, http):
    """A server of that type, as installed, with these files too."""
    def make(kind: str, also=()):
        m = manager(make_config([], loader=kind), http, ["1.21.1"])
        m.loader.name, m.lock = kind, lockmod.Lock(minecraft="1.21.1", loader=kind, loader_version="1", runtime_files=FILES[kind])
        put(m.server_dir, [*FILES[kind], "world/level.dat", *also])
        lockmod.save(m.config.root, m.lock)
        return m
    return make


def backup_of(tmp_path, m, kind: str, also=(), exclude=()) -> Path:
    """A backup of another server, of that type, without details."""
    there = tmp_path / "elsewhere" / "server"
    shutil.rmtree(there, ignore_errors=True)
    put(there, [*FILES[kind], "world/level.dat", "world/theirs.txt", *also])
    return backup.create(there, m.config.backups.dir, "theirs", list(exclude))


def said(then: str, now: str) -> str:
    return (f"This is a backup of a {NAMES[then]} server, and this server is {NAMES[now]}. It has no details file (or a damaged one), so it "
            f"can't be restored here: make a new {NAMES[then]} server and restore it there. Nothing was changed.")


def goes(m, archive: Path) -> None:
    assert snapshots.roll_back(archive, m).startswith(f"restored {archive.name}")


def test_the_marks_are_what_the_types_install():
    assert snapshots.MARKS.keys() == LOADERS.keys() == FILES.keys()
    for kind in ("fabric", "quilt"):
        assert snapshots.MARKS[kind] == LOADERS[kind].launcher
    assert (snapshots.MARKS["paper"], snapshots.MARKS["purpur"]) == (paper.JAR, purpur.JAR)


@pytest.mark.parametrize("now", ["vanilla", "paper", "neoforge", "fabric"])
@pytest.mark.parametrize("then", TOLD)
def test_another_types_is_refused(server, tmp_path, command, then, now):  # noqa: F811
    m = server(now)
    archive = backup_of(tmp_path, m, then)
    if then == now or (then, now) == ("quilt", "vanilla"):  # (a Quilt server has Vanilla's server.jar: it can't be told)
        return goes(m, archive)
    before = is_now(m.config.root)
    with pytest.raises(backup.RestoreError) as e:
        snapshots.roll_back(archive, m)
    assert str(e.value) == said(then, now)
    assert command(m, archive) == f"1\n{said(then, now)}\n"
    assert is_now(m.config.root) == before and not beside(m.config.root)


def test_refused_on_the_page(hub_env, tmp_path):
    hub, c = hub_env
    login(c)
    m = hub.get("alpha").m
    put(m.server_dir, FILES["fabric"])
    archive, own = backup_of(tmp_path, m, "paper"), backup.create(m.server_dir, m.config.backups.dir, "own", [])
    before = is_now(m.config.root)
    done = job(hub, c, "alpha", "/backups/restore", {"name": archive.name})
    assert not done["ok"] and done["message"].splitlines()[0] == said("paper", "fabric") and is_now(m.config.root) == before
    done = job(hub, c, "alpha", "/backups/restore", {"name": own.name})
    assert done["ok"] and done["message"].startswith(f"restored {own.name}")


@pytest.mark.parametrize("details", ["damaged", "there"])
def test_the_details_file(server, tmp_path, details):
    m = server("vanilla")
    archive = backup_of(tmp_path, m, "fabric")
    note = {"minecraft": "1.21.1", "loader": "fabric", "loader_version": "1", "mods": {}, "client_mods": {}, "properties": {},
            "toml": m.config.path.read_text(encoding="utf-8").replace('"vanilla"', '"fabric"'),
            "lock": json.dumps({**m.lock.to_dict(), "loader": "fabric"})}
    snapshots.note_path(archive).write_text(json.dumps(note)[:-9 if details == "damaged" else None], encoding="utf-8")
    if details == "damaged":
        with pytest.raises(backup.RestoreError, match="or a damaged one"):
            snapshots.roll_back(archive, m)
    else:
        assert "rolled back to" in snapshots.roll_back(archive, m) and m.config.server.loader == "fabric"


@pytest.mark.parametrize("folder", ["whole", "without its own files", "empty", "gone"])
@pytest.mark.parametrize("stray", ["", *TOLD])
@pytest.mark.parametrize("kind", FILES)
def test_its_own_backup_never_is(server, kind, stray, folder):
    """Also with another type's files lying about in the backup, that aren't in the folder any more, nor is anything else."""
    m = server(kind, FILES.get(stray, ()))
    archive = backup.create(m.server_dir, m.config.backups.dir, "own", [])
    if folder in ("empty", "gone"):
        shutil.rmtree(m.server_dir)
        if folder == "empty":
            m.server_dir.mkdir()
    else:
        for name in {*FILES.get(stray, ()), *(FILES[kind] if folder != "whole" else ())} - (set(FILES[kind]) if folder == "whole" else set()):
            (m.server_dir / name).unlink()
    assert snapshots._by_its_names(archive, m) == ""
    if stray in ("", "paper"):
        goes(m, archive)
        assert all((m.server_dir / name).is_file() for name in FILES[kind])


def test_when_it_cant_be_told(server, tmp_path):
    """As before: it's restored."""
    m = server("vanilla", ["paper.jar"])
    assert snapshots._by_its_names(backup_of(tmp_path, m, "paper"), m) == ""  # (an old paper.jar in this server's folder)
    m = server("neoforge")
    (m.server_dir / "paper.jar").unlink()
    for archive in (backup_of(tmp_path, m, "vanilla"), backup_of(tmp_path, m, "fabric", also=["paper.jar"]),  # (no mark, and two)
                    backup_of(tmp_path, m, "fabric", exclude=["libraries"])):  # (this one's own may have been left out)
        assert snapshots._by_its_names(archive, m) == ""
    m.config.server.loader = "paper"  # (changed by hand: what's installed is still NeoForge)
    assert snapshots._by_its_names(backup_of(tmp_path, m, "neoforge"), m) == ""


def test_a_file_that_couldnt_be_read_is_missing_in_it(server, tmp_path, monkeypatch):
    m = server("vanilla")
    real = backup._add_tree

    def unreadable(tar, folder, name, keep, failed, *rest):
        real(tar, folder, name, keep, failed, *rest)
        if name == "server":
            failed("server.jar", PermissionError(13, "in use"))
    monkeypatch.setattr(backup, "_add_tree", unreadable)
    assert snapshots._by_its_names(backup_of(tmp_path, m, "paper"), m) == ""


def test_a_damaged_backup_says_that_its_damaged(server, tmp_path):
    m = server("vanilla")
    archive = backup_of(tmp_path, m, "fabric", also=[f"world/{n}" for n in range(200)])
    archive.write_bytes(archive.read_bytes()[:400])
    with pytest.raises(backup.RestoreError, match="can't be restored"):
        snapshots.roll_back(archive, m)
