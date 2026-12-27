"""What the server says on the page, besides the message a job ends with (job_messages.py): see test_i18n.py (#549).

- notices: what a server sends to the bell (and to Discord and phones): ``notifier.send(text)``,
  ``keep_notice(sid, text)`` and ``notice(sid, text)``;
- replies: the ``message`` of an action's answer, which the page shows in a note (``toast(r.message)``): web.py's
  answers, Tailscale's (tailscale.py) and the folder move's (hub.py);
- errors: the server's error messages: ``ApiError(status, text)``, and every other ``raise SomeError(text)``, Python's
  own errors (ValueError, OSError...) too. The page gets their words when a request or a job fails (web.py's and
  joinui.py's ``str(e)``, daemon.py's jobs), alone or inside another's ("couldn't add X: {e}"). NOT_SHOWN has the ones
  that never get there, and why;
- shown: what a part of the page is made of: why a server crashed, the lag finder's report, an update's test, the
  computer's warnings, what keeps a mod or a version back, setting up a friend's game (SHOWN, SHOWN_WORDS);
- phrases: what the server itself says in the page's language, the uninstaller's plan and report: ``phrase("...")``
  (uninstall.py's; SAID has the functions where every text is one). A phrase keeps its blanks' own names.

Each text has a blank, {v1}, {v2}..., for each value in it (job_messages.Reader reads them).
"""
import ast
import functools
import itertools
import re

from craft_conductor import config, diagnose, locations, schedule
from craft_conductor.http import HttpError
from job_messages import SRC, Reader, _numbered, _own_returns

