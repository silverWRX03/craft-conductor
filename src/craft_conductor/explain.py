"""What went wrong, in plain words, with the fixes craft-conductor can do: when a server crashes or won't
start, the Dashboard says why and offers buttons (remove the mod to blame, add the one that's
missing, give it more memory, pick the right Java, use a free port...).

The causes that aren't a mod's fault are recognised by the messages Java and Minecraft print;
the mods to blame come from :mod:`diagnose`. Nothing is changed until a button is pressed.
"""

from __future__ import annotations

import re
import time
import zipfile

from . import pinghelper
from .diagnose import Suspect, diagnose
from .doctor import foreign_address
from .properties import read_properties

# (pattern, id, title, words, action) for problems that aren't one mod's fault
CAUSES = [
    (re.compile(r"You need to agree to the EULA|the Minecraft EULA has not been accepted", re.I), "eula", "The Minecraft EULA hasn't been accepted",
     "Minecraft won't start a server until its EULA (Mojang's terms) is accepted.", {"kind": "eula", "label": "Read and accept the EULA"}),
    (re.compile(r"OutOfMemoryError|Java heap space|GC overhead limit exceeded", re.I), "memory", "The server ran out of memory",
     "Minecraft used all the memory it was given and stopped. More mods, players and loaded chunks need more.",
     {"kind": "memory-up", "label": "Give it more memory"}),
    (re.compile(r"FAILED TO BIND TO PORT|Address already in use|BindException", re.I), "port", "Another program is using the server's port",
     "Only one program can use a port. Another server, or another copy of this one, may still be running.",
     {"kind": "port", "label": "Use a free port"}),
    (re.compile(r"UnsupportedClassVersionError|compiled by a more recent version of the Java Runtime|requires (?:at least )?Java \d+|"
                r"this Minecraft version needs Java \d+", re.I),
     "java", "The server needs a different Java", "The Minecraft version (or a mod) needs a newer Java than the one used.",
     {"kind": "java-auto", "label": "Let Craft Conductor pick the Java version"}),
    (re.compile(r"Failed to load level|Couldn't load (?:level|chunk)|Exception reading .*level\.dat|Chunk file at .* is in the wrong location|"
                r"Failed to read level\.dat|DataFixer.*failed|"
                r"Failed to load world data|World files may be corrupted", re.I), "world", "The world looks damaged",
     "Minecraft couldn't read part of the world. Restoring the last backup made before this is the safest fix.",
     {"kind": "backups", "label": "Open Backups"}),
]
# "FAILED TO BIND TO PORT" too, but no other program has the port: server-ip isn't an address of this computer (#625).
NOT_OUR_ADDRESS = {
    "cause": "server-ip", "title": "The server is set to an address this computer doesn't have",
    "words": "server-ip, in the server's settings, holds an address that isn't this computer's: a new router may have given it "
             "another one. Without an address there, the server uses every one this computer has.",
    "actions": [{"kind": "server-ip", "label": "Clear the address"}]}
# A mod that another mod needs is missing.
MISSING = [
    re.compile(r"requires [^\n]*?of (?:mod )?'([^']+)' \(([\w.-]+)\)[^\n]*?(?:missing|isn't installed|is not installed)", re.I),
    # Fabric Loader 0.19 names only the id: "requires version 13.0.8 or later of architectury, which is missing!" (#494)
    re.compile(r"requires [^\n]*?\bof ([\w.-]+), which is missing", re.I),
    re.compile(r"Mod ID: '([\w.-]+)', Requested by: '[\w.-]+', Expected range: '[^']*', Actual version: '\[MISSING\]'"),
]
MISSING_LINES = 12  # (of what Minecraft said, shown with them)
SKIP = {"minecraft", "java", "fabricloader", "fabric", "forge", "neoforge", "quilt_loader"}
# A mod that only runs on players' computers, on a server: it reached for the parts of Minecraft only
# players' computers have (its menus, its graphics), or said it's for players only.
SAYS_CLIENT_ONLY = r"\bclient[- ]?(?:side[- ]?)?only mod\b|only (?:works|runs) on (?:the )?client"
CLIENT_ONLY = re.compile(
    r"invalid dist DEDICATED_SERVER|in environment type SERVER|"
    r"(?:NoClassDefFoundError|ClassNotFoundException|Attempted to load class)[^\n]*net[/.]minecraft[/.]client[/.]|"
    + SAYS_CLIENT_ONLY, re.I)
