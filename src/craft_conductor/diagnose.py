"""Working out which mod stopped a server from starting.

Mod loaders and Minecraft's crash reports usually say who's at fault, in their own
words. This reads the server's output (and the newest crash report) for the common
patterns and maps what it finds (mod ids, jar names) to the installed mods:

* Fabric/Quilt: "Incompatible mods found!", "Mod 'X' (x) ... requires ...", "breaks" lines,
  "Could not execute entrypoint stage 'main' due to errors, provided by 'x'"
* NeoForge/Forge: "Missing or unsupported mandatory dependencies", "Mod ID: 'x'",
  "Failed to create mod instance. ModID: x", "... has failed to load correctly"
* a file that can't be read: "Error reading fabric.mod.json file for mod at .../x.jar", "Error analyzing [.../x.jar]" (Fabric),
  "File .../x.jar is not a valid mod file", "File .../x.jar is not a jar file", "Failed to open file system from path .../x.jar" (NeoForge)
* Mixins: "Mixin [x.mixins.json:... from mod x]" (or "...] from mod x") / "Mixin apply for mod x failed"
* Paper plugins: "Could not load 'plugins/x.jar'", "Error occurred while enabling X"
* crash reports: "Suspected Mod(s):", "Mod File: .../x.jar"
* stack traces naming a jar: "[x.jar:?]" or "(x.jar)", or a mod (NeoForge and Forge: "TRANSFORMER/x@1.0/"); Minecraft 26.1
  and later don't name the jar: the one that has the class, then (traced)
"""

from __future__ import annotations

import functools
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import pinghelper

IN_TRACE = "it appears in the error's stack trace"
# Each rule: a pattern and which group holds a mod id or name ("id") or a jar file ("jar").
RULES: list[tuple[re.Pattern, str, str]] = [
    # (#672: "damaged" when Java's error about a zip is in the same message, right there or further down. The path goes by
    # its folders, and the message isn't read on for ever: a long line or console mustn't take long here)
    (re.compile(r"\b(?:Error reading [\w.-]+ file for mod at |Error analyzing \[|Failed to open file system from path |"
                r"File (?=[^\n]*\.jar is not a valid mod file))(?:[^/\\\n]*[/\\])*?([^/\\\n]+?\.jar)(?=[\]:\s])"
                r"(?=(?:[^\n]*\n(?!\[|[^\n]*\.jar is not a valid mod file)){0,200}?[^\n]*\bjava\.util\.zip\.ZipException)"),
     "jar", "its file is damaged"),
    (re.compile(r"\bFile (?=[^\n]*\.jar is not a valid mod file)(?:[^/\\\n]*[/\\])*?([^/\\\n]+?\.jar) is not a valid mod file"),
     "jar", "it failed to load"),
    # (NeoForge for newer Minecraft versions, of a file that isn't whole, #824)
    (re.compile(r"\bFile (?=[^\n]*\.jar is not a jar file)(?:[^/\\\n]*[/\\])*?([^/\\\n]+?\.jar) is not a jar file"), "jar", "its file is damaged"),
    (re.compile(r"Mod '([^']+)' \(([\w.-]+)\)[^\n]*?(requires|is incompatible|breaks|conflicts)", re.I), "id2",
     "its requirements aren't met or it conflicts with another mod"),
    (re.compile(r"[Rr]eplace mod '([^']+)' \(([\w.-]+)\)"), "id2", "the loader says to replace it"),
    (re.compile(r"Remove mod '([^']+)' \(([\w.-]+)\)"), "id2", "the loader says to remove it"),
    (re.compile(r"Install ([\w .'-]+?), version .*?, (?:or later|or earlier)"), "name", "a mod needs it installed"),
    (re.compile(r"Failed to create mod instance\. ModID: ([\w.-]+)"), "id", "it crashed while loading"),
    (re.compile(r"entrypoint[^\n]*? provided by '([\w.-]+)'"), "id", "it crashed while loading"),  # (Fabric, Quilt: #231)
    (re.compile(r"Mod ID: '([\w.-]+)', Requested by: '([\w.-]+)'"), "id2rev", "it's missing a mod it needs"),
    (re.compile(r"(?:mod|Mod) ([\w.-]+) (?:\([^)]*\) )?has failed to load correctly"), "id", "it failed to load"),
    (re.compile(r"Mixin \[[^\]]*?(?:\] from mod| from mod) ([\w.-]+)"), "id", "one of its mixins (code changes) failed"),
    (re.compile(r"Mixin apply for mod ([\w.-]+) failed"), "id", "one of its mixins (code changes) failed"),
    (re.compile(r"Could not load '(?:plugins[/\\])?([^'/\\]+\.jar)'"), "jar", "Paper couldn't load the plugin"),
    (re.compile(r"Error occurred while enabling ([\w.-]+)"), "id", "the plugin failed to start"),
    (re.compile(r"Suspected Mods?: ([^\n]+)"), "list", "the crash report suspects it"),
    (re.compile(r"Mod File: [^\n]*?([^/\\\n]+\.jar)"), "jar", "the crash report points at its file"),
    (re.compile(r"[\[(]([\w.+-]+\.jar)[:\])]"), "jar", IN_TRACE),
    (re.compile(r"\b(?:TRANSFORMER|MC-BOOTSTRAP|SECURE-BOOTSTRAP|GAME)/([a-z][a-z0-9_.-]*)@"), "id", IN_TRACE),
]
# A line of a stack trace, and its class: "at knot//com.example.Mod.tick(Mod.java:10)". Not Java's, Minecraft's, the loaders'
# or a common library's: those are in the mods' files at most as copies.
FRAME = re.compile(r"^[ \t]+at (?:\S*/)?(?!(?:javax?|jdk|sun|com\.sun|net\.minecraft|com\.mojang|net\.fabricmc|net\.minecraftforge|net\.neoforged|"
                   r"org\.quiltmc|org\.spongepowered|cpw\.mods|io\.netty|it\.unimi|org\.apache|org\.slf4j|com\.google|kotlinx?|scala)\.)"
                   r"([^\s(/]+)\.[^\s(./]+\(", re.M)
