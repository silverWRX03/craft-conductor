"""The friend's page loaded many times (nothing kept by the browser): which of its files get lost, and how. python joinhot.py [loads] [tabs at once]"""
from packlib import *
N = int(sys.argv[1]) if len(sys.argv) > 1 else 400; TABS = int(sys.argv[2]) if len(sys.argv) > 2 else 3; fr = Friend("tloop", fresh=False); b = Browser()
CODE = """const [url, n, tabs] = arg, bad = [], c = page.context(); let done = 0; const short = (u) => new URL(u).pathname.split('/').slice(2).join('/') || '(page)';
    const one = async (k) => { const p = await c.newPage(), s = await c.newCDPSession(p); await s.send('Network.enable'); await s.send('Network.setCacheDisabled', {cacheDisabled: true}); let lost = [];
        p.on('requestfailed', (r) => lost.push([short(r.url()), (r.failure() || {}).errorText])); p.on('response', (r) => { if (r.status() !== 200) lost.push([short(r.url()), r.status()]); });
        for (let i = 0; i < n / tabs; i++) { lost = []; let went = 'ok'; await p.goto(url, {timeout: 20000}).catch((e) => { went = e.message.split('\\n')[0].replace(/http\\S+/g, '<page>'); });
            const fine = await p.waitForFunction(() => !!document.querySelector('#join .card'), null, {timeout: 8000}).then(() => true, () => false); done++; if (!fine || lost.length || went !== 'ok') bad.push([done, fine, went, lost]); }
        await p.close(); }; await Promise.all([...Array(tabs).keys()].map(one)); return {done, bad}"""
try:
    fr.quit(); u = fr.join(); t0 = time.time(); r = b.js(CODE, [u, N, TABS]); say(r["done"], "loads in", round(time.time() - t0), "s,", TABS, "tabs at once; not as it should be:", len(r["bad"]))
    for x in r["bad"][:20]: print("  ", x)
finally: b.close(); fr.quit()