# Where a new message begins: "[12:00:00] [main/ERROR]: ...", "[main/ERROR]: ..." or Java's own. What follows it
# belongs to it (an error's stack trace and its causes).
MESSAGE = re.compile(r"\[(?=[^\]\n]*(?:\d\d:\d\d:\d\d|/(?:INFO|WARN|ERROR|FATAL|DEBUG|TRACE)\b))|Exception in thread ")
# Mixin says this of every class a mod looked for and didn't need: servers that work fine print it too.
HARMLESS = re.compile(r"\bError loading class: ")
NEWER_CLASS = re.compile(r"([\w$/.-]+) has been compiled by a more recent version")  # (the class Java refused)


def _line(text: str, pos: int) -> str:
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    return text[start:end if end != -1 else len(text)].strip()[:300]


def _messages(text: str) -> list[str]:
    """What was printed, message by message (MESSAGE), without the harmless ones."""
    out: list[list[str]] = []
    new = True
    for line in text.split("\n"):
        if HARMLESS.search(line):
            new = True
        elif new or MESSAGE.match(line):
            out.append([line])
            new = False
        else:
            out[-1].append(line)
    return ["\n".join(x) for x in out]


def _players_only(text: str, suspect, server_dir, mods) -> str:
    """The line that says ``suspect`` (the mod to blame) only runs on players' computers: in the same message as what
    it's blamed for. "" when there's none: one that another mod caused, or that stopped nothing, says nothing about
    this one (#620)."""
    said = [(m, x) for x in _messages(text) if (m := CLIENT_ONLY.search(x))]
    for m, x in said:
        line = _line(x, m.start())
        if suspect.evidence in x or (re.search(SAYS_CLIENT_ONLY, line, re.I) and any(
                re.search(rf"(?<![\w./-]){re.escape(name)}(?![\w/-])", line, re.I) for name in (suspect.name, suspect.mod_id) if name)):
            return line
    if suspect.evidence not in text:  # (it's blamed by the crash report: the message that names it too)
        for m, x in said:
            if any(s.filename == suspect.filename for s in diagnose(x.split("\n"), server_dir, mods, since=float("inf")).suspects):
                return _line(x, m.start())
    return ""


def _newer_java_problem(blamed: Suspect | None, mods) -> dict:
    if blamed is None or not blamed.filename or pinghelper.is_helper(blamed.filename):
        return {"cause": "java", "title": "A mod needs a newer Java",
                "words": "Something on this server was built for a newer Java than the one this Minecraft uses, most likely a mod. "
                         "What Minecraft said may name it: remove it, or use another version of it.",
                "actions": []}
    return {"cause": "mod", "title": f"{blamed.name} needs a newer Java",
            "words": f"{blamed.name} was built for a newer Java than the one this Minecraft uses. Remove it (or switch it off), "
                     "or use another version of it.",
            "actions": [_without(blamed, any(x.filename == blamed.filename for x in mods))]}


def _needs_newer_java(text: str, pattern: re.Pattern, server_dir, mods) -> Suspect | None:
    """The mod that was built for a newer Java, from the messages that say one is needed (``pattern``): the one whose file
    has the class Java refused, else the one the same message is about."""
    from .configs import jar_mods, jars
    for x in filter(pattern.search, _messages(text)):
        m = NEWER_CLASS.search(x)
        name = m and m.group(1).replace(".", "/") + ".class"
        for jar in jars(server_dir) if name and server_dir is not None else []:
            try:
                with zipfile.ZipFile(jar) as z:
                    z.getinfo(name)
            except (OSError, KeyError, zipfile.BadZipFile):
                continue
            called = next((mod.name for mod in mods if mod.filename == jar.name), None) or next((n for _, n in jar_mods(jar)), jar.stem)
            return Suspect(called, "", _line(x, m.start()), filename=jar.name)
        if found := diagnose(x.split("\n"), server_dir, mods, since=float("inf")).suspects:
            return found[0]
    return None


