"""The Minecraft launchers a friend can add a server's instance to.

* **Minecraft Launcher** (the official one): an installation with its own folder,
  set up directly in the launcher's files (join.Joiner).
* **Prism Launcher** (and MultiMC-style launchers): an instance folder, with the
  server's address set to join on launch. Prism downloads Minecraft and the loader.
* **Modrinth App**: a ``.mrpack`` modpack file that the app imports when opened.
* **CurseForge app**: a CurseForge-format modpack zip, imported from
  "Create Custom Profile → Import".

Every mod is downloaded by this computer from Modrinth or CurseForge and checked
against its hash; the files made here only go into this person's own launchers.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from . import nbt, opener
from .desktop import child_env, outside_bundle
from .http import HashMismatch, HttpError, sha1_file

if TYPE_CHECKING:
    from .join import Joiner

KEYS = ("minecraft", "prism", "modrinth", "curseforge")
LABELS = {"minecraft": "Minecraft Launcher", "prism": "Prism Launcher", "modrinth": "Modrinth App",
          "curseforge": "CurseForge"}
MRPACK_HOSTS = ("https://cdn.modrinth.com/",)  # what the Modrinth App downloads by itself


@dataclass
class Found:
    key: str
    label: str
    found: bool
    where: str = ""
    note: str = ""

    def to_dict(self) -> dict:
        return {"key": self.key, "label": self.label, "found": self.found, "where": self.where, "note": self.note}


def _home_dirs(win: list[str], mac: list[str], linux: list[str], env=None, home: Path | None = None) -> list[Path]:
    """Candidate folders; entries starting with "%NAME%" use that environment variable. ``env`` and
    ``home``: another account's environment and home folder (the uninstall's); this process's by default."""
    env = os.environ if env is None else env
    home = Path.home() if home is None else Path(home)
    if os.name == "nt":
        names = win
    elif sys.platform == "darwin":
        names = mac
    else:
        names = linux
    out = []
    for n in names:
        if n.startswith("%"):
            var, _, rest = n[1:].partition("%")
            base = env.get(var)
            if not base:
                continue
            out.append(Path(base) / rest.lstrip("/\\"))
        else:
            out.append(home / n)
    return out


def prism_dirs(env=None, home: Path | None = None) -> list[Path]:
    return _home_dirs(["%APPDATA%/PrismLauncher"],
                      ["Library/Application Support/PrismLauncher"],
                      [".local/share/PrismLauncher", ".var/app/org.prismlauncher.PrismLauncher/data/PrismLauncher"],
                      env, home)


def prism_instances(data_dir: Path) -> Path:
    """Prism's instances folder: "Instances" in its Folders settings (InstanceDir in prismlauncher.cfg),
    which people move to another drive; a relative one is inside Prism's own folder."""
    try:
        lines = (data_dir / "prismlauncher.cfg").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    for line in lines:
        key, sep, value = line.partition("=")
        if sep and key.strip() == "InstanceDir":
            value = value.strip().strip('"').replace("\\\\", "\\")  # (Qt doubles each backslash)
            if value:
                return data_dir / Path(value)  # (an absolute one replaces data_dir)
    return data_dir / "instances"


def modrinth_dirs(env=None, home: Path | None = None) -> list[Path]:
    return _home_dirs(["%APPDATA%/ModrinthApp", "%APPDATA%/com.modrinth.theseus"],
                      ["Library/Application Support/ModrinthApp", "Library/Application Support/com.modrinth.theseus"],
                      [".local/share/ModrinthApp", ".local/share/com.modrinth.theseus"], env, home)


def curseforge_dirs(env=None, home: Path | None = None) -> list[Path]:
    return _home_dirs(["curseforge/minecraft", "%USERPROFILE%/curseforge/minecraft"],
                      ["Documents/curseforge/minecraft"], ["curseforge/minecraft"], env, home)