FILES = tuple(sorted(p.relative_to(SRC).as_posix() for p in SRC.rglob("*.py")))
REPLY_FILES = ("web.py", "tailscale.py", "hub.py")
# What the scan can't read as texts, and why each needs no entry of its own: (file, code) -> why.
NOT_TEXTS = {
    ("tailscale.py", "message[:300]"): "Tailscale's own words (what its program printed)",
    ("tailscale.py", "text.splitlines()[-1][:300] if text else 'tailscale serve failed'"): "Tailscale's own words",
    ("web.py", "r['message']"): "Tailscale's own words (tailscale.serve's answer, above)",
    ("uninstall.py", "str(e)"): "an error's text: the errors' own scan has Craft Conductor's",
    ("uninstall.py", "between.join(('{%s}' % k for k in values))"): "only blanks",
    ("hub.py", "message"): "locations.py's recover (SHOWN)",
    ("web.py", "d.m.recovered['message']"): "manager.py's recovered text, scanned where it's written (its notice)",
}
# Names that hold another part's sentence, put on a line of its own in a notice (read as a blank): (file, name) -> what.
VALUES = {
    ("daemon.py", "summary"): "the lag finder's summary (lagfinder.py), as the Dashboard shows it",
    ("daemon.py", "why"): "the trial update's verdict or error (rehearsal.py), as the Updates page shows it",
}
# Texts that fill a notice's blank (the page translates a value with spaces in it): the reasons a server's whitelist
# was turned on, "...reached from the internet ({reason})": (file, function whose out.append(...) texts, or None for
# the texts given to the function named).
FILLS = (("reach.py", "why_reachable"), (None, "whitelist_when_reachable"))
# Texts an error is, or has in a blank ("couldn't look up {name}: {why}"): what a function returns, or a constant.
ERROR_PARTS = (("http.py", "friendly"), ("players.py", "MOJANG_BUSY"), ("manager.py", "INTERRUPTED"))
# Errors whose words never reach a page: a file, or (file, function) -> why.
NOT_SHOWN = {
    "cli.py": "a command's own errors: the terminal shows them",
    "service.py": "the service commands: the terminal shows them",
    "rcon.py": "the console command: the terminal shows them",
    "uninstall.py": "lines of the uninstaller's report: its phrases, below",
    "handdownload.py": "logged: the file is looked for again",
    "nbt.py": "logged, or said in other words (areas.py)",
    "private.py": "logged",
    "remotezip.py": "logged: the pack is downloaded whole instead",
    "stats.py": "a reading that can't be made is left out",
    "aes.py": "a mistake in the code",
    "webpush.py": "a key no browser makes",
    "guide.py": "a request no page makes",
    ("sides.py", "set_side"): "a request no page makes",
    ("http.py", "connect"): "said as an HttpError (its friendly text)",
    ("lockbox.py", "unlock"): "logged (snapshots.py)",
    ("snapshots.py", "_opened"): "logged",
    ("tunnel.py", "_read_varint"): "logged (uninstall.py asks whether a server answers)",
    ("tunnel.py", "_recv_exact"): "as _read_varint",
    ("tunnel.py", "ping"): "as _read_varint",
    ("web.py", "start"): "PortBusy: the control panel isn't there to show it",
}
WHY_A_MOD = list(dict.fromkeys(why + (" ({v})" if kind == "id2rev" else "") for _, kind, why in diagnose.RULES))
# What a value in an error's text can be, when it's one of a few English words: (file, code) -> the words.
CHOICES = {
    ("config.py", "' or '.join((_KIND_WORDS[k] for k in kinds))"):
        list(dict.fromkeys(" or ".join(config._KIND_WORDS[k] for k in kinds) for kinds in config._KINDS.values())),
    ("schedule.py", "name"): [name for name, _, _ in schedule.FIELDS],
    ("locations.py", "other"): list(locations.KINDS),
    ("locations.py", "kind"): list(locations.KINDS),
    ("snapshots.py", "before.get('minecraft') or '(not installed)'"): ["{v}", "(not installed)"],
    ("snapshots.py", "after.get('minecraft') or '(not installed)'"): ["{v}", "(not installed)"],
    ("schedule.py", "DAYS[int(m.group(3)) % 7]"): list(schedule.DAYS),
    # (a mod to blame, each with its reason: a mod's name can have a bracket or a colon in it, like the text around it)
    ("diagnose.py", "first.reason"): WHY_A_MOD,
    ("explain.py", "first.reason"): WHY_A_MOD,
    # (the sites that were asked, not "{v} and {v}": a mod can be called "Dungeons and Taverns")
    ("planner.py", "' and '.join(self.checked)"): ["{v}", "CurseForge and Modrinth", "Modrinth and CurseForge"],
    ("web.py", "' and '.join(checked)"): ["{v}", "CurseForge and Modrinth", "Modrinth and CurseForge"],
    ("trial.py", "b.reason"): ["{v}", "needs {v}: {v}"],  # (a mod's name can have a colon in it, like the text after it)
    ("preview.py", "why"): ["{v}", "nothing to install"],  # (planner.py's reasons, a line each: trial.py has the same)
    ("modcheck.py", "who"): ["{v}"],                      # (a mod's name, with its version)
    ("java.py", "why"): ["", " ({v})"],                   # (what's wrong with the Java picked in the settings: broken)
    ("java.py", "broken"): ["{v}"],
    ("web.py", "needs"): [""],  # (the rest of the chain, a part of the blank before it: planner.py's '{v}, which requires {v}')
}
# Functions given words for their error's text (``what="cloudflared"``): the words of each call.
GIVEN = ("check_signature", "ensure_space", "_download")
# The functions whose every text is shown on a page, as it is or in a part of it.
SHOWN = {
    "modcheck.py": ("check", "wanted"),                        # (why a mod loader won't start a server or a game)
    "java.py": ("_pick", "problem"),                           # (which Java a server runs on, and why one can't)
    "backup.py": ("_why",),                                    # (why a backup couldn't be put back)
    "cloud.py": ("why",),
    "locations.py": ("check_place", "choosable", "is_synced", "recover"),
    "manager.py": ("recover", "_recover_update", "_no_room_for_backup"),  # (what a start put right, a notice's blank)
    "preview.py": ("downloading_step",),                       # (a map preview's step)
    "singleplayer.py": ("changes",),
    "snapshots.py": ("changes",),                              # (what a roll back undoes)
    "selfupdate.py": ("install_method", "run_install"),
    "schedule.py": ("describe",),                              # (the restart or backup time set, in words)
    "perf.py": ("verdict",),
    "folders.py": ("places",),                                 # (Choose a folder's first list)
    "tunnel.py": ("check",),                                   # (whether playit.gg's address works)
    "explain.py": ("missing_problem", "explain", "left_running", "_newer_java_problem", "_without"),  # (what went wrong)
    "daemon.py": ("_why_it_crashed", "_setup_conflict"),
    "diagnose.py": ("summary",),
    "doctor.py": ("firewall_check", "run", "internet_check", "playit_internet_check"),  # (Check my setup)
    "health.py": ("check",),                                   # (the computer's warnings, on the server list)
    "lagfinder.py": ("report", "_place", "_dimensions", "run"),
    "rehearsal.py": ("verdict", "_manager", "_copy", "_watch", "run"),  # (an update tried on a copy)
    "trial.py": ("check", "_test", "_run"),                    # (Test these mods)
    "planner.py": ("explain", "loader_problem", "plan_for", "decide"),  # (what keeps a mod or a version back)
    "sides.py": ("trim",),
    "mods/base.py": ("not_checked",),
    "loaders/forge.py": ("missing_reason",),
    "web.py": ("mod_requirements", "doctor"),
    "hub.py": ("_attach", "_busy", "_backups_plan", "change_locations", "update_share"),
    "join.py": ("__init__", "leave_out", "run", "run_targets", "install_loader", "sync_mods"),  # (a friend's page: setting up their game)
    "joinui.py": ("setup", "check_extras"),
    "packfiles.py": ("_not_now", "sync", "add_to_zip", "_get_listed"),
    "packupdate.py": ("recover", "_replaced", "_settings_back", "_settings_said"),  # (an update of the pack that was undone or cut off)
    "launchers.py": ("detect", "fetch_mods", "install_prism", "install_modrinth", "install_curseforge"),
    "friendextras.py": ("changes_for", "apply_changes"),
    "upnp.py": ("shared_address",),                            # (the router's box)
}
ONE_WORD = {"places"}  # (of these functions, a text of one word is shown too: "Home", "Desktop")
# Fields whose text a page shows, in any file: self.problem = "...", status["error"] = "...", {"reason": "..."}.
FIELDS = {"error", "problem", "quick_error", "config_problem", "reason", "why_not", "note", "detail"}
SHOWN_AS = {"upnp.py": lambda x: x[0].upper() + x[1:] + "."}   # (a file whose texts the page makes a sentence of)
# Module constants whose texts are shown: (file, name) -> how (each as it is, and the lag finder's in a sentence too).
SHOWN_WORDS = {
    ("explain.py", "CAUSES"): lambda x: [x],
    ("explain.py", "NOT_OUR_ADDRESS"): lambda x: [x],
    ("lagfinder.py", "KINDS"): lambda x: [x, x[0].lower() + x[1:]],
    ("lagfinder.py", "TIPS"): lambda x: [x],
    ("doctor.py", "NETWORKS"): lambda x: [x],
    ("snapshots.py", "EMPTY"): lambda x: [x],
    ("push.py", "KINDS"): lambda x: [x],                       # (which notifications a phone gets)
    **{("makepack.py", x): lambda x: [x] for x in (            # (why a mod isn't in the pack that's made)
        "ONLY_CURSEFORGE", "ONLY_MODRINTH", "BY_HAND", "DATAPACK", "GONE", "CURSEFORGE_PAGE", "PING_HELPER")},
}
# Texts in those functions that no page shows by themselves: (file, text) -> why.
NOT_ON_A_PAGE = {
    **{("doctor.py", x): "a name" for x in ("craft-conductor", "Java", "Windows Firewall")},
    ("rehearsal.py", "craft-conductor update rehearsal"): "the test server's name in Minecraft's own server list",
    ("web.py", ", which requires {v}"): "a part of the reason (CHOICES' needs)",
    **{("locations.py", x): "a folder's name" for x in ("google drive", "my drive", "icloud drive", "mobile documents", "Google Drive")},
    ("planner.py", "{v} and {v}"): "the sites, a part of the sentence (CHOICES)",
    ("web.py", "{v} and {v}"): "the sites, a part of the sentence (CHOICES)",
    ("lagfinder.py", " ({v}% of each tick)"): "a part of the summary, read as one text with it",
    **{("web.py", x): "a part of the reason, read as one text with it" for x in (
        "Minecraft {v}", "this server type", "{v}'s datapack has no build", "{v} has no {v} build")},
    **{("joinui.py", x): "an answer to a request no page of ours makes" for x in ("missing header", "bad request", "not found")},
}
NOT_ON_A_PAGE.update({(file, "Minecraft {v} → {v}"): "names alone" for file in ("snapshots.py", "singleplayer.py")})
NOT_ON_A_PAGE["snapshots.py", "Minecraft (not installed) → (not installed)"] = "nothing changed"
# Calls in those functions whose texts no page shows.
NOT_ON_A_PAGE_CALLS = {"": ("log.", "re.", "proc.send"), "rehearsal.py": ("self.say",)}  # (say: the rehearsal's log lines)
# The functions whose every text is a phrase (None: the whole file), and what's in them that isn't: a function's name or
# a text's code -> why.
SAID = {"uninstall.py": None, "web.py": ("_uninstall_run", "_stop_servers_for_uninstall")}
NOT_SAID = {
    "_windows_delete_later": "a command",
    "'pipx uninstall craft-conductor'": "a command",
    "'python -m pip uninstall craft-conductor'": "a command",
    "f'  Stopping the server in {root}...'": "the command's own line, in the terminal",
}
RECORDED = ("daemon.py", "outcome.get('message') or 'Craft Conductor was updated.'")  # (an update's result: rollback.record_result's)


