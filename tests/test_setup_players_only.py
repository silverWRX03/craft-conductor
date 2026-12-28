"""The setup page and a test start that failed over a mod: it names the mod that the Dashboard would, for the same reason, or
none (#654)."""

import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from craft_conductor.manager import UpgradeError
from craft_conductor.mods.base import ModFile

from test_manager import manager
from test_right_reason import REFUSES, SCREEN, fabric, forge, neoforge
from webui_sources import WEBUI

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
OTHER = "java.lang.IllegalStateException: config/it.json: unexpected end of file"
# Its name, its id, its page's address on the mod site: the short name comes first, as in the issue.
MODS = [("Create", "create", "create"), ("Create Deco", "createdeco", "create-deco"), ("机械 动力", "zhmod", "machine-power"),
        ("机械", "zh2", "machine"), ("Decorations (for Create)", "cdeco", "decorations-for-create"), ("[Let's Do] Vinery", "vinery", "lets-do-vinery"),
        ("Better Combat [NeoForge]", "bettercombat", "better-combat")]
NAMES = {mod_id: name for name, mod_id, _ in MODS}
LONGER = (0, 4, 13, 17, 25)  # (lines added to each error: by then its first words are too old for the message)
LOADERS = {"fabric": (fabric, SCREEN), "neoforge": (neoforge, REFUSES), "forge": (forge, REFUSES)}


class Ended:
    """A Minecraft that said ``lines`` and ended."""
    reports_since, proc, running = 0.0, None, False

    def __init__(self, lines):
        self.lines = lines

    def start(self):
        pass

    stop = lambda self, timeout: None  # noqa: E731
    wait_ready = lambda self, timeout: False  # noqa: E731
    ended_by_itself = lambda self: True  # noqa: E731
    tail = lambda self, n=30: self.lines[-n:]  # noqa: E731


@pytest.fixture
def starts(make_config, http):
    """What the message of a failed start is, and the Dashboard's reason, once Minecraft said that."""
    from craft_conductor.explain import explain
    m = manager(make_config([]), http, ["1.21.1"])
    m.mods_dir.mkdir(parents=True)
    for name, mod_id, slug in MODS:
        with zipfile.ZipFile(m.mods_dir / f"{mod_id}.jar", "w") as z:
            z.writestr("fabric.mod.json", json.dumps({"id": mod_id, "name": name}))
        m.lock.mods.append(ModFile(f"modrinth:{mod_id}", "modrinth", mod_id, name, "V", "1.0", f"{mod_id}.jar", ""))

    def start(said: str) -> tuple[str, dict]:
        lines = said.split("\n")
        m.new_process = lambda lock=None: Ended(lines)
        with pytest.raises(UpgradeError) as e:
            m.start_server()
        # (as setup says it: Manager._rollback, then Daemon.submit)
        return (f"Update failed and was rolled back (Minecraft 1.21.1): {e.value}\nThe details are in C:\\logs\\it.txt",
                explain(lines, m.server_dir, m.lock.mods, since=0.0, kind="start") or {})
    return start


