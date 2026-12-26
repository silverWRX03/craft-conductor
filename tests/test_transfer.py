"""Moving a server to another computer: export to one .zip, import it there."""

import io
import json
import logging
import os
import re
import zipfile

import pytest

from craft_conductor import config as configmod, lock as lockmod, modpack, packupdate, transfer
from craft_conductor.properties import read_properties

from test_hub import login
from test_web import wait_for


def test_export_and_import_through_the_web(hub_env):
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    world = d.m.server_dir / "world"
    (world / "region").mkdir(parents=True, exist_ok=True)
    (world / "level.dat").write_bytes(b"level")
    (world / "session.lock").write_bytes(b"lock")
    (d.m.server_dir / "logs").mkdir(exist_ok=True)
    (d.m.server_dir / "logs" / "latest.log").write_text("noise")
    (d.m.config.state_dir / "java").mkdir(parents=True, exist_ok=True)

    assert c.post("/api/servers/alpha/export", {"backups": False})[0] == 200
    wait_for(lambda: d.last_job and d.last_job["name"] == "export", timeout=30)
    assert d.last_job["ok"], d.last_job
    exports = c.get("/api/servers/alpha/export")[1]["exports"]
    assert len(exports) == 1 and exports[0]["name"].startswith("Alpha ") and exports[0]["name"].endswith(".craft-conductor.zip")
    status, data, headers = c.get(f"/api/servers/alpha/export/download?name={exports[0]['name'].replace(' ', '%20')}")
    assert status == 200 and "attachment" in headers["Content-Disposition"]
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = set(z.namelist())
    assert {"craft-conductor-export.json", "craft-conductor.toml", "craft-conductor.lock.json", "server/world/level.dat"} <= names
    assert not any(n.startswith(("server/logs/", ".craft-conductor")) or n.endswith("session.lock") for n in names)
    assert c.get("/api/servers/alpha/export/download?name=../craft-conductor.toml")[0] == 404

    # "The other computer": upload the export and import it.
    status, staged, _ = c.call("POST", "/api/hub/stage?filename=alpha.zip", raw=data)
    assert status == 200
    status, body, _ = c.post("/api/hub/import", {"id": staged["id"]})
    assert status == 200, body
    sid = body["id"]
    assert sid == "alpha-2" and body["left_out"] == ["invite_secret"]  # (only the auto-made invite secret stays behind)
    new = hub.get(sid)
    from craft_conductor.properties import server_name
    names = [server_name(read_properties(x.m.server_dir / "server.properties")) for x in (d, new)]
    assert names[0] and names[1] == f"{names[0]} (2)"  # (two cards with one name are easy to mix up)
    assert (new.m.server_dir / "world" / "level.dat").read_bytes() == b"level"
    assert new.m.lock.minecraft == "1.21.1" and new.m.config.server.dir == new.m.config.root / "server"
    # It used alpha's port, which is taken here, so it got another.
    assert read_properties(new.m.server_dir / "server.properties")["server-port"] != \
        read_properties(d.m.server_dir / "server.properties").get("server-port", "25565")
    assert new.state == "stopped"
    assert c.post("/api/hub/import", {"id": staged["id"]})[0] == 400  # used up

    assert c.post("/api/servers/alpha/export/delete", {"name": exports[0]["name"]})[0] == 200
    assert c.get("/api/servers/alpha/export")[1]["exports"] == []


