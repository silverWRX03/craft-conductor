"""Adding a server to Prism, the Modrinth App and CurseForge, and the friend's page (mcfui)."""

import hashlib
import json
import threading
import urllib.request
import zipfile

import pytest

from craft_conductor import join, joinui, launchers, nbt

from test_friends import pack
from test_web import Client, wait_for

JAR = b"mod bytes"
CF_JAR = b"cf mod bytes"


def mods():
    return [
        {"name": "A", "filename": "a.jar", "url": "https://cdn.modrinth.com/data/A/versions/1/a.jar",
         "sha1": hashlib.sha1(JAR).hexdigest(), "side": "both"},
        {"name": "C", "filename": "c.jar", "url": "https://edge.forgecdn.net/files/1/2/c.jar",
         "sha1": hashlib.sha1(CF_JAR).hexdigest(), "side": "client"},
    ]


@pytest.fixture
def joiner(tmp_path, http):
    http.files[mods()[0]["url"]] = JAR
    http.files[mods()[1]["url"]] = CF_JAR
    return join.Joiner(join.Invite("mc.example.com", 8766, "A" * 24, "F" * 43), mc_dir=tmp_path / ".minecraft", http=http,
                       say=lambda s: None)


def test_prism_instance(tmp_path, joiner):
    prism = tmp_path / "PrismLauncher"
    r = launchers.install_prism(joiner, pack(mods=mods()), "weekend-survival", prism)
    inst = prism / "instances" / "craft-conductor-weekend-survival"
    assert r["downloaded"] == 2 and (inst / ".minecraft" / "mods" / "a.jar").read_bytes() == JAR
    components = json.loads((inst / "mmc-pack.json").read_text())["components"]
    assert [(c["uid"], c["version"]) for c in components] == [
        ("net.minecraft", "1.21.1"), ("net.fabricmc.intermediary", "1.21.1"), ("net.fabricmc.fabric-loader", "0.16.5")]
    cfg = (inst / "instance.cfg").read_text()
    assert "name=Weekend Survival" in cfg and "JoinServerOnLaunchAddress=mc.example.com" in cfg and "MaxMemAlloc=4096" in cfg
    assert nbt.loads((inst / ".minecraft" / "servers.dat").read_bytes())["servers"][0]["ip"] == "mc.example.com"
    # Running it again keeps settings changed in Prism, and follows the server's changes.
    (inst / "instance.cfg").write_text(cfg.replace("iconKey=default", "iconKey=creeper"))
    launchers.install_prism(joiner, pack(mods=[], loader="neoforge", loader_version="21.1.77"), "weekend-survival", prism)
    assert "iconKey=creeper" in (inst / "instance.cfg").read_text()
    assert json.loads((inst / "mmc-pack.json").read_text())["components"][1] == {"uid": "net.neoforged", "version": "21.1.77"}
    assert not (inst / ".minecraft" / "mods" / "a.jar").exists()


@pytest.mark.parametrize("name, written", [
    ("Weekend Survival", "Weekend Survival"), ("Survival, creative and more", '"Survival, creative and more"'),
    ("Fun; no griefing", '"Fun; no griefing"'), ('The 12" club', '"The 12\\" club"'), ("back\\slash", '"back\\\\slash"'),
    ("a=b", "a=b"), ("@home", "@@home"), ("Zoë's café", "Zoë's café"), ("two\nlines", "two lines")])
def test_a_servers_name_in_prisms_settings_is_written_as_prism_does(tmp_path, joiner, name, written):
    """A comma, a semicolon or quotes in it left Prism without the name, or without what comes after it (#719)."""
    for _ in range(2):  # (again: the file that's there is read first)
        launchers.install_prism(joiner, {**pack(mods=[]), "name": name}, "club", tmp_path)
        lines = (tmp_path / "instances" / "craft-conductor-club" / "instance.cfg").read_text(encoding="utf-8").splitlines()
        assert [x for x in lines if x.startswith("name=")] == [f"name={written}"]
        assert "JoinServerOnLaunchAddress=mc.example.com" in lines and "MaxMemAlloc=4096" in lines
    assert launchers.ini_text(written) == " ".join(name.splitlines())   # (as the uninstall list shows it)


