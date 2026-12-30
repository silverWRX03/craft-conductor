
import time
from pathlib import Path
import pytest

from craft_conductor import backup, config as configmod
from craft_conductor.config import ConfigError, ModSpec, parse_duration
from craft_conductor.http import HttpError
from craft_conductor.java import JavaError
from craft_conductor.java import JavaManager, parse_major
from craft_conductor.loaders import fabric
from craft_conductor.loaders.base import LoaderError, version_key
from craft_conductor.loaders.forge import NEOFORGE_VERSIONS, NeoForgeLoader, neoforge_prefix
from craft_conductor.loaders.fabric import FABRIC_META, QUILT_META, FabricLoader, QuiltLoader
from craft_conductor.process import PLAYERS, READY
from craft_conductor.rcon import decode, encode

from conftest import FakeMojang


def test_durations():
    assert parse_duration("6h") == 21600
    assert parse_duration("30m") == 1800
    assert parse_duration(90) == 90
    with pytest.raises(ConfigError):
        parse_duration("soon")


def test_template_loads_and_mod_blocks_round_trip(tmp_path):
    (tmp_path / "craft-conductor.toml").write_text(configmod.render_template("neoforge", "1.21.1"))
    path = tmp_path / "craft-conductor.toml"
    configmod.append_mod(path, ModSpec("modrinth", "create"))
    configmod.append_mod(path, ModSpec("curseforge", "238222", required=False))
    cfg = configmod.load(tmp_path)
    assert cfg.server.loader == "neoforge"
    assert [(m.source, m.id, m.required) for m in cfg.mods] == [
        ("modrinth", "create", True), ("curseforge", "238222", False)]

    assert configmod.remove_mod(path, "modrinth", "create")
    assert not configmod.remove_mod(path, "modrinth", "create")
    cfg = configmod.load(tmp_path)
    assert [m.id for m in cfg.mods] == ["238222"]
    assert "# Craft Conductor configuration" in path.read_text()  # comments survive edits


def test_setting_required_changes_only_that(tmp_path):
    path = tmp_path / "craft-conductor.toml"
    path.write_text(configmod.render_template("fabric", "1.21.1"))
    configmod.append_mod(path, ModSpec("modrinth", "betamod", channel="beta"))
    path.write_text(path.read_text() + '\n[[mods]]\nid = "byhand"  # added by hand\ndatapack = true')
    configmod.append_mod(path, ModSpec("curseforge", "238222", required=False))
    assert configmod.set_mod_required(path, "modrinth", "betamod", False)
    assert configmod.set_mod_required(path, "modrinth", "byhand", False)  # (no `required` line yet)
    assert configmod.set_mod_required(path, "curseforge", "238222", True)
    assert not configmod.set_mod_required(path, "modrinth", "238222", True)  # (another site's)
    mods = configmod.load(tmp_path).mods
    assert [(m.id, m.required, m.channel, m.datapack) for m in mods] == [
        ("betamod", False, "beta", False), ("byhand", False, None, True), ("238222", True, None, False)]
    assert "# added by hand" in path.read_text()


def test_a_hand_edited_config_in_any_language(tmp_path):
    """craft-conductor.toml is UTF-8 (TOML's rule), whatever this computer's own encoding: a comment in
    Chinese, or a backup folder with accents, edited by hand, reads as written and survives the
    page's changes. A file an old editor saved in this computer's own encoding is still read."""
    path = tmp_path / "craft-conductor.toml"
    usb = tmp_path / "Música"
    template = configmod.render_template("fabric", "1.21.1")
    assert template.count("\n[backups]\n") == 1
    text = template.replace("\n[backups]\n", f'\n[backups]\n# 每天备份\ncopy_to = "{usb.as_posix()}"\n')
    path.write_bytes(text.encode("utf-8"))
    assert configmod.load(tmp_path).backups.copy_to == usb
    configmod.set_value(path, "server", "memory", '"6G"')
    configmod.append_mod(path, ModSpec("modrinth", "lithium"))
    after = path.read_bytes().decode("utf-8")
    assert "# 每天备份" in after and configmod.load(tmp_path).server.memory == "6G"
    import locale
    legacy = locale.getpreferredencoding(False)
    try:
        "é".encode(legacy)
    except (UnicodeEncodeError, LookupError):
        return  # (this computer's own encoding can't hold it: nothing to check)
    path.write_bytes((configmod.render_template("fabric", "1.21.1") + "\n# copias de seguridad: Música\n").encode(legacy))
    if legacy.lower().replace("-", "") not in ("utf8",):
        assert configmod.load(tmp_path).server.loader == "fabric"
        configmod.set_value(path, "server", "memory", '"5G"')
        assert "Música" in path.read_bytes().decode("utf-8")


def test_invalid_config(tmp_path):
    (tmp_path / "craft-conductor.toml").write_text('[server]\nloader = "bukkit"\n')
    with pytest.raises(ConfigError, match="server.loader"):
        configmod.load(tmp_path)



