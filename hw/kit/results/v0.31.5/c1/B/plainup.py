"""python plainup.py   panel B started as by a double-click: its output isn't sent to a file, so the program writes craft-conductor.log itself.
Only on GitHub's computer: started like this an error of the program opens a message on the screen."""
import os
import sys

if not os.environ.get("GITHUB_ACTIONS"):
    raise SystemExit("only on GitHub's computer")
sys.path.insert(0, r"E:\craft-conductor\helpers")
import kit0315 as k  # noqa: E402

real = k.subprocess.Popen


def plain(args, *a, **kw):
    if isinstance(args, list) and args[1:2] == ["start"]:
        for x in ("stdin", "stdout", "stderr"):
            kw.pop(x, None)
    return real(args, *a, **kw)


k.subprocess.Popen = plain
k.up("B")
print("panel B, started without a file for its output")