def test_a_game_installed_before_with_a_name_prism_couldnt_read_is_updated_in_place(tmp_path, joiner):
    from craft_conductor.uninstall import _instance_name
    named = {**pack(mods=[]), "name": 'Fun; no "griefing"'}
    launchers.install_prism(joiner, named, "fun", tmp_path)
    cfg = tmp_path / "instances" / "craft-conductor-fun" / "instance.cfg"
    lines = cfg.read_text(encoding="utf-8").splitlines()
    assert _instance_name(cfg.parent) == named["name"]
    cfg.write_text("\n".join(f"name={named['name']}" if x.startswith("name=") else x for x in lines) + "\n", encoding="utf-8")
    assert _instance_name(cfg.parent) == named["name"]   # (written by 0.31.4, without quotes)
    launchers.install_prism(joiner, named, "fun", tmp_path)
    assert cfg.read_text(encoding="utf-8").splitlines() == lines
    assert [x.name for x in (tmp_path / "instances").iterdir()] == ["craft-conductor-fun"]


def test_prism_instance_goes_to_prisms_own_instances_folder(tmp_path, joiner):
    """Prism's Folders settings can move instances to another drive (InstanceDir in prismlauncher.cfg,
    each backslash doubled): the instance goes there, or Prism never shows it."""
    prism = tmp_path / "PrismLauncher"
    prism.mkdir()
    elsewhere = tmp_path / "Games" / "Prism instances"
    (prism / "prismlauncher.cfg").write_text(
        "[General]\nIconsDir=icons\nInstanceDir=" + str(elsewhere).replace("\\", "\\\\") + "\nLanguage=en_US\n", encoding="utf-8")
    r = launchers.install_prism(joiner, pack(mods=mods()), "weekend-survival", prism)
    inst = elsewhere / "craft-conductor-weekend-survival"
    assert r["where"] == str(inst) and (inst / "instance.cfg").exists() and (inst / ".minecraft" / "mods" / "a.jar").exists()
    assert not (prism / "instances").exists()
    # A relative folder is inside Prism's own; none set (or no settings file) is Prism's default.
    (prism / "prismlauncher.cfg").write_text("InstanceDir=my instances\n", encoding="utf-8")
    assert launchers.prism_instances(prism) == prism / "my instances"
    (prism / "prismlauncher.cfg").write_text("Language=en_US\n", encoding="utf-8")
    assert launchers.prism_instances(prism) == prism / "instances"
    assert launchers.prism_instances(tmp_path / "no-prism") == tmp_path / "no-prism" / "instances"


def test_a_server_name_on_two_lines_stays_one_setting(tmp_path, joiner):
    """A two-line motd (or a name from a server you don't trust) reaches a friend's launchers as one
    line: in Prism's instance.cfg, a line break would start another setting of its own."""
    raw = pack(mods=[])
    raw["name"] = "Welcome!\nJvmArgs=-XX:+Wrong\r\tSecond\x00line"
    checked = join.validate_pack(raw)
    assert checked["name"] == "Welcome! JvmArgs=-XX:+Wrong Second line"
    prism = tmp_path / "PrismLauncher"
    launchers.install_prism(joiner, checked, "weekend-survival", prism)
    cfg = (prism / "instances" / "craft-conductor-weekend-survival" / "instance.cfg").read_text(encoding="utf-8")
    assert "\nJvmArgs=" not in cfg and "name=Welcome! JvmArgs=-XX:+Wrong Second line\n" in cfg
    # (and a name given straight to the installer, as a local pack could be, is kept on its line too)
    launchers.install_prism(joiner, {**checked, "name": "One\nIconKey=x"}, "weekend-survival", prism)
    cfg = (prism / "instances" / "craft-conductor-weekend-survival" / "instance.cfg").read_text(encoding="utf-8")
    assert "\nIconKey=" not in cfg and "name=One IconKey=x\n" in cfg
    with pytest.raises(join.JoinError, match="name"):
        join.validate_pack({**pack(mods=[]), "name": "\n\t\x01"})


