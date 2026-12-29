"""1226 on a clean Windows computer (GitHub's): python friend1226.py <exe>. The standalone program as a friend uses it: from an invite, with the browser it starts itself
and the real Prism Launcher (no Microsoft account here, so Prism opens but the game doesn't start); then I'm done with both still open; the same with the Minecraft Launcher;
then a folder and a text file opened from the control panel, and Quit."""
import glob, shutil, tempfile, zipfile
from hwlib import *
EXE = os.path.abspath(sys.argv[1]); NAME = "craft-conductor-windows-x64.exe"; B = os.environ.get("RUNNER_TEMP", "C:\\t") + "\\cc-1226"; os.makedirs(B, exist_ok=True)
PS = lambda c: subprocess.run(["powershell", "-NoProfile", "-Command", c], capture_output=True, text=True).stdout.strip()
def programs(name): return [int(x) for x in PS(f"Get-CimInstance Win32_Process -Filter \"Name='{name}'\" | ForEach-Object {{ $_.ProcessId }}").split()]
titles = lambda: PS("Get-Process | Where-Object { $_.MainWindowTitle } | ForEach-Object { $_.ProcessName + ': ' + $_.MainWindowTitle }").split("\n")
mei = lambda: set(glob.glob(tempfile.gettempdir() + "\\_MEI*"))
def close_browsers():
    for n in ("msedge.exe", "chrome.exe", "firefox.exe"): subprocess.run(["taskkill", "/F", "/T", "/IM", n], capture_output=True)
    time.sleep(3)
def ends(what, mine, before, t=15):
    """No Warning window, both processes gone within a few seconds, and the folder it unpacked itself into."""
    seen, t0 = set(), time.time()
    while time.time() - t0 < t:
        seen |= {x for x in titles() if "warning" in x.lower()}; left = [p for p in programs(NAME) if p in mine]
        if not left: break
        time.sleep(1)
    check(not left, f"{what}: both craft-conductor processes ended after {time.time() - t0:.0f} s"); time.sleep(3); seen |= {x for x in titles() if "warning" in x.lower()}
    check(not seen, f"{what}: no Warning window {seen or ''}"); check(not (mei() - before), f"{what}: its _MEI folder is gone {[os.listdir(x)[:5] for x in mei() - before] or ''}")
AP, LA = os.environ["APPDATA"], os.environ["LOCALAPPDATA"]; z = B + "\\prism.zip"
subprocess.run(["gh", "release", "download", "-R", "PrismLauncher/PrismLauncher", "-p", "PrismLauncher-Windows-MSVC-1*.zip", "-O", z], check=True); zipfile.ZipFile(z).extractall(LA + "\\Programs\\PrismLauncher"); check(os.path.exists(LA + "\\Programs\\PrismLauncher\\prismlauncher.exe"), "the real Prism Launcher is there")
os.makedirs(AP + "\\PrismLauncher\\instances", exist_ok=True); open(AP + "\\PrismLauncher\\prismlauncher.cfg", "w").write("[General]\nConfigVersion=1.3\nInstanceDir=instances\nLanguage=en_US\nApplicationTheme=system\nIconTheme=pe_colored\nAutomaticJavaDownload=true\nUserAskedAboutAutomaticJavaDownload=true\n")
MC = AP + "\\.minecraft"; os.makedirs(MC, exist_ok=True); json.dump({"profiles": {}, "settings": {}, "version": 3}, open(MC + "\\launcher_profiles.json", "w"))
srv = B + "\\server.exe"; shutil.copy(EXE, srv); p, w = panel(srv, B + "\\home", 8860); sid = create(w, name="Friends", motd="Friends", loader="fabric", minecraft="26.1.2", port=25660)
say("server:", start(w, sid)["state"]); w.post("/api/client", {"enabled": True}, sid=sid); c = w.get("/api/client", sid=sid); inv = (c.get("links") or {}).get("local"); check(bool(inv), f"an invite link {'' if inv else list(c)}")
def friend(launcher, label):
    d = f"{B}\\friend-{launcher}"; os.makedirs(d); exe = f"{d}\\{NAME}"; shutil.copy(EXE, exe); close_browsers(); before = mei(); b0 = len(programs("msedge.exe") + programs("chrome.exe"))
    subprocess.Popen([exe, "join", inv], cwd=d, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=8)
    note = MC + "\\craft-conductor\\join-running.json"; j = wait("the friend's page", lambda: json.load(open(note)), 60, 1); base = f"http://127.0.0.1:{j['port']}/{j['token']}/"
    def ask(rest, body=None):
        r = urllib.request.Request(base + rest, data=None if body is None else json.dumps(body).encode(), method="GET" if body is None else "POST", headers={"Content-Type": "application/json", "X-CRAFT-CONDUCTOR": "1"}); return json.loads(urllib.request.urlopen(r, timeout=60).read() or b"{}")
    time.sleep(6); br = programs("msedge.exe") + programs("chrome.exe"); mine = programs(NAME); say("browser processes it started:", len(br), "windows:", [x for x in titles() if x]); check(len(br) > b0, "its page opened in a browser that it started")
    i = ask("api/info"); say("page:", (i.get("pack") or {}).get("name"), json.dumps(i.get("launchers", []))[:500]); ask("api/setup", {"launchers": [launcher], "memory_gb": 2})
    r = wait("the setup", lambda: not (x := ask("api/progress")).get("running") and x.get("results") and x, 600, 2); say("setup:", json.dumps(r)[-500:])
    say("open again:", ask("api/open", {"launcher": launcher})); time.sleep(12); pr = programs("prismlauncher.exe"); say("Prism processes:", pr, titles())
    if launcher == "prism": check(bool(pr), "Prism is open, started by it")
    edge = next((x for x in (os.environ["ProgramFiles(x86)"] + r"\Microsoft\Edge\Application\msedge.exe", os.environ["ProgramFiles"] + r"\Google\Chrome\Application\chrome.exe") if os.path.exists(x)), None); subprocess.Popen([edge, "about:blank"]); time.sleep(3)
    ask("api/quit", {}); ends(label, [x for x in mine if x in programs(NAME)] or mine, before); say("still open: Prism", len(programs("prismlauncher.exe")), "browser", len(programs("msedge.exe") + programs("chrome.exe"))); check(launcher != "prism" or bool(programs("prismlauncher.exe")), "Prism stayed open")
    subprocess.run(["taskkill", "/F", "/IM", "prismlauncher.exe"], capture_output=True)
friend("prism", "from an invite, Prism"); friend("minecraft", "from an invite, Minecraft Launcher"); stop(w, sid); w.post("/api/hub/quit"); p.wait(90)
h = f"{B}\\panel"; os.makedirs(h); exe = f"{h}\\{NAME}"; shutil.copy(EXE, exe); before = mei(); p, w = panel(exe, B + "\\home", 8861); mine = programs(NAME); w.post("/api/open", {"what": "server"}, sid=sid)
f = f"{B}\\home\\servers\\{sid}\\server\\server.properties"; time.sleep(5); say("windows:", titles(), PS("(New-Object -ComObject Shell.Application).Windows() | ForEach-Object { $_.LocationURL }")); w.post("/api/open", {"what": "logs"}, sid=sid); time.sleep(3)
w.post("/api/hub/quit"); ends("control panel with folders open", mine, before, 90)
end()