def on_the_page(messages, pack=False, more=()):
    """What the setup page says of each: (the mod, whether it says so itself), or None."""
    mods = [{"name": name, "slug": slug, "project_id": mod_id, "path": f"mods/{mod_id}.jar", "source": "modrinth"} for name, mod_id, slug in MODS]
    given = {"picked": [] if pack else [[slug, {"name": name, "explicit": True}] for name, _, slug in MODS] + list(more), "pack": mods if pack else None, "messages": messages}
    r = subprocess.run(["node", str(Path(__file__).with_name("setup_players_only.cjs")), str(WEBUI)], input=json.dumps(given),
                       capture_output=True, text=True, encoding="utf-8", timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stderr
    return [x and tuple(x) for x in json.loads(r.stdout)]


def as_the_dashboard(problem):
    return (problem["actions"][0]["name"], "says that" in problem["words"]) if problem.get("cause") == "players-only" else None


def longer(said, lines):
    """With more of the errors' stack traces, as real ones have: less of what came before is among the last lines."""
    out = []
    for line in said.split("\n"):
        out.append(line)
        if line.startswith("\tat ") and lines:
            out += [f"\tat net.minecraft.Some.thing{n}(Some.java:{n})" for n in range(lines)]
    return "\n".join(out)


def got_over(mod, error=SCREEN):
    return f"[12:00:00] [main/ERROR]: Couldn't set up the recipe viewer, going on without it\n{error}\n\tat com.{mod}.Viewer.<init>(Viewer.java:9) ~[{mod}.jar:?]\n"


def each_failed(*failed):
    """NeoForge names each mod that failed in a message of its own, and lists them at the end."""
    return "\n".join([f"[12:00:03] [modloading-worker-0/ERROR] [ne.ne.fm.ja.FMLModContainer/LOADING]: Failed to create mod instance. ModID: {mod}, class com.{mod}.Main\n{error}\n\tat com.{mod}.Main.a(M.java:4)"
                      for mod, error in failed]
                     + ["[12:00:04] [main/ERROR] [minecraft/Main]: Failed to start the minecraft server\nnet.neoforged.fml.ModLoadingException: Loading errors encountered:"]
                     + [f"\t- {NAMES[mod]} ({mod}) has failed to load correctly\n\t  {error}" for mod, error in failed]
                     + ["\tat net.neoforged.fml.ModLoader.waitForFuture(ModLoader.java:253)", "[12:00:04] [main/INFO] [ne.ne.fm.lo.FMLLoader/]: Closing FML Loader 70573fa",
                        "net.neoforged.fml.startup.FatalStartupException: Couldn't find Minecraft server thread. Startup likely failed.\n\tat net.neoforged.fml.startup.Server.main(Server.java:23)"])


@pytest.mark.parametrize("pack", [False, True], ids=["picked", "a modpack's"])
@pytest.mark.parametrize("loader", LOADERS)
def test_it_names_the_mod_that_the_error_is_about(starts, loader, pack):
    """With "Create" on the list before "Create Deco", it named Create, and its buttons took that one off."""
    says, error = LOADERS[loader]
    told = [starts(longer(says(mod_id, error), n)) for _, mod_id, _ in MODS for n in (0, 5, 30)]
    names = [name for name, _, _ in MODS for _ in range(3)]
    assert [as_the_dashboard(p) for _, p in told] == [(x, False) for x in names]
    assert on_the_page([x for x, _ in told], pack) == [(x, False) for x in names]


def cases():
    """What a server can say, by a name for each."""
    out = {}
    for loader, (says, error) in LOADERS.items():
        for mod in ("create", "createdeco", "zhmod", "cdeco"):
            out[f"{loader}, {mod}, players' parts"] = says(mod, error)
            out[f"{loader}, {mod}, something else"] = says(mod, OTHER)
            for other in ("create", "createdeco", "zhmod"):
                out[f"{loader}, {mod} over something else after {other} got over players' parts"] = got_over(other, error) + says(mod, OTHER)
                out[f"{loader}, {mod} over players' parts after {other} got over them"] = got_over(other, error) + says(mod, error)
        out[f"{loader}, went on after it"] = got_over("createdeco", error) + "[12:00:05] [main/INFO]: Preparing spawn area: 12%"
    for a, b in (("create", "createdeco"), ("createdeco", "create"), ("cdeco", "create"), ("create", "cdeco"), ("zhmod", "createdeco"), ("vinery", "create"), ("create", "bettercombat")):
        out[f"{a} over players' parts and {b} over something else"] = each_failed((a, REFUSES), (b, OTHER))
        out[f"{b} over something else and {a} over players' parts"] = each_failed((b, OTHER), (a, REFUSES))
        out[f"{a} and {b} over players' parts"] = each_failed((a, REFUSES), (b, REFUSES))
        along = f"\tSuppressed: {SCREEN}\n\t\tat knot//com.x.Main.onInitialize(Main.java:4)\n\tCaused by: {SCREEN}\n\t\t... 7 more\n"
        out[f"{a}, and another's error along with it"] = fabric(a, OTHER, more=along)
    for loader in ("neoforge", "forge"):  # (a class on the way that another mod changed: #812, Controlify and Not Enough Crashes in the Actium modpack)
        for mod, other in (("create", "createdeco"), ("createdeco", "create")):
            changed = f"\tat TRANSFORMER/minecraft@26.2/net.minecraft.server.Main.main(Main.java:117) [minecraft-server-patched.jar:?] {{neoforge:mixin[APP:{other}.mixins.json:MixinMain from mod {other}]}}"
            for what, error in (("players' parts", REFUSES), ("something else", OTHER)):
                out[f"{loader}, {mod} over {what}, {other} changed Minecraft"] = LOADERS[loader][0](mod, error).rstrip("\n") + "\n" + changed
                out[f"{loader}, {mod} over {what} in the list, {other} changed Minecraft"] = each_failed((mod, error)).replace("\tat net.neoforged.fml.ModLoader.waitForFuture", f"{changed}\n\tat net.neoforged.fml.ModLoader.waitForFuture")
    for name, mod_id, _ in MODS:
        for said in ("{} is a client-side only mod, it does nothing here", "({}) {} only works on the client", "{} Extra is a client-side only mod", "More {} is a client only mod"):
            out[f"{name}: {said}"] = f"[12:00:00] [main/WARN]: {said.format(*[mod_id, name] if said.startswith('(') else [name])}\n" + fabric(mod_id, OTHER)
    return out


def test_it_says_what_the_dashboard_says(starts):
    """Whatever Minecraft said, and however much of it is among the last lines, which are all that the page gets."""
    told = {(name, n): starts(longer(said, n)) for name, said in cases().items() for n in LONGER}
    page = on_the_page([x for x, _ in told.values()])
    wrong = {k: (got, as_the_dashboard(p), message) for (k, (message, p)), got in zip(told.items(), page) if got != as_the_dashboard(p)}
    assert sum(as_the_dashboard(p) is not None for _, p in told.values()) > 100
    if wrong:
        k = next(iter(wrong))
        raise AssertionError(f"{len(wrong)} of {len(told)}: {[(x, *wrong[x][:2]) for x in wrong][:60]}\n{k}\n{wrong[k][2]}")


def test_another_mods_error_is_no_reason(starts):
    """The second mod got the first one's reason; and what an error says counts only for the mod that the start's message names."""
    text = each_failed(("create", REFUSES), ("cdeco", OTHER))
    said = "server did not finish starting. {} stopped the server:\n" + text
    assert on_the_page([said.format(x) for x in ("Create", "Decorations (for Create)", "Create Deco", "Something Else")]) == [("Create", False), None, None, None]
    assert on_the_page([f"server did not finish starting{x}:\n{text}" for x in ("", ". These mods look to blame: Create, Decorations (for Create)")]) == [None, None]


def test_a_log_line_isnt_taken_for_the_loaders_list(starts):
    """A mod's name can begin with a bracket too, but this one was printed by a mod, and the server went on after it."""
    for head in ("[12:00:00] [main/ERROR]: ", "[02Jan2026 12:00:00.123] [main/ERROR] [x/]: ", "[main/ERROR]: "):
        text = f"{head}[Let's Do] Vinery (vinery) has failed to load correctly\n{REFUSES}\n\tat com.vinery.Main.a(M.java:4)\n" + neoforge("vinery", OTHER)
        message, problem = starts(text)
        assert on_the_page([message]) == [as_the_dashboard(problem)] == [None], head


def test_two_mods_of_one_name(starts):
    """It could be either: none is named. While the page only knows a mod's short name (a setup opened again), that one counts."""
    message, _ = starts(fabric("createdeco", SCREEN))
    assert on_the_page([message], more=[["create-deco-fork", {"name": "Create Deco", "explicit": True}]]) == [None]
    assert on_the_page([message], more=[["create-deco", {"name": "create-deco", "explicit": True}]]) == [("create-deco", False)]
