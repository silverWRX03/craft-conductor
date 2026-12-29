"""A friend's own extras on top of a server's download: shaders, resource packs and more mods.

They're picked on the friend's page (mcfui), kept on the friend's computer per server, and
installed with the server's mods into the right folders (mods/, resourcepacks/, shaderpacks/)
of each launcher. Mods bring their required mods along; shaders bring a shader loader (Iris,
or Oculus on Forge), which needs a mod loader.

When the server moves to a new Minecraft version, each extra is looked up again. Mods without
a build for it are left out (the friend is asked first); packs without one are kept but
switched off, since old packs often still load; the friend can switch them back on.
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Callable

from . import private
from .browse import MAX_RESULTS, PAGE, paging, side_facets
from .config import ModSpec
from .http import HttpClient, HttpError
from .mods.base import ModError, Unavailable
from .mods.modrinth import API, ModrinthProvider

KINDS = {
    # kind: (folder in the game directory, Modrinth project type, label)
    "mod": ("mods", "mod", "mods"),
    "resourcepack": ("resourcepacks", "resourcepack", "resource packs"),
    "shader": ("shaderpacks", "shader", "shaders"),
}
# The shader loader to add with shaders, by mod loader (Modrinth slugs).
SHADER_LOADERS = {"fabric": "iris", "quilt": "iris", "neoforge": "iris", "forge": "oculus"}
MOD_LOADERS = {"fabric": ("fabric",), "quilt": ("quilt", "fabric"), "neoforge": ("neoforge",), "forge": ("forge",)}
SHADERS = "your shaders"  # (what the shader loader is needed by)
FILE_NAME = re.compile(r"[^/\\:*?\"<>|]{1,200}\.(jar|zip)")
ID = re.compile(r"[A-Za-z0-9_.-]{1,100}")


class ExtrasError(Exception):
    pass


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "server"


_lock = threading.RLock()  # one change at a time: each request makes its own Store


class Store:
    """The friend's choices for one server: ~/.minecraft/craft-conductor/extras/<server>.json."""

    def __init__(self, mc_dir: Path, server_name: str, slug: str | None = None):
        # (``slug``: the name the server goes by on this computer, join.server_slug; else its name, as before)
        self.path = mc_dir / "craft-conductor" / "extras" / f"{slug or slugify(server_name)}.json"

    def load(self) -> dict:
        try:
            with _lock:  # (not while a save replaces it: Windows refuses that)
                data = json.loads(private.read_text(self.path))
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                return data
        except (OSError, ValueError):
            pass
        return {"minecraft": None, "items": []}

    def save(self, data: dict) -> None:
        with _lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2))
            private.replace(tmp, self.path)

    def change(self, edit: Callable[[dict], object]) -> dict:
        """Read the choices, let ``edit`` change them, write them back, all as one step, so two
        clicks at once (or a click while setup checks Modrinth) never undo each other. Nothing is
        written if ``edit`` raises."""
        with _lock:
            data = self.load()
            edit(data)
            self.save(data)
            return data

    def add(self, kind: str, project_id: str, slug: str, name: str) -> dict:
        if kind not in KINDS or not ID.fullmatch(project_id):
            raise ExtrasError("that isn't something Craft Conductor can add")

        def edit(data: dict) -> None:
            if any(i["id"] == project_id for i in data["items"]):
                raise ExtrasError(f"{name} is already added")
            data["items"].append({"kind": kind, "id": project_id, "slug": slug if ID.fullmatch(slug or "") else project_id,
                                  "name": str(name)[:100], "enabled": True, "added": time.time()})
        return self.change(edit)

    def remove(self, project_id: str) -> dict:
        def edit(data: dict) -> None:
            data["items"] = [i for i in data["items"] if i["id"] != project_id]
        return self.change(edit)

    def set_enabled(self, project_id: str, enabled: bool, minecraft: str | None = None) -> dict:
        """``minecraft``: the server's. Switching a pack on is the friend's answer for that one, also when the pack has
        no build for it (the page asks): it isn't asked again (#767)."""
        def edit(data: dict) -> None:
            for i in data["items"]:
                if i["id"] == project_id:
                    i["enabled"] = bool(enabled)
                    if enabled and minecraft:
                        i["on_for"] = minecraft
        return self.change(edit)

    def keep_files(self, resolved: dict) -> dict:
        """Remember which file each pack has (resolve() put it in ``resolved``): it stays when the server's next
        Minecraft has no build of it (#767)."""
        files = {i["id"]: i["file"] for i in resolved["items"] if i.get("file")}

        def edit(data: dict) -> None:
            for i in data["items"]:
                if i["id"] in files:
                    i["file"] = files[i["id"]]
        return self.change(edit)


# ------------------------------------------------------------------ search
SORTS = ("relevance", "downloads", "follows", "newest", "updated")