def missing_mods(text: str) -> list[dict]:
    """The mods the loader says other mods need and aren't there: each once, in its order ({"id", "name", "line"})."""
    found = sorted(((m.start(), i, m) for i, p in enumerate(MISSING) for m in p.finditer(text)), key=lambda x: x[:2])
    out: dict[str, dict] = {}
    for start, _, m in found:
        name, mod_id = (m.group(1), m.group(2)) if m.re.groups == 2 else (m.group(1), m.group(1))
        if mod_id.lower() not in SKIP:
            out.setdefault(mod_id.lower(), {"id": mod_id, "name": name, "line": _line(text, start)})
    return list(out.values())


def missing_problem(mods: list[dict]) -> dict:
    """What the Dashboard says when ``mods`` (missing_mods) are missing, with one button that adds them all: the
    loader names every one, and with only the first added the server still didn't start (#582)."""
    lines = list(dict.fromkeys(m["line"] for m in mods))
    evidence = "\n".join(lines[:MISSING_LINES])
    if len(mods) == 1:
        name = mods[0]["name"]
        return {"cause": "missing", "title": f"A mod needs {name}, which isn't installed",
                "words": f"Add {name} (Craft Conductor looks for it on Modrinth), or remove the mod that needs it.",
                "evidence": evidence,
                "actions": [{"kind": "add-mod", "id": mods[0]["id"], "name": name, "label": f"Add {name}"}]}
    names, n = ", ".join(m["name"] for m in mods), len(mods)
    return {"cause": "missing", "title": f"Needed mods aren't installed: {names}",
            "words": "Add them (Craft Conductor looks for each one on Modrinth), or remove the mods that need them.",
            "evidence": evidence,
            "actions": [{"kind": "add-mod", "mods": mods, "name": names,
                         "label": f"Add {names}" if n <= 3 else f"Add all {n} mods"}]}


def left_running(started: float, stuck: bool = False) -> dict:
    """What the Dashboard says while a Minecraft from before still runs (leftover.py), with the one button that
    ends it; ``stuck``: it was told to stop and didn't."""
    base = {"kind": "left", "cause": "left-running", "time": started, "evidence": ""}
    if stuck:
        return {**base, "title": "Its Minecraft from before doesn't stop",
                "words": "It was told to save the world and stop, and it's still running. Give it a few more minutes, or end it "
                         "now: what was built and done since it last saved (every 5 minutes, as a rule) may be lost.",
                "actions": [{"kind": "end-left-now", "label": "End it anyway"}]}
    return {**base, "title": "Its Minecraft is still running from before",
            "words": "Craft Conductor was closed before it could stop this server, so its Minecraft went on by itself. Players can "
                     "still be on it, but Craft Conductor can't see or control it, and it can't be started, updated or backed "
                     "up until that one has stopped.",
            "actions": [{"kind": "end-left", "label": "Save the world and stop it"}]}


def _without(s: Suspect, managed: bool) -> dict:
    """The button that takes a mod to blame off the server."""
    return {"kind": "remove-mod" if managed else "disable-jar", "filename": s.filename, "name": s.name,
            "label": f"Remove {s.name}" if managed else f"Switch {s.name} off"}