def detect(mc_dir: Path, prism_dir: Path | None = None) -> list[Found]:
    """Which launchers this computer seems to have (all can be picked either way)."""
    from .join import PROFILE_FILES
    prism = [prism_dir] if prism_dir else [d for d in prism_dirs() if prism_instances(d).is_dir() or (d / "prismlauncher.cfg").exists()]
    mr = [d for d in modrinth_dirs() if d.is_dir()]
    cf = [d for d in curseforge_dirs() if d.is_dir()]
    official = any((mc_dir / f).exists() for f in PROFILE_FILES)
    return [
        Found("minecraft", LABELS["minecraft"], official, str(mc_dir),
              "" if official else "Install it from minecraft.net, open it and sign in once."),
        Found("prism", LABELS["prism"], bool(prism), str(prism[0]) if prism else "",
              "" if prism else "Not found. Install it from prismlauncher.org and open it once."),
        Found("modrinth", LABELS["modrinth"], bool(mr), str(mr[0]) if mr else "",
              "Opens a modpack file that the Modrinth App imports." if mr else
              "You get a .mrpack file to import once it's installed (modrinth.com/app)."),
        Found("curseforge", LABELS["curseforge"], bool(cf), str(cf[0]) if cf else "",
              "You get a modpack zip to import (Create Custom Profile → Import)."),
    ]


# ------------------------------------------------------------------ helpers
def fetch_mods(joiner: "Joiner", pack: dict, dest: Path) -> list[tuple[dict, Path]]:
    """Download every mod the pack lists into ``dest``, checking hashes."""
    from .join import JoinError
    from .join import folder_of
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    for m in pack.get("mods", []):
        target = dest / folder_of(m) / m["filename"]
        target.parent.mkdir(parents=True, exist_ok=True)
        if not (target.exists() and m.get("sha1") and sha1_file(target) == m["sha1"]):
            joiner.say(f"  downloading {m['name']}")
            try:
                joiner.http.download(m["url"], target, sha1=m.get("sha1"), sha512=m.get("sha512"))
            except (HttpError, HashMismatch) as e:
                if m.get("unfit"):
                    joiner.leave_out(pack, m)
                    continue
                if isinstance(e, HttpError):
                    raise
                raise JoinError(f"{m['name']} didn't match its checksum, so it wasn't installed") from e
        out.append((m, target))
    return out


def pack_files_into(joiner: "Joiner", pack: dict, z: zipfile.ZipFile) -> None:
    """The modpack's own configs and scripts, in a zip a launcher imports (packfiles.py, #288). ``pack`` as after
    Joiner.sync_mods."""
    from . import packfiles
    from .join import JoinError
    from .modpack import ModpackError
    try:
        if packfiles.add_to_zip(joiner.http, pack.get("pack_files"), z, joiner.say) is None:
            pack["pack_files"] = dict(packfiles.UNKNOWN)
    except HashMismatch as e:
        raise JoinError(f"{pack['pack_files']['name']} didn't match its checksum, so its files weren't added") from e
    except (ModpackError, HttpError, OSError) as e:
        raise JoinError(f"couldn't get the modpack's settings and scripts ({e}); try again") from e


def servers_dat(pack: dict) -> bytes:
    return nbt.add_server(None, pack["name"], pack["address"])


def _safe_name(name: str) -> str:
    keep = "".join(c for c in name if c.isalnum() or c in " -_'.()").strip(" .")
    return keep[:60] or "Minecraft server"


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    for n in range(2, 100):
        other = path.with_name(f"{path.stem} ({n}){path.suffix}")
        if not other.exists():
            return other
    return path


# ------------------------------------------------------------------ Prism
PRISM_COMPONENTS = {
    "fabric": [("net.fabricmc.intermediary", "minecraft"), ("net.fabricmc.fabric-loader", "loader")],
    "quilt": [("net.fabricmc.intermediary", "minecraft"), ("org.quiltmc.quilt-loader", "loader")],
    "neoforge": [("net.neoforged", "loader")],
    "forge": [("net.minecraftforge", "loader")],
    "vanilla": [],
}


def _ini_value(text: str) -> str:
    """Text as Prism's settings files hold it (Qt's INI format, #719): in quotes when it has a sign that means something
    there (a comma makes a list, a semicolon a comment)."""
    text = " ".join(text.splitlines())
    if text.startswith("@"):  # (a value of another kind starts with one)
        text = "@" + text
    if text != text.strip() or re.search(r'[,;"\\]', text):
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return text


def ini_text(value: str) -> str:
    """What _ini_value (or Prism) wrote, as text; one written without quotes, as before #719, as it is."""
    value = value.strip()
    if len(value) > 1 and value[0] == value[-1] == '"':
        value = re.sub(r'\\(["\\])', r"\1", value[1:-1])
    return value[1:] if value.startswith("@@") else value