def test_a_setting_of_the_wrong_kind_is_a_plain_error(tmp_path):
    """Valid TOML with a value of another kind (a number where a folder or a list goes) raised a
    TypeError, which stopped Craft Conductor (and the server list with it) instead of listing
    the server with its problem."""
    template = configmod.render_template("fabric", "1.21.1")
    for old, new, words in (("warn_minutes = [10, 5, 1]", "warn_minutes = 5", "warn_minutes must be a list"),
                            ('dir = "backups"', "dir = 7", "dir must be text"),
                            ("remind_days = 30", "remind_days = []", "remind_days must be a whole number")):
        assert old in template
        (tmp_path / "craft-conductor.toml").write_text(template.replace(old, new, 1), encoding="utf-8")
        with pytest.raises(ConfigError, match=words):
            configmod.load(tmp_path)
    # Flags written as one string: each one goes to Java, not each letter.
    (tmp_path / "craft-conductor.toml").write_text(template.replace("jvm_args = []", 'jvm_args = "-XX:+UseZGC -Xss2m"'), encoding="utf-8")
    assert configmod.load(tmp_path).server.jvm_args == ["-XX:+UseZGC", "-Xss2m"]

def test_true_or_false_where_another_kind_goes_is_a_plain_error(tmp_path):
    """[backups] cloud = "yes" stopped Craft Conductor with KeyError: <class 'bool'>, and remind_days = true
    was taken as a number of days."""
    template = configmod.render_template("fabric", "1.21.1")
    for old, new, words in (("remind_days = 30", "remind_days = true", "remind_days must be a whole number"),
                            ("[backups]", '[backups]\ncloud = "yes"', "cloud must be true or false")):
        assert old in template
        (tmp_path / "craft-conductor.toml").write_text(template.replace(old, new, 1), encoding="utf-8")
        with pytest.raises(ConfigError, match=words):
            configmod.load(tmp_path)
    (tmp_path / "craft-conductor.toml").write_text(template.replace("[backups]", "[backups]\ncloud = true", 1), encoding="utf-8")
    assert configmod.load(tmp_path).backups.cloud is True


def test_java_version_parsing():
    assert parse_major('openjdk version "21.0.4" 2024-07-16') == 21
    assert parse_major('java version "1.8.0_392"') == 8
    assert parse_major('openjdk version "17" 2021-09-14') == 17


def test_java_selection(tmp_path):
    (tmp_path / "craft-conductor.toml").write_text(configmod.render_template("fabric", "1.21.1"))
    cfg = configmod.load(tmp_path)
    cfg.java_versions = {17: "/j17", 21: "/j21"}
    cfg.java_auto_install = False
    majors = {"/j17": 17, "/j21": 21, "java": 25}
    jm = JavaManager(cfg, probe_fn=majors.get)
    assert jm.select(21) == "/j21"
    assert jm.select(17) == "/j17"
    assert jm.select(25) == "java"
    with pytest.raises(JavaError, match="Java 17 is on this computer"):  # a newer one only when asked for
        jm.select(16)
    cfg.java_version = 17
    assert jm.select(16) == "/j17"
    cfg.java_version = 21
    assert jm.select(17) == "/j21"  # forced
    with pytest.raises(JavaError, match="needs Java 25"):
        jm.select(25)


def test_config_set_value_keeps_comments(tmp_path):
    path = tmp_path / "craft-conductor.toml"
    path.write_text(configmod.render_template("fabric", "1.21.1"))
    configmod.set_value(path, "java", "version", "21")
    configmod.set_value(path, "server", "memory", '"8G"')
    configmod.set_value(path, "brand_new", "key", "true")
    cfg = configmod.load(tmp_path)
    assert cfg.java_version == 21
    assert cfg.server.memory == "8G"
    assert "# download Eclipse Temurin" in path.read_text()


def test_config_changes_at_the_same_time_are_all_kept(tmp_path):
    """Settings saved at once each read, changed and wrote the whole file: most were lost, and a reader
    could find it half-written ("[server] loader is required"). They take turns, and each is put in
    place whole."""
    import threading
    path = tmp_path / "craft-conductor.toml"
    path.write_text(configmod.render_template("fabric", "1.21.1"))
    errors, stop = [], threading.Event()

    def change(i):
        try:
            for j in range(10):
                configmod.set_value(path, "client", f"k{i}_{j}", "1")
        except Exception as e:  # (any: the point is that none happens)
            errors.append(e)

    def read():
        while not stop.is_set():
            try:
                configmod.load(tmp_path)
            except Exception as e:
                errors.append(e)
    reader = threading.Thread(target=read)
    reader.start()
    writers = [threading.Thread(target=change, args=(i,)) for i in range(6)]
    [t.start() for t in writers]
    [t.join(60) for t in writers]
    stop.set()
    reader.join(10)
    assert errors == []
    text = configmod.read_text(path)
    assert all(f"k{i}_{j} = 1" in text for i in range(6) for j in range(10))
    assert not list(tmp_path.glob("*.tmp"))  # (no copies left behind)


def test_server_properties_editing(tmp_path):
    from craft_conductor.properties import read_properties, write_properties
    path = tmp_path / "server.properties"
    path.write_text("#Minecraft server properties\nmotd=old\nview-distance=10\n")
    write_properties(path, {"motd": "new", "server-port": "25570"})
    assert read_properties(path) == {"motd": "new", "view-distance": "10", "server-port": "25570"}
    assert path.read_text().startswith("#Minecraft")


@pytest.mark.parametrize("name", ["我的服务器", "Máy chủ của tôi", "Café ☕", "Ángel's world 🎮", r"Me\You"])
def test_a_server_name_in_any_language(tmp_path, name):
    """A Java properties file: names are written as \\u escapes (plain ASCII, so every Minecraft reads
    them the same, whatever this computer's own text encoding), and read back as they were typed."""
    from craft_conductor.properties import read_properties, write_properties
    path = tmp_path / "server.properties"
    write_properties(path, {"motd": name})
    assert read_properties(path)["motd"] == name
    path.read_bytes().decode("ascii")  # (Windows' own encoding can't hold most of these)
    if "\\" in name:  # (Java reads a lone backslash as an escape)
        assert "motd=Me\\\\You" in path.read_text()


