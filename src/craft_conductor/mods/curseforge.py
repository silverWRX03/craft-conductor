"""CurseForge API v1 - https://docs.curseforge.com/rest-api/ (needs an API key)."""

from __future__ import annotations

import os
import re

from ..config import ModSpec
from ..http import HttpClient, HttpError
from .base import (CHANNEL_RANK, ModError, ModFile, ModProvider, Project, Unavailable, held_elsewhere, safe_file_name,
                   same_project)

API = "https://api.curseforge.com/v1"


def bundled_key() -> str:
    """The key built into release executables (see packaging/write_build_keys.py), if any."""
    try:
        from .. import _buildkeys  # only exists in release builds made with the key
    except ImportError:
        return ""
    return str(getattr(_buildkeys, "CURSEFORGE_API_KEY", "") or "")


def use_bundled_key() -> None:
    """Fall back to the built-in key wherever CRAFT_CONDUCTOR_CURSEFORGE_API_KEY is read."""
    if bundled_key():
        os.environ.setdefault("CRAFT_CONDUCTOR_CURSEFORGE_API_KEY", bundled_key())
WEBSITE = "https://www.curseforge.com/minecraft/mc-mods"
MINECRAFT_GAME_ID = 432
MODS_CLASS_ID = 6
LOADER_TYPES = {"forge": 1, "fabric": 4, "quilt": 5, "neoforge": 6}
RELEASE_TYPES = {1: "release", 2: "beta", 3: "alpha"}
REQUIRED_DEPENDENCY = 3
_MC_VERSION = re.compile(r"^\d+(\.\d+)+$")


