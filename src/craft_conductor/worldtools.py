"""World tools: game rules with explanations, the world border, and pre-generating terrain with
the Chunky mod. All of it goes through the running server's own commands, so it works on every
loader and version that has them, and nothing is edited behind the server's back.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

# (id, kind, what it does). Newer Minecraft spells rule names in snake_case (keep_inventory);
# both spellings are tried, and a rule this server doesn't know by either is left out.
RULES = [
    ("keepInventory", "bool", "Keep your items and experience when you die."),
    ("doDaylightCycle", "bool", "Day turns to night. Off: the time of day stays where it is."),
    ("doWeatherCycle", "bool", "The weather changes. Off: it stays as it is."),
    ("doMobSpawning", "bool", "Mobs appear by themselves."),
    ("mobGriefing", "bool", "Creepers blow up blocks, endermen pick them up, and so on."),
    ("doFireTick", "bool", "Fire spreads and burns out."),
    ("doInsomnia", "bool", "Phantoms come for players who haven't slept."),
    ("naturalRegeneration", "bool", "Health comes back by itself when you've eaten."),
    ("playersSleepingPercentage", "int", "How many players (in %) must sleep to skip the night."),
    ("announceAdvancements", "bool", "Say in chat when someone gets an advancement."),
    ("showDeathMessages", "bool", "Say in chat when someone dies."),
    ("spawnRadius", "int", "How far from the spawn point new players appear (blocks)."),
]


def snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


# Minecraft 1.21.11 (snapshot 25w44a) moved game rules into a registry and renamed some of them for good;
# the others only changed spelling. The new name of each rule that was renamed.
RENAMED = {"doDaylightCycle": "advance_time", "doWeatherCycle": "advance_weather", "doMobSpawning": "spawn_mobs",
           "doInsomnia": "spawn_phantoms", "naturalRegeneration": "natural_health_regeneration",
           "announceAdvancements": "show_advancement_messages", "spawnRadius": "respawn_radius"}
# Rules that 1.21.11 and 26.x no longer have (doFireTick: there is a number, fire_spread_radius_around_player,
# but no on/off switch): not asked about there, so the server has nothing to log as an error.
GONE = {"doFireTick"}


def registry_names(minecraft: str | None) -> bool | None:
    """Whether this Minecraft version names its game rules the new way (1.21.11, and 26.1 on); None when
    that isn't known from the version (a snapshot, or no version)."""
    m = re.match(r"(\d+)\.(\d+)(?:\.(\d+))?$", minecraft or "")
    if not m:
        return None
    version = tuple(int(x or 0) for x in m.groups())
    return version >= (1, 21, 11)


RULE_NAME = re.compile(r"[A-Za-z_]{2,60}")
VALUE = re.compile(r"true|false|-?\d{1,9}")
_CURRENT = re.compile(r"(?:Gamerule|Game rule)\s+(\S+)\s+is currently set to:?\s*(\S+)", re.I)
_BORDER = re.compile(r"world border is currently\s+([\d.,]+)\s+block", re.I)
_CHUNKY = re.compile(r"\[Chunky\].*?(?:Task running|Task finished|Processed)[^\n]*?(\d[\d,]*)\s+chunks?\s*\(([\d.]+)%\)", re.I)
_CHUNKY_DONE = re.compile(r"\[Chunky\].*?(Task finished|Task cancelled|Task stopped)", re.I)


def _is(said: str, name: str) -> bool:
    return said.lower().removeprefix("minecraft:") == name.lower()


def _answer(name: str, refusals: bool = True):
    """Finds the answer about this rule: the Settings page asks about several at once, from two places."""
    def parse(lines: list[str]):
        for line in lines:
            if (m := _CURRENT.search(line)) and _is(m.group(1), name):
                return m.group(2).rstrip(".")
            if refusals and re.search(r"Incorrect argument|Unknown or incomplete command|Unknown game ?rule", line, re.I):
                return False  # this name isn't known to this version
        return None
    return parse


_looks = threading.Lock()


def read_rules(proc, minecraft: str | None = None) -> list[dict]:
    """_read_rules, one look at a time for each server: a refusal on the console doesn't say which question it's about,
    and two pages at the same moment took each other's for their own (#850)."""
    with _looks:
        look = getattr(proc, "rule_look", None) or threading.Lock()
        try:
            proc.rule_look = look
        except AttributeError:
            pass
    with look:
        return _read_rules(proc, minecraft)


