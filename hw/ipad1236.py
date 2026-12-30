"""1236 with Apple's own iPad simulator and its real Safari, as it comes (GitHub's Mac): python3 ipad1236.py <exe>. The invite page and the control panel, read by safaridriver, and pictures."""
import urllib.parse
from hwlib import *
exe = os.path.abspath(sys.argv[1]); base = os.path.join(os.environ.get("RUNNER_TEMP", "."), "cc1236"); os.makedirs(base, exist_ok=True); out = os.path.abspath("dist"); os.makedirs(out, exist_ok=True)
sh = lambda c, t=600: (lambda r: (r.returncode, (r.stdout + r.stderr).strip()))(subprocess.run(c, shell=True, capture_output=True, text=True, timeout=t))
devs = [d for l in json.loads(sh("xcrun simctl list devices available -j")[1])["devices"].items() if "iOS" in l[0] for d in [dict(x, os=l[0].rsplit(".", 1)[-1]) for x in l[1]] if "iPad" in d["name"]]
say("iPads here:", [(d["name"], d["os"]) for d in devs]); ipad = max(devs, key=lambda d: ([int(x) for x in re.findall(r'[0-9]+', d['os'])], 'Air 11' in d['name'])); say("this one:", ipad["name"], ipad["os"])
sh(f"xcrun simctl boot {ipad['udid']}"); say("started:", sh(f"xcrun simctl bootstatus {ipad['udid']} -b", 900)[1][-120:])
p, w = panel(exe, base + "/home", 8793); sid = create(w, name="Test 1236", loader="vanilla", minecraft="latest", port=25590)
if not w.get("/api/client", sid=sid).get("enabled"): w.post("/api/client", {"enabled": True}, sid=sid)
links = w.post("/api/client/new-link", {"days": 1}, sid=sid)["links"]; page = next(v for v in links.values() if isinstance(v, str) and "github.io/craft-conductor/join/" in v)
say("safaridriver:", sh("sudo safaridriver --enable")); drv = subprocess.Popen(["safaridriver", "-p", "4545"])
def wd(m, path, b=None, t=300):
    r = urllib.request.Request("http://127.0.0.1:4545" + path, data=json.dumps(b or {}).encode() if m == "POST" else None, method=m, headers={"Content-Type": "application/json"})
    try: return json.loads(urllib.request.urlopen(r, timeout=t).read())["value"]
    except urllib.error.HTTPError as e: raise RuntimeError(e.read().decode()[:600]) from None
wait("safaridriver", lambda: urllib.request.urlopen("http://127.0.0.1:4545/status", timeout=5).status == 200, 120)
caps = {"browserName": "Safari", "platformName": "iOS", "safari:useSimulator": True, "safari:deviceType": "iPad", "safari:deviceUDID": ipad["udid"]}
S = "/session/" + wait("a session", lambda: wd("POST", "/session", {"capabilities": {"alwaysMatch": caps}}, 600)["sessionId"], 900, 10); js = lambda c: wd("POST", S + "/execute/sync", {"script": c, "args": []}); go = lambda u: wd("POST", S + "/url", {"url": u})
shot = lambda n: say("picture", n, sh(f"xcrun simctl io {ipad['udid']} screenshot '{out}/{n}.png'")[0])
SEE = "return [...document.querySelectorAll('a,button')].filter(e=>e.getClientRects().length).map(e=>e.innerText.trim()).filter(Boolean)"
try:
    go(page); time.sleep(8); who = js("return [navigator.userAgent, navigator.maxTouchPoints, innerWidth]"); say("this Safari calls itself:", who); check("Macintosh" in who[0] and who[1] > 1, "it's Safari as it comes: it calls itself a Mac, with a touch screen")
    text, seen = js("return document.querySelector('main').innerText"), js(SEE); say("the invite page:", text[:900]); say("buttons:", seen); shot("1236-invite")
    check(re.search(r"computer you play", text, re.I) is not None, "the invite page says to open it on the computer you play on")
    check(not any(re.search(r"\bMac\b", x) for x in js("return [...document.querySelectorAll('.btn')].filter(e=>e.getClientRects().length).map(e=>e.innerText.trim())")), "no Mac download as a button")
    go("http://127.0.0.1:8793/"); time.sleep(6); shot("1236-signin"); wd("POST", S + "/execute/sync", {"script": "const e=document.querySelector('#login-password'); e.value=arguments[0]; e.dispatchEvent(new Event('input',{bubbles:true})); document.querySelector('#login-form button[type=submit]').click()", "args": [open(base + "/home/pw.txt").read()]}); time.sleep(10)
    top = js("return document.querySelector('#app').innerText"); say("the control panel:", top[:900]); shot("1236-panel"); check(re.search(r"Share.{0,60}Add to Home Screen", top, re.S) is not None, "the control panel's top line says Share, then Add to Home Screen")
except Exception as e: check(False, f"{type(e).__name__}: {str(e)[:700]}"); shot("1236-error")
finally:
    try: wd("DELETE", S)
    except Exception: pass
    drv.terminate(); w.post("/api/hub/quit")
end()
