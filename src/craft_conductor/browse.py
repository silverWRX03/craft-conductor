"""Searching Modrinth (and CurseForge, with an API key) for the mod browser window.

Results and project pages are normalised to one shape so the web UI can show either
source the same way. Descriptions come back as Markdown (Modrinth) or HTML
(CurseForge); the page sanitises them before showing them.
"""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

from .http import HttpClient, HttpError
from .mods import curseforge as cf
from .mods.base import ModError
from .mods.base import CHANNEL_RANK
from .mods.modrinth import API as MODRINTH, ModrinthProvider, keep_buildable

SORTS = ("relevance", "downloads", "follows", "newest", "updated")
CF_SORT = {"relevance": None, "downloads": 6, "follows": 2, "newest": 11, "updated": 3}
CF_MODPACKS_CLASS_ID = 4471
PAGE = 20
# How deep a search can go: CurseForge refuses a page past its 10,000th result, and Modrinth's
# search stops there too. Hangar has no such limit, but nobody scrolls that far.
MAX_RESULTS = 10_000
ENVS = ("", "only", "both", "server", "players")  # which side(s) a mod runs on: this side's and both (""), this side only,
# or both; for every mod (side "any", one mod list): the server only, players only


def environment(client_side: str | None, server_side: str | None) -> str:
    """Where a Modrinth mod runs, from its environment tags: "server", "client", "both" or ""."""
    on_client = client_side in ("required", "optional")
    on_server = server_side in ("required", "optional")
    return "both" if on_client and on_server else "server" if on_server else "client" if on_client else ""


def side_facets(side: str = "server", env: str = "") -> list[list[str]]:
    """Modrinth facets for mods that run on ``side`` ("server" or "client"); ``env`` narrows them to
    mods for that side only ("only": the other side is unsupported) or for both sides ("both").
    ``side`` "any" (one mod list): every mod, or ``env`` "server", "players" or "both"."""
    if side == "any":
        runs = lambda s: [f"{s}_side:required", f"{s}_side:optional"]  # noqa: E731
        return {"server": [runs("server"), ["client_side:unsupported"]], "players": [runs("client"), ["server_side:unsupported"]],
                "both": [runs("server"), runs("client")]}.get(env, [])
    facets = [[f"{side}_side:required", f"{side}_side:optional"]]
    other = "client" if side == "server" else "server"
    if env == "only":
        facets.append([f"{other}_side:unsupported"])
    elif env == "both":
        facets.append([f"{other}_side:required", f"{other}_side:optional"])
    return facets


def paging(offset: int, got: int, total: int) -> dict:
    """Where a page of ``got`` results (counting ones left out for having no build) sits in a
    search: its ``offset``, the provider's ``total`` and the offset of the ``next`` page, or None
    at the real end. The page keeps asking until ``next`` is None, whatever it showed, since
    results left out make what it shows fewer than what came back."""
    nxt = offset + PAGE
    end = got < PAGE or nxt >= total or nxt + PAGE > MAX_RESULTS
    return {"total": total, "offset": offset, "page": PAGE, "next": None if end else nxt}


class BrowseError(Exception):
    pass


def _cf_url(m: dict, kind: str = "mod") -> str:
    """A CurseForge project's page (only ever on curseforge.com)."""
    url = str((m.get("links") or {}).get("websiteUrl") or "")
    if url.startswith("https://www.curseforge.com/"):
        return url
    return f"https://www.curseforge.com/minecraft/{'modpacks' if kind == 'modpack' else 'mc-mods'}/{m.get('slug', '')}"


