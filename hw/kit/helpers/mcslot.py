"""At most 2 real Minecraft servers at once on this PC, all agents together.
python mcslot.py take NAME [WAIT_SECONDS]   -> prints the slot, or exits 1 when both are taken (default wait 0)
python mcslot.py free NAME                  -> gives back every slot NAME holds
python mcslot.py show
Take a slot BEFORE starting a server, give it back AFTER it has stopped."""
import sys
import time
from pathlib import Path

ROOT = Path(r"E:\craft-conductor\servers\_slots")
ROOT.mkdir(parents=True, exist_ok=True)
SLOTS = [ROOT / "slot1", ROOT / "slot2"]


def owner(s):
    try:
        return (s / "who").read_text(encoding="utf-8")
    except OSError:
        return ""


cmd, name = (sys.argv + ["", "", ""])[1:3]
if cmd == "take" and name:
    until = time.monotonic() + float(sys.argv[3] if len(sys.argv) > 3 else 0)
    # First come, first served (2026-12-28, 12:46): each one that waits has a ticket, renewed every round; one that isn't renewed is out of the line.
    line = ROOT / "line"
    line.mkdir(exist_ok=True)
    ticket = line / f"{time.time():.3f} {name}"

    def my_turn():
        """Fewer older tickets than free slots."""
        ticket.write_text("", encoding="utf-8")
        older = 0
        for t in line.iterdir():
            try:
                if time.time() - t.stat().st_mtime > 15:
                    t.unlink(missing_ok=True)
                elif t.name < ticket.name:
                    older += 1
            except OSError:
                pass
        return older < sum(not s.exists() for s in SLOTS)

    import atexit
    atexit.register(lambda: ticket.unlink(missing_ok=True))
    while True:
        for s in SLOTS if my_turn() else ():
            try:
                s.mkdir()
            except FileExistsError:
                continue
            (s / "who").write_text(f"{name} since {time.strftime('%H:%M:%S')}", encoding="utf-8")
            print("took", s.name)
            sys.exit(0)
        if time.monotonic() >= until:
            print("both taken:", " | ".join(owner(s) for s in SLOTS))
            sys.exit(1)
        time.sleep(3)
elif cmd == "free" and name:
    for s in SLOTS:
        if owner(s).split(" since ")[0] == name:
            (s / "who").unlink(missing_ok=True)
            s.rmdir()
            print("freed", s.name)
else:
    for s in SLOTS:
        print(s.name, (owner(s) or "?") if s.exists() else "free")
    print("waiting:", ", ".join(sorted(t.name.split(" ", 1)[1] for t in (ROOT / "line").glob("*") if time.time() - t.stat().st_mtime < 15)) or "nobody")