def test_modrinth_pack(tmp_path, joiner):
    path = launchers.build_mrpack(joiner, pack(mods=mods()), tmp_path)
    assert path.name == "Weekend Survival.mrpack"
    with zipfile.ZipFile(path) as z:
        index = json.loads(z.read("modrinth.index.json"))
        assert index["dependencies"] == {"minecraft": "1.21.1", "fabric-loader": "0.16.5"}
        assert [f["path"] for f in index["files"]] == ["mods/a.jar"]  # on Modrinth's CDN: by link
        f = index["files"][0]
        assert f["fileSize"] == len(JAR) and f["hashes"]["sha512"] == hashlib.sha512(JAR).hexdigest()
        assert z.read("overrides/mods/c.jar") == CF_JAR  # elsewhere: inside the pack
        assert nbt.loads(z.read("overrides/servers.dat"))["servers"][0]["name"] == "Weekend Survival"
    assert launchers.build_mrpack(joiner, pack(), tmp_path).name == "Weekend Survival (2).mrpack"


def test_curseforge_pack(tmp_path, joiner):
    path = launchers.build_curseforge(joiner, pack(mods=mods(), loader="forge", loader_version="47.3.0"), tmp_path)
    with zipfile.ZipFile(path) as z:
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["minecraft"] == {"version": "1.21.1", "modLoaders": [{"id": "forge-47.3.0", "primary": True}]}
        assert manifest["manifestType"] == "minecraftModpack" and manifest["overrides"] == "overrides"
        assert z.read("overrides/mods/a.jar") == JAR and z.read("overrides/mods/c.jar") == CF_JAR


def test_tampered_mod_is_refused(tmp_path, joiner, http):
    http.files[mods()[0]["url"]] = b"evil"
    with pytest.raises(join.JoinError, match="checksum"):
        launchers.build_curseforge(joiner, pack(mods=mods()), tmp_path)


def test_run_targets_keeps_going(tmp_path, joiner, monkeypatch):
    monkeypatch.setattr(launchers, "prism_dirs", lambda: [tmp_path / "no-prism"])
    results = joiner.run_targets(pack(mods=mods()), ["curseforge", "minecraft", "prism", "modrinth"],
                                 open_after=False, out_dir=tmp_path)
    by = {r["launcher"]: r for r in results}
    assert [r["launcher"] for r in results] == ["minecraft", "prism", "modrinth", "curseforge"]
    assert not by["minecraft"]["ok"] and "Minecraft Launcher" in by["minecraft"]["message"]  # not installed
    assert not by["prism"]["ok"] and by["modrinth"]["ok"] and by["curseforge"]["ok"]
    assert (tmp_path / "Weekend Survival.mrpack").exists()


def test_detect(tmp_path, monkeypatch):
    mc = tmp_path / ".minecraft"
    mc.mkdir()
    (mc / "launcher_profiles.json").write_text("{}")
    (tmp_path / "prism" / "instances").mkdir(parents=True)
    found = {f.key: f for f in launchers.detect(mc, tmp_path / "prism")}
    assert found["minecraft"].found and found["prism"].found and set(found) == set(launchers.KEYS)


def test_friend_page(tmp_path, http, joiner, monkeypatch):
    http.json["https://mc.example.com:8766/join/" + "A" * 24 + "/pack.json"] = pack(mods=mods())
    monkeypatch.setattr(launchers, "open_prism", lambda slug, address: True)
    ui = joinui.JoinUI(join.Invite("mc.example.com", 8766, "A" * 24, "F" * 43), mc_dir=tmp_path / ".minecraft", http=http,
                       prism_dir=tmp_path / "prism", out_dir=tmp_path)
    (tmp_path / "prism" / "instances").mkdir(parents=True)
    url = ui.start()
    try:
        c = Client(url.rstrip("/"))
        status, page, _ = c.get("/")
        assert status == 200 and "join.js" in page
        info = c.get("/api/info")[1]
        assert info["pack"]["name"] == "Weekend Survival" and info["pack"]["mods"] == ["A", "C"]
        assert {x["key"]: x["found"] for x in info["launchers"]}["prism"]
        # Without the secret, from another site, or without the header: refused.
        assert Client(url.split("/", 3)[0] + "//" + url.split("/")[2]).get("/api/info")[0] == 404
        assert c.call("GET", "/api/info", headers={"Host": "evil.example:80"})[0] == 403
        req = urllib.request.Request(url + "api/setup", data=b'{"launchers":["prism"]}', method="POST")
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(req, timeout=5)
        assert c.post("/api/setup", {"launchers": []})[0] == 400

        assert info["pack"]["memory_gb"] == 4 and "system_gb" in info
        assert c.post("/api/setup", {"launchers": ["prism"], "memory_gb": 999})[0] == 400
        assert c.post("/api/setup", {"launchers": ["prism", "modrinth"], "memory_gb": 6})[0] == 200  # their own choice
        wait_for(lambda: not ui.running and ui.results, timeout=20)
        cfg = (tmp_path / "prism" / "instances" / "craft-conductor-weekend-survival" / "instance.cfg").read_text()
        assert "MaxMemAlloc=6144" in cfg
        progress = c.get("/api/progress?since=0")[1]
        assert [r["ok"] for r in progress["results"]] == [True, True] and "Finished." in progress["lines"]
        assert c.get(f"/api/progress?since=0&run={progress['run']}")[1]["lines"] == progress["lines"]
        assert c.get("/api/progress?since=x")[0] == 400 and c.get("/api/progress?run=x")[0] == 400
        assert (tmp_path / "prism" / "instances" / "craft-conductor-weekend-survival" / "mmc-pack.json").exists()
        assert c.post("/api/open", {"launcher": "prism"})[1]["ok"]
        assert c.post("/api/quit")[0] == 200 and ui.done.is_set()
    finally:
        ui.stop()