def test_server_properties_as_minecraft_writes_them(tmp_path):
    """Minecraft keeps server.properties in UTF-8 (older ones: ISO-8859-1, with \\u escapes); a value it
    escaped (https\\://) means what it says. Lines craft-conductor doesn't change stay byte for byte."""
    from craft_conductor.properties import read_properties, write_properties
    path = tmp_path / "server.properties"
    utf8 = "#Minecraft server properties\r\nmotd=Ángel's Café\r\nresource-pack=https\\://example.com/a.zip\r\nserver-port=25565\r\n"
    path.write_bytes(utf8.encode("utf-8"))
    assert read_properties(path) == {"motd": "Ángel's Café", "resource-pack": "https://example.com/a.zip",
                                     "server-port": "25565"}
    write_properties(path, {"server-port": "25566"})
    assert path.read_bytes().split(b"\n")[:3] == utf8.encode("utf-8").split(b"\n")[:3]
    assert read_properties(path)["server-port"] == "25566"
    old = b"motd=Caf\xe9 \\u00e0 la plage \\uD83C\\uDFAE\nlevel-name=world\n"  # (ISO-8859-1)
    path.write_bytes(old)
    assert read_properties(path)["motd"] == "Café à la plage 🎮"
    write_properties(path, {"level-name": "world2"})
    assert path.read_bytes().split(b"\n")[0] == old.split(b"\n")[0]  # (still ISO-8859-1, and still LF on Windows)
    assert read_properties(path)["level-name"] == "world2" and b"\r" not in path.read_bytes()


def test_a_two_line_motd_is_one_name(tmp_path):
    """Minecraft shows ``motd=Welcome!\\nSecond line`` on two lines in its server list; as the server's
    name (the page, invites, friends' launchers, typing it to delete the server) it's one line."""
    from craft_conductor.properties import read_properties, server_name
    path = tmp_path / "server.properties"
    path.write_bytes(b"motd=Welcome!\\nSecond\\tline\nlevel-name=world\n")
    props = read_properties(path)
    assert props["motd"] == "Welcome!\nSecond\tline"  # (what Minecraft reads)
    assert server_name(props) == "Welcome! Second line"
    assert server_name({}, "alpha") == "alpha" and server_name({"motd": " \n "}, "alpha") == "alpha"


def test_a_coloured_motd_is_a_plain_name(tmp_path):
    """Colour codes in a motd (``§6``, escaped as ``\\u00A7`` by older Minecraft) colour it in
    Minecraft's server list; the server's name is the plain text, so typing it to delete the server
    doesn't take a ``§``."""
    from craft_conductor.properties import read_properties, server_name
    path = tmp_path / "server.properties"
    path.write_bytes(b"motd=\\u00A76Gold \\u00A7lServer\\u00A7r\n")
    assert server_name(read_properties(path)) == "Gold Server"
    path.write_bytes("motd=§aGreen§r §x§f§f§0§0§0§0Hex\n".encode("utf-8"))  # (as 1.17+ writes it)
    assert server_name(read_properties(path)) == "Green Hex"
    assert server_name({"motd": "§a§l"}, "alpha") == "alpha"


def test_a_new_server_named_in_any_language(tmp_path):
    from craft_conductor import setup as setupmod
    from craft_conductor.properties import read_properties
    cfg = setupmod.configure(tmp_path, setupmod.SetupSpec(motd="我的服务器", accept_eula=True))
    assert read_properties(cfg.server.dir / "server.properties")["motd"] == "我的服务器"


def test_neoforge_versions(http):
    assert neoforge_prefix("1.21.1") == "21.1."
    assert neoforge_prefix("1.21") == "21.0."
    assert neoforge_prefix("26.1") == "26.1."
    http.json[NEOFORGE_VERSIONS] = {"versions": ["21.1.9", "21.1.77", "21.1.100-beta", "21.2.1", "21.1.10"]}
    loader = NeoForgeLoader(http, FakeMojang(http, ["1.21.1"]))
    assert loader.latest_version("1.21.1") == "21.1.77"
    assert loader.latest_version("1.21.4") is None


def test_neoforge_falls_back_to_maven_metadata(http):
    from craft_conductor.http import HttpError
    from craft_conductor.loaders.forge import NEOFORGE_MAVEN
    http.json[NEOFORGE_VERSIONS] = HttpError(NEOFORGE_VERSIONS, 403, "Forbidden")
    texts = {f"{NEOFORGE_MAVEN}/maven-metadata.xml":
             "<metadata><versioning><versions><version>21.1.9</version><version>21.1.77</version>"
             "<version>21.1.100-beta</version></versions></versioning></metadata>"}
    http.texts = texts
    assert NeoForgeLoader(http, FakeMojang(http, ["1.21.1"])).latest_version("1.21.1") == "21.1.77"
    http.json[NEOFORGE_VERSIONS] = {"versions": ["26.1.1", "26.1.2"]}  # (the API leaving older builds out)
    assert NeoForgeLoader(http, FakeMojang(http, ["1.21.1"])).latest_version("1.21.1") == "21.1.77"