def install_prism(joiner: "Joiner", pack: dict, slug: str, data_dir: Path) -> dict:
    """An instance in Prism's instances folder (re-running updates it in place)."""
    inst = prism_instances(data_dir) / f"craft-conductor-{slug}"
    game = inst / ".minecraft"
    game.mkdir(parents=True, exist_ok=True)
    components = [{"uid": "net.minecraft", "version": pack["minecraft"], "important": True}]
    for uid, which in PRISM_COMPONENTS[pack["loader"]]:
        components.append({"uid": uid, "version": pack["minecraft"] if which == "minecraft" else pack["loader_version"]})
    (inst / "mmc-pack.json").write_text(json.dumps({"components": components, "formatVersion": 1}, indent=2))
    memory = int(pack.get("memory_gb") or 4) * 1024
    cfg = inst / "instance.cfg"
    old = {}
    if cfg.exists():  # keep settings the person changed in Prism
        for line in cfg.read_text(encoding="utf-8", errors="replace").splitlines():
            k, sep, v = line.partition("=")
            if sep and not line.startswith("["):
                old[k] = v
    old.update({"ConfigVersion": "1.2", "InstanceType": "OneSix", "name": _ini_value(pack["name"]),
                "JoinServerOnLaunch": "true" if pack["address"] else "false",
                "JoinServerOnLaunchAddress": _ini_value(pack["address"]), "OverrideMemory": "true",
                "MaxMemAlloc": str(memory), "MinMemAlloc": old.get("MinMemAlloc", "512")})
    old.setdefault("iconKey", "default")
    # (one setting per line: a value with a line break would start another setting)
    cfg.write_text("[General]\n" + "".join(f"{k}={' '.join(str(v).splitlines())}\n" for k, v in old.items()),
                   encoding="utf-8")
    fetched, removed = joiner.sync_mods(pack, game)
    if pack["address"]:
        joiner.add_server(pack, game)
    return {"launcher": "prism", "where": str(inst), "downloaded": fetched, "removed": removed,
            "message": f"added \"{pack['name']}\" to Prism Launcher" + ("; it joins the server when you press Launch" if pack["address"] else "")}


def prism_command(instance_id: str, address: str) -> list[list[str]]:
    args = ["--launch", instance_id, *(["--server", address] if address else [])]
    if os.name == "nt":
        cands = []
        for base in (os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles")):
            if base:
                for sub in ("Programs/PrismLauncher", "PrismLauncher"):
                    exe = Path(base) / sub / "prismlauncher.exe"
                    if exe.exists():
                        cands.append([str(exe), *args])
        return cands
    if sys.platform == "darwin":
        return [["open", "-a", "Prism Launcher", "--args", *args]]
    cands = []
    if shutil.which("prismlauncher"):
        cands.append(["prismlauncher", *args])
    if shutil.which("flatpak"):
        cands.append(["flatpak", "run", "org.prismlauncher.PrismLauncher", *args])
    return cands


def open_prism(slug: str, address: str) -> bool:
    for cmd in prism_command(f"craft-conductor-{slug}", address):
        try:
            with outside_bundle():
                subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 env=child_env())
            return True
        except OSError:
            continue
    return False


class _SettingsAside:
    """A zip being made, for the modpack's files: the settings that a friend's own packs are switched on in go into
    ``folder`` instead, to be put in the zip once, when they're whole (#773)."""
    NAMES = ("options.txt", "config/iris.properties")

    def __init__(self, z: zipfile.ZipFile, folder: Path):
        self._zip, self._folder = z, folder

    def __getattr__(self, name):
        return getattr(self._zip, name)

    def namelist(self) -> list[str]:
        return self._zip.namelist() + [f"overrides/{n}" for n in self.NAMES if (self._folder / n).is_file()]

    def open(self, name: str, mode: str = "r"):
        rel = name.removeprefix("overrides/")
        if mode != "w" or rel not in self.NAMES:
            return self._zip.open(name, mode)
        target = self._folder / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        return target.open("wb")


def _pack_and_settings(joiner: "Joiner", pack: dict, z: zipfile.ZipFile) -> None:
    """The modpack's own files, with the friend's resource packs and shaders switched on in its settings (as
    Joiner.sync_mods does in a game's folder)."""
    from .friendextras import enable_packs
    with tempfile.TemporaryDirectory() as tmp:
        pack_files_into(joiner, pack, _SettingsAside(z, Path(tmp)))
        enable_packs(Path(tmp), [m for m in pack.get("mods", []) if m.get("extra")])
        for p in sorted(Path(tmp).rglob("*")):
            if p.is_file():
                z.write(p, "overrides/" + p.relative_to(tmp).as_posix())


