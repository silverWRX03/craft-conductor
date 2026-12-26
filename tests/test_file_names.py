"""A mod file from your computer keeps its name, whatever letters and signs are in it (#739)."""

import re
from urllib.parse import quote

import pytest

from craft_conductor import join
from craft_conductor.clientpack import client_dir, own_name
from craft_conductor.http import HttpClient

from test_hub import login

NAMES = ["мод.jar", "Rückkehr.jar", "Let's Do! & more #2.jar", "模组 100% {новый} ~ $1;x.jar", "м" * 98 + ".jar"]
BAD = ["a/b.jar", "..\\b.jar", "../x.jar", "a:b.jar", "a\nb.jar", "a\u202ebraj.jar", ".hidden.jar", ".jar", "NUL.jar", "a?.jar", "<a>.jar",
       "м" * 99 + ".jar", "a" * 197 + ".jar"]
PAGES = {"mods/local": "servers/alpha/mods/local", "client/local": "servers/alpha/client/local", "hub/stage": "hub/stage"}


def send(c, page: str, name: str, data: bytes = b"a mod"):
    status, r, _ = c.call("POST", f"/api/{PAGES[page]}?filename={quote(name, safe='')}", raw=data)
    return status, r


@pytest.mark.parametrize("page", PAGES)
def test_each_page_takes_it(hub_env, page):
    hub, c = hub_env
    login(c)
    m = hub.get("alpha").m
    folder = {"mods/local": m.mods_dir, "client/local": client_dir(m.config), "hub/stage": hub.staging_dir}[page]
    for name in [*NAMES, "MOD.JAR"]:
        status, r = send(c, page, name)
        kept = "MOD.jar" if name == "MOD.JAR" else name  # (Fabric only takes ".jar")
        assert status == 200 and r.get("filename", r.get("name")) == kept, r
        assert [p.read_bytes() for p in folder.rglob("*") if p.name == kept] == [b"a mod"]
    before = sorted(p.name for p in hub.home.rglob("*") if p.is_file())
    for name in BAD:
        status, r = send(c, page, name)
        assert status == 400 and r["error"].startswith("that file's name can't be used"), (name, r)
    for name in ("mod.exe", "jar", "mod.jar.txt"):
        status, r = send(c, page, name)
        assert status == 400 and r["error"].startswith("only .jar"), (name, r)
    assert sorted(p.name for p in hub.home.rglob("*") if p.is_file()) == before


def test_a_friend_gets_it(hub_env, tmp_path):
    """From the server's own share address, as the link says. (Every friend's Craft Conductor since 0.30.0 checks the names
    in the list with this same pattern.)"""
    hub, c = hub_env
    login(c)
    for name in NAMES:
        assert send(c, "client/local", name, name.encode())[0] == 200
    assert c.post("/api/servers/alpha/client", {"enabled": True})[0] == 200
    assert sorted(c.get("/api/servers/alpha/client")[1]["local_mods"]) == sorted(NAMES)
    links = c.get("/api/servers/alpha/client")[1]["links"]
    link = join.parse_invite(links["local"] or links["internet"])
    j = join.Joiner(join.Invite("127.0.0.1", hub.share.port, link.token, link.fp), mc_dir=tmp_path / "mc", http=HttpClient(cache_ttl=0), say=lambda s: None)
    pack = j.fetch_pack()
    pack["mods"] = [x for x in pack["mods"] if x.get("local")]  # (the others aren't on this computer)
    assert all(re.fullmatch(r"[^/\\:*?\"<>|]{1,200}\.jar", x["filename"]) for x in pack["mods"])
    j.sync_mods(pack, tmp_path / "game")
    assert {p.name: p.read_bytes().decode() for p in (tmp_path / "game" / "mods").iterdir()} == {n: n for n in NAMES}

    # Moved to the server and back, and taken away.
    for name in NAMES:
        assert c.post("/api/servers/alpha/client/local/to-server", {"name": name})[0] == 200
        assert name in hub.get("alpha").m.unmanaged_jars()
        assert c.post("/api/servers/alpha/client/local/remove", {"name": name})[0] == 404


def test_names_as_before(hub_env):
    for name in ("my-mod+1.0.jar", "A (b) [c], d's_e.jar", "x" * 120 + ".jar"):
        assert own_name(name, ".jar") == name
    assert own_name("world.ZIP", ".jar", ".zip") == "world.zip" and own_name("world.zip", ".jar") is None
