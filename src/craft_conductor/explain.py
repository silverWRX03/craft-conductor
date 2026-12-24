"""What went wrong, in plain words, with the fixes craft-conductor can do: when a server crashes or won't
start, the Dashboard says why and offers buttons (remove the mod to blame, add the one that's
missing, give it more memory, pick the right Java, use a free port...).

The causes that aren't a mod's fault are recognised by the messages Java and Minecraft print;
the mods to blame come from :mod:`diagnose`. Nothing is changed until a button is pressed.
"""

from __future__ import annotations

import re
import time

from . import pinghelper
from .diagnose import diagnose

# (pattern, id, title, words, action) for problems that aren't one mod's fault
CAUSES = [
    (re.compile(r"You need to agree to the EULA", re.I), "eula", "The Minecraft EULA hasn't been accepted",
     "Minecraft won't start a server until its EULA (Mojang's terms) is accepted.", {"kind": "eula", "label": "Read and accept the EULA"}),
    (re.compile(r"OutOfMemoryError|Java heap space|GC overhead limit exceeded", re.I), "memory", "The server ran out of memory",
     "Minecraft used all the memory it was given and stopped. More mods, players and loaded chunks need more.",
     {"kind": "memory-up", "label": "Give it more memory"}),
    (re.compile(r"FAILED TO BIND TO PORT|Address already in use|BindException", re.I), "port", "Another program is using the server's port",
     "Only one program can use a port. Another server, or another copy of this one, may still be running.",
     {"kind": "port", "label": "Use a free port"}),
    (re.compile(r"UnsupportedClassVersionError|compiled by a more recent version of the Java Runtime|requires (?:at least )?Java \d+", re.I),
     "java", "The server needs a different Java", "The Minecraft version (or a mod) needs a newer Java than the one used.",
     {"kind": "java-auto", "label": "Let Craft Conductor pick the Java version"}),
    (re.compile(r"Failed to load level|Couldn't load (?:level|chunk)|Exception reading .*level\.dat|Chunk file at .* is in the wrong location|"
                r"Failed to read level\.dat|DataFixer.*failed|"
                r"Failed to load world data|World files may be corrupted", re.I), "world", "The world looks damaged",
     "Minecraft couldn't read part of the world. Restoring the last backup made before this is the safest fix.",
     {"kind": "backups", "label": "Open Backups"}),
]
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
CLIENT_ONLY = re.compile(
    r"invalid dist DEDICATED_SERVER|in environment type SERVER|"
    r"(?:NoClassDefFoundError|ClassNotFoundException|Attempted to load class)[^\n]*net[/.]minecraft[/.]client[/.]|"
    r"\bclient[- ]?(?:side[- ]?)?only mod\b|only (?:works|runs) on (?:the )?client", re.I)


def _line(text: str, pos: int) -> str:
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    return text[start:end if end != -1 else len(text)].strip()[:300]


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


def explain(lines: list[str], server_dir=None, mods=(), since: float | None = None, kind: str = "crash") -> dict | None:
    """What went wrong, with buttons; None when nothing is recognised."""
    text = "\n".join(lines)
    now = time.time()
    base = {"kind": kind, "time": now}
    for pattern, cause, title, words, action in CAUSES:
        m = pattern.search(text)
        if m:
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
        players = None if helper else CLIENT_ONLY.search(text)   # (the helper is the server's own, never players')
        if players and first.filename in by_file:  # (players get it instead: Move it to players' mods)
            return {**base, "cause": "players-only", "title": f"{first.name} only runs on players' computers",
                    "words": f"{first.name} reached for parts of Minecraft that only players' computers have, so the server "
                             "stopped. Moving it to players' mods takes it off the server and keeps it in your friends' "
                             "download (Craft Conductor couldn't tell before: its mod site doesn't say where it runs).",
                    "evidence": _line(text, players.start()),
                    "actions": [{"kind": "players-only", "filename": first.filename, "name": first.name,
                                 "label": f"Move {first.name} to players' mods"},
                                {"kind": "remove-mod", "filename": first.filename, "name": first.name,
                                 "label": f"Remove {first.name}"}]}
        if players and first.filename and first.filename.endswith(".jar"):  # (a file of your own, #189)
            return {**base, "cause": "players-only", "title": f"{first.name} only runs on players' computers",
                    "words": f"{first.name} reached for parts of Minecraft that only players' computers have, so the server "
                             "stopped. An update of it won't change that. Moving it to players' mods takes it off the server "
                             "and puts it in your friends' download (Friends → players' mods, your own files).",
                    "evidence": _line(text, players.start()),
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
            managed = s.filename in by_file
            actions.append({"kind": "remove-mod" if managed else "disable-jar", "filename": s.filename, "name": s.name,
                            "label": f"Remove {s.name}" if managed else f"Switch {s.name} off"})
        names = ", ".join(s.name for s in d.suspects[:3])
        words = (f"{first.name} (Craft Conductor's own helper for players' ping): {first.reason}. Stop showing ping takes "
                 "it off the server at the next start." if helper else
                 f"{first.name}: {first.reason}. Removing it (or switching it off) usually gets the server going; "
                 "check for an update of it later.")
        return {**base, "cause": "mod", "title": f"{names} stopped the server" if len(d.suspects) == 1 else f"These mods look to blame: {names}",
                "words": words, "evidence": first.evidence[:300], "actions": [a for a in actions if a["filename"]]}
    return None
