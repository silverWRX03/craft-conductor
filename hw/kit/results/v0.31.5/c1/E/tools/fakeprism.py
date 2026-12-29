"""For a dry run of visible_go.py without any window: stands in for prismlauncher.exe (VISIBLE_PRISM). With --launch it writes the game's
first log lines and holds the mods open with a real Java (Game.java) until that Java ends."""
import subprocess, sys, time, os
from pathlib import Path
a = sys.argv[1:]; d = Path(a[a.index("--dir") + 1])
if "--launch" not in a: time.sleep(5); sys.exit(0)
g = d / "instances" / a[a.index("--launch") + 1] / ".minecraft"; (g / "logs").mkdir(exist_ok=True); time.sleep(3)
flag = d.parent / f"game-{os.getpid()}.open"
p = subprocess.Popen([r"C:\Program Files\Java\jdk-21.0.10\bin\javaw.exe", "-cp", str(Path(__file__).parent), "Game", str(g), str(flag)], creationflags=0x08000000)
time.sleep(2); (g / "logs" / "latest.log").write_text("[Render thread/INFO]: Reloading ResourceManager: vanilla\n[Sound Library Loader/INFO]: Sound engine started\n", encoding="utf-8")
p.wait()
