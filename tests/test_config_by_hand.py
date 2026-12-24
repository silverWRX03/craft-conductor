"""craft-conductor.toml with a table written by hand another way than ``[client]``: ``client = { … }``, ``client.enabled = …``.
Setting a value put a second ``[client]`` in the file, which then couldn't be read any more."""

import re
import tomllib
import zipfile

import pytest

from craft_conductor import backup, clientpack, config as configmod, snapshots, transfer
from craft_conductor.config import ModSpec
from craft_conductor.daemon import Daemon

from test_manager import manager, update

TOKEN = "made-up-token-for-this-test"
WAYS = {
    "a heading": f'[client]  # friends\nenabled = true  # yes\ntoken = "{TOKEN}"\nmods = [  # the "#1" list\n  "sodium",  # fps\n]\n',
    "a heading with spaces": f'[ "client" ]\nenabled = true\ntoken = "{TOKEN}"\nmods = ["sodium"]',
    "on one line": f'client = {{ enabled = true, token = "{TOKEN}", mods = ["sodium"] }}  # friends, # of mine\n',
    "each with its name": f'client.enabled = true  # yes\n"client".token = "{TOKEN}"\nclient.mods = [\n  "sodium",\n]\n',
}


def written(text: str, how: str) -> str:
    """``text`` (a craft-conductor.toml without a [client]) with it, where that way of writing it may stand."""
    return f"{text}\n{WAYS[how]}" if WAYS[how].startswith("[") else f"# mine\n{WAYS[how]}{text}"


@pytest.mark.parametrize("how", WAYS)
def test_a_value_is_set_whichever_way_the_table_is_written(tmp_path, how):
    path = tmp_path / "craft-conductor.toml"
    path.write_text(written('[server]  # it\nloader = "fabric"\n', how), encoding="utf-8")

    def now() -> dict:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        assert data["server"] == {"loader": "fabric"} and "[server]  # it\n" in path.read_text(encoding="utf-8")
        return data["client"]
    then = {"enabled": True, "token": TOKEN, "mods": ["sodium"]}
    assert now() == then
    configmod.set_value(path, "client", "enabled", "false")
    configmod.set_value(path, "client", "expires", "5")
    configmod.set_client_mods(path, ["sodium", "a-b"], {"a-b": "beta"})
    assert now() == {**then, "enabled": False, "expires": 5, "mods": ["sodium", "a-b"], "channels": {"a-b": "beta"}}
    assert configmod.unset_value(path, "client", "mods") and not configmod.unset_value(path, "client", "mods")
    assert now() == {"enabled": False, "token": TOKEN, "expires": 5, "channels": {"a-b": "beta"}}
    text = path.read_text(encoding="utf-8")
    assert ("# yes" in text) == ("# yes" in WAYS[how]) and ("# friends" in text) == ("# friends" in WAYS[how])


def test_one_that_is_the_only_line_or_empty():
    set_to = configmod.with_value
    assert set_to("client.enabled = true", "client", "enabled", "false") == "client.enabled = false\n"
    assert set_to("client = {}", "client", "enabled", "false") == "client.enabled = false\n"
    assert set_to("", "client", "enabled", "false") == "\n[client]\nenabled = false\n"
    assert set_to("[client]  # last", "client", "enabled", "false") == "[client]  # last\nenabled = false\n"
    assert set_to('[client]\nchannels.a = "beta"\nchannels.b = "beta"\n', "client", "channels", "{}") == "[client]\nchannels = {}\n"
    assert set_to("[client]\nmemory_gb = 4 GB\n", "client", "memory_gb", "4") == "[client]\nmemory_gb = 4\n"  # (a mistake put right)


@pytest.mark.parametrize("java", [
    '[java]\nversion = 21\n\n[java.versions]\n21 = "a"  # mine\n17 = "b"\n', '[java]\nversion = 21\nversions = { 21 = "a", 17 = "b" }\n',
    '[java]\nversion = 21\nversions.21 = "a"\nversions."17" = "b"\n', 'java = { version = 21, versions = { 21 = "a", 17 = "b" } }\n',
    'java.version = 21\njava.versions = { 21 = "a", 17 = "b" }\n', 'java.version = 21\njava.versions.21 = "a"\njava.versions.17 = "b"\n'])