class Texts:
    def __init__(self):
        self.notices: dict[str, str] = {}  # text -> where (file:line)
        self.replies: dict[str, str] = {}
        self.errors: dict[str, str] = {}
        self.shown: dict[str, str] = {}
        self.phrases: dict[str, str] = {}
        self.unsaid: list[str] = []        # a text in one of SAID's functions that isn't a phrase (file:line code)
        self.unread: list[str] = []        # a notice or reply that isn't a text the scan can read (file:line code)


class ErrorReader(Reader):
    """Reads an error's text with the English words in it that depend on something (``{'has' if one else 'have'}``, a
    name set to one of a few texts, CHOICES, GIVEN): each way it can read, a text of its own to translate."""

    def __init__(self, code):
        super().__init__(())
        self.code, self.given = code, {}

    def calls(self, fn):
        """The text each call to ``fn`` gives its parameters: [{name: text}, ...]."""
        args = [a.arg for a in fn.args.args]
        usual = {a: d for a, d in zip(args[len(args) - len(fn.args.defaults):], fn.args.defaults)}
        got = [usual] if len(usual) and fn.name == "check_signature" else []  # (called by another name too: check(path))
        for file, tree in self.code.trees.items():
            for n in ast.walk(tree):
                if (isinstance(n, ast.Call) and (getattr(n.func, "attr", "") or getattr(n.func, "id", "")) == fn.name
                        and any(g is fn for _, g in self.target(file, self.code.enclosing(n), n.func))):
                    got.append({**usual, **dict(zip(args, n.args)), **{k.arg: k.value for k in n.keywords}})
        return [{a: v.value if isinstance(v, ast.Constant) else _joined(v) for a, v in x.items()
                 if isinstance(v, (ast.Constant, ast.JoinedStr))} for x in got]

    def constant(self, file, node):
        """What a module's constant is set to (OLD_INVITE, world.OPEN_IN_MINECRAFT)."""
        name = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""
        where = f"{ast.unparse(node.value)}.py" if isinstance(node, ast.Attribute) else file
        for n in self.code.trees[where].body if where in self.code.trees else []:
            if any(isinstance(t, ast.Name) and t.id == name for t in getattr(n, "targets", [getattr(n, "target", None)])):
                return n.value
        return None

    def ways(self, file, fn, part):
        """The texts one part of an f-string can be."""
        if isinstance(part, ast.Constant):
            return [str(part.value)]
        x = part.value
        if any(f == file for f, _ in CHOICES) and (file, ast.unparse(x)) in CHOICES:
            return CHOICES[file, ast.unparse(x)]
        if part.conversion != -1:
            return ["{v}"]
        got = None
        if isinstance(x, ast.IfExp):
            got = [t for v in _sides(x) for t in self.texts(file, fn, v, True) or ["{v}"]]
        elif isinstance(x, ast.Name) and isinstance(fn, ast.FunctionDef) and (file, x.id) not in self.values:
            sets = self.assigned(fn, x.id)
            if sets and all(isinstance(v, (ast.Constant, ast.JoinedStr, ast.IfExp)) for v in sets):
                got = [t for each in sets for v in _sides(each) for t in self.texts(file, fn, v, True) or ["{v}"]]
                got = got if any(" " in t for t in got) else None  # (one word: a file's name, a state)
        return list(dict.fromkeys(got)) if got else ["{v}"]

    def texts(self, file, fn, node, part=False):
        if any(f == file for f, _ in CHOICES) and (file, ast.unparse(node)) in CHOICES:
            return CHOICES[file, ast.unparse(node)]
        if isinstance(node, ast.JoinedStr):
            ways = [{}]
            if isinstance(fn, ast.FunctionDef) and fn.name in GIVEN:
                used = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
                ways = [dict(x) for x in dict.fromkeys(tuple((a, v) for a, v in c.items() if a in used) for c in self.calls(fn))]
            out = []
            for given in ways or [{}]:
                parts = [[given[x.value.id]] if isinstance(x, ast.FormattedValue) and isinstance(x.value, ast.Name) and x.value.id in given
                         else self.ways(file, fn, x) for x in node.values]
                out += ["".join(p) for p in itertools.product(*parts)]
            return list(dict.fromkeys(out))
        if not part and isinstance(node, (ast.Name, ast.Attribute)) and not (isinstance(fn, ast.FunctionDef) and isinstance(node, ast.Name)
                                                                and self.assigned(fn, node.id)):
            value = self.constant(file, node)
            if value is not None:
                return self.texts(file, None, value, part)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and len(node.args) == 2
                and isinstance(d := self.constant(file, node.func.value), ast.Dict)):  # (ERRORS.get(code, "..."))
            return [t for v in [*d.values, node.args[1]] for t in self.texts(file, fn, v, part) or []]
        if fn is None and isinstance(node, ast.Name):
            return ["{v}"] if part else None
        if (part and isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "join"
                and isinstance(node.func.value, ast.Constant) and re.match(r"\n\w", node.func.value.value)):
            return ["{v}" + node.func.value.value + "{v}"]  # ("stop these first: " + "\nalso: ".join(...): lines that start with words)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "replace" and _is_text(node.func.value):
            return self.texts(file, fn, node.func.value, part)  # (f"{x} has no {y} build".replace("  ", " "))
        return super().texts(file, fn, node, part)

    def raised(self, file, fn, exc):
        """The texts ``raise exc`` raises: SomeError(text), or a function that answers with one (held_elsewhere(...))."""
        name = getattr(exc.func, "attr", "") or getattr(exc.func, "id", "")
        if name == "HttpError":  # (a page shows its friendly text: the reason itself only when that's what it is)
            why = exc.args[2] if len(exc.args) > 2 else None
            why = why.value if isinstance(why, ast.Constant) else None
            return [why] if why and HttpError("https://example.com", None, why).friendly == why else []
        made = self.target(file, fn, exc.func) if name.lstrip("_")[:1].islower() else []
        if made:
            return [t for f, g in made for v in _own_returns(g) if isinstance(v, ast.Call) and v.args
                    for t in self.texts(f, g, v.args[0]) or []]
        return self.texts(file, fn, exc.args[0]) or [] if exc.args else []