def test_fabric_latest_version(http):
    http.json[f"{FABRIC_META}/versions/loader/1.21.1"] = [
        {"loader": {"version": "0.17.0-beta", "stable": False}},
        {"loader": {"version": "0.16.10", "stable": True}},
    ]
    http.json[f"{FABRIC_META}/versions/loader/26.1"] = []
    loader = FabricLoader(http, FakeMojang(http, ["1.21.1"]))
    assert loader.latest_version("1.21.1") == "0.16.10"
    assert loader.latest_version("26.1") is None
    assert loader.latest_version("9.9") is None  # 404 means unsupported


def test_quilt_latest_version_is_the_highest_stable_one(http):
    # Quilt's list isn't sorted: taking the first stable entry picked 0.24.0, which can't
    # start Minecraft 26.1.
    http.json[f"{QUILT_META}/versions/loader/26.1"] = [
        {"loader": {"version": "0.20.0-beta.9"}},
        {"loader": {"version": "0.24.0"}},
        {"loader": {"version": "0.31.0-beta.4"}},
        {"loader": {"version": "0.30.1"}},
        {"loader": {"version": "0.18.4-pre.1"}},
        {"loader": {"version": "0.9.0"}},
    ]
    http.json[f"{QUILT_META}/versions/loader/1.21.1"] = [{"loader": {"version": "0.26.0-beta.1"}}]
    loader = QuiltLoader(http, FakeMojang(http, ["26.1"]))
    assert loader.latest_version("26.1") == "0.30.1"
    assert loader.latest_version("1.21.1") is None
    assert loader.latest_version("9.9") is None  # 404 means unsupported


@pytest.mark.parametrize("answer, says", [(None, "HTTP 404"), (HttpError("https://meta.quiltmc.org", 503, "HTTP 503"), "it didn't work"),
                                          ({}, "it didn't work")], ids=["taken down", "no answer", "still there"])
def test_a_quilt_version_that_was_taken_down_is_the_sites_to_say(http, monkeypatch, tmp_path, answer, says):
    """Its installer only failed (#734)."""
    http.json[f"{QUILT_META}/versions/installer"] = [{"version": "0.9.2"}]
    http.files[f"{fabric.QUILT_MAVEN}/0.9.2/quilt-installer-0.9.2.jar"] = b"jar"
    if answer is not None:
        http.json[f"{QUILT_META}/versions/loader/1.21.1/0.27.99/server/json"] = answer

    def fails(*a, **k):
        raise LoaderError("it didn't work")
    monkeypatch.setattr(fabric, "run_installer", fails)
    with pytest.raises((LoaderError, HttpError), match=says) as e:
        QuiltLoader(http, FakeMojang(http, ["1.21.1"])).install("1.21.1", "0.27.99", tmp_path, "java")
    assert (getattr(e.value, "status", None) == 404 and "0.27.99" in e.value.url) == (says == "HTTP 404")


def test_version_key_orders_prereleases_first():
    assert sorted(["1.2.0", "1.10.0", "1.2.0-beta", "1.9"], key=version_key) == \
        ["1.2.0-beta", "1.2.0", "1.9", "1.10.0"]


def test_mojang_ordering_handles_new_version_scheme(http):
    mojang = FakeMojang(http, ["1.21.9", "1.21.10", "26.1"])
    assert mojang.newer_than("1.21.9") == ["26.1", "1.21.10"]
    assert mojang.latest_release() == "26.1"


def test_log_patterns():
    assert READY.search('[12:00:00] [Server thread/INFO]: Done (4.512s)! For help, type "help"')
    assert READY.search('[12:00:00] [Server thread/INFO] [minecraft/DedicatedServer]: Done (31.2s)! For help')
    assert not READY.search("<steve> Done (1s)! lol")
    assert PLAYERS.search("[Server thread/INFO]: There are 3 of a max of 20 players online: a, b, c").group(1) == "3"


def test_rcon_packets():
    packet = encode(7, 2, "list")
    assert int.from_bytes(packet[:4], "little") == len(packet) - 4
    assert decode(packet[4:]) == (7, 2, "list")


def test_backup_restore_prune(tmp_path):
    server = tmp_path / "server"
    (server / "world").mkdir(parents=True)
    (server / "world" / "level.dat").write_text("v1")
    (server / "logs").mkdir()
    (server / "logs" / "latest.log").write_text("noise")
    backups = tmp_path / "backups"

    archive = backup.create(server, backups, "test", ["logs"])
    (server / "world" / "level.dat").write_text("v2")
    (server / "new.txt").write_text("x")
    (server / "logs" / "latest.log").write_text("today's noise")
    backup.restore(archive, server)
    assert (server / "world" / "level.dat").read_text() == "v1"
    assert not (server / "new.txt").exists()
    # The backup left the logs out: restoring it keeps the server's own (it used to delete them).
    assert (server / "logs" / "latest.log").read_text() == "today's noise"

    for i in range(3):
        backup.create(server, backups, f"extra{i}", [])
    backup.prune(backups, 2)
    assert len(backup.list_backups(backups)) == 2


def test_memory_setting(tmp_path, monkeypatch):
    def memory(value):
        return configmod.parse(tmp_path, {"server": {"loader": "fabric", "memory": value}}).server.memory
    assert memory("4g") == "4G" and memory("4096M") == "4096M" and memory("AUTO") == "auto"
    for bad in ("4", "4 GB", "-1G", "0G", "lots"):
        with pytest.raises(ConfigError, match="server.memory"):
            memory(bad)

    # "auto" becomes a real size on the java command line, never -Xmxauto.
    from craft_conductor import setup as setupmod
    from craft_conductor.lock import Lock
    from craft_conductor.manager import Manager
    monkeypatch.setattr(setupmod, "suggested_memory_gb", lambda total=None: 6)
    m = Manager.__new__(Manager)
    m.config = configmod.parse(tmp_path, {"server": {"loader": "fabric", "memory": "auto"}})
    argv = m.launch_argv(Lock(minecraft="1.21.1", launch=["-jar", "server.jar"]), java="java")
    assert argv[:3] == ["java", "-Xms6G", "-Xmx6G"]