def test_the_java_of_each_version(tmp_path, java):
    """(a table inside another: ``[java.versions]``)"""
    path = tmp_path / "craft-conductor.toml"
    path.write_text(java + '\n[server]\nloader = "fabric"\n', encoding="utf-8")

    def now() -> dict:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        assert data["server"] == {"loader": "fabric"} and data["java"]["version"] == 21
        return data["java"].get("versions", {})
    assert now() == {"21": "a", "17": "b"}
    configmod.set_value(path, "java.versions", "21", '"c"')
    configmod.set_value(path, "java.versions", "25", '"d"')
    assert now() == {"21": "c", "17": "b", "25": "d"}
    assert configmod.unset_value(path, "java.versions", "17") and not configmod.unset_value(path, "java.versions", "17")
    assert now() == {"21": "c", "25": "d"}


@pytest.mark.parametrize("java", ["java = { version = 21 }\n", "java.version = 21\n", "[java]\nversion = 21\n", ""])
def test_the_first_java_of_a_version(java):
    got = tomllib.loads(configmod.with_value(java, "java.versions", "25", '"d"'))
    assert got["java"] == ({"version": 21, "versions": {"25": "d"}} if java else {"versions": {"25": "d"}})


def test_a_name_in_quotes_is_the_same_one():
    text = configmod.with_value("", "pins", '"modrinth:AABB"', '{ version = "1" }')
    assert configmod.with_value(text, "pins", '"modrinth:AABB"', '"2"') == '\n[pins]\n"modrinth:AABB" = "2"\n'


@pytest.mark.parametrize("how", WAYS)
def test_a_server_with_one_goes_on(make_config, http, modrinth, tmp_path, how):
    """Rolled back, it can be read and has the link it had; and neither a backup's note nor an export has a password in it."""
    cfg = make_config()
    text = re.sub(r"(?ms)^\[client\].*?(?=^\[|\Z)", "", configmod.read_text(cfg.path))
    configmod.write_text(cfg.path, written(text, how))
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    assert update(m).ok
    assert "created" in Daemon(m, autostart=False).backup_now("then")
    archive = backup.list_backups(m.config.backups.dir)[-1]
    assert TOKEN not in snapshots.note_path(archive).read_text(encoding="utf-8")
    exported = transfer.export(m, tmp_path / "x.craft-conductor.zip")
    with zipfile.ZipFile(exported) as z:
        for name in z.namelist():
            assert TOKEN.encode() not in z.read(name), name
    clientpack.make_link(m.config.path)
    m.reload_config()
    new = m.config.client.token
    assert "rolled back" in snapshots.roll_back(archive, m)
    after = configmod.load(m.config.root).client
    assert after.enabled and after.token == new != TOKEN and after.mods == ["sodium"]


# ------------------------------------------------------------------ the mods (#638)
MODS = {
    "as Craft Conductor writes them": '''
[[mods]]
source = "modrinth"
id = "sodium"
required = true

[[mods]]
source = "curseforge"
id = 238222
required = false  # nice to have
''',
    "a comment behind the heading": '''
[[mods]]  # for the farm
id = "sodium"

[[mods]] # maps
source = "curseforge"
id = 238222
required = false  # nice to have
''',
    "spaces and quotes": '''
[[ mods ]]
id = "sodium"  # fast
  [[ "mods" ]]
  source = "curseforge"
  id = 238222
  "required" = false  # nice to have
''',
    "one line": '''mods = [{ id = "sodium" }, { source = "curseforge", id = 238222, required = false }]  # mine, [all] of them
''',
    "one list": '''mods = [  # mine
  # the "#1"
  { id = "sodium" },  # fast, {really}
  # maps
  { source = "curseforge", id = 238222, required = false },
  # that's all
]
''',
}
REST = '''
# the server
[server]  # it
loader = "fabric"

[web]
# its door
port = 8770
'''