def test_an_export_leaves_out_the_discord_webhook_and_curseforge_key(hub_env, tmp_path):
    """An export is a file that gets sent around and kept: a Discord webhook or a CurseForge key in
    it would work for anyone who has it. They're left out, and the import says where to enter them
    again. The copy made on this computer to try a beta keeps them."""
    import tomllib
    from craft_conductor import config as configmod
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    webhook = "https://discord.com/api/webhooks/0/fake-webhook-for-tests"
    configmod.set_value(d.m.config.path, "notify", "discord_webhook", json.dumps(webhook))
    configmod.set_value(d.m.config.path, "curseforge", "api_key", '"fake-curseforge-key-for-tests"')
    d.m.reload_config()

    path = transfer.export(d.m, tmp_path / "out.zip")
    from test_secrets import access, only_mine
    assert only_mine(path), access(path)  # (it still holds the invite secret and an RCON password: this account's only)
    with zipfile.ZipFile(path) as z:
        settings = z.read("craft-conductor.toml").decode("utf-8")
        manifest = json.loads(z.read("craft-conductor-export.json"))
    assert "fake-webhook" not in settings and "fake-curseforge" not in settings
    parsed = tomllib.loads(settings)
    assert parsed["notify"]["discord_webhook"] == "" and parsed["curseforge"]["api_key"] == ""
    assert parsed["server"]["loader"] == d.m.config.server.loader  # (the rest is as it was)
    assert manifest["left_out"] == ["curseforge_api_key", "discord_webhook", "invite_secret"] and manifest["locked"] == []
    assert webhook in d.m.config.path.read_text(encoding="utf-8")  # (the server itself keeps them)

    status, staged, _ = c.call("POST", "/api/hub/stage?filename=alpha.zip", raw=path.read_bytes())
    status, body, _ = c.post("/api/hub/import", {"id": staged["id"]})
    assert status == 200 and body["left_out"] == ["curseforge_api_key", "discord_webhook", "invite_secret"]
    imported = hub.get(body["id"]).m.config
    assert imported.discord_webhook == "" and "fake-curseforge" not in imported.path.read_text(encoding="utf-8")

    copy = transfer.export(d.m, tmp_path / "copy.zip", keep_secrets=True)  # (the beta copy)
    with zipfile.ZipFile(copy) as z:
        assert webhook in z.read("craft-conductor.toml").decode("utf-8")
        assert json.loads(z.read("craft-conductor-export.json"))["left_out"] == []


def test_a_second_export_with_the_same_name_keeps_the_first(hub_env, tmp_path):
    """Two exports in the same minute had the same name, and the second silently replaced the first
    (#137): each one is kept, the second named "(2)"."""
    hub, _ = hub_env
    d = hub.get("alpha")
    name = transfer.export_name("Test Purpur")
    first = transfer.export(d.m, tmp_path / name, holds=["world"])
    second = transfer.export(d.m, tmp_path / name, holds=["mods"])
    third = transfer.export(d.m, tmp_path / name)
    assert first.name == name and second.name == name.replace(".craft-conductor.zip", " (2).craft-conductor.zip")
    assert third.name.endswith(" (3).craft-conductor.zip") and len(set((first, second, third))) == 3
    with zipfile.ZipFile(first) as z:
        assert json.loads(z.read("craft-conductor-export.json"))["holds"] == ["world"]  # (the first, as it was)
    assert sorted(p.name for p in tmp_path.glob("*.craft-conductor.zip")) == sorted((first.name, second.name, third.name))