def search(http: HttpClient, kind: str, query: str, pack: dict, offset: int = 0, sort: str = "",
           category: str = "") -> dict:
    """One page of Modrinth projects of this kind for the server's Minecraft (and loader, for
    mods), with where it sits in the search (``next``: the next page's offset, None at the end)."""
    if kind not in KINDS:
        raise ExtrasError("unknown kind")
    if sort and sort not in SORTS:
        raise ExtrasError("unknown sort order")
    if category and not ID.fullmatch(category):
        raise ExtrasError("unknown category")
    if kind == "mod" and pack["loader"] not in MOD_LOADERS:
        raise ExtrasError("this server runs plain Minecraft, so players can't add mods; resource packs work")
    if kind == "shader" and pack["loader"] not in SHADER_LOADERS:
        raise ExtrasError("shaders need a mod loader (Iris runs on Fabric, Quilt and NeoForge; Oculus on Forge), "
                          "and this server runs plain Minecraft")
    facets = [[f"project_type:{KINDS[kind][1]}"], [f"versions:{pack['minecraft']}"]]
    if kind == "mod":
        facets.append([f"categories:{x}" for x in MOD_LOADERS[pack["loader"]]])
        # Only mods that run on the player's computer alone: the ones that also run on the server
        # (side "both") come with the server's own download, so they'd be there twice.
        facets.extend(side_facets("client", "only"))
    if category:
        facets.append([f"categories:{category}"])
    offset = max(0, min(int(offset), MAX_RESULTS - PAGE))
    data = http.get_json(f"{API}/search", params={"query": query[:100], "facets": json.dumps(facets),
                                                   "index": sort or ("relevance" if query else "downloads"),
                                                   "limit": PAGE, "offset": offset})
    hits = data.get("hits", [])
    results = [{"id": h["project_id"], "slug": h.get("slug", ""), "name": h.get("title", ""),
             "summary": h.get("description", ""), "icon": h.get("icon_url") or "", "downloads": h.get("downloads", 0),
             "follows": h.get("follows", 0), "author": h.get("author", ""), "updated": h.get("date_modified", ""),
             "kind": kind} for h in hits]
    return {"results": results, **paging(offset, len(hits), int(data.get("total_hits", offset + len(hits))))}


# ---------------------------------------------------------------- resolving
def _file_entry(project, version: dict, folder: str, needed_by: str | None = None) -> dict:
    files = version.get("files") or []
    f = next((x for x in files if x.get("primary")), files[0] if files else None)
    if not f or not FILE_NAME.fullmatch(str(f.get("filename", ""))):
        raise Unavailable(f"{project.name} has no usable file")
    hashes = f.get("hashes") or {}
    entry = {"name": project.name, "filename": f["filename"], "url": f["url"], "sha1": hashes.get("sha1"),
             "sha512": hashes.get("sha512"), "project": f"modrinth:{project.id}", "side": "client",
             "folder": folder, "extra": True, "version": version.get("version_number", "")}
    if needed_by:
        entry["needed_by"] = needed_by
    return entry


def _pack_version(provider: ModrinthProvider, project_id: str, kind: str, minecraft: str | None) -> dict | None:
    loaders = ("minecraft",) if kind == "resourcepack" else ("iris", "optifine")
    try:
        versions = provider._versions(project_id, loaders, minecraft)
    except HttpError as e:
        if e.status == 404:
            return None
        raise
    ok = [v for v in versions if minecraft is None or minecraft in v.get("game_versions", [])]
    releases = [v for v in ok if v.get("version_type", "release") == "release"] or ok
    return max(releases, key=lambda v: v.get("date_published", "")) if releases else None


