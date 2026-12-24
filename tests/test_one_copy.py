"""Friends get one copy of each mod, the server's, also when it comes from CurseForge and something else
they get asks for the same mod on Modrinth: the game doesn't start with two (#591)."""

import hashlib
import json

import pytest

from craft_conductor import config as configmod, friendextras, join, sides
from craft_conductor.clientpack import PackBuilder
from craft_conductor.config import ModSpec
from craft_conductor.mods.base import ModFile, Project, Unavailable
from craft_conductor.mods.modrinth import API

from test_manager import manager, update


@pytest.fixture(autouse=True)
def nothing_remembered():
    sides._known.clear()
    yield
    sides._known.clear()


class CurseForge:
    """A stand-in for CurseForge: one build of each mod."""
    source, pins = "curseforge", {}

    def __init__(self, http):
        self.http, self.mods = http, {}

    def add(self, pid, name, slug, filename, deps=(), manual=False):
        data = f"{name} from CurseForge".encode()
        url = f"https://edge.forgecdn.net/files/{pid}/1/{filename}"
        self.http.files[url] = data
        self.mods[pid] = (Project("curseforge", pid, slug, name), {
            "version_id": f"{pid}10", "version_number": "1.0", "filename": filename, "url": "" if manual else url,
            "sha1": hashlib.sha1(data).hexdigest(), "dependencies": list(deps),
            "manual_url": f"https://www.curseforge.com/minecraft/mc-mods/{slug}/files/{pid}10" if manual else None})
        return self.mods[pid][1]["sha1"]

    def held(self, project, minecraft):
        return None

    def project(self, pid):
        if pid not in self.mods:
            raise Unavailable(f"no {pid}")
        return self.mods[pid][0]

    def resolve(self, spec, minecraft, loaders, channel):
        project = self.project(spec.id)
        return ModFile(key=project.key, source="curseforge", project_id=spec.id, name=project.name, **self.mods[spec.id][1])


def download(m):
    """The friends' download, as a friend's computer reads it."""
    return join.validate_pack(json.loads(json.dumps(PackBuilder(m).build("mc.example.com"))))


def names(pack):
    return sorted(x["filename"] for x in pack["mods"])


@pytest.mark.parametrize("theirs, slug", [("Shared Library", "sharedlib"), ("Shared Library (Fabric)", "shared-library")])
def test_a_library_from_curseforge_isnt_joined_by_modrinths(theirs, slug, make_config, http, modrinth):
    modrinth.project("LIB", "shared-library", "Shared Library", server_side="unsupported")
    modrinth.version("LIB", "2.0", ["1.21.1"])
    modrinth.project("MAPM", "minimap", "Mini Map", server_side="unsupported")
    modrinth.version("MAPM", "1.0", ["1.21.1"], deps=["LIB"])
    cfg = make_config([ModSpec("curseforge", "500")])
    configmod.set_value(cfg.path, "client", "mods", '["minimap"]')
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    m.providers["curseforge"] = curse = CurseForge(http)
    curse.add("500", theirs, slug, "shared-cf.jar")
    assert update(m).ok
    pack = download(m)
    assert names(pack) == ["MAPM-1.0.jar", "shared-cf.jar"]
    assert pack["skipped"] == [] and pack["problems"] == []


def test_mods_that_only_have_a_like_name_both_come(make_config, http, modrinth):
    modrinth.project("LIB", "shared-library", "Shared Library", server_side="unsupported")
    modrinth.version("LIB", "2.0", ["1.21.1"])
    cfg = make_config([ModSpec("curseforge", "500")])
    configmod.set_value(cfg.path, "client", "mods", '["shared-library"]')
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    m.providers["curseforge"] = curse = CurseForge(http)
    curse.add("500", "Shared Library Extras", "shared-library-extras", "extras.jar")
    assert update(m).ok
    assert names(download(m)) == ["LIB-2.0.jar", "extras.jar"]


@pytest.mark.parametrize("how", ["same name", "same file", "by hand"])
def test_a_friends_shader_uses_the_loader_the_download_has(how, make_config, http, modrinth, tmp_path):
    """Iris and Sodium come from CurseForge: a friend who adds a shader gets the shader, not a second Iris."""
    modrinth.project("SOD", "sodium", "Sodium", server_side="unsupported")
    modrinth.version("SOD", "0.7", ["1.21.1"])
    modrinth.project("IRI", "iris", "Iris Shaders", server_side="unsupported")
    modrinth.version("IRI", "1.9", ["1.21.1"], deps=["SOD"])
    modrinth.project("BSL", "bsl", "BSL Shaders")
    modrinth.version("BSL", "8.2", ["1.21.1"], loaders=("iris", "optifine"), filename="BSL.zip")
    cfg = make_config()
    configmod.set_value(cfg.path, "client", "mods", '["curseforge:12"]')
    m = manager(configmod.load(cfg.root), http, ["1.21.1"])
    m.providers["curseforge"] = curse = CurseForge(http)
    curse.add("11", "Sodium", "sodium", "sodium-cf.jar")
    # (Another name on CurseForge: its file says which mod it is on Modrinth.)
    sha1 = curse.add("12", "Oculus for Fabric" if how == "same file" else "Iris Shaders", "irisshaders", "iris-cf.jar",
                     deps=["11"], manual=how == "by hand")
    if how == "same file":
        http.posts[f"{API}/version_files"] = lambda body: {sha1: {"project_id": "IRI"}} if sha1 in body["hashes"] else {}
    assert update(m).ok
    pack = download(m)
    assert names(pack) == (["sodium-cf.jar"] if how == "by hand" else ["iris-cf.jar", "sodium-cf.jar"])
    store = friendextras.Store(tmp_path, "Weekend Server")
    store.add("shader", "BSL", "bsl", "BSL Shaders")
    entries, problems = friendextras.resolve(http, store.load(), pack, {x.get("project") for x in pack["mods"]})
    assert problems == [] and [e["filename"] for e in entries] == ["BSL.zip"]