def test_an_export_carries_what_was_chosen_and_locks_the_secrets_chosen(hub_env, tmp_path):
    """The export window: parts can stay behind, and the passwords, keys and IP bans picked to go
    along are locked with a password made for the export; the import asks for it."""
    from craft_conductor import config as configmod, secretzip
    from craft_conductor.properties import read_properties, write_properties
    hub, c = hub_env
    login(c)
    d = hub.get("alpha")
    sd = d.m.server_dir
    (sd / "world" / "region").mkdir(parents=True, exist_ok=True)
    (sd / "world" / "level.dat").write_bytes(b"level")
    (sd / "mods").mkdir(exist_ok=True)
    (sd / "mods" / "lithium.jar").write_bytes(b"jar")
    (sd / "bluemap" / "web").mkdir(parents=True)
    (sd / "bluemap" / "web" / "tile.png").write_bytes(b"tile")
    (sd / "banned-ips.json").write_text('[{"ip": "203.0.113.9", "reason": "test"}]')
    write_properties(sd / "server.properties", {"enable-rcon": "true", "rcon.password": "fake-rcon-password"})
    configmod.set_value(d.m.config.path, "curseforge", "api_key", '"fake-curseforge-key-for-tests"')
    configmod.set_value(d.m.config.path, "notify", "discord_webhook", '"https://discord.com/api/webhooks/0/fake"')
    (d.m.config.root / "client-mods").mkdir(exist_ok=True)
    (d.m.config.root / "client-mods" / "my-own.jar").write_bytes(b"for players")
    d.m.reload_config()
    info = c.get("/api/servers/alpha/export")[1]
    assert {"world", "mods", "maps"} <= set(info["parts"])
    assert set(info["sensitive"]) == {"curseforge_api_key", "discord_webhook", "invite_secret", "rcon", "ip_bans"}

    # Everything but the world and the map; the CurseForge key, RCON and the IP bans go along, locked.
    status, body, _ = c.post("/api/servers/alpha/export", {"backups": False, "parts": ["mods", "configs", "players"],
                                                          "secrets": ["curseforge_api_key", "rcon", "ip_bans"]})
    assert status == 200 and re.fullmatch(r"[A-Z2-9]{4}(-[A-Z2-9]{4}){5}", body["password"])
    wait_for(lambda: d.last_job and d.last_job["name"] == "export", timeout=30)
    assert d.last_job["ok"], d.last_job
    assert body["password"] not in json.dumps(d.last_job)  # (only whoever asked sees it)
    name = c.get("/api/servers/alpha/export")[1]["exports"][0]["name"]
    data = c.get(f"/api/servers/alpha/export/download?name={name.replace(' ', '%20')}")[1]
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = set(z.namelist())
        manifest = json.loads(z.read("craft-conductor-export.json"))
        locked = secretzip.decrypt(z.read("craft-conductor-locked.zip"), body["password"])
        props = z.read("server/server.properties").decode("latin-1")
        settings = z.read("craft-conductor.toml").decode("utf-8")
    assert "server/mods/lithium.jar" in names and "client-mods/my-own.jar" in names
    assert not any(n.startswith(("server/world/", "server/bluemap/")) for n in names) and "server/banned-ips.json" not in names
    assert "fake-rcon-password" not in props and "fake-curseforge" not in settings and "webhooks" not in settings
    assert manifest["locked"] == ["curseforge_api_key", "ip_bans", "rcon"] and manifest["left_out"] == ["discord_webhook", "invite_secret"]
    assert json.loads(locked["secrets.json"]) == {"toml": {"curseforge.api_key": "fake-curseforge-key-for-tests"},
                                                  "properties": {"rcon.password": "fake-rcon-password"}}
    assert b"203.0.113.9" in locked["server/banned-ips.json"]

    # "The other computer": the import asks for the password, and a wrong one changes nothing.
    staged = c.call("POST", "/api/hub/stage?filename=alpha.zip", raw=data)[1]
    first = c.post("/api/hub/import", {"id": staged["id"]})[1]
    assert first["needs_password"] and first["locked"] == ["curseforge_api_key", "ip_bans", "rcon"]
    status, wrong, _ = c.post("/api/hub/import", {"id": staged["id"], "password": "AAAA-AAAA-AAAA-AAAA-AAAA-AAAA"})
    assert status == 400 and "isn't the one" in wrong["error"]
    status, done, _ = c.post("/api/hub/import", {"id": staged["id"], "password": body["password"]})
    assert status == 200 and done["opened"] == ["curseforge_api_key", "ip_bans", "rcon"] and done["left_out"] == ["discord_webhook", "invite_secret"]
    new = hub.get(done["id"]).m
    assert new.config.curseforge_api_key == "fake-curseforge-key-for-tests" and new.config.discord_webhook == ""
    assert read_properties(new.server_dir / "server.properties")["rcon.password"] == "fake-rcon-password"
    assert b"203.0.113.9" in (new.server_dir / "banned-ips.json").read_bytes()
    assert (new.server_dir / "mods" / "lithium.jar").is_file() and not (new.server_dir / "world").exists()
    assert (new.config.root / "client-mods" / "my-own.jar").read_bytes() == b"for players"

    # Without the password: everything but the locked part; RCON gets a new password of its own.
    staged = c.call("POST", "/api/hub/stage?filename=alpha.zip", raw=data)[1]
    status, skip, _ = c.post("/api/hub/import", {"id": staged["id"], "skip_locked": True})
    assert status == 200 and skip["opened"] == [] and set(skip["left_out"]) == {"curseforge_api_key", "discord_webhook",
                                                                                "invite_secret", "ip_bans", "rcon"}
    other = hub.get(skip["id"]).m
    fresh = read_properties(other.server_dir / "server.properties")["rcon.password"]
    assert fresh and fresh != "fake-rcon-password" and not (other.server_dir / "banned-ips.json").exists()


