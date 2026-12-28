"""What went wrong, in plain words, with the fixes craft-conductor can do: when a server crashes or won't
start, the Dashboard says why and offers buttons (remove the mod to blame, add the one that's
missing, give it more memory, pick the right Java, use a free port...).

The causes that aren't a mod's fault are recognised by the messages Java and Minecraft print;
the mods to blame come from :mod:`diagnose`. Nothing is changed until a button is pressed.
"""

from __future__ import annotations

import io
import re
import time
import zipfile
from pathlib import Path

from . import pinghelper
from .diagnose import Suspect, diagnose, traced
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
CLIENT_ONLY = re.compile(
    r"invalid dist DEDICATED_SERVER|in environment type SERVER|"
    r"(?:NoClassDefFoundError|ClassNotFoundException|Attempted to load class)[^\n]*net[/.]minecraft[/.]client[/.]", re.I)
SAYS_CLIENT_ONLY = r"is an? client[- ]?(?:side[- ]?)?only mod\b|only (?:works|runs) on (?:the )?client(?:[- ]?side)?\s*(?:[.,;:!(]|$)"
# Where a new message begins: "[12:00:00] [main/ERROR]: ...", "[main/ERROR]: ..." or Java's own. What follows it
# belongs to it: an error's stack trace and its causes (TRACE). Anything else after a trace is a message of its own.
MESSAGE = re.compile(r"\[(?=[^\]\n]*(?:\d\d:\d\d:\d\d|/(?:INFO|WARN|ERROR|FATAL|DEBUG|TRACE)\b))|Exception in thread ")
FRAME = re.compile(r"\s+at ")
TRACE = re.compile(r"\s+at |\s*\.\.\. \d+ |\s*(?:Caused by|Suppressed): |\s*$")
HEADER = re.compile(r"(?:(?:\[[^\]\n]*\]|\([^)\n]*\)|:) *)*")  # ("[12:00:00] [main/WARN]: (somemod) ")
# Another error that came along with this one (Fabric: a second mod's, without that mod's name).
SUPPRESSED = re.compile(r"\n[ \t]+Suppressed: [^\n]*(?:\n[ \t]+[^\n]*)*")
# Whose message it is matters: a mod can print an error that it got over. Minecraft's and the loaders' own words that
# the start failed, while the mods were being loaded:
START_FAILED = re.compile(r"(?:^|\]: )Failed to start the minecraft server\s*(?:\n|$)|^Exception in thread \"main\" |"
                          r"Could not execute entrypoint stage '(?:main|server|preLaunch|init|server_init|pre_launch)' due to errors, provided by ")
MOD_FAILED = re.compile(r"(?:^\s*|\]: )Failed to create mod instance\. ModID: ")  # (NeoForge, Forge: each mod that failed...
MODS_FAILED = re.compile(r"Loading errors encountered|ModLoadingException|LoadingFailedException")  # ... and once at the end)
SERVER_FAILED = re.compile(r"(?:^|\]: )Encountered an unexpected exception\s*(?:\n|$)")  # (later on: the world, the server itself)
AN_ERROR = re.compile(r"(?:\[[^\]\n]*\] ?)*\[[^\]\n]*\b(?:ERROR|FATAL)\]|(?!\[)(?:[\w.$]+(?:Exception|Error)\b|[^\n]*\n(?:[^\n]*\n)*?\s+at )")
# Two mods that don't go together (Fabric names both), and its advice: what it says to install or replace isn't to blame.
CONFLICT = re.compile(r"Mod '[^'\n]+' \([\w.-]+\)[^\n]*? (?:is incompatible|breaks|conflicts) ", re.I)
A_MOD = re.compile(r"[Mm]od '([^'\n]+)' \(([\w.-]+)\)")
ADVICE = re.compile(r"^\W*(?:Install|Replace) ")
# What's printed on the way out.
CLOSING = re.compile(r"crash report|Stopping (?:the )?server|Saving (?:players|worlds|chunks)|(?:chunks|dimensions) are saved|"
                     r"Closing FML Loader|Clearing ModLoader", re.I)