def _read_rules(proc, minecraft: str | None) -> list[dict]:
    """The rules this server knows, with their values. Each command a server refuses is logged by the
    server as an error, so as few as possible are sent: the version says which names it uses; without
    it the first answer tells which spelling it uses; and what a server answered is remembered (on
    ``proc``, for as long as it runs), so later visits send only commands that work. A server that
    doesn't answer at all is asked only once."""
    new = registry_names(minecraft)
    known: dict = getattr(proc, "rule_names", None)
    if known is None:
        known = {}
        try:
            proc.rule_names = known
        except AttributeError:
            pass
    out: list[dict] = []
    style = {True: "snake", False: "camel", None: None}[new]  # "camel", "snake", or not known yet
    for camel, kind, words in RULES:
        if new and camel in GONE:
            continue
        if camel in known:
            names = [known[camel]] if known[camel] else []
        elif style == "camel":
            names = [camel]
        elif style == "snake":
            names = [snake(camel), RENAMED.get(camel)]
        else:
            names = [camel, snake(camel), RENAMED.get(camel)]
        refused = 0
        candidates = list(dict.fromkeys(n for n in names if n))
        for name in candidates:
            got = proc.ask(f"gamerule {name}", _answer(name), timeout=2)
            if got is None:
                return out  # not answering (busy, or still starting): don't make the page wait 2 s for every rule
            if got is not False:
                if style is None:
                    style = "camel" if name == camel else "snake"
                known[camel] = name
                out.append({"id": name, "kind": kind, "value": got, "words": words})
                break
            refused += 1
        else:
            if candidates and refused == len(candidates):
                known[camel] = None  # (this version has no such rule: not asked about again)
    return out


def set_rule(proc, rule: str, value: str) -> str:
    if not RULE_NAME.fullmatch(rule) or not VALUE.fullmatch(value):
        raise ValueError("a game rule is a name and true, false or a number")
    proc.send(f"gamerule {rule} {value}")
    proc.setting_rules = NOT_KNOWN  # (it may be one of SETTING_RULES: asked again at the next look)
    return f"game rule {rule} set to {value}"  # (words at its start: the page translates it with names in it, #549)


# ------------------------------------------------- settings that Minecraft made game rules (#725)
# Minecraft 1.21.9 (snapshot 25w35a) took these out of server.properties: the world has them, as game rules, and what
# the file says does nothing. Each with its name there, before 1.21.11 and since.
SETTING_RULES = {"allow-nether": ("allowEnteringNetherUsingPortals", "allow_entering_nether_using_portals"),
                 "pvp": ("pvp", "pvp"),
                 "spawn-monsters": ("spawnMonsters", "spawn_monsters"),
                 "enable-command-block": ("commandBlocksEnabled", "command_blocks_work")}
# Taken out of it in 1.21.2 (snapshot 24w33a), with nothing in their place (#740).
GONE_SETTINGS = ("spawn-animals", "spawn-npcs")
FIRST_RULES = "first-game-rules.json"  # (in the server's state folder: what was chosen when it was made)
_NOW_SET = re.compile(r"(?:Gamerule|Game rule)\s+(\S+)\s+is (?:now|already) set to:?\s*([\w-]+)", re.I)  # (already: 26.x; "[Name: ...]" too)
NOT_KNOWN = (None, {}, 0)  # (proc.setting_rules: when the game was asked, what it said, and proc.line_count just before)


def _since(minecraft: str | None, release: tuple[int, int, int], week: tuple[int, int]) -> bool:
    """Whether this Minecraft is that release or newer; of the weekly snapshots, that week's or newer."""
    text = minecraft or ""
    if m := re.match(r"(\d\d)w(\d\d)", text):
        return (int(m[1]), int(m[2])) >= week
    m = re.match(r"(\d+)\.(\d+)(?:\.(\d+))?(?![\d.])", text)
    return bool(m) and tuple(int(x or 0) for x in m.groups()) >= release


def setting_rules(minecraft: str | None) -> dict[str, str]:
    """The server.properties settings that are game rules in this version, each with the rule's name ({}: none are)."""
    if not _since(minecraft, (1, 21, 9), (25, 35)):
        return {}
    new = _since(minecraft, (1, 21, 11), (25, 44))
    return {key: names[new] for key, names in SETTING_RULES.items()}