def pack_server(make_config, http, modrinth):
    """A server made from a modpack: one of its mods left out, one of its configs edited since."""
    from test_manager import manager, update
    from test_pack_update import build, publish
    good1, old = build(http, modrinth, "GOODMODA", "GOODV001", "Good Mod"), build(http, modrinth, "OLDMODAA", "OLDV0001", "Old Mod")
    cut = build(http, modrinth, "CUTMODAA", "CUTV0001", "Cut Mod")
    publish(http, "PACKV001", "Test Pack 1.0", "2026-01-01T00:00:00Z", [good1, old, cut],
            {"overrides/config/a.txt": "one", "overrides/config/mine.txt": "pack"})
    cfg = make_config()
    modpack.apply(cfg.root, "PACKV001", http, exclude=[cut["path"]])
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    (m.server_dir / "config" / "mine.txt").write_text("mine")
    good2, new = build(http, modrinth, "GOODMODA", "GOODV002", "Good Mod"), build(http, modrinth, "NEWMODAA", "NEWV0001", "New Mod")
    publish(http, "PACKV002", "Test Pack 1.1", "2026-02-01T00:00:00Z", [good2, new, cut],
            {"overrides/config/a.txt": "two", "overrides/config/mine.txt": "pack 2"})
    return m


def test_a_modpacks_server_is_updated_after_a_move_as_before(tmp_path, make_config, http, modrinth):
    """The export left out what the pack had put where, so on the new computer a pack update kept the mods the pack
    had dropped, brought back the one left out, and wrote over the owner's config without a word (#589)."""
    from test_manager import manager
    from test_pack_update import daemon_of
    here = pack_server(make_config, http, modrinth)
    archive = transfer.export(here, tmp_path / "exports" / "alpha.craft-conductor.zip")
    transfer.import_into(archive, tmp_path / "there")
    assert packupdate.load_state(tmp_path / "there") == packupdate.load_state(here.config.root)
    m = manager(configmod.load(tmp_path / "there"), http, ["1.21.1"])
    message = packupdate.run(daemon_of(m), "PACKV002")
    assert {x.name: x.version_id for x in m.lock.mods} == {"Good Mod": "GOODV002", "New Mod": "NEWV0001"}
    assert (m.server_dir / "config" / "mine.txt").read_text() == "mine" and "config/mine.txt" in message
    assert (m.server_dir / "config" / "a.txt").read_text() == "two"


GOOD = {"mods": {"modrinth:AAAAAAAA": "BBBBBBBB"}, "friends": {"curseforge:12": "34"}, "removed": ["modrinth:CCCCCCCC"],
        "files": {"config/a.txt": "0" * 40}}
PLAYERS = {"url": "https://github.com/x/y/releases/download/1/a.jar", "server": True, "sha1": "0" * 40, "sha512": "0" * 128}
PACK_TOML = '[server]\nloader = "vanilla"\n[modpack]\nsource = "modrinth"\nproject = "PACKPROJ"\nversion = "PACKV001"\nname = "X"\n'