def resolve(http: HttpClient, data: dict, pack: dict, included: set[str]) -> tuple[list[dict], list[dict]]:
    """Files for the friend's extras on this server's Minecraft, and what can't be had for it.

    ``included``: projects already in the server's download (not added twice, nor is a mod the download
    has from CurseForge: the server's copy is the one, #591). A mod that needs one without a build here can't
    be had either (``lacks``: the one it needs), as on the server (#665)."""
    from .clientpack import in_download
    provider = ModrinthProvider(http)
    theirs = [e for key in ("mods", "manual") for e in pack.get(key) or [] if isinstance(e, dict)]
    mc, loader = pack["minecraft"], pack["loader"]
    entries: list[dict] = []
    problems: list[dict] = []
    seen = set(included)
    needs: dict[str, list[str]] = {}        # project id -> the ids of the mods it needs
    no_build: dict[str, dict] = {}          # project id -> the problem it has
    todo: list[tuple[str, str, str | None]] = []   # (project id or slug, kind, needed by)
    for item in data["items"]:
        todo.append((item["id"], item["kind"], None))
    if any(i["kind"] == "shader" for i in data["items"]) and loader in SHADER_LOADERS:
        todo.append((SHADER_LOADERS[loader], "mod", SHADERS))
    by_id = {i["id"]: i for i in data["items"]}

    def keep(item: dict | None) -> bool:
        """A pack that can't be had: the one they have stays, switched off unless they switched it on for this
        Minecraft. Whether they know (they're asked once, #767)."""
        if item is None or item["kind"] == "mod":
            return False
        answered = item.get("enabled", True) and item.get("on_for") == mc and "file" in item
        if item.get("file") and item["file"].get("project") not in included:
            entries.append({**item["file"], "enabled": answered, "unfit": True})
        return answered or not item.get("enabled", True)
    while todo:
        pid, kind, needed_by = todo.pop(0)
        item = by_id.get(pid)
        try:
            project = provider.project(pid)
        except (ModError, HttpError) as e:
            if not keep(item):
                problems.append({"id": pid, "name": item["name"] if item else pid, "kind": kind, "reason": str(e)})
            continue
        if f"modrinth:{project.id}" in seen or (kind == "mod" and in_download(project, theirs)):
            continue
        seen.add(f"modrinth:{project.id}")
        try:
            if kind == "mod":
                if loader not in MOD_LOADERS:
                    raise Unavailable("this server runs plain Minecraft, which can't run mods")
                f = provider.resolve(ModSpec("modrinth", project.id), mc, MOD_LOADERS[loader], "release", side="client")
                version = {"version_number": f.version_number, "files": [{"filename": f.filename, "url": f.url,
                           "primary": True, "hashes": {"sha1": f.sha1, "sha512": f.sha512}}]}
                entries.append(_file_entry(project, version, "mods", needed_by))
                needs[project.id] = f.dependencies
                todo += [(dep, "mod", project.name) for dep in f.dependencies if f"modrinth:{dep}" not in seen]
            else:
                version = _pack_version(provider, project.id, kind, mc)
                if version is None:
                    # (a list from before 0.31.5 doesn't say which file they have: the build for the Minecraft it was
                    # for, else the newest)
                    if item and not item.get("file"):
                        old = data.get("minecraft") and _pack_version(provider, project.id, kind, data["minecraft"])
                        if old := old or _pack_version(provider, project.id, kind, None):
                            item["file"] = _file_entry(project, old, KINDS[kind][0])
                    if keep(item):
                        continue
                    raise Unavailable(f"no {KINDS[kind][2][:-1]} build of {project.name} for Minecraft {mc}")
                entry = _file_entry(project, version, KINDS[kind][0])
                entry["enabled"] = bool(item.get("enabled", True)) if item else True
                entries.append(entry)
                if item:
                    item["file"] = {k: v for k, v in entry.items() if k != "enabled"}
        except (Unavailable, ModError) as e:
            problems.append({"id": project.id, "name": project.name, "kind": kind, "reason": str(e),
                             "needed_by": needed_by})
            if kind == "mod" and project.client_side != "unsupported":
                no_build[project.id] = problems[-1]
    return _without(entries, problems, needs, no_build, by_id)


