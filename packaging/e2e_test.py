"""End-to-end test of a built craft-conductor executable against the real services.

Unlike the unit tests (which fake every server) this downloads real Minecraft, a real
mod loader, real mods and a real Java, boots a real server, and drives it through
the web UI, RCON and the command line. It needs internet access and a few GB of RAM.

    python packaging/e2e_test.py dist/craft-conductor --loader fabric --minecraft 1.21.1 \\
        --mod fabric-api --mod lithium --upgrade

The Minecraft EULA (https://aka.ms/MinecraftEULA) is accepted for the test server.
On failure, logs are copied to ./e2e-logs for the CI artifact.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))  # (a check the built one has no command for)
from craft_conductor import world as worldmod  # noqa: E402

PORT = 8793
LOGS = Path("e2e-logs")


class Failed(Exception):
    pass


def step(title: str) -> None:
    print(f"\n=== {title}", flush=True)


def run(exe: str, *args: str, env: dict, timeout: int = 600, ok: bool = True) -> str:
    t0 = time.time()
    out = subprocess.run([exe, *args], env=env, capture_output=True, text=True, timeout=timeout,
                         stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
    text = (out.stdout + out.stderr).strip()
    print(f"$ craft-conductor {' '.join(args)}  ({time.time() - t0:.0f}s, exit {out.returncode})")
    print("\n".join("  " + line for line in text.splitlines()[-40:]))
    if ok and out.returncode != 0:
        raise Failed(f"`craft-conductor {' '.join(args)}` exited with {out.returncode}")
    return text


class Web:
    def __init__(self, password: str):
        self.cookie = ""
        self.call("POST", "/api/login", {"password": password})

    def call(self, method: str, path: str, body: dict | None = None):
        headers = {"X-CRAFT-CONDUCTOR": "1", "Content-Type": "application/json"}
        if self.cookie:
            headers["Cookie"] = self.cookie
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data, method=method, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as r:
            if "Set-Cookie" in r.headers:
                self.cookie = r.headers["Set-Cookie"].split(";")[0]
            return json.loads(r.read() or b"{}")


def wait(what: str, fn, timeout: float, every: float = 2.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            result = fn()
            if result:
                return result
        except (OSError, urllib.error.URLError, ValueError) as e:
            last = e
        time.sleep(every)
    raise Failed(f"timed out waiting for {what}" + (f" (last error: {last})" if last else ""))


def main() -> int:
    # (what craft-conductor prints, mods' names and versions among it, can have any character: a Windows
    # runner's console is cp1252, and printing "→" stopped the whole test with a UnicodeEncodeError)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("exe")
    ap.add_argument("--loader", required=True)
    ap.add_argument("--minecraft", default="latest")
    ap.add_argument("--mod", action="append", default=[])
    ap.add_argument("--memory", default="3G")
    ap.add_argument("--upgrade", action="store_true", help="also run `craft-conductor update` to the newest compatible version")
    args = ap.parse_args()

    exe = str(Path(args.exe).resolve())
    work = Path(tempfile.mkdtemp(prefix="craft-conductor-e2e-"))
    root = work / "server-root"
    env = {**os.environ, "XDG_CONFIG_HOME": str(work / "cfg"), "APPDATA": str(work / "cfg")}
    daemon = None
    try:
        step(f"create a {args.loader} server (Minecraft {args.minecraft}, mods: {', '.join(args.mod) or 'none'})")
        mods = [x for m in args.mod for x in ("--mod", m)]
        run(exe, "--accept-notice", "create", str(root), "--loader", args.loader, "--minecraft", args.minecraft,
            *mods, "--memory", args.memory, "--port", "25599", "--rcon", "--accept-eula", "-q",
            env=env, timeout=1800)
        lock = json.loads((root / "craft-conductor.lock.json").read_text())
        print(f"installed: Minecraft {lock['minecraft']}, {lock['loader']} {lock['loader_version']}, "
              f"Java {lock['java_major']}, {len(lock['mods'])} mod file(s)")
        if len(lock["mods"]) < len(args.mod):
            raise Failed(f"expected at least {len(args.mod)} mods, got {[m['name'] for m in lock['mods']]}")
        folder = "plugins" if args.loader in ("paper", "purpur") else "mods"  # Paper and Purpur run plugins
        for m in lock["mods"]:
            if not (root / "server" / folder / m["filename"]).is_file():
                raise Failed(f"{m['filename']} is missing from {folder}/")
        run(exe, "-C", str(root), "java", "list", env=env)

        step("check for updates")
        run(exe, "-C", str(root), "check", env=env, timeout=300)

        if args.upgrade:
            step("upgrade to the newest compatible Minecraft (backup, swap, test boot)")
            before = lock["minecraft"]
            run(exe, "-C", str(root), "update", "-y", "-q", env=env, timeout=1800)
            after = json.loads((root / "craft-conductor.lock.json").read_text())
            print(f"Minecraft {before} -> {after['minecraft']} ({len(after['mods'])} mod files)")
            if after["minecraft"] == before:
                print("(already on the newest compatible version)")

        step("set up a player's Minecraft for this server (craft-conductor join)")
        dot_mc = work / "dot-minecraft"  # stands in for the Minecraft Launcher's folder
        dot_mc.mkdir()
        (dot_mc / "launcher_profiles.json").write_text('{"profiles": {}}')
        run(exe, "join", "--from-server", str(root), "--minecraft-dir", str(dot_mc), "--yes", "--no-launcher",
            env=env, timeout=1800)
        profiles = json.loads((dot_mc / "launcher_profiles.json").read_text())["profiles"]
        profile = next((p for key, p in profiles.items() if key.startswith("craft-conductor-")), None)
        if not profile:
            raise Failed("no launcher installation was added")
        version = json.loads((dot_mc / "versions" / profile["lastVersionId"] / f"{profile['lastVersionId']}.json").read_text())
        parent = version["inheritsFrom"]
        final = json.loads((root / "craft-conductor.lock.json").read_text())
        if parent != final["minecraft"] and not (dot_mc / "versions" / parent / f"{parent}.json").is_file():
            raise Failed(f"the {final['loader']} version {parent} wasn't installed for the launcher")
        game = Path(profile["gameDir"])
        jars = sorted(p.name for p in (game / "mods").glob("*.jar"))
        if final["mods"] and not jars and args.loader != "paper":  # plugins stay on the server
            raise Failed("no mods were downloaded for the player")
        if not (game / "servers.dat").is_file():
            raise Failed("the server wasn't added to the multiplayer list")
        print(f"launcher installation \"{profile['name']}\" -> {profile['lastVersionId']} (inherits {parent}), "
              f"{len(jars)} mod(s): {', '.join(jars) or 'none'}")

        step("run the server with the web UI")
        log = open(work / "run.log", "w", encoding="utf-8")
        daemon = subprocess.Popen([exe, "-C", str(root), "run", "--web", "--web-port", str(PORT)], env=env,
                                  stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        web = wait("the web UI", lambda: Web("PASSWORD"), 120)  # the default until it's changed
        assert web.call("GET", "/api/status")["auth"]["default"], "expected the default password"
        web.call("POST", "/api/auth/change", {"mode": "pin", "secret": "2468"})
        web = Web("2468")
        print("signed in with the default password, then switched to a PIN")
        status = wait("the server to finish starting", lambda: (s := web.call("GET", "/api/status"))["state"] == "running" and s, 900, 5)
        print(f"web UI: {status['state']}, Minecraft {status['minecraft']}, {status['mods']} mods")

        web.call("POST", "/api/command", {"command": "list"})
        wait("`list` output in the web console",
             lambda: any("players online" in line["text"] for line in web.call("GET", "/api/console?since=0")["lines"]), 60)
        print("web console works")
        text = "Café 大家好"  # (on Windows this once reached the server as "Caf?" and "???")
        web.call("POST", "/api/command", {"command": f"say {text}"})
        wait("a message in French and Chinese in the web console",
             lambda: any(text in line["text"] for line in web.call("GET", "/api/console?since=0")["lines"]), 60)
        server_log = root / "server" / "logs" / "latest.log"
        wait("the message in Minecraft's log", lambda: text in server_log.read_text(encoding="utf-8", errors="replace"), 60)
        print("non-English text reaches the server and comes back as it was")
        level = worldmod.level_dir(root / "server")
        if not worldmod.in_use(level):  # (single-player Minecraft locks a world the same way)
            raise Failed(f"the running server's world ({level.name}) wasn't recognised as open")
        print("the running server's world is recognised as open in Minecraft")
        for path in ("/api/mods", "/api/players", "/api/java", "/api/backups", "/api/settings", "/api/licenses"):
            web.call("GET", path)
        print("web API pages load")

        step("RCON: console command and op a player while running")
        out = run(exe, "-C", str(root), "cmd", "list", env=env)
        if "players online" not in out:
            raise Failed("RCON `list` gave no player count")
        # The server looks the name up with Mojang, which rate-limits busy CI addresses; craft-conductor
        # reports that as an error, so give Mojang a few chances before calling it a failure.
        for attempt in range(4):
            if attempt:
                time.sleep(30)
            if "the server says" not in run(exe, "-C", str(root), "player", "op", "Notch", env=env, ok=False):
                break
        wait("ops.json to list Notch",
             lambda: "Notch" in (root / "server" / "ops.json").read_text(), 60)
        print("op via RCON works")

        step("stop cleanly")
        run(exe, "-C", str(root), "stop", env=env)
        daemon.wait(timeout=300)
        print(f"daemon exited with {daemon.returncode}")
        if daemon.returncode != 0:
            raise Failed(f"craft-conductor run exited with {daemon.returncode}")
        daemon = None
        if "Stopping the server" not in (root / "server" / "logs" / "latest.log").read_text(errors="replace"):
            raise Failed("the Minecraft server didn't log a clean shutdown")
        if worldmod.in_use(worldmod.level_dir(root / "server")):
            raise Failed("the world still looked open in Minecraft after the server stopped")
        print("once stopped, the world is free to copy")

        step("manage players while stopped (Mojang UUID lookup)")
        run(exe, "-C", str(root), "player", "ban", "jeb_", "--reason", "e2e test", env=env)
        bans = json.loads((root / "server" / "banned-players.json").read_text())
        if not any(b["name"].lower() == "jeb_" for b in bans):
            raise Failed("jeb_ was not added to banned-players.json")
        run(exe, "-C", str(root), "player", "pardon", "jeb_", env=env)

        step("backups")
        run(exe, "-C", str(root), "backup", "--label", "e2e", env=env)
        listing = run(exe, "-C", str(root), "backup", "--list", env=env)
        if "e2e" not in listing:
            raise Failed("the backup isn't listed")

        print("\nEND-TO-END TEST PASSED")
        return 0
    except (Failed, subprocess.TimeoutExpired) as e:
        print(f"\nEND-TO-END TEST FAILED: {e}")
        if args.loader == "neoforge":  # (what NeoForge's servers answered, for working out why)
            import urllib.request
            for url in ("https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/neoforge",
                        "https://maven.neoforged.net/releases/net/neoforged/neoforge/maven-metadata.xml"):
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "craft-conductor-e2e"})
                    with urllib.request.urlopen(req, timeout=20) as r:
                        body = r.read().decode("utf-8", "replace")
                    print(f"{url}: HTTP {r.status}, {len(body)} bytes, 21.1.x: {body.count('21.1.')}, starts: {body[:160]!r}")
                except Exception as err:
                    print(f"{url}: {err!r}")
        return 1
    finally:
        if daemon is not None and daemon.poll() is None:
            try:
                run(exe, "-C", str(root), "stop", env=env, ok=False, timeout=60)
                daemon.wait(timeout=120)
            except Exception:
                daemon.kill()
        LOGS.mkdir(exist_ok=True)
        for src in (work / "run.log", root / "server" / "logs" / "latest.log", root / "craft-conductor.toml",
                    root / "craft-conductor.lock.json"):
            if src.exists():
                shutil.copy(src, LOGS / src.name)
        crash = root / "server" / "crash-reports"
        if crash.is_dir():
            shutil.copytree(crash, LOGS / "crash-reports", dirs_exist_ok=True)


if __name__ == "__main__":
    sys.exit(main())