@pytest.mark.parametrize("record, kept", [
    (json.dumps(GOOD), True),
    ("{", False), pytest.param("[" * 100_000, False, id="nested"), ("[]", False), ("{}", False), ("\ud800".encode("utf-8", "surrogatepass"), False),
    (json.dumps({**GOOD, "mods": 5}), False), (json.dumps({**GOOD, "mods": {"modrinth:AAAAAAAA": 5}}), False),
    (json.dumps({**GOOD, "friends": {"../x": "1"}}), False), (json.dumps({**GOOD, "removed": {"a": 1}}), False),
    (json.dumps({**GOOD, "removed": [5]}), False), (json.dumps({**GOOD, "files": {"config/a.txt": "no checksum"}}), False),
    (json.dumps({**GOOD, "files": {"mods/../../x.jar": "0" * 40}}), False),
    # Its mods for players that aren't on Modrinth (#590): friends are sent to these addresses.
    (json.dumps({**GOOD, "players": {"mods/a.jar": PLAYERS, "mods/b.jar": {k: PLAYERS[k] for k in ("url", "server", "sha512")}}}), True),
    *((json.dumps({**GOOD, "players": players}), False) for players in (
        [], {"mods/a.jar": 5}, {"mods/../a.jar": PLAYERS}, {"mods/x/a.jar": PLAYERS}, {"config/a.jar": PLAYERS}, {"mods/a.exe": PLAYERS},
        {"mods/a\n.jar": PLAYERS}, {"mods/con.jar": PLAYERS}, {"mods/a.jar": {}}, {"mods/a.jar": {**PLAYERS, "extra": 1}})),
    *((json.dumps({**GOOD, "players": {"mods/a.jar": {**PLAYERS, **bad}}}), False) for bad in (
        {"url": "http://github.com/a.jar"}, {"url": "https://example.com/a.jar"}, {"url": "https://github.com@example.com/a.jar"},
        {"url": None}, {"server": "yes"}, {"sha1": "0" * 39}, {"sha1": None}, {"sha512": "0" * 40}))])
def test_an_exports_modpack_record_is_checked(tmp_path, record, kept):
    """An export can come from anyone, and a damaged record would be read as "nothing came from the pack"."""
    archive = tmp_path / "x.craft-conductor.zip"
    archive.write_bytes(zip_with({"craft-conductor-export.json": json.dumps({"format": 1, "name": "X"}),
                                  "craft-conductor.toml": PACK_TOML, "modpack.json": record, "server/world/level.dat": "ok"}))
    root = tmp_path / "there"
    transfer.import_into(archive, root)
    assert (root / "server" / "world" / "level.dat").read_text() == "ok"
    assert packupdate.state_path(root).exists() == kept


def test_a_server_without_a_modpack_gets_no_record(tmp_path):
    archive = tmp_path / "x.craft-conductor.zip"
    archive.write_bytes(zip_with({"craft-conductor-export.json": json.dumps({"format": 1, "name": "X"}),
                                  "craft-conductor.toml": '[server]\nloader = "vanilla"\n', "modpack.json": json.dumps(GOOD)}))
    transfer.import_into(archive, tmp_path / "there")
    assert not packupdate.state_path(tmp_path / "there").exists()


