"""Modrinth API v2 - https://docs.modrinth.com/api/"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor

from ..config import ModSpec
from ..http import HttpClient, HttpError
from .base import (CHANNEL_RANK, ClientOnly, ModError, ModFile, ModProvider, Project, Unavailable, held_elsewhere,
                   safe_file_name, same_project)

API = "https://api.modrinth.com/v2"
PLUGIN_LOADERS = ("paper", "spigot", "bukkit", "purpur", "folia")
MOD_LOADERS = ("fabric", "quilt", "forge", "neoforge")


class ModrinthProvider(ModProvider):
    source = "modrinth"

    def __init__(self, http: HttpClient):
        self.http = http

    def project(self, mod_id: str) -> Project:
        try:
            p = self.http.get_json(f"{API}/project/{mod_id}")
        except HttpError as e:
            if e.status == 404:
                raise ModError(f"no Modrinth project named {mod_id!r}") from e
            raise
        return Project(source=self.source, id=p["id"], slug=p["slug"], name=p["title"],
                       server_side=p.get("server_side", "unknown"), client_side=p.get("client_side", "unknown"))

    def find_same(self, project: Project, among: frozenset[str] = frozenset()) -> Project | None:
        right = lambda p: same_project(project, p) and (not among or bool(among & {p.id, p.slug}))  # noqa: E731
        try:
            # (the other site's slug goes in the address: a plain name only, never "." or "..")
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", project.slug or ""):
                try:
                    found = self.project(project.slug)
                    if right(found):
                        return found
                except ModError:
                    pass  # no project with that slug here
            data = self.http.get_json(f"{API}/search", params={
                "query": project.name, "limit": 20 if among else 5, "facets": json.dumps([["project_type:mod"]])})
        except HttpError as e:
            raise ModError(f"couldn't search Modrinth: {e}") from e
        for hit in data.get("hits", []):
            found = Project(source=self.source, id=hit["project_id"], slug=hit.get("slug", ""), name=hit.get("title", ""),
                            server_side=hit.get("server_side", "unknown"), client_side=hit.get("client_side", "unknown"))
            if right(found):
                return found
        return None

    def projects(self, ids: list[str]) -> dict[str, dict]:
        """Several projects in one request: id -> project data."""
        if not ids:
            return {}
        data = self.http.get_json(f"{API}/projects", params={"ids": json.dumps(sorted(set(ids)))})
        return {p["id"]: p for p in data}

    def _versions(self, project_id: str, loaders: tuple[str, ...], minecraft: str | None = None) -> list[dict]:
        # One request per project; filtering by game version happens locally so that
        # checking many candidate Minecraft versions stays cheap. With ``minecraft``, only
        # that version's builds are fetched: much smaller for mods with long histories.
        params = {"loaders": json.dumps(list(loaders))}
        if minecraft:
            params["game_versions"] = json.dumps([minecraft])
        versions = self.http.get_json(f"{API}/project/{project_id}/version", params=params)
        # Verify each file's metadata too; never trust only a search/API filter.
        return [v for v in versions if set(loaders).intersection(v.get("loaders", []))
                and (minecraft is None or minecraft in v.get("game_versions", []))]

    def best_channels(self, project_ids: list[str], loaders: tuple[str, ...], minecraft: str,
                      workers: int = 6) -> dict[str, str | None]:
        """For each project, the most stable kind of build it has for these loaders and this
        Minecraft: "release", "beta" or "alpha", or None when it has none. Search results can't
        say (their version and loader lists cover all of a mod's builds together), so this looks
        at each mod's builds, several at a time. A failed lookup is "unknown", never ready."""
        def one(pid: str) -> str | None:
            try:
                versions = self._versions(pid, loaders, minecraft)
            except HttpError:
                return "unknown"
            kinds = {v.get("version_type", "release") for v in versions if minecraft in v.get("game_versions", [])}
            return min(kinds, key=lambda k: CHANNEL_RANK.get(k, 9)) if kinds else None
        ids = list(dict.fromkeys(project_ids))
        if not ids:
            return {}
        with ThreadPoolExecutor(max_workers=min(workers, len(ids))) as pool:
            return dict(zip(ids, pool.map(one, ids)))

    @staticmethod
    def _acceptable(version: dict, channel: str) -> bool:
        return CHANNEL_RANK.get(version.get("version_type", "release"), 9) <= CHANNEL_RANK[channel]

    def supported_versions(self, spec: ModSpec, loaders: tuple[str, ...], channel: str) -> set[str]:
        project = self.project(spec.id)
        out: set[str] = set()
        for v in self._versions(project.id, loaders):
            if self._acceptable(v, channel):
                out.update(v.get("game_versions", []))
        return out

    def resolve(self, spec: ModSpec, minecraft: str, loaders: tuple[str, ...], channel: str,
                side: str = "server") -> ModFile:
        project = self.project(spec.id)
        if side == "server" and project.server_side == "unsupported":
            raise ClientOnly(f"{project.name} is client-side only")
        if side == "client" and project.client_side == "unsupported":
            raise Unavailable(f"{project.name} only runs on servers")
        pin = self.held(project, minecraft)
        if pin is not None:
            return self._file(project, self._pinned(project, pin, minecraft, loaders), spec, loaders)
        try:
            versions = self._versions(project.id, loaders)  # all of them: reused for other Minecraft versions
        except HttpError as e:
            if e.status == 404:
                raise
            # Mods with long histories (Fabric API has thousands of builds) can time out;
            # ask for just this Minecraft version's builds instead.
            versions = self._versions(project.id, loaders, minecraft)
        candidates = [v for v in versions
                      if minecraft in v.get("game_versions", []) and self._acceptable(v, channel)]
        if not candidates:
            raise Unavailable(f"{project.name} has no {'/'.join(loaders)} build for {minecraft}")
        # Prefer the loader listed first (e.g. a native Quilt build over a Fabric one),
        # then the newest publish date.
        def rank(v):
            loader_rank = min((loaders.index(l) for l in v.get("loaders", []) if l in loaders), default=99)
            return (-loader_rank, v.get("date_published", ""))
        return self._file(project, max(candidates, key=rank), spec, loaders)

    def _pinned(self, project: Project, pin, minecraft: str, loaders: tuple[str, ...]) -> dict:
        try:
            version = self.http.get_json(f"{API}/version/{pin.version}")
        except HttpError as e:
            if e.status == 404:
                raise Unavailable(f"{project.name} is held at a build Modrinth doesn't have any more: pick another version") from e
            raise
        if version.get("project_id") != project.id or not set(loaders).intersection(version.get("loaders", [])):
            raise Unavailable(f"{project.name} is held at a build that isn't for {'/'.join(loaders)}: pick another version")
        if minecraft not in version.get("game_versions", []) and minecraft != pin.minecraft:
            raise held_elsewhere(project.name, version.get("version_number", pin.version), minecraft)
        return version

    def versions(self, project: Project, loaders: tuple[str, ...]) -> list[dict]:
        out = [{"id": v["id"], "number": v.get("version_number", ""), "channel": v.get("version_type", "release"),
                "date": v.get("date_published", ""), "minecraft": v.get("game_versions", []), "loaders": v.get("loaders", [])}
               for v in self._versions(project.id, loaders)]
        return sorted(out, key=lambda v: v["date"], reverse=True)

    def _file(self, project: Project, version: dict, spec: ModSpec, loaders: tuple[str, ...]) -> ModFile:
        files = version.get("files", [])
        if not files:
            raise Unavailable(f"{project.name} {version['version_number']} has no files")
        f = next((f for f in files if f.get("primary")), files[0])
        if not safe_file_name(str(f["filename"])):
            raise Unavailable(f"{project.name} {version['version_number']}: its file has a name that isn't safe to save")
        deps = self.required_projects(version, () if spec.pack else loaders)  # (a pack brings what its mods need: not looked up)
        return ModFile(
            key=project.key, source=self.source, project_id=project.id, name=project.name,
            version_id=version["id"], version_number=version["version_number"],
            filename=f["filename"], url=f["url"],
            sha1=f.get("hashes", {}).get("sha1"), sha512=f.get("hashes", {}).get("sha512"),
            dependencies=deps, required=spec.required, dependency_of=spec.dependency_of,
            channel=version.get("version_type", "release"),
        )

    def required_projects(self, version: dict, loaders: tuple[str, ...]) -> list[str]:
        """The projects a version requires on ``loaders``. Some mods name a dependency by one of its versions
        only (no project id); those are looked up, so the dependency isn't missed. A file for several loaders
        lists what it needs on each of them, and some for one loader list another's by mistake: what's made for
        other loaders only isn't needed here (#664)."""
        out = []
        for d in version.get("dependencies", []):
            if d.get("dependency_type") != "required":
                continue
            pid = d.get("project_id")
            if not pid and d.get("version_id"):
                try:
                    pid = self.http.get_json(f"{API}/version/{d['version_id']}").get("project_id")
                except HttpError as e:
                    raise Unavailable("couldn't check a required dependency; try again before installing") from e
            if not pid:
                raise Unavailable("a required dependency has no project id; check the mod's installation instructions")
            if pid and pid not in out and not (loaders and self._for_others(pid, loaders)):
                out.append(pid)
        return out

    def _for_others(self, project_id: str, loaders: tuple[str, ...]) -> bool:
        """Whether a mod has builds for other loaders and none at all for ``loaders``, whatever the Minecraft."""
        try:
            made_for = set(self.http.get_json(f"{API}/project/{project_id}").get("loaders") or [])
        except HttpError:
            return False  # (can't tell: it's needed, and looking it up says what's wrong)
        return bool(made_for & {*MOD_LOADERS, *PLUGIN_LOADERS}) and not made_for & set(loaders)

    def identify(self, sha1_hashes: list[str]) -> dict[str, dict]:
        """Map jar sha1 -> Modrinth version (used to import an existing mods folder)."""
        if not sha1_hashes:
            return {}
        return self.http.post_json(f"{API}/version_files", {"hashes": sha1_hashes, "algorithm": "sha1"})

    def search(self, query: str, loaders: tuple[str, ...], limit: int = 20, index: str = "relevance",
               side: str = "server", minecraft: str | None = None) -> list[dict]:
        """Mods for the server (or, with ``side="client"``, for players' computers) matching
        ``query``, most relevant first (or most downloaded). With ``minecraft``, only mods
        that have a build for that version."""
        facets = [[f"categories:{l}" for l in loaders], [f"{side}_side:required", f"{side}_side:optional"],
                  ["project_type:mod"]]
        if any(l in PLUGIN_LOADERS for l in loaders):
            facets = [[f"categories:{l}" for l in loaders]]  # server plugins: their loaders say it all
        if minecraft:
            facets.append([f"versions:{minecraft}"])
        data = self.http.get_json(f"{API}/search", params={
            "query": query, "limit": limit, "index": index, "facets": json.dumps([f for f in facets if f])})
        return [{
            "id": h["project_id"], "slug": h.get("slug", ""), "name": h.get("title", ""),
            "description": h.get("description", ""), "icon": h.get("icon_url") or "",
            "downloads": h.get("downloads", 0), "server_side": h.get("server_side", "unknown"),
            "client_side": h.get("client_side", "unknown"),
            "latest_version": h.get("latest_version", ""),
        } for h in data.get("hits", [])]


def keep_buildable(channels: dict[str, str | None], hits: list[dict], early: bool, key: str = "id") -> dict:
    """Search results that really have a build for the chosen Minecraft and loader, each
    marked with its most stable ``channel``; ones with only alpha/beta builds only when
    ``early``. Also says how many were left out, and why."""
    out, hidden, early_hidden = [], 0, 0
    for hit in hits:
        channel = channels.get(hit[key], "release")
        if channel is None:
            hidden += 1
        elif channel == "unknown":
            out.append({**hit, "channel": None})
        elif channel != "release" and not early:
            early_hidden += 1
        else:
            out.append({**hit, "channel": channel})
    return {"results": out, "hidden": hidden, "early_hidden": early_hidden}