def gone_settings(minecraft: str | None) -> list[str]:
    """The settings that do nothing any more in this version."""
    return list(GONE_SETTINGS) if _since(minecraft, (1, 21, 2), (24, 33)) else []


def read_settings(proc, minecraft: str | None, max_age: float = 30) -> dict[str, str]:
    """What the game uses for setting_rules(), by their names in server.properties; {} when it doesn't say, within about
    two seconds for all of them. Each question is a line on the console, so an answer is good for ``max_age`` seconds,
    however many pages are open (no answer: for five), or until the console says that somebody set one of them."""
    at, got, line = getattr(proc, "setting_rules", NOT_KNOWN)
    if at is not None and time.monotonic() - at < (max_age if got else min(max_age, 5)) and _still(proc, minecraft, got, line):
        return dict(got)
    got, deadline, line = {}, time.monotonic() + 2, proc.line_count
    for key, name in setting_rules(minecraft).items():
        # (this version has the rule, so a refusal on the console is about somebody else's question)
        value = proc.ask(f"gamerule {name}", _answer(name, refusals=False), timeout=max(0.1, deadline - time.monotonic()))
        if value not in ("true", "false"):
            got = {}  # (busy, or still starting: some known and some not would only puzzle)
            break
        got[key] = value
    proc.setting_rules = (time.monotonic(), got, line)
    return dict(got)


def _still(proc, minecraft: str | None, got: dict[str, str], line: int) -> bool:
    """Whether no rule was set to anything else than ``got`` since that line: on the console, in the game or by us."""
    lines = proc.since(line)
    if lines is None:
        return False  # (too long ago to know)
    said = {m[1].lower().removeprefix("minecraft:"): m[2].lower() for x in lines if (m := _NOW_SET.search(x))}
    return all(said.get(name.lower(), got.get(key)) == got.get(key) for key, name in setting_rules(minecraft).items())


def _confirmed(name: str):
    def parse(lines: list[str]):
        for line in lines:
            if (m := _NOW_SET.search(line)) and _is(m[1], name):
                return m[2].rstrip(".").lower()
        return None
    return parse


def change_settings(proc, minecraft: str | None, values: dict[str, str]) -> list[str]:
    """Set these settings as game rules; returns the ones that the game didn't confirm."""
    rules, missed = setting_rules(minecraft), []
    known = getattr(proc, "setting_rules", NOT_KNOWN)[1]
    for key, value in values.items():
        message = f"game rule {rules[key]} set to {value}"
        if proc.ask(f"gamerule {rules[key]} {value}", _confirmed(rules[key]), timeout=3) == value:
            if key in known:  # (all of them are known, or none)
                known[key] = value
            log.info("game rule: %s", message)
        else:
            missed.append(key)
            proc.setting_rules = NOT_KNOWN  # (what it is now isn't known: asked at the next look)
    return missed


def note_first(state_dir: Path, chosen: dict[str, str]) -> None:
    """A new server is about to be made: what was chosen for it (``chosen``, as in server.properties) of the settings
    that may be game rules in its version, for first_rules(). Only what isn't as usual: nothing is set that nobody chose."""
    from .serverprops import BY_KEY
    note = {k: chosen[k] for k in SETTING_RULES if chosen.get(k) in ("true", "false") and chosen[k] != BY_KEY[k].default}
    _write_first(state_dir, note)


def note_update(state_dir: Path, server_dir: Path, before: str | None, after: str) -> None:
    """An update is about to start this server on a Minecraft that has these settings as game rules, coming from one that
    read them in server.properties: note what was off, for first_rules(), as every rule is
    on in the world until it's set (#759). (Command blocks are off when the file doesn't say.)"""
    if not before or setting_rules(before) or not setting_rules(after):
        return
    from .properties import read_properties
    from .serverprops import BY_KEY
    props = read_properties(server_dir / "server.properties")
    _write_first(state_dir, {k: "false" for k in SETTING_RULES if props.get(k, BY_KEY[k].default).strip().lower() != "true"})


def _write_first(state_dir: Path, note: dict[str, str]) -> None:
    path = state_dir / FIRST_RULES
    if not note:
        path.unlink(missing_ok=True)
        return
    state_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(note), encoding="utf-8")