def test_friend_page_when_the_server_is_away(tmp_path, http):
    ui = joinui.JoinUI(join.Invite("mc.example.com", 8766, "B" * 24, "F" * 43), mc_dir=tmp_path, http=http)
    info = ui.info()
    assert info["pack"] is None and "new one" in info["error"]  # the invite isn't known there
    with pytest.raises(ValueError):
        ui.setup(["minecraft"])


def test_join_opens_the_page_or_falls_back(monkeypatch, capsys):
    from craft_conductor import cli
    code = "A" * 24
    monkeypatch.setattr(cli, "interactive", lambda: True)
    calls = []
    monkeypatch.setattr(joinui, "run", lambda invite, **kw: calls.append("page") or None)  # no browser
    monkeypatch.setattr(join, "run_interactive", lambda invite, **kw: calls.append(kw["targets"]) or 0)
    assert cli.main(["join", join.Invite("mc.example.com", 8766, code, "F" * 43).code]) == 0
    assert calls == ["page", ["minecraft"]]
    calls.clear()
    assert cli.main(["join", join.Invite("mc.example.com", 8766, code, "F" * 43).code, "--launcher", "prism,modrinth"]) == 0
    assert calls == [["prism", "modrinth"]]
    assert cli.main(["join", join.Invite("mc.example.com", 8766, code, "F" * 43).code, "--launcher", "tlauncher"]) == 2


def test_opening_craft_conductor_again_brings_its_page_back(tmp_path, http):
    """A friend closes the tab by mistake, then opens craft-conductor again (or "Open in craft-conductor" on an invite
    page): the craft-conductor that's still running shows its page again, with the new invite."""
    mc = tmp_path / ".minecraft"
    ui = joinui.JoinUI(None, mc_dir=mc, http=http)
    opened = []
    ui.open_browser = opened.append
    url = ui.start()
    try:
        note = mc / "craft-conductor" / "join-running.json"
        assert json.loads(note.read_text())["token"] == ui.token
        invite = join.Invite("mc.example.com", 8766, "C" * 24, "F" * 43)
        assert joinui.hand_over(mc, invite)
        wait_for(lambda: opened)
        assert opened == [url] and ui.invite == invite
        # no invite: the page again, back at Servers you've joined (not the server shown last, #354)
        assert joinui.hand_over(mc, None) and ui.invite is None
    finally:
        ui.stop()
    assert not note.exists()
    note.write_text(json.dumps({"port": 1, "token": "D" * 24}))  # left over from a crash
    assert not joinui.hand_over(mc, None)


def _open_copy(mc, http, version):
    """A craft-conductor already open on this computer, running as run() does, that noted the given version
    (None: noted none, as every copy before 0.31.4 did)."""
    ui = joinui.JoinUI(None, mc_dir=mc, http=http)
    opened = []
    ui.open_browser = opened.append
    ui.start()
    note = mc / "craft-conductor" / "join-running.json"
    data = json.loads(note.read_text())
    if version is None:
        data.pop("version", None)
    else:
        data["version"] = version
    note.write_text(json.dumps(data))
    stopped = threading.Event()

    def run():
        ui.wait()
        ui.stop()
        stopped.set()
    threading.Thread(target=run, daemon=True).start()
    return ui, opened, stopped


