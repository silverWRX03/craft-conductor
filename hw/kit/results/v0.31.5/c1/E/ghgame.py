"""Only on GitHub's computers: one instance of any tester's friend, started in the real Prism 12 with the real game (its demo, no account).
python ghgame.py <the friend's Prism folder> <part of the instance's name> <the java.exe for it> <a name for its files> [server=<latest.log>] [import=<.mrpack>] [list] [wait=<seconds>]
server=: waits until that server says that a player joined. list: the server is off, so the game's server list is shown in a picture. import=: Prism imports that file first.
The last line it prints is a JSON object with what was seen."""
import json, os, subprocess, sys
if os.environ.get("GITHUB_ACTIONS") != "true": raise SystemExit("only for GitHub's computers: it opens windows")
if "GAME_READY" not in os.environ:  # (pywin32 can only be loaded by a Python started after it was put there)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "PySide6-Essentials", "cryptography", "pywinauto", "pillow"], check=True)
    raise SystemExit(subprocess.run([sys.executable, *sys.argv], env={**os.environ, "GAME_READY": "1"}).returncode)
from pathlib import Path
FOLDER, PART, JAVA, NAME = Path(sys.argv[1]).resolve(), *sys.argv[2:5]; more = dict((x.split("=", 1) + [""])[:2] for x in sys.argv[5:])
os.environ["VISIBLE_DIR"], os.environ["VISIBLE_JAVA"] = str(FOLDER), JAVA; sys.argv = sys.argv[:1]; os.chdir(Path(__file__).parent)
from ghvisible import *  # noqa: E402
SEEN = {"name": NAME}


def bring_in():
    """Prism's own import of a pack: its question "New Instance" is answered with OK (demo() does it)."""
    here = lambda: {p.name for p in (FOLDER / "instances").iterdir() if (p / "instance.cfg").exists()}
    had = here(); start("--import", more["import"]); end = time.time() + 300; new = set()
    while time.time() < end and not (new and any((FOLDER / "instances" / next(iter(new))).rglob("*.jar"))): time.sleep(3); new = here() - had
    time.sleep(15); shot(f"game-{NAME}-imported"); SEEN["imported"] = sorted(new); i = FOLDER / "instances" / next(iter(new)); SEEN["the instance's name in Prism"] = re.search(r"(?m)^name=(.*)$", (i / "instance.cfg").read_text(encoding="utf-8"))[1]


def game():
    log = Path(more["server"]) if more.get("server") else None; joined = lambda: [x[-60:] for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if "joined the game" in x] if log else []
    n = len(joined()); g = go.Real(PART); SEEN["mods"] = sorted(p.name for p in (g.game / "mods").glob("*.jar")); SEEN["loading"] = g.lines("Loading Minecraft")[:1]
    if log or "list" in more: SEEN["goes to the server by itself"] = go_on(g)
    if log:
        end = time.time() + int(more.get("wait") or 180)
        while len(joined()) == n and time.time() < end: time.sleep(2)
        SEEN["joined"] = joined()[n:]; time.sleep(12)
    elif "list" in more: time.sleep(8); shot(f"game-{NAME}-refused"); game_click(.5, .619); time.sleep(8)
    else: time.sleep(15)
    shot(f"game-{NAME}"); SEEN["shader"] = g.lines("Using shaderpack|Shaders are disabled|Failed to (load|create).*(shader|pipeline)"); SEEN["said"] = [x[-160:] for x in g.lines("Disconnect|connect to server|Incompatible|Mod resolution|crash", 4)]
    SEEN["its list of mods"] = [x.strip() for x in g.text().splitlines() if re.match(r"\s+- [a-z]", x)]


c = FOLDER / "prismlauncher.cfg"; s = c.read_text(encoding="utf-8"); j = java()
if "IgnoreJavaWizard" not in s: c.write_text(s.rstrip("\n") + f"\nLanguage=en_US\nApplicationTheme=system\nIconTheme=pe_colored\nIgnoreJavaWizard=true\nJavaPath={j.as_posix()}\nAutomaticJavaDownload=false\nAutomaticJavaSwitch=false\nUserAskedAboutAutomaticJavaDownload=true\n", encoding="utf-8")
if "names" in more:  # (Prism's main window: the instances' names on the screen)
    start(); end = time.time() + 90
    while time.time() < end and not any(PART in str(x[1]) for x in dump(NAME)): time.sleep(5)
    shot(f"game-{NAME}-prism"); SEEN["on Prism's window"] = sorted({str(x[1]) for x in dump(NAME) if PART in str(x[1])}); go.close_all(); PART = "craft-conductor"
if "import" in more: part("import", bring_in); PART = (SEEN.get("imported") or ["?"])[0]
part(NAME, game)
for x in ("assets", "libraries", "meta", "cache"): shutil.rmtree(FOLDER / x, ignore_errors=True)  # (not among the job's files: they're Minecraft's own)
print(json.dumps(SEEN, ensure_ascii=False))