class CurseForgeProvider(ModProvider):
    source = "curseforge"

    def __init__(self, http: HttpClient, api_key: str):
        self.http = http
        self.api_key = api_key

    def _get(self, path: str, params: dict | None = None):
        if not self.api_key:
            raise ModError("CurseForge mods need an API key: set [curseforge] api_key or CRAFT_CONDUCTOR_CURSEFORGE_API_KEY")
        return self.http.get_json(f"{API}{path}", params=params, headers={"x-api-key": self.api_key})["data"]

    def project(self, mod_id: str) -> Project:
        try:
            if mod_id.isdigit():
                m = self._get(f"/mods/{mod_id}")
            else:
                hits = self._get("/mods/search", {"gameId": MINECRAFT_GAME_ID, "classId": MODS_CLASS_ID,
                                                  "slug": mod_id})
                if not hits:
                    raise ModError(f"no CurseForge mod with slug {mod_id!r}")
                m = hits[0]
        except HttpError as e:
            if e.status == 404:
                raise ModError(f"no CurseForge mod {mod_id!r}") from e
            raise
        return Project(source=self.source, id=str(m["id"]), slug=m.get("slug", ""), name=m["name"],
                       server_side="unknown")

    def handles(self, loaders: tuple[str, ...]) -> bool:
        return any(l in LOADER_TYPES for l in loaders)

    def find_same(self, project: Project, among: frozenset[str] = frozenset()) -> Project | None:
        try:
            for params in ({"slug": project.slug} if project.slug else None, {"searchFilter": project.name, "pageSize": 20 if among else 5}):
                if not params:
                    continue
                for m in self._get("/mods/search", {"gameId": MINECRAFT_GAME_ID, "classId": MODS_CLASS_ID, **params}):
                    found = Project(source=self.source, id=str(m["id"]), slug=m.get("slug", ""), name=m.get("name", ""),
                                    server_side="unknown")
                    if same_project(project, found) and (not among or among & {found.id, found.slug}):
                        return found
        except HttpError as e:
            raise ModError(f"couldn't search CurseForge: {e}") from e
        return None

    def _files(self, project_id: str, loader: str, minecraft: str | None) -> list[dict]:
        out, index = [], 0
        while True:
            params = {"modLoaderType": LOADER_TYPES[loader], "pageSize": 50, "index": index}
            if minecraft:
                params["gameVersion"] = minecraft
            page = self._get(f"/mods/{project_id}/files", params)
            out.extend(page)
            index += 50
            if len(page) < 50 or index >= 1000:
                return out

    @staticmethod
    def _acceptable(f: dict, channel: str) -> bool:
        return CHANNEL_RANK[RELEASE_TYPES.get(f.get("releaseType"), "alpha")] <= CHANNEL_RANK[channel]

    @staticmethod
    def _for_loader(f: dict, loader: str) -> bool:
        """Whether a file is for ``loader`` by its own tags: the API's loader filter isn't trusted alone
        (as for Modrinth). A file that names no loader at all is taken at the filter's word."""
        named = {str(v).lower() for v in f.get("gameVersions", [])} & set(LOADER_TYPES)
        return not named or loader in named

    def supported_versions(self, spec: ModSpec, loaders: tuple[str, ...], channel: str) -> set[str]:
        project = self.project(spec.id)
        out: set[str] = set()
        for loader in loaders:
            if loader not in LOADER_TYPES:
                continue
            for f in self._files(project.id, loader, None):
                if self._acceptable(f, channel) and self._for_loader(f, loader):
                    out.update(v for v in f.get("gameVersions", []) if _MC_VERSION.match(v))
        return out

    def resolve(self, spec: ModSpec, minecraft: str, loaders: tuple[str, ...], channel: str) -> ModFile:
        project = self.project(spec.id)
        pin = self.held(project, minecraft)
        if pin is not None:
            return self._file(project, self._pinned(project, pin, minecraft, loaders), spec, loaders, minecraft)
        for loader in loaders:
            if loader not in LOADER_TYPES:
                continue
            files = [f for f in self._files(project.id, loader, minecraft)
                     if minecraft in f.get("gameVersions", []) and self._acceptable(f, channel) and self._for_loader(f, loader)]
            if not files:
                continue
            return self._file(project, max(files, key=lambda f: f.get("fileDate", "")), spec, loaders, minecraft)
        raise Unavailable(f"{project.name} has no {'/'.join(loaders)} build for {minecraft}")

    def _pinned(self, project: Project, pin, minecraft: str, loaders: tuple[str, ...]) -> dict:
        try:
            f = self._get(f"/mods/{project.id}/files/{pin.version}")
        except HttpError as e:
            if e.status == 404:
                raise Unavailable(f"{project.name} is held at a build CurseForge doesn't have any more: pick another version") from e
            raise
        tags = {str(v).lower() for v in f.get("gameVersions", [])}
        named = tags & set(LOADER_TYPES)
        if str(f.get("modId")) != project.id or (named and not named & set(loaders)):
            raise Unavailable(f"{project.name} is held at a build that isn't for {'/'.join(loaders)}: pick another version")
        if minecraft not in f.get("gameVersions", []) and minecraft != pin.minecraft:
            raise held_elsewhere(project.name, f.get("displayName", pin.version), minecraft)
        return f

    def versions(self, project: Project, loaders: tuple[str, ...]) -> list[dict]:
        out, seen = [], set()
        for loader in loaders:
            if loader not in LOADER_TYPES:
                continue
            for f in self._files(project.id, loader, None):
                if f["id"] in seen:
                    continue
                seen.add(f["id"])
                out.append({"id": str(f["id"]), "number": f.get("displayName") or f.get("fileName", ""),
                            "channel": RELEASE_TYPES.get(f.get("releaseType"), "alpha"), "date": f.get("fileDate", ""),
                            "minecraft": [v for v in f.get("gameVersions", []) if _MC_VERSION.match(v)],
                            "loaders": [v.lower() for v in f.get("gameVersions", []) if v.lower() in LOADER_TYPES]})
        return sorted(out, key=lambda v: v["date"], reverse=True)

    def _for_others(self, project_id: str, loaders: tuple[str, ...], minecraft: str) -> bool:
        """Whether a mod has files for other loaders and none at all for ``loaders``, whatever the Minecraft: a file
        for several loaders lists what it needs on each of them (#716, as for Modrinth: #664). A file that names no
        loader could be for any, but only one for this ``minecraft`` could ever be used here: many mods still have
        such files from before CurseForge asked for the loader (#847)."""
        names = {number: name for name, number in LOADER_TYPES.items()}
        try:
            newest = self._get(f"/mods/{project_id}").get("latestFilesIndexes")
            if newest:  # (the newest file for each loader and Minecraft)
                made_for = {names.get(x.get("modLoader")) for x in newest if x.get("modLoader") in names or x.get("gameVersion") == minecraft}
            else:
                files = self._get(f"/mods/{project_id}/files", {"pageSize": 50, "index": 0})
                tags = [{str(v).lower() for v in f.get("gameVersions", [])} for f in files]
                made_for = {x for t in tags for x in (t & set(LOADER_TYPES) or ({None} if minecraft in t else set()))}
                if len(files) >= 50:  # (there are older ones)
                    made_for.add(None)
        except HttpError:
            return False  # (can't tell: it's needed, and looking it up says what's wrong)
        return bool(made_for) and None not in made_for and not made_for & set(loaders)

    def _file(self, project: Project, f: dict, spec: ModSpec, loaders: tuple[str, ...], minecraft: str) -> ModFile:
        if not safe_file_name(str(f.get("fileName", ""))):
            raise Unavailable(f"{project.name} {f.get('displayName', '')}: its file has a name that isn't safe to save")
        # Authors can opt out of third-party downloads; then a person has to fetch
        # the file from the website, and craft-conductor picks it up from the manual folder.
        manual_url = None if f.get("downloadUrl") else manual_download_url(project, f["id"])
        sha1 = next((h["value"] for h in f.get("hashes", []) if h.get("algo") == 1), None)
        deps = [str(d["modId"]) for d in f.get("dependencies", [])
                if d.get("relationType") == REQUIRED_DEPENDENCY]
        if not spec.pack:  # (a pack brings what its mods need: not looked up)
            deps = [d for d in deps if not self._for_others(d, loaders, minecraft)]
        return ModFile(
            key=project.key, source=self.source, project_id=project.id, name=project.name,
            version_id=str(f["id"]), version_number=f.get("displayName", f["fileName"]),
            filename=f["fileName"], url=f.get("downloadUrl") or "", sha1=sha1,
            dependencies=deps, required=spec.required, dependency_of=spec.dependency_of,
            channel=RELEASE_TYPES.get(f.get("releaseType"), "alpha"), manual_url=manual_url,
        )


def manual_download_url(project: Project, file_id: int | str) -> str:
    """Where a person downloads a mod CurseForge won't let apps download: ``/download/<file>`` starts that
    exact file (the file's page, ``/files/<file>``, leads with the newest one's Download button on a phone,
    #361)."""
    if project.slug:
        return f"{WEBSITE}/{project.slug}/download/{file_id}"
    return f"https://www.curseforge.com/projects/{project.id}"