def _first_note(state_dir: Path) -> dict[str, str]:
    try:
        note = json.loads((state_dir / FIRST_RULES).read_text(encoding="utf-8"))
        return {k: v for k, v in note.items() if k in SETTING_RULES and v in ("true", "false")}
    except (OSError, ValueError, AttributeError):
        return {}


def first_waiting(state_dir: Path) -> bool:
    return (state_dir / FIRST_RULES).exists()


def first_rules(proc, manager, wait: float = 2) -> None:
    """A new server is up for the first time, or one on its new Minecraft: set what was chosen for it (note_first,
    note_update). Each goes from the note once the
    game confirmed it, or when somebody set that rule themselves meanwhile: at once, so that no later start sets it
    again. What's left waits for the next start."""
    state_dir = manager.config.state_dir
    note = _first_note(state_dir)
    if not note:
        return
    rules: dict[str, str] = {}

    def drop(key: str) -> None:  # (only ever taken off what's there now: the server may have been started again since)
        del note[key]
        _write_first(state_dir, {k: v for k, v in _first_note(state_dir).items() if k != key})

    def done(key: str) -> bool:  # (set in this run already: by somebody, or by us and only the answer came late)
        return any((m := _NOW_SET.search(x)) and _is(m[1], rules[key]) for x in proc.tail(500))
    judged = time.monotonic() + 20  # (an update's first start: its Minecraft is written down in a moment, or it's undone)
    while proc.running and not setting_rules(manager.lock.minecraft) and setting_rules(getattr(proc, "minecraft", None)) \
            and time.monotonic() < judged:
        time.sleep(0.1)
    for _ in range(10):
        minecraft = manager.lock.minecraft  # (written down only once the server passed its first start)
        rules = setting_rules(minecraft)
        for key in list(note):
            # (an older Minecraft: it reads them in server.properties. Not one that an update only just started)
            if minecraft and not rules and getattr(proc, "minecraft", minecraft) == minecraft:
                drop(key)
            elif rules and (done(key) or proc.running and not change_settings(proc, minecraft, {key: note[key]})):
                drop(key)
        until = time.monotonic() + wait
        while note and proc.running and (left := until - time.monotonic()) > 0:
            time.sleep(min(1, left))
            for key in [k for k in note if rules and done(k)]:
                drop(key)
        if not note or not proc.running:
            break
        wait = min(60, wait * 2)


def border_size(proc) -> float | None:
    def parse(lines):
        for line in lines:
            if m := _BORDER.search(line):
                return float(m.group(1).replace(",", ""))
        return None
    return proc.ask("worldborder get", parse, timeout=3)


def set_border(proc, diameter: int, x: int = 0, z: int = 0) -> str:
    if not 16 <= diameter <= 59_999_968:
        raise ValueError("the world border must be between 16 and 59,999,968 blocks wide")
    if not (abs(x) <= 29_999_984 and abs(z) <= 29_999_984):
        raise ValueError("the centre is outside the world")
    proc.send(f"worldborder center {x} {z}")
    proc.send(f"worldborder set {diameter}")
    return f"world border: {diameter} blocks wide around {x}, {z}"


def chunky_progress(lines: list[str]) -> dict | None:
    """The latest pre-generation progress Chunky printed, if any."""
    for line in reversed(lines):
        if _CHUNKY_DONE.search(line):
            return {"running": False, "percent": 100.0 if "finished" in line.lower() else None, "line": line.strip()}
        if m := _CHUNKY.search(line):
            return {"running": True, "percent": float(m.group(2)), "chunks": int(m.group(1).replace(",", "")), "line": line.strip()}
    return None


CHUNKY_ACTIONS = {"pause": "chunky pause", "continue": "chunky continue", "cancel": "chunky cancel"}


def chunky_start(proc, radius: int, x: int = 0, z: int = 0) -> str:
    if not 100 <= radius <= 50_000:
        raise ValueError("pick a radius between 100 and 50,000 blocks")
    proc.send(f"chunky center {x} {z}")
    proc.send(f"chunky radius {radius}")
    proc.send("chunky start")
    proc.send("chunky confirm")  # (Chunky asks when a task for the world already exists)
    return f"pre-generating {radius} blocks around {x}, {z}"