class Browser:
    def __init__(self, http: HttpClient, curseforge_key: str = ""):
        self.http = http
        self.cf_key = curseforge_key
        self._categories: dict[tuple, tuple[float, list]] = {}

    @property
    def sources(self) -> list[str]:
        return ["modrinth", "curseforge"] if self.cf_key else ["modrinth"]

    # ------------------------------------------------------------ search
    def search(self, source: str = "modrinth", kind: str = "mod", query: str = "", loader: str | None = None,
               version: str | None = None, category: str | None = None, sort: str = "relevance",
               offset: int = 0, early: bool = False, side: str = "server", env: str = "") -> dict:
        """One page of results. For mods with a loader and a Minecraft version, only ones that
        really have a build for both (``early``: including ones with only alpha/beta builds).
        ``side`` is where the mods go (the server, or players' computers); ``env`` narrows Modrinth
        mods to ones for that side only, or ones for both sides."""
        if kind not in ("mod", "modpack"):
            raise BrowseError("unknown kind")
        if sort not in SORTS:
            raise BrowseError("unknown sort order")
        offset = max(0, min(int(offset), MAX_RESULTS - PAGE))
        plugins = loader in ("paper", "purpur")  # (loaders.PLUGIN_SERVERS)
        if side not in ("server", "client", "any"):
            raise BrowseError("unknown side")
        if env not in ENVS:
            raise BrowseError("unknown environment")
        if source == "curseforge":
            if side == "client":
                raise BrowseError("mods for players come from Modrinth; switch the source to Modrinth")
            if plugins:
                raise BrowseError("Paper plugins come from Modrinth; switch the source to Modrinth")
            return self._cf_search(query, loader, version, category, sort, offset, early, kind)
        if source == "hangar":
            if not plugins or kind != "mod":
                raise BrowseError("Hangar has Paper plugins; it's offered for Paper servers")
            return self._hangar_search(query, version, category, sort, offset)
        if source != "modrinth":
            raise BrowseError("unknown source")
        facets = [[f"project_type:{kind}"], *side_facets(side, env if kind == "mod" else "")]
        if plugins and kind == "mod":
            facets = [["categories:paper", "categories:spigot", "categories:bukkit"]]
        elif loader and kind == "mod":
            facets.append([f"categories:{loader}"] + (["categories:fabric"] if loader == "quilt" else []))
        if loader and kind == "modpack":
            facets.append([f"categories:{loader}"])
        if version:
            facets.append([f"versions:{version}"])
        if category:
            facets.append([f"categories:{category}"])
        data = self.http.get_json(f"{MODRINTH}/search", params={
            "query": query, "facets": json.dumps(facets), "index": sort, "offset": offset, "limit": PAGE})
        hits = [{
            "source": "modrinth", "id": h["project_id"], "slug": h.get("slug", ""), "name": h.get("title", ""),
            "summary": h.get("description", ""), "icon": h.get("icon_url") or "", "author": h.get("author", ""),
            "downloads": h.get("downloads", 0), "follows": h.get("follows", 0),
            "updated": h.get("date_modified", ""), "created": h.get("date_created", ""),
            "categories": h.get("display_categories") or h.get("categories", []),
            "versions": h.get("versions", [])[-6:], "kind": kind,
            "environment": "" if plugins else environment(h.get("client_side"), h.get("server_side")),
            "url": f"https://modrinth.com/{'plugin' if plugins else kind}/{h.get('slug') or h['project_id']}",
        } for h in data.get("hits", [])]
        page = paging(offset, len(hits), int(data.get("total_hits", offset + len(hits))))
        if kind == "mod" and loader and version and hits:
            from .loaders import LOADERS
            loaders = LOADERS[loader].mod_loaders if loader in LOADERS else (loader,)
            channels = ModrinthProvider(self.http).best_channels([h["id"] for h in hits], loaders, version)
            return {**keep_buildable(channels, hits, early), **page}
        return {"results": hits, "hidden": 0, "early_hidden": 0, **page}

    def _cf(self, path: str, params: dict | None = None, whole: bool = False):
        if not self.cf_key:
            raise BrowseError("searching CurseForge needs a CurseForge API key (Settings)")
        data = self.http.get_json(f"{cf.API}{path}", params=params, headers={"x-api-key": self.cf_key})
        return data if whole else data["data"]

    def _cf_channels(self, ids: list[str], loader: str, version: str) -> dict[str, str | None]:
        """Like ModrinthProvider.best_channels, from each CurseForge project's files."""
        def one(mod_id: str) -> str | None:
            try:
                files = self._cf(f"/mods/{mod_id}/files", {"gameVersion": version, "modLoaderType": cf.LOADER_TYPES[loader],
                                                          "pageSize": 50})
            except HttpError:
                return "unknown"
            kinds = {cf.RELEASE_TYPES.get(f.get("releaseType"), "alpha") for f in files
                     if version in f.get("gameVersions", []) and cf.CurseForgeProvider._for_loader(f, loader)}
            return min(kinds, key=lambda k: CHANNEL_RANK[k]) if kinds else None
        with ThreadPoolExecutor(max_workers=min(6, len(ids))) as pool:
            return dict(zip(ids, pool.map(one, ids)))

    def _cf_search(self, query, loader, version, category, sort, offset, early=False, kind="mod") -> dict:
        class_id = CF_MODPACKS_CLASS_ID if kind == "modpack" else cf.MODS_CLASS_ID
        params = {"gameId": cf.MINECRAFT_GAME_ID, "classId": class_id, "searchFilter": query,
                  "index": offset, "pageSize": PAGE, "sortOrder": "desc"}
        if CF_SORT[sort]:
            params["sortField"] = CF_SORT[sort]
        if loader in cf.LOADER_TYPES:
            params["modLoaderType"] = cf.LOADER_TYPES[loader]
        if version:
            params["gameVersion"] = version
        if category and category.isdigit():
            params["categoryId"] = category
        data = self._cf("/mods/search", params, whole=True)
        hits = [{
            "source": "curseforge", "id": str(m["id"]), "slug": m.get("slug", ""), "name": m.get("name", ""),
            "summary": m.get("summary", ""), "icon": (m.get("logo") or {}).get("thumbnailUrl", ""),
            "author": ", ".join(a.get("name", "") for a in m.get("authors", [])[:2]),
            "downloads": int(m.get("downloadCount", 0)), "follows": 0,
            "updated": m.get("dateModified", ""), "created": m.get("dateReleased", ""),
            "categories": [c.get("name", "") for c in m.get("categories", [])][:4], "versions": [],
            "kind": kind, "url": _cf_url(m, kind),
        } for m in data["data"]]
        total = (data.get("pagination") or {}).get("totalCount")
        page = paging(offset, len(hits), int(total) if isinstance(total, int) else offset + len(hits) + (PAGE if len(hits) == PAGE else 0))
        if kind == "mod" and loader in cf.LOADER_TYPES and version and hits:
            return {**keep_buildable(self._cf_channels([h["id"] for h in hits], loader, version), hits, early), **page}
        return {"results": hits, "hidden": 0, "early_hidden": 0, **page}

    HANGAR_SORTS = {"relevance": "-stars", "downloads": "-downloads", "follows": "-stars", "newest": "-newest",
                    "updated": "-updated"}
    HANGAR_CATEGORIES = ("admin_tools", "chat", "dev_tools", "economy", "gameplay", "games", "protection",
                         "role_playing", "world_management", "misc")

    def _hangar_search(self, query, version, category, sort, offset) -> dict:
        from .mods.hangar import API as HANGAR, WEBSITE as HANGAR_SITE
        params = {"q": query or "", "limit": PAGE, "offset": offset, "platform": "PAPER",
                  "sort": self.HANGAR_SORTS.get(sort, "-stars")}
        if version:
            params["version"] = version
        if category in self.HANGAR_CATEGORIES:
            params["category"] = category
        data = self.http.get_json(f"{HANGAR}/projects", params=params)
        hits = []
        for p in data.get("result", []):
            ns = p.get("namespace") or {}
            slug = str(ns.get("slug") or p.get("name", ""))
            hits.append({"source": "hangar", "id": slug, "slug": slug, "name": p.get("name", slug),
                         "summary": p.get("description", ""), "icon": p.get("avatarUrl") or "", "author": ns.get("owner", ""),
                         "downloads": (p.get("stats") or {}).get("downloads", 0), "follows": (p.get("stats") or {}).get("stars", 0),
                         "updated": p.get("lastUpdated", ""), "created": p.get("createdAt", ""),
                         "categories": [p["category"]] if p.get("category") else [], "versions": [], "kind": "mod",
                         "environment": "", "url": f"{HANGAR_SITE}/{ns.get('owner', '')}/{slug}"})
        total = int((data.get("pagination") or {}).get("count", offset + len(hits)))
        return {"results": hits, "hidden": 0, "early_hidden": 0, **paging(offset, len(hits), total)}

    # ----------------------------------------------------------- details
    def project(self, source: str, project_id: str) -> dict:
        if source == "hangar":
            from .mods.hangar import API as HANGAR, WEBSITE as HANGAR_SITE
            try:
                p = self.http.get_json(f"{HANGAR}/projects/{project_id}")
            except HttpError as e:
                if e.status == 404:
                    raise ModError("that plugin doesn't exist any more") from e
                raise
            ns = p.get("namespace") or {}
            slug = str(ns.get("slug") or p.get("name", project_id))
            try:  # the project's own page (markdown)
                body = self.http.get_text(f"{HANGAR}/pages/main/{slug}")
            except (HttpError, AttributeError, ValueError):
                body = p.get("description", "")
            links = {}
            for section in (p.get("settings") or {}).get("links", []) or []:
                for link in section.get("links", []) or []:
                    if str(link.get("url", "")).startswith("https://") and link.get("name"):
                        links[str(link["name"])[:30]] = link["url"]
            return {"source": "hangar", "id": slug, "slug": slug, "name": p.get("name", slug),
                    "summary": p.get("description", ""), "icon": p.get("avatarUrl") or "", "body": body,
                    "body_format": "markdown", "downloads": (p.get("stats") or {}).get("downloads", 0),
                    "follows": (p.get("stats") or {}).get("stars", 0), "updated": p.get("lastUpdated", ""),
                    "license": ((p.get("settings") or {}).get("license") or {}).get("name", "") or "",
                    "categories": [p["category"]] if p.get("category") else [], "gallery": [], "links": dict(list(links.items())[:6]),
                    "url": f"{HANGAR_SITE}/{ns.get('owner', '')}/{slug}", "loaders": ["paper"], "game_versions": [],
                    "kind": "mod", "versions": []}
        if source == "curseforge":
            if not project_id.isdigit():
                raise BrowseError("that isn't a CurseForge project")
            m = self._cf(f"/mods/{project_id}")
            kind = "modpack" if m.get("classId") == CF_MODPACKS_CLASS_ID else "mod"
            try:
                body = self._cf(f"/mods/{project_id}/description")
            except (HttpError, BrowseError):
                body = m.get("summary", "")
            return {
                "source": "curseforge", "id": str(m["id"]), "slug": m.get("slug", ""), "name": m.get("name", ""),
                "summary": m.get("summary", ""), "icon": (m.get("logo") or {}).get("thumbnailUrl", ""),
                "body": body, "body_format": "html", "downloads": int(m.get("downloadCount", 0)), "follows": 0,
                "updated": m.get("dateModified", ""), "license": "",
                "categories": [c.get("name", "") for c in m.get("categories", [])],
                "gallery": [{"url": s.get("url", ""), "title": s.get("title", "")} for s in m.get("screenshots", [])][:8],
                "links": {k: v for k, v in (m.get("links") or {}).items() if isinstance(v, str) and v.startswith("https://")},
                "url": _cf_url(m, kind),
                "loaders": [], "game_versions": [], "kind": kind, "versions": self._cf_pack_versions(m) if kind == "modpack" else [],
            }
        if source != "modrinth":
            raise BrowseError("unknown source")
        try:
            p = self.http.get_json(f"{MODRINTH}/project/{project_id}")
        except HttpError as e:
            if e.status == 404:
                raise ModError("that project doesn't exist any more") from e
            raise
        kind = p.get("project_type", "mod")
        out = {
            "source": "modrinth", "id": p["id"], "slug": p.get("slug", ""), "name": p.get("title", ""),
            "summary": p.get("description", ""), "icon": p.get("icon_url") or "", "body": p.get("body", ""),
            "body_format": "markdown", "downloads": p.get("downloads", 0), "follows": p.get("followers", 0),
            "updated": p.get("updated", ""), "license": (p.get("license") or {}).get("name", ""),
            "categories": p.get("categories", []),
            "gallery": [{"url": g.get("url", ""), "title": g.get("title") or ""} for g in p.get("gallery", [])][:8],
            "links": {k: p[k] for k in ("source_url", "issues_url", "wiki_url", "discord_url")
                      if isinstance(p.get(k), str) and p[k].startswith("https://")},
            "url": f"https://modrinth.com/{kind}/{p.get('slug') or p['id']}",
            "loaders": p.get("loaders", []), "game_versions": p.get("game_versions", [])[-12:], "kind": kind,
            "client_side": p.get("client_side"), "server_side": p.get("server_side"), "versions": [],
        }
        if kind == "modpack":
            versions = self.http.get_json(f"{MODRINTH}/project/{p['id']}/version")
            out["versions"] = [{"id": v["id"], "name": v.get("version_number", ""), "minecraft": v.get("game_versions", []),
                                "loaders": v.get("loaders", []), "date": v.get("date_published", "")}
                               for v in versions[:25]]
        return out

    def _cf_pack_versions(self, m: dict) -> list[dict]:
        """A CurseForge modpack's newest files, shaped like Modrinth's modpack versions (the id
        is ``curseforge:<file id>``, which setup hands to curseforgepack.py)."""
        files = self._cf(f"/mods/{int(m['id'])}/files", {"pageSize": 25})
        out = []
        for f in files:
            if f.get("isServerPack") or not isinstance(f.get("id"), int):
                continue
            versions = [str(v) for v in f.get("gameVersions") or []]
            out.append({"id": f"curseforge:{f['id']}", "name": f.get("displayName") or f.get("fileName", ""),
                        "minecraft": [v for v in versions if cf._MC_VERSION.match(v)],
                        "loaders": [v.lower() for v in versions if v.lower() in cf.LOADER_TYPES],
                        "date": f.get("fileDate", ""), "server_pack": bool(f.get("serverPackFileId"))})
        return out

    def categories(self, source: str = "modrinth", kind: str = "mod") -> list[dict]:
        if not re.fullmatch(r"[a-z]{1,20}", kind or "") or source not in ("modrinth", "curseforge", "hangar"):
            raise BrowseError("unknown source or kind")  # (each answer is kept for a day: no odd keys)
        key = (source, kind)
        cached = self._categories.get(key)
        if cached and time.monotonic() - cached[0] < 86400:
            return cached[1]
        if source == "hangar":
            out = [{"id": c, "name": c.replace("_", " ").capitalize()} for c in self.HANGAR_CATEGORIES]
        elif source == "curseforge":
            data = self._cf("/categories", {"gameId": cf.MINECRAFT_GAME_ID,
                                            "classId": CF_MODPACKS_CLASS_ID if kind == "modpack" else cf.MODS_CLASS_ID})
            out = sorted(({"id": str(c["id"]), "name": c["name"]} for c in data), key=lambda c: c["name"])
        else:
            data = self.http.get_json(f"{MODRINTH}/tag/category")
            out = sorted(({"id": c["name"], "name": c["name"].replace("-", " ").capitalize()} for c in data
                          if c.get("project_type") == kind and c.get("header") == "categories"),
                         key=lambda c: c["name"])
        self._categories[key] = (time.monotonic(), out)
        return out
