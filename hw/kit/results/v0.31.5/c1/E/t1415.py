"""1415: the friend's own memory choice stays through Updates; the suggested number follows the server."""
from elib import *
SID, NAME = "test-1440", "Test 1440"
if __name__ == "__main__":
    t = Test(1415); w = kit.session(T); fr = Friend("t1415", official=True); b = Browser()
    toml = HOME / "servers" / SID / "craft-conductor.toml"; before = toml.read_text(encoding="utf-8")

    def server_says(gb):
        """memory_gb under [client] in the server's craft-conductor.toml, by hand."""
        s = toml.read_text(encoding="utf-8"); a, _, c = s.partition("[client]")
        c = re.sub(r"(?m)^memory_gb *=.*$", f"memory_gb = {gb}", c, count=1) if re.search(r"(?m)^memory_gb *=", c.split("\n[")[0]) else f"\nmemory_gb = {gb}" + c
        toml.write_text(a + "[client]" + c, encoding="utf-8")

    def memory(): return b.js("return page.$eval('select[name=memory]', (e) => [e.value, e.selectedOptions[0].textContent])")
    def choose(gb): b.js("await page.locator('select[name=memory]').selectOption(arg)", str(gb))
    def prism():
        c = dict(x.split("=", 1) for x in (fr.instance(slug) / "instance.cfg").read_text(encoding="utf-8").splitlines() if "=" in x); return c["OverrideMemory"], c["MaxMemAlloc"]
    def official(): return re.search(r"-Xmx\d+G", json.loads((fr.mc / "launcher_profiles.json").read_text(encoding="utf-8"))["profiles"][f"craft-conductor-{slug}"]["javaArgs"]).group(0)
    def mem(): return [*prism(), official()]
    SIX = ["true", "6144", "-Xmx6G"]
    def again():
        fr.quit(); fr.join(); fr.open(b); fr.joined(b); fr.update(b, NAME); return memory()

    try:
        server_says(4); link = invite(w, SID); end = time.time() + 60
        while w.get("/api/client", sid=SID)["memory_gb"] != 4 and time.time() < end: time.sleep(2)
        fr.join(link); fr.open(b); got = memory(); t.eq("the server's number is chosen and marked", got, ["4", "4 GB (suggested by the server)"])
        choose(6); r = fr.add(b); slug = list(fr.slugs().values())[0]
        t.eq("set up with 6 GB", r["ends"], [["Minecraft Launcher", "ready"], ["Prism Launcher", "ready"]]); t.eq("Prism's and the Minecraft Launcher's memory", mem(), SIX)
        got = again(); t.eq("Update starts at the friend's choice", got, ["6", "6 GB"]); b.shot("1415-own", full=True)
        fr.add(b); t.eq("after updating, the launchers' memory", mem(), SIX)
        server_says(5); t0 = time.time()
        while w.get("/api/client", sid=SID)["memory_gb"] != 5 and time.time() - t0 < 60: time.sleep(2)
        t.eq("memory_gb changed by hand in craft-conductor.toml: the server's Friends page has", w.get("/api/client", sid=SID)["memory_gb"], 5)
        got = again(); t.eq("the server's number changed: Update starts at", got, ["6", "6 GB"])
        t.ok("the choices", lambda v: "5 GB (suggested by the server)" in v and "4 GB" in v, b.js("return page.$$eval('select[name=memory] option', (x) => x.map((e) => e.textContent))"))
        fr.add(b); t.eq("and in the launchers", mem(), SIX)
        got = again(); choose(5); fr.add(b); t.eq("the suggested number (5) chosen, and updated: the launchers' memory", mem(), ["true", "5120", "-Xmx5G"])
        server_says(3); t0 = time.time()
        while w.get("/api/client", sid=SID)["memory_gb"] != 3 and time.time() - t0 < 60: time.sleep(2)
        got = again(); t.eq("the server's number changed once more: Update starts at", got, ["3", "3 GB (suggested by the server)"]); b.shot("1415-followed", full=True)
        t.unseen("Prism's own settings window (Edit, Settings, Java): its instance.cfg was read instead")
        t.done("t1415.py, 1415-*.png")
    finally: toml.write_text(before, encoding="utf-8"); b.close(); fr.quit()