# --------------------------------------------------------------- Modrinth
MRPACK_LOADERS = {"fabric": "fabric-loader", "quilt": "quilt-loader", "neoforge": "neoforge", "forge": "forge"}


def build_mrpack(joiner: "Joiner", pack: dict, out_dir: Path) -> Path:
    """A Modrinth modpack: Modrinth-hosted mods by link, anything else inside the file."""
    deps = {"minecraft": pack["minecraft"]}
    if pack["loader"] in MRPACK_LOADERS:
        deps[MRPACK_LOADERS[pack["loader"]]] = pack["loader_version"]
    files = []
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        from .join import folder_of
        for m, jar in fetch_mods(joiner, pack, Path(tmp)):
            data = jar.read_bytes()
            if m["url"].startswith(MRPACK_HOSTS):
                files.append({"path": f"{folder_of(m)}/{m['filename']}", "downloads": [m["url"]], "fileSize": len(data),
                              "hashes": {"sha1": hashlib.sha1(data).hexdigest(), "sha512": hashlib.sha512(data).hexdigest()},
                              "env": {"client": "required", "server": "required" if m.get("side") != "client" else "unsupported"}})
            else:
                z.writestr(f"overrides/{folder_of(m)}/{m['filename']}", data)
        _pack_and_settings(joiner, pack, z)
        if pack["address"]:
            z.writestr("overrides/servers.dat", servers_dat(pack))
        z.writestr("modrinth.index.json", json.dumps({
            "formatVersion": 1, "game": "minecraft", "versionId": str(pack.get("updated") or "1"),
            "name": pack["name"], "summary": f"Plays on {pack['address']} (made by Craft Conductor)" if pack["address"] else "Made by Craft Conductor",
            "files": files, "dependencies": deps}, indent=2))
    path = _unique(out_dir / f"{_safe_name(pack['name'])}.mrpack")
    path.write_bytes(buf.getvalue())
    return path


def install_modrinth(joiner: "Joiner", pack: dict, out_dir: Path, open_it: bool = True) -> dict:
    path = build_mrpack(joiner, pack, out_dir)
    installed = any(d.is_dir() for d in modrinth_dirs())
    opened = False
    if open_it:  # the Modrinth App imports .mrpack files it's given; otherwise just show where it is
        opened = opener.open_path(path) if installed else (opener.reveal(path) and False)
    return {"launcher": "modrinth", "where": str(path), "opened": opened,
            "message": (f"opened {path.name} with the Modrinth App: confirm the import there" if opened else
                        f"saved {path.name}; in the Modrinth App press + (Create an instance) → Import, and pick it")}


# ------------------------------------------------------------- CurseForge
def cf_loader_id(pack: dict) -> list[dict]:
    if pack["loader"] == "vanilla":
        return []
    return [{"id": f"{pack['loader']}-{pack['loader_version']}", "primary": True}]


def build_curseforge(joiner: "Joiner", pack: dict, out_dir: Path) -> Path:
    """A CurseForge modpack zip, with the mods inside (for this person's own import only)."""
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        from .join import folder_of
        for m, jar in fetch_mods(joiner, pack, Path(tmp)):
            z.write(jar, f"overrides/{folder_of(m)}/{m['filename']}")
        _pack_and_settings(joiner, pack, z)
        if pack["address"]:
            z.writestr("overrides/servers.dat", servers_dat(pack))
        z.writestr("manifest.json", json.dumps({
            "minecraft": {"version": pack["minecraft"], "modLoaders": cf_loader_id(pack)},
            "manifestType": "minecraftModpack", "manifestVersion": 1, "name": pack["name"],
            "version": str(pack.get("updated") or "1"), "author": "craft-conductor", "files": [], "overrides": "overrides"},
            indent=2))
    path = _unique(out_dir / f"{_safe_name(pack['name'])} (CurseForge).zip")
    path.write_bytes(buf.getvalue())
    return path


def install_curseforge(joiner: "Joiner", pack: dict, out_dir: Path, open_it: bool = True) -> dict:
    path = build_curseforge(joiner, pack, out_dir)
    shown = opener.reveal(path) if open_it else False
    return {"launcher": "curseforge", "where": str(path), "opened": shown,
            "message": f"saved {path.name}; in CurseForge: Minecraft → Create Custom Profile → Import, and pick it"}