# Mixin says this of every class a mod looked for and didn't need: servers that work fine print it too.
HARMLESS = re.compile(r"\bError loading class: ")
# The class Java refused, and which Java it was built for.
NEWER_CLASS = re.compile(r"([\w$/.-]+) has been compiled by a more recent version(?:[^\n]*?\(class file version (\d+))?")
DAMAGED = Exception  # (a mod's file that can't be read: each way of packing has an error of its own, lzma's for one, #655)
INNER_LIMIT = 100 << 20  # (a library inside a mod: read into memory)


def _line(text: str, pos: int) -> str:
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    return text[start:end if end != -1 else len(text)].strip()[:300]


def _messages(text: str) -> list[str]:
    """What was printed, message by message (MESSAGE), without the harmless ones."""
    out: list[list[str]] = []
    new, trace = True, False
    for line in text.split("\n"):
        if HARMLESS.search(line):
            new = True
            continue
        if new or MESSAGE.match(line) or (trace and not TRACE.match(line)):
            out.append([line])
            new = trace = False
        else:
            out[-1].append(line)
        trace = trace or bool(FRAME.match(line))
    return ["\n".join(x) for x in out]


def _ended_by(text: str) -> list[str]:
    """The messages that say why Minecraft ended. None of them when it went on after its last error."""
    said = _messages(text)
    own = [x for x in said if START_FAILED.search(x) or MOD_FAILED.search(x) or SERVER_FAILED.search(x)]
    if own:
        last = own[-1]
        if MOD_FAILED.search(last) or MODS_FAILED.search(last):
            return [x for x in own if MOD_FAILED.search(x) or x is last]
        return [last]
    errors = [i for i, x in enumerate(said) if AN_ERROR.match(x)]
    after = said[errors[-1] + 1:] if errors else []
    if not errors or (after and not CLOSING.search(after[0])):
        return []
    return [said[errors[-1]]]


def _named(message: str, server_dir, mods) -> list[Suspect]:
    """The mods that this message alone is about (no crash report)."""
    return diagnose(message.split("\n"), server_dir, mods).suspects or traced(message, server_dir, mods)


def _players_only(text: str, suspect: Suspect, ended: list[str], server_dir, mods) -> tuple[str, bool]:
    """The line that says ``suspect`` (the mod to blame) may be one only players run. Its error counts when it's the one
    that ended Minecraft (_ended_by): one that the mod got over, or that another mod caused, says nothing about it. It's
    never proof: a mod with blocks can have a fault that looks the same, so the person decides (#620). And whether
    that's what the mod says of itself, not what went wrong."""
    for x in ended:
        if m := CLIENT_ONLY.search(SUPPRESSED.sub("", x)):
            named = [s.filename or s.mod_id for s in _named(x, server_dir, mods)]
            if (suspect.filename or suspect.mod_id) in named:
                return _line(SUPPRESSED.sub("", x), m.start()), False
    # "Good Mod is a client-side only mod": its whole name, and nothing else that the sentence could be about.
    names = "|".join(re.escape(n) for n in (suspect.name, suspect.mod_id) if n)
    itself = re.compile(rf"(?:the )?(?:mod )?[\"'`]?(?:{names})[\"'`]?(?: \([\w.-]+\))?(?: v?\d[\w.+-]*)? (?:{SAYS_CLIENT_ONLY})", re.I)
    for line in text.split("\n"):
        if names and itself.match(line, HEADER.match(line).end()):
            return line.strip()[:300], True
    return "", False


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