def zip_with(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_import_is_careful(tmp_path):
    manifest = json.dumps({"format": 1, "name": "X"})
    bad = tmp_path / "bad.zip"
    bad.write_bytes(zip_with({"hello.txt": "hi"}))
    with pytest.raises(transfer.TransferError, match="isn't a Craft Conductor server export"):
        transfer.read_manifest(bad)
    bad.write_bytes(b"not a zip")
    with pytest.raises(transfer.TransferError, match="isn't a .zip"):
        transfer.read_manifest(bad)
    bad.write_bytes(zip_with({"craft-conductor-export.json": json.dumps({"format": 99}), "craft-conductor.toml": ""}))
    with pytest.raises(transfer.TransferError, match="newer Craft Conductor"):
        transfer.read_manifest(bad)

    # Paths outside the server (or craft-conductor's own files) are never written.
    evil = tmp_path / "evil.zip"
    evil.write_bytes(zip_with({"craft-conductor-export.json": manifest, "craft-conductor.toml": '[server]\nloader = "vanilla"\n',
                               "server/../../escaped.txt": "x", "/etc/passwd": "x", ".craft-conductor/web-auth.json": "{}",
                               "server/world/level.dat": "ok"}))
    root = tmp_path / "imported"
    transfer.import_into(evil, root)
    assert (root / "server" / "world" / "level.dat").read_text() == "ok"
    assert not (tmp_path / "escaped.txt").exists() and not (root / ".craft-conductor" / "web-auth.json").exists()
    with pytest.raises(transfer.TransferError, match="isn't empty"):
        transfer.import_into(evil, root)

    # A broken craft-conductor.toml: nothing is left behind.
    broken = tmp_path / "broken.zip"
    broken.write_bytes(zip_with({"craft-conductor-export.json": manifest, "craft-conductor.toml": "[server\nnot toml"}))
    with pytest.raises(transfer.TransferError):
        transfer.import_into(broken, tmp_path / "b")
    assert not (tmp_path / "b").exists()


def test_an_imported_servers_lists_come_along(tmp_path):
    """It's the owner's own server: who's an operator, who can join and who's banned stay as they were."""
    lists = {f"server/{n}": f"mine in {n}" for n in ("ops.json", "whitelist.json", "banned-players.json", "usercache.json", "ops.txt", "white-list.txt")}
    archive = tmp_path / "mine.zip"
    archive.write_bytes(zip_with({"craft-conductor-export.json": json.dumps({"format": 1, "name": "X"}), "craft-conductor.toml": '[server]\nloader = "vanilla"\n', **lists}))
    transfer.import_into(archive, tmp_path / "imported")
    assert {n: (tmp_path / "imported" / n).read_text() for n in lists} == lists


def test_forge_launch_file_follows_the_os(tmp_path, monkeypatch):
    from craft_conductor.loaders import base
    root = tmp_path / "s"
    root.mkdir()
    lockmod.save(root, lockmod.Lock(minecraft="1.21.1", launch=["@libraries/net/neoforged/neoforge/21.1.1/win_args.txt", "nogui"]))
    monkeypatch.setattr(base, "args_file_name", lambda: "unix_args.txt")
    transfer._fix_launch(root)
    assert lockmod.load(root).launch[0].endswith("/unix_args.txt")


def test_an_export_with_details_of_the_wrong_kind_is_still_read(hub_env, tmp_path, caplog):
    """An export can come from anyone: a name that's a number, or "locked" that isn't a list, answered
    "internal error" instead of importing (or saying what's wrong)."""
    hub, _ = hub_env
    odd = tmp_path / "odd.craft-conductor.zip"
    odd.write_bytes(zip_with({"craft-conductor-export.json": json.dumps({"format": 1, "name": 5, "folder": [], "locked": 5,
                                                                          "left_out": [{"a": 1}, "secrets"]}),
                              "craft-conductor.toml": '[server]\nloader = "vanilla"\n', "server/world/level.dat": "ok"}))
    manifest = transfer.read_manifest(odd)
    assert "name" not in manifest and manifest["locked"] == [] and manifest["left_out"] == ["secrets"]
    with caplog.at_level(logging.INFO, logger="craft_conductor.hub"):
        sid, _ = hub.import_archive(odd)
    assert sid == "imported" and (hub.servers_dir / sid / "server" / "world" / "level.dat").read_text() == "ok"
    # the log names the server as it's listed, not "imported None" (#287)
    assert any(r.getMessage().startswith("imported imported into") for r in caplog.records)
    assert not any("None" in r.getMessage() for r in caplog.records)


def test_new_server_ids_keep_accented_letters():
    """#287: "Rückkehr Café" was r-ckkehr-caf. A folder added from elsewhere keeps the id it had."""
    from craft_conductor import hub as hubmod
    assert hubmod.slugify("Rückkehr Café") == "ruckkehr-cafe"
    assert hubmod.slugify("Überwelt ☕ ñ") == "uberwelt-n"
    assert hubmod.slugify("☕☕") == "server"
    assert hubmod._folder_id("Rückkehr Café") == "r-ckkehr-caf"


@pytest.mark.parametrize("server, expected", [
    ("Rückkehr Café", "Rückkehr Café"),                 # (letters in any language are kept, #300)
    ("Rückéhr", "Rückéhr"),                        # (an accent typed as its own character stays on its letter)
    ("Ελληνικά 日本 сервер", "Ελληνικά 日本 сервер"),
    ("a/b\\c:d*e?f\"g<h>i|j", "abcdefghij"),             # (nothing a file name can't hold)
    ("evil‮gpj.exe\x07", "evilgpj.exe"),           # (no direction or control characters)
    ("...", "server"),
])
def test_an_export_keeps_the_servers_name_in_any_language(server, expected):
    name = transfer.export_name(server)
    assert name.startswith(expected + " ") and name.endswith(".craft-conductor.zip"), name


def test_an_import_leaves_out_the_other_computers_second_backup_folder(tmp_path):
    """#705: a path of the other system's was refused, and the whole import with it."""
    for i, folder in enumerate(("/media/usb/backups", "D:\\\\backups")):
        archive = tmp_path / f"{i}.zip"
        archive.write_bytes(zip_with({"craft-conductor-export.json": json.dumps({"format": 1, "name": "X"}), "craft-conductor.toml":
                                      f'[server]\nloader = "vanilla"\n[backups]\ncopy_to = "{folder}"\ncopy_keep = 7\n'}))
        transfer.import_into(archive, tmp_path / str(i))
        cfg = configmod.load(tmp_path / str(i))
        assert cfg.backups.copy_to is None and cfg.backups.copy_keep == 7


@pytest.mark.parametrize("when, held", [(86400 * 2, 1980), (-86400 * 400, 1980), (4417200000, 2107), (1700000000, 2023)])
def test_a_file_of_any_date_is_exported(tmp_path, make_config, http, modrinth, when, held):
    """#709: one file from before 1980 stopped the whole export."""
    from test_rehearsal import installed
    cfg, m = installed(make_config, http, modrinth)
    odd = [cfg.server.dir / "odd.txt", cfg.root / lockmod.LOCK_NAME]
    odd[0].write_text("hi")
    for path in odd:
        try:
            os.utime(path, (when, when))
        except OSError:
            pytest.skip("this system has no such dates")
    with zipfile.ZipFile(transfer.export(m, tmp_path / "x.zip")) as z:
        assert z.read("server/odd.txt") == b"hi" and z.testzip() is None
        assert z.getinfo("server/odd.txt").date_time[0] == held


def test_a_name_in_an_old_encoding_is_exported(tmp_path, make_config, http, modrinth):
    """#709: on Linux a file's name can be in an old encoding, which no .zip can hold: it's in there as it should read."""
    assert transfer._zip_name("server/Rückkehr/caf\udce9/x.txt") == "server/Rückkehr/café/x.txt"
    assert transfer._zip_name("server/a\ud800b.txt") == "server/a\ufffdb.txt"
    from test_rehearsal import installed
    cfg, m = installed(make_config, http, modrinth)
    try:
        (cfg.server.dir / "caf\udce9.txt").write_text("hi")
    except (OSError, UnicodeError):
        pytest.skip("this system has no such names")
    said = []
    out = transfer.export(m, tmp_path / "x.zip", say=said.append)
    assert zipfile.ZipFile(out).read("server/café.txt") == b"hi" and any("server/café.txt" in x for x in said)
    transfer.import_into(out, tmp_path / "new")
    assert (tmp_path / "new" / "server" / "café.txt").read_text() == "hi"


@pytest.mark.parametrize("name", ["मेरा सर्वर", "เซิร์ฟเวอร์ของฉัน", "خادم مُحَمَّد", "என் சேவையகம்"])
def test_an_exports_file_name_keeps_the_signs_that_join_a_letter(name):
    """#738: Hindi's and Thai's vowel signs were left out of it, as accents once were (#300)."""
    assert transfer.export_name(name).startswith(name + " 20")
    assert transfer.export_name("a\u202eb/c\x07").startswith("abc 20")


@pytest.mark.parametrize("name, file", [("❤️", "server"), ("Café ❤️ SMP", "Café  SMP"), ("a❤️", "a"), ("1️⃣", "1"), ("मेरा ❤️", "मेरा")])
def test_an_exports_file_name_has_no_signs_of_letters_left_out(name, file):
    """An emoji's own joining sign can't be seen: a server named only "❤️" got a file name that starts with it."""
    assert re.sub(r" \d{4}-.*", "", transfer.export_name(name)) == file
