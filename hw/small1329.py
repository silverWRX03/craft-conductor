"""1329 for real on a clean Windows computer (GitHub's): python small1329.py <exe>. A small virtual disk with a real NTFS file system, filled up, emptied, and taken out."""
import shutil, tempfile
from hwlib import *
EXE = os.path.abspath(sys.argv[1]); BASE = os.environ.get("RUNNER_TEMP", "C:\\t") + "\\cc-small"; shutil.rmtree(BASE, ignore_errors=True); os.makedirs(BASE); V = BASE + "\\small.vhdx"; L = "S"
def diskpart(*lines):
    f = BASE + "\\dp.txt"; open(f, "w").write("\n".join(lines) + "\n"); r = subprocess.run(["diskpart", "/s", f], capture_output=True, text=True); say("diskpart:", r.returncode, " | ".join(x.strip() for x in r.stdout.splitlines() if "success" in x.lower() or "error" in x.lower())); return r.returncode
def free(): return shutil.disk_usage(L + ":\\").free
exe = shutil.copy(EXE, BASE + "\\craft-conductor-windows-x64.exe"); say(subprocess.run([exe, "--version"], capture_output=True, text=True).stdout.strip())
p, w = panel(exe, BASE + "\\home", 8860); sid = create(w, name="Small", motd="Small", loader="vanilla", minecraft="latest", port=25641)
def backup():
    w.post("/api/backups/create", {}, sid=sid); x = job(w, sid); m = (x.get("last_job") or {}); names = [b["name"] for b in w.get("/api/backups", sid=sid)["backups"]]; say("Back up now:", m.get("ok"), repr(m.get("message"))); return m, names
def notices(): return [n["message"] for n in w.get("/api/hub?notices_since=0").get("notices", []) if "second folder" in n["message"]]
def on_drive(): return sorted(os.path.relpath(os.path.join(r, f), L + ":\\") for r, d, fs in os.walk(L + ":\\") for f in fs if "System Volume" not in r)
m, names = backup(); size = max(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(BASE + "\\home\\servers") for f in fs if f in names); say("one backup takes", size, "bytes")
try:
    assert diskpart(f'create vdisk file="{V}" maximum=400 type=expandable', f'select vdisk file="{V}"', "attach vdisk", "create partition primary", "format fs=ntfs quick label=small", f"assign letter={L}") == 0
    to = L + ":\\copies"; os.makedirs(to); w.post("/api/settings", {"backup_copy_to": to, "backup_copy_keep": 5}, sid=sid); st = w.get("/api/settings", sid=sid); st = st.get("settings", st); say("second folder:", st.get("backup_copy_to"), "there:", st.get("backup_copy_ok"))
    room = min(size // 2, 3_000_000); fill = free() - room
    with open(L + ":\\filler.bin", "wb") as f:
        while fill > 0: f.write(b"x" * min(fill, 1 << 20)); fill -= 1 << 20
    say("free on the small drive:", free(), "- less than a backup:", free() < size); check(0 < free() < size and free() + os.path.getsize(L + ":\\filler.bin") > size * 2, "the drive has less room than one backup takes, and enough once the filler is gone")
    n0 = len(notices()); m, a = backup(); check(m.get("ok") and len(a) == len(names) + 1, f"the backup is made ({len(a)} backups)"); check("copied to its second folder" in m["message"] and "the drive is full" in m["message"], "the message says that it couldn't be copied because the drive is full")
    check(not [x for x in on_drive() if x.endswith(".part")], f"no .part file on the drive: {on_drive()}"); n1 = notices(); check(len(n1) == n0 + 1 and "the drive is full" in n1[-1], f"one notice says the same: {n1[n0:]}")
    m, b = backup(); check(m.get("ok") and "the drive is full" in m["message"], "a second backup is made, not copied"); check(len(notices()) == n0 + 1, f"no other notice ({len(notices())})"); check(not [x for x in on_drive() if x.endswith(".part")], f"no .part file: {on_drive()}")
    os.remove(L + ":\\filler.bin"); say("free again:", free()); m, c = backup(); new = [x for x in c if x not in b]; check(m.get("ok") and "copied to" in m["message"] and "couldn't" not in m["message"], "with room it's copied"); say("on the drive:", on_drive())
    got = [x for x in on_drive() if x.endswith(".tar.gz")]; check(len(got) >= 1 and all(os.path.getsize(L + ":\\" + x) > 0 for x in got), f"the copy is on the drive: {got}")
    assert diskpart(f'select vdisk file="{V}"', "detach vdisk") == 0; check(not os.path.exists(L + ":\\"), "the drive is out")
    m, d = backup(); check(m.get("ok") and "the folder isn't there" in m["message"], "without the drive the message says that the folder isn't there"); n2 = notices(); say("notices in the end:", n2)
finally:
    diskpart(f'select vdisk file="{V}"', "detach vdisk")
    try: w.post("/api/hub/quit"); p.wait(60)
    except Exception as e: say("end:", e); p.terminate()
end()