def test_web_auth_store(tmp_path):
    from craft_conductor import webauth
    cfg = configmod.parse(tmp_path, {"server": {"loader": "fabric"}})
    store = webauth.AuthStore(cfg)
    auth = store.get()
    assert auth.default and auth.check("PASSWORD") and auth.check("Password") and not auth.check("passwort")
    store.set("pin", "0042")
    assert webauth.AuthStore(cfg).get().check("0042")  # saved
    for mode, secret in (("pin", "123"), ("pin", "123456789"), ("password", "abc"), ("password", "PASSWORD"),
                         ("magic", "x")):
        with pytest.raises(ConfigError):
            store.set(mode, secret)
    assert store.get().check("0042")  # failed changes keep the old one
    with pytest.raises(ConfigError):
        store.set("none")  # there's always a password or PIN
    # A sign-in file from before "no password" was removed: back to the default PASSWORD.
    store.path.write_text('{"format": 2, "mode": "none"}')
    fresh = webauth.AuthStore(cfg).get()
    assert fresh.mode == "password" and fresh.default and fresh.check("PASSWORD")
    store.set("pin", "0042")

    # craft-conductor 0.1's generated plain-text password is replaced by the default PASSWORD.
    legacy = tmp_path / "old"
    (legacy / ".craft-conductor").mkdir(parents=True)
    (legacy / ".craft-conductor" / "web-password").write_text("s3cret-from-0.1\n")
    old = webauth.AuthStore(configmod.parse(legacy, {"server": {"loader": "fabric"}})).get()
    assert old.check("PASSWORD") and old.default and not old.check("s3cret-from-0.1")
    assert not (legacy / ".craft-conductor" / "web-password").exists()

    # [web] password in craft-conductor.toml wins and can't be changed from the UI.
    cfg.web.password = "from-config"
    assert store.get().managed and store.get().check("from-config")
    with pytest.raises(ConfigError, match="craft-conductor.toml"):
        store.set("pin", "1234")
    cfg.web.password = ""
    assert store.get().check("0042") and not store.get().managed


def test_host_allowlist():
    import socket
    from craft_conductor.web import host_allowed
    for ok in ("localhost:8765", "127.0.0.1:8765", "[::1]:8765", "10.0.0.5", "pc.local", "a.localhost",
               socket.gethostname(), None, "proxy.example.com"):
        assert host_allowed(ok, ["proxy.example.com"]), ok
    for bad in ("evil.example", "evil.example:8765", "localhost.evil.example", "127.0.0.1.nip.io"):
        assert not host_allowed(bad, []), bad


def test_http_waits_out_rate_limits(monkeypatch):
    import io
    import urllib.error
    from email.message import Message
    from craft_conductor import http as httpmod

    def limited(retry_after=None):
        headers = Message()
        if retry_after:
            headers["Retry-After"] = retry_after
        return urllib.error.HTTPError("https://api.mojang.com/x", 429, "Too Many Requests", headers, io.BytesIO())

    replies = [limited("12"), limited(), limited(), limited(), io.BytesIO(b'{"id": "abc"}')]
    slept = []
    monkeypatch.setattr(httpmod.time, "sleep", slept.append)

    def urlopen(req, timeout):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        reply.headers = {}
        return reply
    monkeypatch.setattr(httpmod._OPENER, "open", urlopen)
    assert httpmod.HttpClient(cache_ttl=0).get_json("https://api.mojang.com/x") == {"id": "abc"}
    assert slept == [12, 10, 20, 30]  # Retry-After first, then growing waits

    # Other client errors still fail at once, and plain failures stop after the normal retries.
    replies[:] = [urllib.error.HTTPError("u", 404, "nope", Message(), io.BytesIO())]
    with pytest.raises(httpmod.HttpError):
        httpmod.HttpClient(cache_ttl=0).get_json("https://api.mojang.com/y")


SLOW_SAVER = """
import sys, time
print("[12:00:00] [Server thread/INFO]: Done (0.1s)! For help, type \\"help\\"", flush=True)
for line in sys.stdin:
    cmd = line.strip()
    print(f"[12:00:01] [Server thread/INFO]: {cmd}", flush=True)
    if cmd == "save-all flush" and WORD:
        time.sleep(1.5)  # (a big world on a slow disk)
        print("[12:00:03] [Server thread/INFO]: Saved the " + WORD, flush=True)
    elif cmd == "stop":
        sys.exit(0)
"""


@pytest.mark.parametrize("word", ["game", "world"])  # ("world": Minecraft 1.12 and older)
def test_a_running_server_is_copied_once_it_says_the_world_is_saved(tmp_path, word):
    """Before a backup or an export, saving is paused and the whole world written out: the copy waits
    for the server to say it's done, not for a fixed few seconds that a big world can outlast."""
    import sys
    import time as _time
    from craft_conductor.process import ServerProcess
    proc = ServerProcess([sys.executable, "-c", SLOW_SAVER.replace("WORD", repr(word))], tmp_path, echo=False)
    proc.start()
    try:
        assert proc.wait_ready(20)
        started = _time.monotonic()
        assert proc.pause_saving()
        assert _time.monotonic() - started >= 1.4
        assert any(line.endswith("Saved the " + word) for line in proc.lines)
        proc.resume_saving()
    finally:
        proc.stop(10)
    assert [line.rsplit(": ", 1)[1] for line in proc.lines if line.endswith(("save-off", "save-on", "flush"))] == \
        ["save-off", "save-all flush", "save-on"]