def _has_class(z: zipfile.ZipFile, name: str, version: int | None, seen: dict[tuple[int, int], bool], depth: int = 0) -> bool:
    """Whether a mod's file has this class, built for that Java, in itself or in a library inside it. ``seen``: the libraries
    looked at already (many mods carry the same one)."""
    try:
        with z.open(name) as f:
            if version is None or int.from_bytes(f.read(8)[6:], "big") == version:
                return True
    except DAMAGED:  # (or it isn't in there)
        pass
    for x in z.infolist():
        if not x.filename.endswith(".jar") or x.file_size > INNER_LIMIT or depth == 5:
            continue
        key = (x.CRC, x.file_size)
        if key not in seen:
            seen[key] = False
            try:
                with zipfile.ZipFile(io.BytesIO(z.read(x))) as inner:
                    seen[key] = _has_class(inner, name, version, seen, depth + 1)
            except DAMAGED:
                pass
        if seen[key]:
            return True
    return False


def _needs_newer_java(over: list[str], server_dir, mods) -> Suspect | None:
    """The mod that was built for a newer Java: the only one whose file has the class that Java refused in what ended
    Minecraft (``over``). None when that's in no mod's file or in more than one's: then nobody is to blame for sure (#624)."""
    from .configs import jar_mods, jars
    refused = next(filter(None, map(NEWER_CLASS.search, over)), None)
    if refused is None or server_dir is None:
        return None
    name, version = refused.group(1).replace(".", "/") + ".class", int(refused.group(2)) if refused.group(2) else None
    have: list[Path] = []
    seen: dict[tuple[int, int], bool] = {}
    for jar in jars(server_dir):
        try:
            with zipfile.ZipFile(jar) as z:
                if _has_class(z, name, version, seen):
                    have.append(jar)
        except DAMAGED:
            continue
        if len(have) > 1:
            return None
    if not have:
        return None
    called = next((m.name for m in mods if m.filename == have[0].name), None) or next((n for _, n in jar_mods(have[0])), have[0].stem)
    return Suspect(called, "", "", filename=have[0].name)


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


def over_a_mod(lines: list[str], server_dir, mods, since: float, java_auto: bool = True) -> bool:
    """Whether a start surely failed over the mods that are there: one that's needed is missing, or what ended Minecraft
    names the one to blame, or the class for a newer Java that only one of them has (#624), or is the loader's word that
    they couldn't be loaded. Not when it's only a guess (#650)."""
    cause = (explain(lines, server_dir, mods, since=since, kind="start", java_auto=java_auto) or {}).get("cause")
    return cause == "missing" or cause in ("mod", "players-only") and any(
        MODS_FAILED.search(x) or NEWER_CLASS.search(x) or _named(x, server_dir, mods) for x in _ended_by("\n".join(lines)))


def over_which_mods(lines: list[str], server_dir, mods) -> set[str]:
    """The files of the mods that a start failed over, when it surely did over a mod (over_a_mod): every one that what
    ended Minecraft names, both of two that don't go together, and the ones that ask for a mod that's missing, never that
    one. One that's only in the error's stack trace counts when it's the only one there (#659)."""
    text = "\n".join(lines)
    ended = _ended_by(text)
    said = [x for x in "\n".join([*(_line(text, m.start()) for p in MISSING for m in p.finditer(text)), *ended]).split("\n")
            if not ADVICE.search(x)]
    said += [f"Remove mod '{name}' ({mod_id})" for x in said if CONFLICT.search(x) for name, mod_id in A_MOD.findall(x)]
    named = _named("\n".join(x for x in said if not FRAME.match(x)), server_dir, mods)
    if any(map(NEWER_CLASS.search, ended)) and (newer := _needs_newer_java(ended, server_dir, mods)):
        named.append(newer)
    if not named:
        traced = _named("\n".join(said), server_dir, mods)
        named = traced if len(traced) == 1 else []
    return {s.filename for s in named if s.filename}


