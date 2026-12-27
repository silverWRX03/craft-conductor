"""Bringing existing worlds to a server: from a .zip or a singleplayer save."""

import gzip
import io
import subprocess
import sys
import zipfile

import pytest

from craft_conductor import backup, nbt, snapshots, world
from craft_conductor.nbt import BYTE, Tagged

from test_hub import login
from test_web import wait_for


def level_dat(name="My World", version="1.20.1", hardcore=False) -> bytes:
    return gzip.compress(nbt.dumps({"Data": {"LevelName": name, "Version": {"Name": version},
                                             "hardcore": Tagged(BYTE, int(hardcore))}}))


def zip_bytes(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_level_info():
    assert world.level_info(level_dat(hardcore=True)) == {"name": "My World", "version": "1.20.1", "hardcore": True, "mods": []}
    assert world.level_info(b"not gzip") == {}
    assert world.level_info(gzip.compress(nbt.dumps({"Data": "no group of values"}))) == {}


def test_install_from_zip(tmp_path):
    src = tmp_path / "w.zip"
    src.write_bytes(zip_bytes({"saves/My World/level.dat": level_dat(), "saves/My World/region/r.0.0.mca": b"r",
                               "saves/My World/session.lock": b"x", "saves/My World/../../evil.txt": b"x",
                               "readme.txt": b"not the world"}))
    info = world.install(src, tmp_path / "server" / "world")
    w = tmp_path / "server" / "world"
    assert info["name"] == "My World" and (w / "region" / "r.0.0.mca").read_bytes() == b"r"
    assert not (w / "session.lock").exists() and not (tmp_path / "evil.txt").exists() and not (w / "readme.txt").exists()
    with pytest.raises(world.WorldError, match="already exists"):
        world.install(src, w)

    # What a modpack put there for whatever world the server has goes in with it, and replaces nothing of it.
    for name in ("datapacks/p.zip", "region/r.0.0.mca", "region/r.1.1.mca", "data/x.dat", "serverconfig/a.toml"):
        (tmp_path / "s" / "world" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "s" / "world" / name).write_bytes(b"the pack's")
    world.install(src, tmp_path / "s" / "world")
    w = tmp_path / "s" / "world"
    assert (w / "level.dat").exists() and (w / "datapacks" / "p.zip").read_bytes() == (w / "serverconfig" / "a.toml").read_bytes() == b"the pack's"
    assert [p.name for p in (w / "region").iterdir()] == ["r.0.0.mca"] and (w / "region" / "r.0.0.mca").read_bytes() == b"r"
    assert not (w / "data").exists() and [p.name for p in (tmp_path / "s").iterdir()] == ["world"]

    # A Paper/Spigot server's world: the Nether and the End sit next to it.
    paper = tmp_path / "paper.zip"
    paper.write_bytes(zip_bytes({"world/level.dat": level_dat(), "world_nether/DIM-1/region/n.mca": b"n",
                                 "world_the_end/DIM1/region/e.mca": b"e"}))
    world.install(paper, tmp_path / "p")
    assert (tmp_path / "p" / "DIM-1" / "region" / "n.mca").read_bytes() == b"n"
    assert (tmp_path / "p" / "DIM1" / "region" / "e.mca").read_bytes() == b"e"

    empty = tmp_path / "empty.zip"
    empty.write_bytes(zip_bytes({"hello.txt": b"hi"}))
    with pytest.raises(world.WorldError, match="no level.dat"):
        world.install(empty, tmp_path / "x")
    assert not (tmp_path / "x").exists()


def test_replace_puts_the_old_world_back_on_failure(tmp_path):
    dest = tmp_path / "world"
    dest.mkdir()
    (dest / "level.dat").write_bytes(b"old")
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip")
    with pytest.raises(world.WorldError):
        world.replace(bad, dest)
    assert (dest / "level.dat").read_bytes() == b"old"
    good = tmp_path / "good.zip"
    good.write_bytes(zip_bytes({"level.dat": level_dat(name="New")}))
    assert world.replace(good, dest)["name"] == "New"
    assert not any(p.name.startswith(".") for p in tmp_path.iterdir())


def singleplayer(tmp_path):
    saves = tmp_path / "mc" / "saves"
    (saves / "Old").mkdir(parents=True)
    (saves / "Old" / "level.dat").write_bytes(level_dat(name="Old Times", version="1.16.5"))
    (saves / "Old" / "region").mkdir()
    (saves / "Old" / "region" / "r.0.0.mca").write_bytes(b"old region")
    (saves / "not a world").mkdir()
    return [("Minecraft Launcher", saves)]


def test_singleplayer_worlds(tmp_path):
    sources = singleplayer(tmp_path)
    worlds = world.list_saves(sources)
    assert [(w["name"], w["version"], w["launcher"]) for w in worlds] == [("Old Times", "1.16.5", "Minecraft Launcher")]
    assert world.find_save(worlds[0]["id"], sources) == sources[0][1] / "Old"
    with pytest.raises(world.WorldError):
        world.find_save("0" * 16, sources)
    world.install(sources[0][1] / "Old", tmp_path / "copy")
    assert (tmp_path / "copy" / "region" / "r.0.0.mca").read_bytes() == b"old region"


def test_worlds_on_the_web(hub_env, tmp_path, monkeypatch):
    hub, c = hub_env
    login(c)
    sources = singleplayer(tmp_path)
    monkeypatch.setattr(world, "_launcher_saves", lambda: sources)
    saves = c.get("/api/hub/saves")[1]["worlds"]
    assert saves[0]["name"] == "Old Times"

    # A new server started from a singleplayer world.
    status, body, _ = c.post("/api/hub/create", {"loader": "vanilla", "motd": "From save", "world": "save:" + saves[0]["id"],
                                                  "accept_eula": True})
    assert status == 200, body
    d = hub.get(body["id"])
    wait_for(lambda: d.last_job and d.last_job["name"] == "set up server", timeout=30)
    assert d.last_job["ok"], d.last_job
    assert (d.m.server_dir / "world" / "region" / "r.0.0.mca").read_bytes() == b"old region"
    assert c.post("/api/hub/create", {"loader": "vanilla", "world": "save:" + "0" * 16, "accept_eula": True})[0] == 400
    assert c.post("/api/hub/create", {"loader": "vanilla", "world": "../x", "accept_eula": True})[0] == 400

    # Replacing the world of an existing server, from an uploaded .zip; the old one is backed up.
    alpha = hub.get("alpha")
    (alpha.m.server_dir / "world").mkdir(exist_ok=True)
    (alpha.m.server_dir / "world" / "level.dat").write_bytes(b"alpha's world")
    staged = c.call("POST", "/api/hub/stage?filename=new.zip", raw=zip_bytes({"New/level.dat": level_dat(name="New")}))[1]
    assert c.post("/api/servers/alpha/world/replace", {"world": staged["id"]})[0] == 200
    wait_for(lambda: alpha.last_job and alpha.last_job["name"] == "replace world", timeout=30)
    assert alpha.last_job["ok"], alpha.last_job
    assert world.level_info((alpha.m.server_dir / "world" / "level.dat").read_bytes())["name"] == "New"
    kept = next(b for b in backup.list_backups(alpha.m.config.backups.dir) if "before-new-world" in b.name)
    assert snapshots.load(kept)["minecraft"] == alpha.m.lock.minecraft  # (with its details, #702)
    assert c.post("/api/servers/alpha/world/replace", {"world": "nope"})[0] == 400


# Holds a world's session.lock the way Minecraft does while the world is open (an OS lock).
LOCKER = """
import os, sys
f = open(sys.argv[1], "r+b")
if os.name == "nt":
    import msvcrt
    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1 << 20)
else:
    import fcntl
    fcntl.lockf(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
print("locked", flush=True)
sys.stdin.read()
"""


def test_a_world_open_in_minecraft_is_not_copied(hub_env, tmp_path, monkeypatch):
    """Minecraft (1.16 and newer) locks a world's session.lock while the world is open; in
    single-player, until Save and Quit to Title. A copy made then could catch it half-saved, so
    it's refused, and says how to close it. (packaging/e2e_test.py checks a real server's lock.)"""
    hub, c = hub_env
    login(c)
    sources = singleplayer(tmp_path)
    monkeypatch.setattr(world, "_launcher_saves", lambda: sources)
    save = sources[0][1] / "Old"
    (save / "session.lock").write_bytes("☃".encode())  # (what Minecraft writes in it)
    assert not world.in_use(save)
    holder = subprocess.Popen([sys.executable, "-c", LOCKER, str(save / "session.lock")],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "locked"
        assert world.in_use(save)
        with pytest.raises(world.WorldError, match="open in Minecraft"):
            world.install(save, tmp_path / "copy")
        assert not (tmp_path / "copy").exists()
        sid, servers = world.list_saves(sources)[0]["id"], set(hub.daemons)
        status, body, _ = c.post("/api/hub/create", {"loader": "vanilla", "motd": "From save", "world": "save:" + sid,
                                                      "accept_eula": True})
        assert status == 400 and "Save and Quit to Title" in body["error"]
        assert set(hub.daemons) == servers  # (nothing was made)
    finally:
        holder.stdin.close()
        holder.wait(timeout=10)
    assert not world.in_use(save)  # closed in Minecraft: it copies
    world.install(save, tmp_path / "copy")
    assert (tmp_path / "copy" / "region" / "r.0.0.mca").read_bytes() == b"old region"


def test_a_world_from_a_newer_minecraft_is_asked_about_first(hub_env):
    """#233: a world last played on 26.3, brought into a 26.2 server, was opened (and saved) by the
    setup's first start without a word. It's refused until the person says to import it anyway."""
    hub, c = hub_env
    login(c)
    staged = c.call("POST", "/api/hub/stage?filename=newer.zip", raw=zip_bytes({"W/level.dat": level_dat(version="26.3")}))[1]
    body = {"loader": "vanilla", "minecraft": "26.2", "motd": "Newer", "world": staged["id"], "accept_eula": True}
    status, r, _ = c.post("/api/hub/create", body)
    assert status == 400 and "last played on Minecraft 26.3, newer than this server's 26.2" in r["error"], r
    assert not (hub.servers_dir / "newer").exists()  # (nothing written)
    from craft_conductor import setup as setupmod
    for minecraft in ("26.3", "26.10", "latest"):  # (the same, newer, or the newest: no question)
        spec = setupmod.SetupSpec.from_dict({"loader": "vanilla", "minecraft": minecraft, "accept_eula": True})
        spec.world_source = hub.world_source(staged["id"])
        setupmod.world_not_newer(spec)  # (raises when it's refused)
    status, r, _ = c.post("/api/hub/create", {**body, "world_older_ok": True})
    assert status == 200, r


# ---------------------------------------------------------------- a replaced world that's left over (#755)
def worlds(sd, new=None, old=True):
    """A server's folder as it was when the power went while the old world was being deleted."""
    (sd / "world" / "region").mkdir(parents=True, exist_ok=True)
    (sd / "world" / "level.dat").write_bytes(level_dat(name="New") if new is None else new)
    (sd / ".world.replaced" / "region").mkdir(parents=True)
    if old:
        (sd / ".world.replaced" / "level.dat").write_bytes(level_dat(name="Old"))
    (sd / ".world.replaced" / "region" / "r.0.0.mca").write_bytes(b"old region")


@pytest.mark.parametrize("old", [True, False], ids=["whole", "half deleted"])
def test_a_replaced_world_thats_left_over_goes_at_the_next_opening(tmp_path, old):
    sd = tmp_path / "server"
    import shutil
    worlds(sd, old=old)
    assert not world.recover(sd / "world")  # (nothing was put back)
    assert [p.name for p in sd.iterdir()] == ["world"]
    shutil.rmtree(sd / "world")  # (to get a new one: the old one doesn't come back)
    assert not world.recover(sd / "world") and not list(sd.iterdir())


@pytest.mark.parametrize("new", [b"", b"cut off", None], ids=["empty", "damaged", "missing"])
def test_the_only_whole_world_is_never_deleted_nor_left_out(tmp_path, new):
    sd = tmp_path / "server"
    worlds(sd, new=new or b"")
    if new is None:
        (sd / "world" / "level.dat").unlink()
    world.recover(sd / "world")
    assert (sd / ".world.replaced" / "region" / "r.0.0.mca").read_bytes() == b"old region"
    assert ".world.replaced" not in world.left_over(sd)


def test_replacing_a_world_cut_off_at_any_moment_never_brings_parts_of_one_back(tmp_path, monkeypatch):
    """Each moment a folder is renamed or something in it is deleted; then Craft Conductor is opened, and later the
    world is deleted by hand."""
    import os
    import shutil

    class Off(BaseException):
        pass
    new = tmp_path / "new.zip"
    new.write_bytes(zip_bytes({"level.dat": level_dat(name="New"), "region/r.0.0.mca": b"new region"}))
    whole = {"Old": b"old region", "New": b"new region"}
    at, seen = 0, []
    while True:
        at += 1
        sd, left = tmp_path / f"s{at}", [at]
        (sd / "world" / "region").mkdir(parents=True)
        (sd / "world" / "level.dat").write_bytes(level_dat(name="Old"))
        (sd / "world" / "region" / "r.0.0.mca").write_bytes(b"old region")

        def cut(real):
            def step(*a, **k):
                left[0] -= 1
                if left[0] <= 0:
                    raise Off
                return real(*a, **k)
            return step
        with monkeypatch.context() as m:
            for name in ("replace", "unlink", "rmdir"):
                m.setattr(os, name, cut(getattr(os, name)))
            try:
                world.replace(new, sd / "world")
            except Off:
                pass
        if left[0] > 0:
            break
        world.recover(sd / "world")
        name = world.level_info((sd / "world" / "level.dat").read_bytes())["name"]
        assert (sd / "world" / "region" / "r.0.0.mca").read_bytes() == whole[name], at
        assert [p.name for p in sd.iterdir()] == ["world"], at
        seen.append(name)
        shutil.rmtree(sd / "world")
        assert not world.recover(sd / "world") and not list(sd.iterdir()), at
    assert set(seen) == {"Old", "New"} and len(seen) > 5


def test_a_replaced_world_with_a_file_in_use_doesnt_come_back(tmp_path, monkeypatch):
    """Windows won't delete a file that's open: what's left goes at the next opening, or the one after it."""
    sd = tmp_path / "server"
    worlds(sd)
    with monkeypatch.context() as m:
        m.setattr(world, "rmtree", lambda path, ignore_errors=False: None)
        world.recover(sd / "world")
    assert not (sd / ".world.replaced").exists() and world.left_over(sd) >= {p.name for p in sd.glob(".*")}
    world.recover(sd / "world")
    assert [p.name for p in sd.iterdir()] == ["world"]


def test_a_replaced_world_that_was_a_link_leaves_what_it_led_to(tmp_path):
    from test_setup_again import link_to
    far, sd = tmp_path / "far", tmp_path / "server"
    far.mkdir()
    sd.mkdir()
    (far / "level.dat").write_bytes(level_dat(name="Old"))
    link_to(sd / "world", far)
    new = tmp_path / "new.zip"
    new.write_bytes(zip_bytes({"level.dat": level_dat(name="New")}))
    world.replace(new, sd / "world")
    assert [p.name for p in sd.iterdir()] == ["world"] and [p.name for p in far.iterdir()] == ["level.dat"]


def test_whats_left_of_a_replaced_world_isnt_in_backups_or_exports(hub_env, tmp_path):
    import tarfile
    from craft_conductor import transfer
    hub, c = hub_env
    m = hub.get("alpha").m
    worlds(m.server_dir)
    (m.server_dir / ".world.importing").mkdir()
    (m.server_dir / ".world.importing" / "level.dat").write_bytes(b"half")

    def held():
        with tarfile.open(backup.create(m.server_dir, m.config.backups.dir, "b", [])) as t, \
                zipfile.ZipFile(transfer.export(m, tmp_path / "x.zip")) as z:
            return [{n.split("/")[1] for n in names if n.startswith("server/") and "world" in n} for names in (t.getnames(), z.namelist())]
    assert held() == [{"world"}, {"world"}]
    (m.server_dir / "world" / "level.dat").write_bytes(b"cut off")  # (the old one is the only whole one)
    assert held() == [{"world", ".world.replaced"}] * 2
    (m.server_dir / "world" / "level.dat").write_bytes(level_dat(name="New"))
    m.recover()  # (as at every opening and before every start)
    assert not list(m.server_dir.glob(".world.*"))