def of(path) -> list[tuple]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    assert {k: v for k, v in data.items() if k != "mods"} == tomllib.loads(REST)
    text = path.read_text(encoding="utf-8")
    assert all(line in text.splitlines() for line in REST.strip().splitlines() if line)
    return [(x.get("source", "modrinth"), str(x["id"]), x.get("required", True)) for x in data.get("mods", [])]


@pytest.fixture(params=MODS)
def by_hand(request, tmp_path):
    """A craft-conductor.toml with two mods, written each way they may be."""
    path, mods = tmp_path / "craft-conductor.toml", MODS[request.param]
    path.write_text(mods + REST if mods.startswith("mods =") else REST + mods, encoding="utf-8")
    assert of(path) == [("modrinth", "sodium", True), ("curseforge", "238222", False)]
    return path


def test_a_mod_is_taken_out_whichever_way_it_is_written(by_hand):
    before = by_hand.read_bytes()
    assert not configmod.remove_mod(by_hand, "curseforge", "sodium") and by_hand.read_bytes() == before
    assert configmod.remove_mod(by_hand, "modrinth", "sodium")
    assert of(by_hand) == [("curseforge", "238222", False)]
    assert configmod.remove_mod(by_hand, "curseforge", "238222") and not configmod.remove_mod(by_hand, "curseforge", "238222")
    assert of(by_hand) == []


def test_a_mod_is_added_whichever_way_the_others_are_written(by_hand):
    configmod.append_mod(by_hand, ModSpec("modrinth", "lithium", channel="beta"))
    assert of(by_hand) == [("modrinth", "sodium", True), ("curseforge", "238222", False), ("modrinth", "lithium", True)]


def test_a_mod_becomes_optional_or_required_whichever_way_it_is_written(by_hand):
    before = by_hand.read_bytes()
    assert not configmod.set_mod_required(by_hand, "modrinth", "238222", True) and by_hand.read_bytes() == before
    assert configmod.set_mod_required(by_hand, "modrinth", "sodium", False)
    assert configmod.set_mod_required(by_hand, "curseforge", "238222", True)
    assert of(by_hand) == [("modrinth", "sodium", False), ("curseforge", "238222", True)]


def test_a_saved_list_is_put_back_whichever_way_the_mods_are_written(by_hand):
    for _ in range(2):
        configmod.set_mods(by_hand, [ModSpec("modrinth", "sodium"), ModSpec("modrinth", "lithium", required=False)])
        assert of(by_hand) == [("modrinth", "sodium", True), ("modrinth", "lithium", False)]
    configmod.set_mods(by_hand, [])
    assert of(by_hand) == []


def test_comments_stay_with_the_mods_and_the_tables_they_are_about(tmp_path):
    path = tmp_path / "craft-conductor.toml"
    path.write_text(MODS["one list"] + 'client.enabled = true  # friends\n' + REST, encoding="utf-8")
    assert configmod.remove_mod(path, "modrinth", "sodium")
    assert path.read_text(encoding="utf-8") == "# that's all\nclient.enabled = true  # friends\n" + REST + '''
# mine
# the "#1"
# maps
[[mods]]
source = "curseforge"
id = 238222
required = false
'''

    path.write_text('''[server]
loader = "fabric"

# the farm
[[mods]]  # big
id = "a"  # one
# version 2 is slow
required = true

# the maps
[[mods]]
id = "b"

# its door
[web]
port = 8770
''', encoding="utf-8")
    assert configmod.remove_mod(path, "modrinth", "b") and configmod.set_mod_required(path, "modrinth", "a", False)
    assert path.read_text(encoding="utf-8") == '''[server]
loader = "fabric"

# the farm
[[mods]]  # big
id = "a"  # one
# version 2 is slow
required = false

# the maps
# its door
[web]
port = 8770
'''