def test_a_newer_copy_takes_over_from_an_older_one_left_open(tmp_path, http, monkeypatch):
    """#517: a friend still had an older craft-conductor open and opened a newer one: the newer one handed
    over to the old one, which went on showing its old page. Now an older copy that isn't setting anything up
    is asked to close and the newer one opens its own page; a same or newer one still gets the page back."""
    mc = tmp_path / ".minecraft"
    note = mc / "craft-conductor" / "join-running.json"
    invite = join.Invite("mc.example.com", 8766, "C" * 24, "F" * 43)
    for older in (None, "0.31.2"):  # before 0.31.4 (no version noted), and an older version noted
        ui, opened, stopped = _open_copy(mc, http, older)
        assert not joinui.hand_over(mc, invite)  # it closed: this copy opens its own page
        assert stopped.wait(5) and opened == [] and not note.exists()

    # setting Minecraft up right now: not cut off halfway, its page comes back as before
    ui, opened, stopped = _open_copy(mc, http, None)
    ui.running = True
    try:
        assert joinui.hand_over(mc, invite)
        wait_for(lambda: opened)
        assert not stopped.is_set()
    finally:
        ui.running = False
        ui.done.set()
        stopped.wait(5)

    # the same version, or a newer one, open: its page comes back, as before
    from craft_conductor import __version__
    for version in (__version__, "99.0.0"):
        ui, opened, stopped = _open_copy(mc, http, version)
        try:
            assert joinui.hand_over(mc, invite)
            wait_for(lambda: opened)
            assert not stopped.is_set()
        finally:
            ui.done.set()
            stopped.wait(5)

    # an older one that doesn't close when asked: its page comes back rather than two copies
    monkeypatch.setattr(joinui, "CLOSE_WAIT_SECONDS", 0.5)
    ui, opened, stopped = _open_copy(mc, http, "0.31.2")
    monkeypatch.setattr(ui.done, "set", lambda: None)  # (it ignores the quit)
    try:
        assert joinui.hand_over(mc, invite)
        wait_for(lambda: opened)
        assert not stopped.is_set()
    finally:
        threading.Event.set(ui.done)
        stopped.wait(5)


def test_servers_joined_before_say_when_they_changed(tmp_path, http):
    """A friend's craft-conductor remembers each server's setup, and says which changed since."""
    mc = tmp_path / ".minecraft"
    invite = join.Invite("mc.example.com", 8766, "E" * 24, "F" * 43)
    url = f"https://mc.example.com:8766/join/{'E' * 24}/pack.json"
    http.json[url] = pack(mods=mods())
    joinui.remember(mc, "Weekend Survival", invite.code, joinui.pack_digest(join.validate_pack(pack(mods=mods()), invite.url)))
    ui = joinui.JoinUI(None, mc_dir=mc, http=http)
    assert [s["changed"] for s in ui.check_remembered()] == [False]
    http.json[url] = pack(mods=mods()[:1])  # the server dropped a mod
    [s] = ui.check_remembered()
    assert s["changed"] is True and s["minecraft"] == "1.21.1"
    del http.json[url]  # away
    assert ui.check_remembered()[0]["error"]


def test_the_same_invite_opened_again_asks_for_the_mods_again(tmp_path, http):
    """The friend's Craft Conductor is still open and the same link is opened again: the server is
    asked again, so the owner's changes (or "try again later" while they fix the mods) show (#210)."""
    invite = join.Invite("mc.example.com", 8766, "A" * 24, "F" * 43)
    url = "https://mc.example.com:8766/join/" + "A" * 24 + "/pack.json"
    http.json[url] = pack(mods=mods())
    ui = joinui.JoinUI(invite, mc_dir=tmp_path / ".minecraft", http=http)
    ui.open_browser = lambda link: None
    ui.load_pack()
    assert [m["name"] for m in ui.pack["mods"]] == ["A", "C"]
    from craft_conductor.http import HttpError
    http.json[url] = HttpError(url, 423, "HTTP 423")  # (the owner broke the friends' mods: links paused)
    ui.reopen(invite.code)
    ui.load_pack()
    assert ui.pack is None and "Try again later" in ui.pack_error