def _sides(node):
    """What ``a if x else b`` can be, each side by itself: one the scan can't read is a value, the other still a text."""
    return [*_sides(node.body), *_sides(node.orelse)] if isinstance(node, ast.IfExp) else [node]


def _joined(node) -> str:
    return "".join(str(x.value) if isinstance(x, ast.Constant) else "{v}" for x in node.values)


def _parameter(scope, node) -> bool:
    """``node`` is a parameter of the function it's in (its callers give the text: they're scanned themselves)."""
    if not isinstance(node, ast.Name) or scope is None:
        return False
    a = scope.args
    return node.id in [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs]


@functools.cache  # (one scan for every test that asks: read it, don't change it)
def server_texts() -> Texts:
    reader = Reader(FILES)
    reader.values |= set(VALUES)
    code, out = reader.code, Texts()
    code.imported = functools.cache(code.imported)  # (asked for the same names over and over, a whole file read each time)
    errors = ErrorReader(code)
    errors.values |= {("web.py", "said"), ("manager.py", "title"), ("manager.py", "no_room")}  # (mods' names; texts of their own)

    def error(file, scope, texts, where):
        for text in texts or []:
            if text.strip() and text.strip() != "{v}" and not text.endswith(": "):  # (f"...: {why}" if why else "...")
                out.errors.setdefault(_numbered(text), where)

    def keep(into, file, scope, node, where, unread=True):
        if (file, ast.unparse(node)) in NOT_TEXTS:
            return
        if (file, ast.unparse(node)) == RECORDED:  # (each message an update's result is recorded with)
            got = ["Craft Conductor was updated."]
            for f, tree in code.trees.items():
                for n in ast.walk(tree):
                    called = isinstance(n, ast.Call) and (n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", ""))
                    at = {"record_result": 4, "record_failure": 3}.get(called)  # (where the message is)
                    if at and len(n.args) > at:
                        got += reader.texts(f, code.enclosing(n), n.args[at]) or []
            for text in got:
                into.setdefault(_numbered(text), where)
            return
        got = reader.texts(file, scope, node)
        if got is None:
            if unread:
                out.unread.append(f"{where} {ast.unparse(node)[:100]}")
            return
        for text in got:
            if text.strip() and text.strip() != "{v}":
                into.setdefault(_numbered(text), where)

    for file, tree in code.trees.items():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            f, where = node.func, f"{file}:{node.lineno}"
            scope = code.enclosing(node)
            name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
            text = None
            if name == "send" and isinstance(f, ast.Attribute) and "notifier" in ast.unparse(f.value) and node.args:
                text = node.args[0]
            elif name in ("keep_notice", "notice") and isinstance(f, ast.Attribute) and len(node.args) == 2:
                text = node.args[1]
            if text is not None:
                lam = next((p for p in [code.parents.get(node)] if isinstance(p, ast.Lambda)), None)
                if _parameter(scope, text) or lam is not None and text.id in [a.arg for a in lam.args.args]:
                    continue
                keep(out.notices, file, scope, text, where)
            if name == "ApiError" and len(node.args) >= 2:
                for arg in node.args[1].values if isinstance(node.args[1], ast.BoolOp) else [node.args[1]]:
                    error(file, scope, errors.texts(file, scope, arg), where)  # (str(e) or "check the map settings")
            if name == "Result" and len(node.args) >= 2 and ast.unparse(node.args[0]) == "False":  # (an update that wasn't made)
                error(file, scope, errors.texts(file, scope, node.args[1]), where)
        for node in ast.walk(tree) if file not in NOT_SHOWN else []:
            if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and ast.unparse(node.exc.func) != "ApiError":
                scope = code.enclosing(node)
                if (file, getattr(scope, "name", "")) not in NOT_SHOWN:
                    error(file, scope, errors.raised(file, scope, node.exc), f"{file}:{node.lineno}")
        if file in REPLY_FILES:
            for node in ast.walk(tree):
                if not isinstance(node, ast.Dict):
                    continue
                for k, v in zip(node.keys, node.values):
                    if isinstance(k, ast.Constant) and k.value == "message":
                        scope = code.enclosing(node)
                        if file == "hub.py" and not _in(code, node, "_move"):
                            continue  # (hub.py's other dicts with a message are notices and jobs, scanned as such)
                        keep(out.replies, file, scope, v, f"{file}:{node.lineno}")
            for node in ast.walk(tree):  # message = {"playit": "...", ...}[way]: each of them
                if (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "message" for t in node.targets)
                        and isinstance(node.value, ast.Subscript) and isinstance(node.value.value, ast.Dict)):
                    for v in node.value.value.values:
                        keep(out.replies, file, code.enclosing(node), v, f"{file}:{node.lineno}")
    def shown(file, scope, node, words=r"\w \S|\S \w|^[A-Z][a-z]+\.$"):
        for text in errors.texts(file, scope, node) or []:
            if re.search(words, text) and re.search(r"[A-Za-z]{3}", text.replace("{v}", "")) and (file, text) not in NOT_ON_A_PAGE:
                out.shown.setdefault(_numbered(SHOWN_AS.get(file, str)(text.strip())), f"{file}:{node.lineno}")

    for file, names in SHOWN.items():
        left = set(names)
        for fn in ast.walk(code.trees[file]):  # (each one of that name: two classes can have a "run")
            if isinstance(fn, ast.FunctionDef) and fn.name in names:
                left.discard(fn.name)
                for node in _texts_in(fn, file):
                    shown(file, code.enclosing(node), node, *(["^[A-Z]"] if fn.name in ONE_WORD else []))
                for node in ast.walk(fn):  # (Check my setup's lines: a title can be one word, "Accounts")
                    if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "Check":
                        shown(file, fn, node.args[1], ".")
        assert not left, (file, left)  # (renamed: rename it in SHOWN)
    for file, tree in code.trees.items():
        for node in ast.walk(tree) if file not in NOT_SHOWN else []:
            for name, value in _fields(node):
                if name in FIELDS and (file, getattr(code.enclosing(node), "name", "")) not in NOT_SHOWN:
                    for text in _texts_in(value, file):
                        shown(file, code.enclosing(node), text)
    for (file, name), ways in SHOWN_WORDS.items():
        for node in _texts_in(errors.constant(file, ast.Name(name)), file):
            for text in ways(node.value):
                shown(file, None, ast.copy_location(ast.Constant(text), node), r"\w \S|\S \w|^\(")
    for file, fn in FILLS:
        for f, tree in code.trees.items():
            for node in ast.walk(tree):
                if file is None and isinstance(node, ast.Call) and node.args and (
                        (node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")) == fn):
                    keep(out.notices, f, code.enclosing(node), node.args[0], f"{f}:{node.lineno}")
                if (f == file and isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "append" and node.args and getattr(code.enclosing(node), "name", "") == fn):
                    keep(out.notices, f, code.enclosing(node), node.args[0], f"{f}:{node.lineno}")
    for file, name in ERROR_PARTS:
        fn = code.methods.get((file, name))
        error(file, None, reader.returns(file, fn) if fn else errors.texts(file, None, ast.Name(name)), file)
    for file, tree in code.trees.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _is_phrase(node):
                for text in _sides(node.args[0]):
                    if isinstance(text, ast.Constant):
                        out.phrases.setdefault(text.value, f"{file}:{node.lineno}")
                    elif (file, ast.unparse(text)) not in NOT_TEXTS:
                        out.unread.append(f"{file}:{node.lineno} {ast.unparse(node)[:100]}")
    for file, names in SAID.items():
        for fn in ast.walk(code.trees[file]):
            if isinstance(fn, ast.FunctionDef) and (names is None or fn.name in names) and fn.name not in NOT_SAID:
                out.unsaid += [f"{file}:{node.lineno} {ast.unparse(node)}" for node in _unsaid(fn)
                               if ast.unparse(node) not in NOT_SAID]
    return out


def _fields(node):
    """What ``node`` puts in fields: (the field's name, the value) of x["error"] = ..., self.error = ... or a dict."""
    if isinstance(node, ast.Assign):
        for t in node.targets:
            if isinstance(t, ast.Attribute):
                yield t.attr, node.value
            elif isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant):
                yield t.slice.value, node.value
    elif isinstance(node, ast.Dict):
        yield from ((k.value, v) for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant))