def explain(lines: list[str], server_dir=None, mods=(), since: float | None = None, kind: str = "crash",
            java_auto: bool = True) -> dict | None:
    """What went wrong, with buttons; None when nothing is recognised. ``java_auto``: letting Craft Conductor pick the
    Java would change which one is used (no: it does already, and a mod is what needs a newer one, #624)."""
    text = "\n".join(lines)
    now = time.time()
    base = {"kind": kind, "time": now}
    for pattern, cause, title, words, action in CAUSES:
        m = pattern.search(text)
        if m:
            if cause == "port" and server_dir is not None and foreign_address(read_properties(server_dir / "server.properties").get("server-ip", "")):
                return {**base, **NOT_OUR_ADDRESS, "evidence": _line(text, m.start())}
            if cause == "java" and not java_auto:
                said = [_line(x, m.start()) for x in _messages(text) if (m := pattern.search(x))]
                if not said:
                    continue
                return {**base, **_newer_java_problem(_needs_newer_java(text, pattern, server_dir, mods), mods), "evidence": said[0]}
            return {**base, "cause": cause, "title": title, "words": words, "evidence": _line(text, m.start()), "actions": [action]}
    missing = missing_mods(text)
    if missing:
        return {**base, **missing_problem(missing)}
    d = diagnose(lines, server_dir, mods, since=since)
    if d.suspects:
        by_file = {m.filename: m for m in mods}
        for s in d.suspects:
            if pinghelper.is_helper(s.filename):
                s.name = pinghelper.NAME
        first = d.suspects[0]
        helper = pinghelper.is_helper(first.filename)
        players = "" if helper else _players_only(text, first, server_dir, mods)   # (the helper is the server's own, never players')
        if players and first.filename in by_file:  # (players get it instead: Move it to players' mods)
            if kind == "crash":  # (the server had started with it: it may be one with a fault, that the world needs)
                title = f"{first.name} stopped the server"
                words = (f"{first.name} reached for parts of Minecraft that only players' computers have. If only players need "
                         "it, move it to players' mods: it's off the server from the next start, and stays in your friends' "
                         "download. Blocks and items it added to the world would go too (a backup is made first).")
            else:
                title = f"{first.name} only runs on players' computers"
                words = (f"{first.name} reached for parts of Minecraft that only players' computers have, so the server "
                         "stopped. Moving it to players' mods takes it off the server and keeps it in your friends' "
                         "download (Craft Conductor couldn't tell before: its mod site doesn't say where it runs).")
            return {**base, "cause": "players-only", "title": title, "words": words, "evidence": players,
                    "actions": [{"kind": "players-only", "filename": first.filename, "name": first.name,
                                 "label": f"Move {first.name} to players' mods"},
                                {"kind": "remove-mod", "filename": first.filename, "name": first.name,
                                 "label": f"Remove {first.name}"}]}
        if players and first.filename and first.filename.endswith(".jar"):  # (a file of your own, #189)
            return {**base, "cause": "players-only", "title": f"{first.name} only runs on players' computers",
                    "words": f"{first.name} reached for parts of Minecraft that only players' computers have, so the server "
                             "stopped. An update of it won't change that. Moving it to players' mods takes it off the server "
                             "and puts it in your friends' download (Friends → players' mods, your own files).",
                    "evidence": players,
                    "actions": [{"kind": "jar-to-players", "filename": first.filename, "name": first.name,
                                 "label": f"Move {first.name} to players' mods"},
                                {"kind": "disable-jar", "filename": first.filename, "name": first.name,
                                 "label": f"Switch {first.name} off"}]}
        actions = []
        for s in d.suspects[:3]:
            if pinghelper.is_helper(s.filename):   # (Switch off and Move are refused for it: the ping setting puts it there)
                if not any(a["kind"] == "ping-off" for a in actions):
                    actions.append({"kind": "ping-off", "filename": s.filename, "name": s.name, "label": "Stop showing ping"})
                continue
            actions.append(_without(s, s.filename in by_file))
        names = ", ".join(s.name for s in d.suspects[:3])
        words = (f"{first.name} (Craft Conductor's own helper for players' ping): {first.reason}. Stop showing ping takes "
                 "it off the server at the next start." if helper else
                 f"{first.name}: {first.reason}. Removing it (or switching it off) usually gets the server going; "
                 "check for an update of it later.")
        return {**base, "cause": "mod", "title": f"{names} stopped the server" if len(d.suspects) == 1 else f"These mods look to blame: {names}",
                "words": words, "evidence": first.evidence[:300], "actions": [a for a in actions if a["filename"]]}
    return None
