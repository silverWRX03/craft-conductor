"""A stand-in for CurseForge's API on the tests' FakeHttp: the real code asks, these are the answers."""

from craft_conductor.mods import curseforge as cf


class CurseForge:
    def __init__(self, http):
        self.http, self.mods, self.files = http, {}, {}
        http.json[f"{cf.API}/mods/search"] = self._search

    def _search(self, params):
        out = [m for m in self.mods.values()
               if m["slug"] == params.get("slug") or (params.get("searchFilter") or "\0").lower() in m["name"].lower()]
        return {"data": out, "pagination": {"totalCount": len(out)}}

    def add(self, pid: int, slug: str, name: str, versions: list[str], loaders: list[str], deps=(), filename: str = "",
            release: int = 1, index: bool = False) -> dict:
        """A mod with one file (``pid`` * 10). ``index``: its page lists the newest files, as CurseForge's does."""
        filename = filename or f"{slug}-1.0.jar"
        url = f"https://edge.forgecdn.net/files/{pid}/1/{filename}"
        self.http.files[url] = f"{name} cf".encode()
        self.mods[pid] = {"id": pid, "slug": slug, "name": name, "classId": 6, "links": {}}
        if index:
            self.mods[pid]["latestFilesIndexes"] = [
                {"gameVersion": v, "fileId": pid * 10, "filename": filename, "releaseType": release, "modLoader": cf.LOADER_TYPES[x.lower()]}
                for v in versions for x in loaders]
        f = self.files[pid] = {
            "id": pid * 10, "modId": pid, "displayName": f"{name} 1.0", "fileName": filename, "releaseType": release,
            "fileDate": "2026-01-01T00:00:00Z", "downloadUrl": url, "gameVersions": [*versions, *loaders], "hashes": [],
            "dependencies": [{"modId": d, "relationType": 3} for d in deps]}
        names = {str(number): name for name, number in cf.LOADER_TYPES.items()}

        def listing(params):
            loader, version = names.get(str(params.get("modLoaderType"))), params.get("gameVersion")
            ok = (loader is None or loader in [x.lower() for x in loaders]) and (version is None or version in versions)
            return {"data": [f] if ok else []}
        self.http.json[f"{cf.API}/mods/{pid}"] = {"data": self.mods[pid]}
        self.http.json[f"{cf.API}/mods/{pid}/files/{pid * 10}"] = {"data": f}
        self.http.json[f"{cf.API}/mods/{pid}/files"] = listing
        return f