def test_opened_again_without_an_invite_shows_the_servers_joined(tmp_path, http):
    """After updating one server under Servers you've joined, opening Craft Conductor again without an
    invite (a copy still running is handed over to) showed that server again, not the list (#354)."""
    invite = join.Invite("mc.example.com", 8766, "B" * 24, "F" * 43)
    http.json["https://mc.example.com:8766/join/" + "B" * 24 + "/pack.json"] = pack(mods=mods())
    ui = joinui.JoinUI(invite, mc_dir=tmp_path / ".minecraft", http=http)
    ui.open_browser = lambda link: None
    ui.load_pack()
    assert ui.pack is not None
    ui.running = True  # (setting Minecraft up right now: that page stays)
    ui.reopen("")
    assert ui.invite is invite and ui.pack is not None
    ui.running = False
    ui.reopen("")
    assert ui.invite is None and ui.pack is None and ui.pack_error == ""
    assert ui.joiner.invite.host == "localhost"  # (the placeholder: no server until an invite comes)


def test_a_finished_setup_offers_the_way_back_to_the_servers_joined(tmp_path, http):
    """Done setting up: ← Servers you've joined goes back to the list on the page itself (#354)."""
    mc = tmp_path / ".minecraft"
    invite = join.Invite("mc.example.com", 8766, "C" * 24, "F" * 43)
    http.json["https://mc.example.com:8766/join/" + "C" * 24 + "/pack.json"] = pack(mods=mods())
    ui = joinui.JoinUI(invite, mc_dir=mc, http=http)
    ui.load_pack()
    assert ui.joined_before() is False  # (nothing set up yet)
    ui.results = [{"launcher": "minecraft", "ok": True}]
    assert ui.joined_before() is False  # (and no list to go back to)
    joinui.remember(mc, "Weekend Survival", invite.code, "digest")
    assert ui.joined_before() is True and ui.info()["joined_before"] is True
    ui.running = True
    assert ui.back_to_list() is False and ui.invite is invite
    ui.running = False
    assert ui.back_to_list() is True
    info = ui.info()
    assert info["need_invite"] and [r["name"] for r in info["remembered"]] == ["Weekend Survival"]


def test_a_second_server_of_the_same_name_is_named_by_the_friend(tmp_path, http):
    """Two servers both called "A Minecraft Server", from two people: the launchers and Servers you've joined
    showed the same name twice (#355). The second asks for a name, and keeps it when it's updated (#306)."""
    mc = tmp_path / ".minecraft"
    first = join.Invite("one.example.com", 8766, "G" * 24, "F" * 43)
    joinui.remember(mc, "A Minecraft Server", first.code, "", "server-one")
    second = join.Invite("two.example.com", 8766, "H" * 24, "F" * 43)
    http.json["https://two.example.com:8766/join/" + "H" * 24 + "/pack.json"] = pack(name="A Minecraft Server", server_id="server-two")
    ui = joinui.JoinUI(second, mc_dir=mc, http=http)
    ui.load_pack()
    assert ui.info()["name_here"] == {"label": "", "taken": True, "suggested": "A Minecraft Server (2)"}
    installed = []

    def run_targets(p, targets, **kw):
        installed.append(p["name"])
        return [{"launcher": "minecraft", "ok": True}]
    ui.joiner.run_targets = run_targets
    ui.setup(["minecraft"], name="  Sam's\tserver \x01 ")
    wait_for(lambda: not ui.running)
    assert installed == ["Sam's server"]  # (the launchers' name for it)
    assert [x["name"] for x in joinui.remembered(mc)] == ["Sam's server", "A Minecraft Server"]
    # Updated later (Servers you've joined → Update): the same name, without asking.
    ui.reopen(second.code)
    ui.load_pack()
    assert ui.info()["name_here"] == {"label": "Sam's server", "taken": False, "suggested": "Sam's server"}
    ui.joiner.run_targets = run_targets
    ui.setup(["minecraft"])
    wait_for(lambda: not ui.running)
    assert installed[-1] == "Sam's server" and len(joinui.remembered(mc)) == 2
    # A name left out while it's taken: the suggestion, never the same name twice.
    third = join.Invite("three.example.com", 8766, "J" * 24, "F" * 43)
    http.json["https://three.example.com:8766/join/" + "J" * 24 + "/pack.json"] = pack(name="A Minecraft Server", server_id="server-3")
    ui.reopen(third.code)
    ui.load_pack()
    ui.joiner.run_targets = run_targets
    ui.setup(["minecraft"])
    wait_for(lambda: not ui.running)
    assert installed[-1] == "A Minecraft Server (2)"