# Like Minecraft while it starts: a command that comes before it's up is answered with an error and lost.
SLOW_STARTER = """
import sys, threading, time
up = threading.Event()
def later():
    time.sleep(1.0)
    print("[12:00:05] [Server thread/INFO]: Done (5.0s)! For help, type \\"help\\"", flush=True)
    up.set()
threading.Thread(target=later, daemon=True).start()
for line in sys.stdin:
    if not up.is_set():
        print("[12:00:01] [Server thread/ERROR]: An unexpected error occurred while trying to execute that command", flush=True)
    elif line.strip() == "stop":
        print("[12:00:06] [Server thread/INFO]: Stopping the server", flush=True)
        sys.exit(0)
"""


def test_a_stop_asked_for_while_the_server_starts_stops_it_once_its_up(tmp_path):
    """`craft-conductor stop` before "Done": the stop was lost, and the server ran on until it was forced
    to stop 2 minutes later (#293). It's sent again once the server is up, and the server stops itself."""
    import sys
    import time as _time
    from craft_conductor.process import ServerProcess
    proc = ServerProcess([sys.executable, "-c", SLOW_STARTER], tmp_path, echo=False)
    proc.start()
    _time.sleep(0.3)
    assert not proc.ready.is_set()
    started = _time.monotonic()
    assert proc.stop(20) == 0  # (exited by itself, not terminated)
    assert _time.monotonic() - started < 15
    assert any("Stopping the server" in line for line in proc.lines)


# Reads and writes its console in UTF-8 bytes, as every Minecraft server reads it (and writes it
# with CONSOLE_UTF8), and keeps the bytes it was sent.
UTF8_SERVER = r"""
import sys
out = sys.stdout.buffer
out.write(b"[12:00:00] [Server thread/INFO]: Done (0.1s)! For help, type help\n")
out.flush()
for raw in sys.stdin.buffer:
    with open("received.bin", "ab") as f:
        f.write(raw)
    line = raw.decode("utf-8", "replace").strip()
    out.write(f"[12:00:01] [Server thread/INFO]: [Server] {line[4:]}\n".encode("utf-8"))
    out.flush()
    if line == "stop":
        break
"""


def test_the_console_speaks_utf8_in_any_language(tmp_path):
    """On Windows a Broadcast or console command went in the computer's code page, so "Café"
    reached the server as "Caf\\ufffd" and "大家好" as "???", and what the server said came back
    garbled (BUG-015). Checked with real servers in packaging/e2e_test.py."""
    import sys
    import time as _time
    from craft_conductor.process import ServerProcess
    text = "Café 大家好 🎉"
    proc = ServerProcess([sys.executable, "-c", UTF8_SERVER], tmp_path, echo=False)
    proc.start()
    try:
        assert proc.wait_ready(20)
        proc.send("say " + text)
        deadline = _time.monotonic() + 10
        while not any(text in line for line in proc.lines) and _time.monotonic() < deadline:
            _time.sleep(0.05)
        assert any(line.endswith("[Server] " + text) for line in proc.lines)  # (what the Console shows)
    finally:
        proc.stop(10)
    assert (tmp_path / "received.bin").read_bytes().startswith(("say " + text).encode("utf-8"))


def test_java_is_told_to_use_utf8_unless_the_server_says_otherwise(tmp_path):
    from craft_conductor.lock import Lock
    from craft_conductor.manager import Manager
    from craft_conductor.process import CONSOLE_UTF8
    m = Manager.__new__(Manager)
    m.config = configmod.parse(tmp_path, {"server": {"loader": "fabric", "memory": "2G",
                                                     "jvm_args": ["-Dfile.encoding=COMPAT"]}})
    argv = m.launch_argv(Lock(minecraft="1.21.1", launch=["-jar", "server.jar"]), java="java")
    assert argv[:3] == ["java", "-Xms2G", "-Xmx2G"] and argv[-2:] == ["-jar", "server.jar"]
    assert all(flag in argv for flag in CONSOLE_UTF8)
    # A -D in the server's own JVM arguments comes later, so Java uses it.
    assert argv.index("-Dfile.encoding=COMPAT") > argv.index("-Dfile.encoding=UTF-8")
    # Java is told that there's no screen (Fabric's own error window kept a failed start hanging, #865), before the
    # server's own arguments too.
    assert argv.index("-Djava.awt.headless=true") < argv.index("-Dfile.encoding=COMPAT")


def test_a_server_that_never_says_its_saved_is_still_copied(tmp_path, monkeypatch, caplog):
    import sys
    from craft_conductor import process
    monkeypatch.setattr(process, "SAVE_TIMEOUT", 1)
    proc = process.ServerProcess([sys.executable, "-c", SLOW_SAVER.replace("WORD", "''")], tmp_path, echo=False)
    proc.start()
    try:
        assert proc.wait_ready(20)
        assert proc.pause_saving() is False
        assert "didn't say it had saved the world" in caplog.text
    finally:
        proc.stop(10)