SKIP_IDS = {"minecraft", "java", "fabricloader", "fabric", "forge", "neoforge", "quilt_loader", "mixinextras", "unknown"}


@dataclass
class Suspect:
    name: str
    reason: str
    evidence: str
    mod_id: str = ""
    filename: str = ""


@dataclass
class Diagnosis:
    suspects: list[Suspect] = field(default_factory=list)

    @property
    def summary(self) -> str:
        if not self.suspects:
            return ""
        names = ", ".join(s.name for s in self.suspects[:3])
        first = self.suspects[0]
        return (f"It looks like {'this mod is' if len(self.suspects) == 1 else 'these mods are'} the problem: {names} "
                f"({first.reason}: \"{first.evidence[:160]}\")")

    def to_dict(self) -> dict:
        return {"summary": self.summary, "suspects": [s.__dict__ for s in self.suspects]}


def headline(message: str, limit: int = 400) -> str:
    """An error in one line: its first line and, when that ends with a colon (the server's last
    lines follow), the last of those that says something (not a Java stack frame)."""
    lines = [line.strip() for line in message.splitlines() if line.strip()]
    if not lines:
        return ""
    out = lines[0]
    if out.endswith(":"):
        said = [line for line in lines[1:] if not line.startswith(("at ", "... "))]
        if said:
            out = f"{out} {said[-1]}"
    return out[:limit]


def _reports(server_dir: Path) -> list[tuple[float, Path]]:
    """Minecraft's crash reports, and when each was written."""
    out = []
    for p in (server_dir / "crash-reports").glob("crash-*.txt"):
        try:
            out.append((p.stat().st_mtime, p))
        except OSError:  # (deleted meanwhile)
            continue
    return out


def last_report(server_dir: Path) -> float:
    """When the newest crash report there was written (0: none). Asked right before a start: only newer ones are that
    start's own. (Not the time of the start: a disk can count in whole seconds, or by another computer's clock.)"""
    return max((written for written, _ in _reports(server_dir)), default=0.0)


def _crash_report(server_dir: Path, since: float) -> str:
    """The newest crash report written after ``since``."""
    written, newest = max(_reports(server_dir), default=(0.0, None))
    if newest is None or written <= since:
        return ""
    try:
        return newest.read_text(encoding="utf-8", errors="replace")[:200_000]  # (UTF-8, as Minecraft writes it)
    except OSError:
        return ""


def _installed(server_dir: Path, jar: str) -> bool:
    return (server_dir / "mods" / jar).is_file() or (server_dir / "plugins" / jar).is_file()


def _helper_jars(server_dir: Path) -> list[Path]:
    """Craft Conductor's own ping helper in mods/ or plugins/ (configs.jars() leaves it out: it has no config)."""
    out = []
    for folder in ("mods", "plugins"):
        if (server_dir / folder).is_dir():
            out += [p for p in sorted((server_dir / folder).glob("*.jar")) if pinghelper.is_helper(p.name)]
    return out


def _loaded(jars: list[str], by_file: dict, text: str) -> str:
    """Which of several files with the same mod in them was loaded (#814): the one that the loader or the crash report
    names, or else the newest, which is what the loaders take."""
    for jar in jars:
        if re.search(r"(?:selecting |mod file: )[^\n]*" + re.escape(jar), text, re.I):
            return jar
    if all(jar in by_file for jar in jars):
        return max(jars, key=lambda jar: [int(n) for n in re.findall(r"\d+", by_file[jar].version_number)[:3]])
    return jars[0]


