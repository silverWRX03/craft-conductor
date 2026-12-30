// Is winwatch.py able to see a black window that flashes while every core is busy? (only on GitHub's computers: it opens ten real ones)
const d = require('./d.js'), fs = d.fs; d.main(async () => {
  if (!process.env.GITHUB_ACTIONS) throw new Error("only on GitHub's computers"); const hogs = require('node:os').cpus().map(() => d.cp.spawn(process.execPath, ['-e', 'const e = Date.now() + 120000; while (Date.now() < e);'], { windowsHide: true, stdio: 'ignore' }));
  const one = async (name, hide) => { const w = d.winWatch(name, 100); await w.ready(); await d.sleep(1000); d.run('pythonw', ['-c', `import subprocess, time\nfor i in range(10):\n    subprocess.run(["cmd", "/c", "exit"]${hide ? ', creationflags=0x08000000' : ''}); time.sleep(.3)`]); await d.sleep(1500); const r = await w.stop(); d.log(name, r); return r; };
  const open = await one('open', false), hidden = await one('hidden', true); for (const h of hogs) h.kill();
  d.ok('ten black windows that flash while the computer is busy: each one is seen', open.fresh.length >= 10, `${open.fresh.length} seen, ${open.fresh.filter((x) => /already gone/.test(x)).length} of them only from Windows' notice, after they had gone`); d.ok('the same ten without a window: none is seen', hidden.fresh.length === 0, hidden.fresh);
});