def test_process_stats():
    import os
    import time as _time
    from craft_conductor import stats
    rss, cpu = stats.sample(os.getpid())
    assert rss > 1024 * 1024 and cpu > 0
    s = stats.Sampler()
    first = s.read(os.getpid())
    assert first["memory_bytes"] > 0 and first["cpu_percent"] is None  # needs two readings
    end = _time.monotonic() + 0.6
    while _time.monotonic() < end:
        sum(range(1000))  # keep a core busy
    second = s.read(os.getpid())
    assert 0 < second["cpu_percent"] <= 100
    assert s.read(None) is None
    assert stats.heap_bytes("6G", 4) == 6 * 1024 ** 3 and stats.heap_bytes("512m", 4) == 512 * 1024 ** 2
    assert stats.heap_bytes("auto", 3) == 3 * 1024 ** 3


def test_skins(tmp_path, http):
    import base64
    import json as _json
    from craft_conductor.skins import SESSION_PROFILE, SkinError, Skins
    server = tmp_path / "server"
    server.mkdir()
    (server / "usercache.json").write_text(_json.dumps([{"name": "Notch", "uuid": "069a79f4-44e9-4726-a5be-fca90e38aaf5"}]))
    png = b"\x89PNG\r\n\x1a\n" + b"skin" * 10
    textures = base64.b64encode(_json.dumps(
        {"textures": {"SKIN": {"url": "http://textures.minecraft.net/texture/abc123"}}}).encode()).decode()
    http.json[f"{SESSION_PROFILE}/069a79f444e94726a5befca90e38aaf5"] = {"properties": [{"name": "textures", "value": textures}]}
    http.files["https://textures.minecraft.net/texture/abc123"] = png
    skins = Skins(tmp_path / "skins", server, http)
    assert skins.png("Notch") == png
    http.files.clear()
    assert skins.png("notch") == png  # cached on disk
    with pytest.raises(SkinError):
        skins.png("../etc")
    with pytest.raises(SkinError):
        skins.png("Nobody")  # not in the cache and Mojang doesn't know them
    # A texture address that isn't Mojang's is refused.
    (server / "usercache.json").write_text(_json.dumps([{"name": "Evil", "uuid": "0" * 32}]))
    bad = base64.b64encode(_json.dumps({"textures": {"SKIN": {"url": "http://evil.example/x"}}}).encode()).decode()
    http.json[f"{SESSION_PROFILE}/{'0' * 32}"] = {"properties": [{"name": "textures", "value": bad}]}
    with pytest.raises(SkinError):
        skins.png("Evil")


def test_advanced_server_settings():
    from craft_conductor import serverprops
    ok = serverprops.validate({"pvp": False, "view-distance": "16", "level-type": "minecraft:flat",
                               "level-seed": " 12345 ", "resource-pack": "", "hardcore": "true"})
    assert ok == {"pvp": "false", "view-distance": "16", "level-type": "minecraft:flat", "level-seed": "12345",
                  "resource-pack": "", "hardcore": "true"}
    assert serverprops.validate(None) == {}
    for bad in ({"enable-rcon": True}, {"server-port": 1}, {"view-distance": 2}, {"view-distance": "x"},
                {"pvp": "maybe"}, {"level-type": "minecraft:mars"}, {"level-seed": "a\nb"},
                {"level-name": "../../etc"}, {"resource-pack": "ftp://x"}, "pvp=false"):
        with pytest.raises(ConfigError):
            serverprops.validate(bad)
    current = serverprops.current({"pvp": "false"})
    assert current["pvp"] == "false" and current["view-distance"] == "10"
    assert {p["key"] for p in serverprops.schema()} >= {"level-seed", "online-mode", "spawn-protection"}


def test_download_cleans_up_on_windows(tmp_path, monkeypatch):
    """Windows can't delete or rename a file that's open, or that antivirus is scanning."""
    import os
    from craft_conductor import http as httpmod
    client = httpmod.HttpClient()

    # The request fails before any data: the .part file is closed first, and the real error shows.
    closed = []
    real_unlink = Path.unlink
    def unlink(self, missing_ok=False):
        closed.append(self.name)
        return real_unlink(self, missing_ok=missing_ok)
    monkeypatch.setattr(Path, "unlink", unlink)
    def fail(req):
        raise httpmod.HttpError("https://example.com/a.jar", 403, "HTTP 403")
    monkeypatch.setattr(client, "_open", fail)
    with pytest.raises(httpmod.HttpError, match="403"):
        client.download("https://example.com/a.jar", tmp_path / "mods" / "a.jar")
    assert closed and not list((tmp_path / "mods").iterdir())

    # Antivirus holds the finished file for a moment: moving it into place waits and retries.
    src = tmp_path / "src.part"
    src.write_bytes(b"jar")
    tries = []
    real_replace = os.replace
    def replace(a, b):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError(32, "The process cannot access the file because it is being used by another process")
        return real_replace(a, b)
    monkeypatch.setattr(httpmod.os, "replace", replace)
    monkeypatch.setattr(httpmod.time, "sleep", lambda s: None)
    httpmod._replace(str(src), tmp_path / "dest.jar")
    assert len(tries) == 3 and (tmp_path / "dest.jar").read_bytes() == b"jar"


def test_an_exit_code_is_said_in_words():
    from craft_conductor.process import exit_words
    assert exit_words(4294967295) == exit_words(-1) == "it was ended unexpectedly (exit code -1)"
    assert exit_words(1) == "exit code 1" and exit_words(3221225477 - (1 << 32)) == "exit code -1073741819"
    assert exit_words(3221225477) == "exit code -1073741819"  # (a Windows crash: its code as a signed number)
    assert exit_words(None) == "no exit code"


