"""An iPad calls itself a Mac ("Macintosh; Intel Mac OS X 10_15_7", since iPadOS 13): only its touch screen tells (#600).

The checks of the invite page (site/join/join.js) and the control panel (app-help.js, app-phone.js), run in Node with
each device's own answers."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from webui_sources import panel_js

ROOT = Path(__file__).resolve().parents[1]
SAFARI = "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4"
CHROME = "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
MAC = f"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) {SAFARI} Safari/605.1.15"
DEVICES = {  # what it is -> (what it says it is, fingers its screen can tell apart, the invite page's download, the panel's name, a phone?, iOS?)
    "an iPad": (MAC, 5, None, "iPad", True, True),
    "an iPad with the mobile site": (f"Mozilla/5.0 (iPad; CPU OS 17_4 like Mac OS X) {SAFARI} Mobile/15E148 Safari/604.1", 5, None, "iPad", True, True),
    "an iPhone": (f"Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) {SAFARI} Mobile/15E148 Safari/604.1", 5, None, "iPhone", True, True),
    "a Mac": (MAC, 0, "macos", "Mac", False, False),
    "a Mac, in a browser that doesn't say": (MAC, None, "macos", "Mac", False, False),
    "a Windows PC with a touch screen": (f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) {CHROME}", 10, "windows", "Windows computer", False, False),
    "a Linux PC with a touch screen": (f"Mozilla/5.0 (X11; Linux x86_64) {CHROME}", 10, "linux", "Linux computer", False, False),
    "an Android phone": (f"Mozilla/5.0 (Linux; Android 16; Pixel 9) {CHROME.replace('Safari', 'Mobile Safari')}", 5, None, "Android phone", True, False),
}


def part(source: str, start: str, end: str) -> str:
    found = re.search(rf"^{re.escape(start)}.*?{end}", source, re.S | re.M)
    assert found, f"{start} isn't in the page's code"
    return found[0]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_what_each_device_is_taken_for():
    invite, panel = (ROOT / "site/join/join.js").read_text(encoding="utf-8"), panel_js()
    code = "\n".join(["const [devices, out] = [JSON.parse(process.argv[1]), {}];",
                      "for (const [name, [userAgent, maxTouchPoints]] of Object.entries(devices)) {",
                      "  const navigator = maxTouchPoints === null ? { userAgent } : { userAgent, maxTouchPoints };",
                      part(invite, "function detectOS()", r"^}"),
                      part(panel, "const IPAD =", r";$") if "const IPAD =" in panel else "",
                      part(panel, "const IOS =", r";$"),
                      part(panel, "function deviceName()", r"^}"),
                      part(panel, "const PHONE =", r";$"),
                      "  out[name] = [detectOS(), deviceName(), PHONE, IOS];",
                      "}",
                      "console.log(JSON.stringify(out));"])
    r = subprocess.run(["node", "-e", code, json.dumps({k: v[:2] for k, v in DEVICES.items()})], capture_output=True, text=True,
                       encoding="utf-8", timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == {k: list(v[2:]) for k, v in DEVICES.items()}


def test_one_check_for_an_ipad():
    """The panel's pages ask IPAD, IOS and PHONE, not the browser's name again (three of them missed iPads)."""
    assert len(re.findall(r"/[\w|]*iPad[\w|]*/i?\.test\(", panel_js())) == 1