def diagnose(lines: list[str], server_dir: Path | None = None, mods=(), since: float = float("inf")) -> Diagnosis:
    """Find the mods to blame. ``mods`` are the installed ModFiles (for names and file names). ``since``: only a crash
    report written after this counts (last_report, from before the start); none unless it's given."""
    from .configs import jar_mods, jars
    by_file = {m.filename: m for m in mods}
    ids: dict[str, str] = {}   # mod id -> jar file name
    same: dict[str, list[str]] = {}  # mod id -> every jar file that has it
    names: dict[str, str] = {}  # lower-case name -> jar file name
    shown: dict[str, str] = {}  # mod id -> the name its jar gives it
    for jar in jars(server_dir) + _helper_jars(server_dir) if server_dir is not None else []:
        for mod_id, display in jar_mods(jar):
            ids.setdefault(mod_id.lower(), jar.name)
            same.setdefault(mod_id.lower(), []).append(jar.name)
            names.setdefault(display.lower(), jar.name)
            shown.setdefault(mod_id.lower(), display)
        if pinghelper.is_helper(jar.name):   # (and as people may write it: "Craft Conductor Ping", "CraftConductorPing")
            for alias in (pinghelper.NAME, pinghelper.NAME.replace(" ", "")):
                names.setdefault(alias.lower(), jar.name)
    for m in mods:
        names.setdefault(m.name.lower(), m.filename)

    text = "\n".join(lines)
    if server_dir is not None:
        text += "\n" + _crash_report(server_dir, since)
    for mod_id, files in same.items():
        if len(files) > 1:
            ids[mod_id] = _loaded(files, by_file, text)

    found: dict[str, Suspect] = {}

    def add(key: str, reason: str, evidence: str, jar: str = "", mod_id: str = "") -> None:
        key_l = key.lower().strip()
        if not key_l or key_l in SKIP_IDS:
            return
        jar = jar or ids.get(key_l) or names.get(key_l) or ""
        if not jar and key_l.endswith(".jar"):
            jar = key
        mod = by_file.get(jar)
        name = mod.name if mod else shown.get(key_l) or (key if not key_l.endswith(".jar") else key.rsplit(".", 1)[0])
        in_mods = bool(jar) and server_dir is not None and _installed(server_dir, jar)
        if not (mod or in_mods or key_l in ids or key_l in names):
            return  # not one of this server's mods (a library, or Minecraft itself)
        ident = jar or key_l
        if ident not in found:
            found[ident] = Suspect(name=name, reason=reason, evidence=evidence.strip(), mod_id=mod_id or key_l, filename=jar)

    for pattern, kind, reason in RULES:
        for m in pattern.finditer(text):
            end = text.find("\n", m.end())
            evidence = text[text.rfind("\n", 0, m.start()) + 1:end if end != -1 else len(text)]
            if kind == "id2":
                add(m.group(2), reason, evidence, mod_id=m.group(2))
            elif kind == "id2rev":  # the mod that asked is the one that can't load
                add(m.group(2), reason + f" ({m.group(1)})", evidence, mod_id=m.group(2))
            elif kind == "id":
                add(m.group(1), reason, evidence, mod_id=m.group(1))
            elif kind == "name":
                add(m.group(1), reason, evidence)
            elif kind == "jar":
                add(m.group(1), reason, evidence, jar=m.group(1) if m.group(1) in by_file or (
                    server_dir is not None and _installed(server_dir, m.group(1))) else "")
            elif kind == "list":
                for part in re.split(r",\s*", m.group(1)):
                    token = re.match(r"\s*([^(]+?)\s*(?:\(([\w.-]+)\))?\s*$", part)
                    if token:
                        add(token.group(2) or token.group(1), reason, evidence)
    return Diagnosis(list(found.values()))


@functools.lru_cache(maxsize=2048)
def _classes_in(jar: str, changed: float, classes: tuple[str, ...]) -> frozenset[str]:
    """Which of these classes a mod's file has (not the ones in a library inside it)."""
    try:
        with zipfile.ZipFile(jar) as z:
            return frozenset(x for x in classes if x.replace(".", "/") + ".class" in z.NameToInfo)
    except (OSError, ValueError, zipfile.BadZipFile):
        return frozenset()


def traced(message: str, server_dir: Path | None, mods=()) -> list[Suspect]:
    """The mods whose code is in an error's stack trace, by its classes: Minecraft 26.1 and later don't say which file
    each line is from (#827). A class that's in more than one mod's file says nothing about any of them."""
    from .configs import jar_mods, jars
    lines = {}  # class -> its first line
    for m in FRAME.finditer(message):
        lines.setdefault(m.group(1), message[m.start():].lstrip().split("\n", 1)[0].rstrip())
    if not lines or server_dir is None:
        return []
    has: dict[str, list[Path]] = {}
    for jar in jars(server_dir) + _helper_jars(server_dir):
        try:
            for x in _classes_in(str(jar), jar.stat().st_mtime, tuple(lines)):
                has.setdefault(x, []).append(jar)
        except OSError:  # (gone meanwhile)
            continue
    out: dict[str, Suspect] = {}
    for x, evidence in lines.items():
        if len(has.get(x, ())) == 1 and (jar := has[x][0]).name not in out:
            mod_id, name = next(iter(jar_mods(jar)), (jar.stem, jar.stem))
            name = next((m.name for m in mods if m.filename == jar.name), name)
            out[jar.name] = Suspect(name, IN_TRACE, evidence, mod_id=mod_id, filename=jar.name)
    return list(out.values())