PAPER_COLOURS = r"""
import sys
sys.stdout.reconfigure(encoding="utf-8")  # (as Java is told to write)
esc = chr(27)
print(f"[12:00:00 INFO]: {esc}[38;2;52;159;218mℹ {esc}[38;2;255;255;255mServer Plugins (2):{esc}[0m", flush=True)
print(f"[12:00:00 INFO]:  {esc}[38;2;85;85;85m- {esc}[0m{esc}[38;2;85;255;85mChunky{esc}[0m, {esc}[1;32mTAB{esc}[m", flush=True)
print("[12:00:00 INFO]: Done (1.0s)! For help, type \"help\"", flush=True)
sys.stdin.read()
"""


def test_colour_codes_in_the_server_output_are_left_out(tmp_path):
    """Paper's plugins (`plugins`, TAB's start-up lines) write colour codes even to a program: the
    Console showed them as "␛[38;2;85;255;85mChunky␛[0m" (#132). They're left out of what's kept."""
    import sys
    import time as _time
    from craft_conductor.process import ServerProcess
    proc = ServerProcess([sys.executable, "-c", PAPER_COLOURS], tmp_path, echo=False)
    seen = []
    proc.on_line = seen.append
    proc.start()
    try:
        assert proc.wait_ready(20)
        _time.sleep(0.2)
    finally:
        proc.stop(10)
    assert list(proc.lines)[:2] == ["[12:00:00 INFO]: ℹ Server Plugins (2):", "[12:00:00 INFO]:  - Chunky, TAB"]
    assert seen[:2] == list(proc.lines)[:2]


def test_the_servers_last_lines_are_read_while_none_are_added(tmp_path):
    """tail() read the lines while the server wrote one: now and then "deque mutated during iteration"
    (the Dashboard's console, a crash report)."""
    import threading
    from craft_conductor.process import ServerProcess
    p = ServerProcess(["java"], tmp_path, echo=False)
    p.lines.extend(["one", "two", "three"])
    got = []
    with p._line_cond:  # (as while the server's reader adds a line)
        t = threading.Thread(target=lambda: got.append(p.tail(2)))
        t.start()
        t.join(0.3)
        assert t.is_alive() and got == []  # (it waits for the line to be in)
    t.join(5)
    assert got == [["two", "three"]]


class _Console:
    """A running server's console input (stdin), as tests need it: slow writes, or stuck ones."""
    def __init__(self, stuck=None):
        self.text, self.stuck = [], stuck

    def write(self, s):
        if self.stuck is not None:
            self.stuck.wait(10)  # (a server that isn't reading: its input is full)
        half = len(s) // 2
        self.text.append(s[:half])
        time.sleep(0.002)  # (a long line goes in more than one piece)
        self.text.append(s[half:])

    def flush(self):
        pass


def _running_process(tmp_path, console):
    from types import SimpleNamespace
    from craft_conductor.process import ServerProcess
    p = ServerProcess(["java"], tmp_path, echo=False)
    p.proc = SimpleNamespace(poll=lambda: None, stdin=console)
    return p


def test_commands_sent_at_the_same_moment_dont_mix(tmp_path):
    """The console, a scheduled message and a backup could send at once: their lines went into the
    server's console mixed together (CC-019 of the Dec 2026 audit, #449)."""
    import threading
    console = _Console()
    p = _running_process(tmp_path, console)
    words = ["say " + w * 40 for w in "abcd"]
    threads = [threading.Thread(target=lambda w=w: [p.send(w) for _ in range(10)]) for w in words]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    lines = "".join(console.text).splitlines()
    assert len(lines) == 40 and set(lines) == set(words)


def test_a_server_that_isnt_reading_its_console_doesnt_hold_up_its_lines(tmp_path):
    """ask() waited to write while holding the server's lines: a server that had stopped reading its
    console then held up the reader, the console page and every other question too."""
    import threading
    stuck = threading.Event()
    p = _running_process(tmp_path, _Console(stuck))
    p.lines.extend(["one", "two"])
    t = threading.Thread(target=lambda: p.ask("list", lambda lines: None, timeout=5), daemon=True)
    t.start()
    time.sleep(0.2)  # (ask() is writing now)
    got = []
    reader = threading.Thread(target=lambda: got.append(p.tail(1)), daemon=True)
    reader.start()
    reader.join(2)
    stuck.set()
    assert got == [["two"]]


QUITTER = """
import sys
sys.stdin.readline()
sys.exit(1)
"""


def test_a_question_to_a_server_that_exits_isnt_waited_out(tmp_path):
    """A server that stopped (or crashed) while asked something, like saving the world before a backup:
    the question waited its whole time (a minute, for saving) for an answer that couldn't come."""
    import sys
    from craft_conductor.process import ServerProcess
    proc = ServerProcess([sys.executable, "-c", QUITTER], tmp_path, echo=False)
    proc.start()
    try:
        started = time.monotonic()
        assert proc.save_all(timeout=20) is False
        assert time.monotonic() - started < 5
    finally:
        proc.stop(5)


def test_players_online_is_a_question_like_the_others(tmp_path):
    """How many are online: asked with ask(), so it gets the same care (and none of its own copy)."""
    p = _running_process(tmp_path, _Console())
    asked = []
    p.ask = lambda command, parse, timeout=5: asked.append(command) or parse(
        ["[12:00:00] [Server thread/INFO]: There are 3 of a max of 20 players online: a, b, c"])
    assert p.players_online() == 3 and asked == ["list"]