def _is_phrase(call) -> bool:
    return (getattr(call.func, "id", "") or getattr(call.func, "attr", "")) == "phrase"


def _unsaid(node):
    """The texts written in ``node`` (words with a space between them) that aren't a phrase's: not a docstring, a log
    line, what something is compared with, nor the words of an error only a mistake in the code raises (ValueError)."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.Expr) and isinstance(child.value, ast.Constant) or isinstance(child, (ast.Compare, ast.FunctionDef)):
            continue
        if isinstance(child, ast.Call) and (_is_phrase(child) or ast.unparse(child.func).startswith(("log.", "re.", "ValueError"))):
            continue
        if isinstance(child, ast.JoinedStr) or isinstance(child, ast.Constant) and isinstance(child.value, str):
            if re.search(r"[A-Za-z]{2} \S|\S [A-Za-z]{2}", _joined(child) if isinstance(child, ast.JoinedStr) else child.value):
                yield child
            continue
        yield from _unsaid(child)


def _texts_in(node, file):
    """The whole texts written in ``node``: not those in an error raised, a log line, a pattern, a docstring, a
    command for Minecraft or what something is compared with. A separator with words in it (", which requires ".join)
    is a text between two values."""
    if isinstance(node, ast.Raise) or isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
        return
    if isinstance(node, ast.Compare):
        return
    if isinstance(node, ast.Call):
        if ast.unparse(node.func).startswith(NOT_ON_A_PAGE_CALLS[""] + NOT_ON_A_PAGE_CALLS.get(file, ())):
            return
        if isinstance(node.func, ast.Attribute) and node.func.attr == "join" and isinstance(node.func.value, ast.Constant):
            yield ast.copy_location(ast.Constant("{v}" + node.func.value.value + "{v}"), node)
            for arg in node.args:
                yield from _texts_in(arg, file)
            return
    if _is_text(node):
        yield node
        for part in ast.walk(node):  # (a value in it that's put together from texts: its own)
            if isinstance(part, ast.FormattedValue) and isinstance(part.value, ast.Call):
                yield from _texts_in(part.value, file)
        return
    for child in ast.iter_child_nodes(node):
        yield from _texts_in(child, file)


def _is_text(node) -> bool:
    if isinstance(node, ast.BinOp):
        return isinstance(node.op, ast.Add) and (_is_text(node.left) or _is_text(node.right))
    if isinstance(node, ast.IfExp):
        return _is_text(node.body) and _is_text(node.orelse)
    return isinstance(node, ast.JoinedStr) or isinstance(node, ast.Constant) and isinstance(node.value, str)


def _in(code, node, attr) -> bool:
    """``node`` is set as self.<attr> (self._move = {...})."""
    p = code.parents.get(node)
    return isinstance(p, ast.Assign) and any(isinstance(t, ast.Attribute) and t.attr == attr for t in p.targets)


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    t = server_texts()
    for kind in ("notices", "replies", "shown"):
        print(f"--- {kind}:")
        for text, where in sorted(getattr(t, kind).items(), key=lambda x: x[1]):
            print(f"{where:18} {text!r}")
    print(f"--- errors: {len(t.errors)}")
    print("--- unread:")
    for u in t.unread:
        print(u)