def explain(lines: list[str], server_dir=None, mods=(), since: float = float("inf"), kind: str = "crash",
            java_auto: bool = True) -> dict | None:
    """What went wrong, with buttons; None when nothing is recognised. ``since``: as for diagnose. ``java_auto``:
    letting Craft Conductor pick the Java would change which one is used (no: it does already, and a mod is what needs a
    newer one, #624)."""
    text = "\n".join(lines)
    now = time.time()
    base = {"kind": kind, "time": now}
    java = None  # (an error about a newer Java that isn't what ended Minecraft)
    for pattern, cause, title, words, action in CAUSES:
        m = pattern.search(text)
        if m:
            if cause == "port" and server_dir is not None and foreign_address(read_properties(server_dir / "server.properties").get("server-ip", "")):
                return {**base, **NOT_OUR_ADDRESS, "evidence": _line(text, m.start())}
            if cause == "java" and not java_auto:
                messages, ended = _messages(text), _ended_by(text)
                said = [x for x in messages if pattern.search(x)]
                if not said:
                    continue
                over = [x for x in ended if pattern.search(x)]
                x = (over or said)[0]
                java = {**base, **_newer_java_problem(_needs_newer_java(over, server_dir, mods), mods),
                        "evidence": _line(x, pattern.search(x).start())}
                if over or not ended:
                    return java
                lines = "\n".join(x for x in messages if x not in said).split("\n")  # (a mod got over it: something else it was)
                text = "\n".join(lines)
                continue
            return {**base, "cause": cause, "title": title, "words": words, "evidence": _line(text, m.start()), "actions": [action]}
    missing = missing_mods(text)
    if missing:
        return {**base, **missing_problem(missing)}
    ended = _ended_by(text)
    # (a mod got over the newer Java's error, so others may have got over theirs: only what ended it counts, and its crash report)
    d = diagnose("\n".join(ended).split("\n") if java else lines, server_dir, mods, since=since)
    d.suspects += [s for x in ended for s in _named(x, server_dir, mods) if (s.filename or s.mod_id) not in
                   [y.filename or y.mod_id for y in d.suspects]]
    if d.suspects:
        # (one that's only in an error printed earlier comes after the ones that what ended it is about: it may have
        # stopped nothing, #620)
        about = [s.filename or s.mod_id for x in ended for s in _named(x, server_dir, mods)]
        if about:
            d.suspects.sort(key=lambda s: (s.filename or s.mod_id) not in about and s.evidence in text)
        by_file = {m.filename: m for m in mods}
        for s in d.suspects:
            if pinghelper.is_helper(s.filename):
                s.name = pinghelper.NAME
        first = d.suspects[0]
        helper = pinghelper.is_helper(first.filename)
        # (the helper is the server's own, never players')
        players, says = ("", False) if helper else _players_only(text, first, ended, server_dir, mods)
        if players and (first.filename in by_file or first.filename.endswith(".jar")):
            # Why, and what each button does (its note): the person decides, and has to know what about (#620).
            why = (f"{first.name} says that it's only for players' computers." if says else
                   f"It looks like {first.name} tried to use a part of Minecraft that only players' computers have, such as its "
                   "menus: a server has no screen. It may be a mod that only players need, or one with a fault: Craft Conductor "
                   "can't tell which.")
            out = {**base, "cause": "players-only", "title": f"{first.name} stopped the server",
                   "words": f"{why} Nothing has been changed, so you decide.", "evidence": players}
            of = {"filename": first.filename, "name": first.name}
            if first.filename in by_file:
                return {**out, "note": "Either way, blocks and items it added to the world go too (a backup is made first).",
                        "actions": [{"kind": "players-only", **of, "label": f"Move {first.name} to players' mods",
                                     "note": "Off the server from the next start, and still in your friends' download."},
                                    {"kind": "remove-mod", **of, "label": f"Remove {first.name}",
                                     "note": "Off the server from the next start, and out of your friends' download."}]}
            # (a file of your own, #189: nothing makes a backup then)
            return {**out, "note": "Either way, blocks and items it added to the world go too: make a backup first.",
                    "actions": [{"kind": "jar-to-players", **of, "label": f"Move {first.name} to players' mods",
                                 "note": "Off the server from the next start, and in your friends' download (Friends → players' mods)."},
                                {"kind": "disable-jar", **of, "label": f"Switch {first.name} off",
                                 "note": "Off the server from the next start. The file is kept: you can switch it on again on the Mods page."}]}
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
    return java