def _without(entries: list[dict], problems: list[dict], needs: dict[str, list[str]], no_build: dict[str, dict],
             picked: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    """The mods that need one in ``no_build`` go too, and what only they brought along. The friend is told of the mod
    they picked, not of the one it needs."""
    named = {e["project"].partition(":")[2]: e for e in entries if e["folder"] == "mods"}
    lacking, blamed = dict(no_build), set()
    while True:
        found = next(((pid, dep) for pid in named if pid not in lacking for dep in needs.get(pid, []) if dep in lacking), None)
        if found is None:
            break
        pid, dep = found
        blamed.add(dep)
        cause = lacking[dep]
        reason = cause["reason"] if cause.get("lacks") else f"{cause['reason']} (needed by {named[pid]['name']})"
        lacking[pid] = {"id": pid, "name": named[pid]["name"], "kind": "mod", "reason": reason,
                        "needed_by": named[pid].get("needed_by"), "lacks": cause.get("lacks") or cause["name"]}
        problems = [*problems, lacking[pid]]
    if not blamed:
        return entries, problems
    kept, todo = set(), [pid for pid, e in named.items() if pid not in lacking and (pid in picked or e.get("needed_by") == SHADERS)]
    while todo:
        pid = todo.pop()
        if pid not in kept:
            kept.add(pid)
            todo += needs.get(pid, [])
    return ([e for e in entries if e["folder"] != "mods" or e["project"].partition(":")[2] in kept],
            [p for p in problems if p["id"] in picked or p["id"] not in blamed])


def changes_for(data: dict, pack: dict, problems: list[dict]) -> list[dict]:
    """What happens to each extra that doesn't fit the server's new Minecraft, if the friend goes on."""
    out = []
    for p in problems:
        if p.get("needed_by") and p["kind"] == "mod" and not p.get("lacks"):  # (``lacks``: its reason says by what already)
            p = {**p, "reason": f"{p['reason']} (needed by {p['needed_by']})"}
        action = "removed" if p["kind"] == "mod" else "switched off"
        out.append({**p, "action": action})
    return out


def apply_changes(store: Store, pack: dict, problems: list[dict]) -> tuple[dict, list[str]]:
    """The friend chose to go on: leave out mods that don't fit, keep packs but switch them off."""
    notes: list[str] = []
    bad = {p["id"]: p for p in problems}

    def edit(data: dict) -> None:
        items = []
        for i in data["items"]:
            if i["id"] in bad and i["kind"] == "mod":
                lacks = bad[i["id"]].get("lacks")
                notes.append(f"{i['name']} was removed: it needs {lacks}, which has no build for Minecraft {pack['minecraft']} yet"
                             if lacks else f"{i['name']} was removed: it has no build for Minecraft {pack['minecraft']} yet")
                continue
            if i["id"] in bad and i.get("enabled", True):
                i["enabled"] = False
                notes.append(f"{i['name']} was switched off: it may not work on Minecraft {pack['minecraft']}. You can "
                             "switch it back on, but the game may crash")
            items.append(i)
        data["items"], data["minecraft"] = items, pack["minecraft"]
    return store.change(edit), notes


# ------------------------------------------------------------ in the game
def enable_packs(game_dir: Path, entries: list[dict], gone: tuple[str, ...] = ()) -> None:
    """Switch the friend's resource packs and shaders on (or off) in this game directory;
    ``gone``: pack files just removed (so they're forgotten in the settings too)."""
    packs = [e for e in entries if e.get("folder") == "resourcepacks"]
    shaders = [e for e in entries if e.get("folder") == "shaderpacks"]
    if packs or gone:
        opts = game_dir / "options.txt"
        lines = opts.read_text(encoding="utf-8", errors="replace").splitlines() if opts.exists() else []

        def listed(key: str) -> list[str]:
            current = None
            for line in lines:
                if line.startswith(key):
                    try:
                        current = json.loads(line.split(":", 1)[1])
                    except ValueError:
                        current = None
            return [str(x) for x in current] if isinstance(current, list) else []
        current = listed("resourcePacks:")
        mine = {before + name for name in (*(e["filename"] for e in packs), *gone) for before in ("file/", "")}
        on = [f"file/{e['filename']}" for e in packs if e.get("enabled", True)]
        wanted = [x for x in current if x not in mine] or ["vanilla"]
        wanted += [x for x in on if x not in wanted]
        # (the game takes one made for another Minecraft off its list, unless it's named as an incompatible one too, #767.
        # When it finds that such a one does fit, it only takes it off the incompatible ones, and doesn't switch it on: its
        # name without "file/", which the game knows too, does that; Fabric takes out the same name named twice, #834)
        doubtful = [f"file/{e['filename']}" for e in packs if e.get("unfit") and e.get("enabled", True)]
        new_line = "resourcePacks:" + json.dumps([x for y in wanted for x in ([y.removeprefix("file/"), y] if y in doubtful else [y])],
                                                 separators=(",", ":"))
        old = listed("incompatibleResourcePacks:")
        unfit = [x for x in old if x not in mine] + doubtful
        lines = [ln for ln in lines if not ln.startswith("resourcePacks:")] + [new_line]
        if unfit != old:
            lines = [ln for ln in lines if not ln.startswith("incompatibleResourcePacks:")]
            lines.append("incompatibleResourcePacks:" + json.dumps(unfit, separators=(",", ":")))
        game_dir.mkdir(parents=True, exist_ok=True)
        opts.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if shaders:
        on = next((e for e in shaders if e.get("enabled", True)), None)
        props = game_dir / "config" / "iris.properties"
        found = {}
        if props.exists():
            for line in props.read_text(encoding="utf-8", errors="replace").splitlines():
                k, sep, v = line.partition("=")
                if sep and not line.startswith("#"):
                    found[k.strip()] = v.strip()
        found["enableShaders"] = "true" if on else "false"
        if on:
            found["shaderPack"] = on["filename"]
        props.parent.mkdir(parents=True, exist_ok=True)
        props.write_text("#Set up by craft-conductor\n" + "".join(f"{k}={v}\n" for k, v in found.items()), encoding="utf-8")
        # Oculus (Forge) reads its own file
        if (game_dir / "mods").is_dir() and any(p.name.lower().startswith("oculus") for p in (game_dir / "mods").glob("*.jar")):
            (game_dir / "config" / "oculus.properties").write_text(props.read_text(encoding="utf-8"), encoding="utf-8")
