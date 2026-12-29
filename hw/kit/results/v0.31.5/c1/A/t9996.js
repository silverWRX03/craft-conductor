// The coordinator's question: an ordinary server whose start hangs (a mod of my own waits for a file while loading): can a person end it with any button, or must they wait the 10 minutes? The new program, then the released 0.31.4.
//   node t9996.js [5 | 4]
const { run, open, panel, slot, quiet, log, fs, A, ROOT, HOME, sleep, short, ports, BASE } = require('./lib.js'); const { execFileSync } = require('node:child_process'); const P = ports(2), which = process.argv[2] || '54';
const javas = () => execFileSync('powershell', ['-NoProfile', '-Command', "Get-CimInstance Win32_Process -Filter \"Name='java.exe'\" | ? { $_.CommandLine -match 'v0.31.3-win11.home.' -or $_.ExecutablePath -match 'v0.31.3-win11.home.' } | % { $_.ProcessId }"], { windowsHide: true, encoding: 'utf8' }).trim().split(/\s+/).filter(Boolean).map(Number);
const phase = async (u, L, port) => {
  const { page } = u; await u.newServer(); await u.type('Fabric'); await u.version('26.1.2'); await u.fill({ name: 'Bug hang ' + L, port }); await u.ready(); quiet(); slot.take('9996'); const m = await u.make(), id = m.id, goOn = u.server(id) + '/go-on'; log(L, 'setup', m.ok, short(m.message, 120)); if ((await u.status(id)).state !== 'stopped') await u.stop(id);
  const state = async () => { const s = await u.status(id); return JSON.stringify({ state: s.state, job: s.job && s.job.name }); };
  const power = () => page.evaluate(() => [...document.querySelectorAll('button, a.btn')].filter((b) => b.offsetParent && /^(start|stop|restart|cancel|delete|end|quit|kill|force|open|folder|finish)/i.test(b.innerText.trim())).map((b) => b.innerText.trim().replace(/\s+/g, ' ').slice(0, 30) + (b.disabled ? ' (GREYED OUT)' : '')));
  const list = async () => { await page.goto(`${BASE}/#servers`); await page.reload(); await page.getByRole('button', { name: 'Import a server…' }).first().waitFor({ timeout: 60000 }); await u.settle(2500); };
  try {
    if (L === 'new') {  // (three corrections of my scripts, tried here first)
      await u.go('#servers'); log('go #servers:', page.url().split('#')[1]); await u.go(`#s/${id}/dashboard`); await page.getByRole('link', { name: /^(← All s|S)ervers$/ }).first().click(); await page.waitForTimeout(1500); log('the link back to the list:', page.url().split('#')[1]);
      await u.go(`#s/${id}/settings`); await page.locator('#main summary', { hasText: 'Advanced server settings' }).first().click(); await page.waitForTimeout(500); await u.shot('t9996-server-settings', page, true);
      log('Server settings has:', JSON.stringify(await page.evaluate(() => Object.fromEntries([...document.querySelectorAll('#main label')].filter((l) => l.querySelector('input,select')).map((l) => { const i = l.querySelector('input,select'); return [l.innerText.split('\n').find((x) => x.trim()) || '?', i.type === 'checkbox' ? String(i.checked) : i.value]; })))));
    }
    fs.copyFileSync(A + '/packs/cc-hang-1.0.0.jar', u.server(id) + '/mods/cc-hang-1.0.0.jar'); await u.go(`#s/${id}/dashboard`); await u.settle(2500); await page.getByRole('button', { name: 'Start', exact: true }).first().click(); const t0 = Date.now(), at = () => `${L} ${Math.round((Date.now() - t0) / 1000)} s`;
    await sleep(45000); log(at(), await state(), 'its java:', javas()); log(at(), 'Dashboard:', await power()); await u.shot(`t9996-${L}-dashboard`);
    await list(); log(at(), 'server list:', await power()); await u.shot(`t9996-${L}-servers`);
    const stop = page.locator('[data-act="stop"]').first(); if (await stop.count() && await stop.isEnabled()) { const n = (await u.toasts()).length; await stop.click(); await u.settle(1500); const q = page.locator('.modal-backdrop'); if (await q.count()) { log(at(), 'it asks:', short(await q.first().innerText(), 300)); await q.first().getByRole('button', { name: /^Stop/ }).first().click(); } await sleep(8000); log(at(), 'Stop on the server list pressed:', (await u.toasts()).slice(n), await state(), 'its java:', javas()); await u.shot(`t9996-${L}-stop`); } else log(at(), 'no Stop to press on the server list');
    // Quit
    if (javas().length) {
      const panelPid = +fs.readFileSync(A + '/panel.pid', 'utf8'); await page.locator('#quit').click(); await page.waitForTimeout(1200); const q = page.locator('.modal-backdrop').first(); log(at(), 'Quit asks:', short(await q.innerText(), 400)); await u.shot(`t9996-${L}-quit`); await q.getByRole('button', { name: 'Quit', exact: true }).click(); const t1 = Date.now(); let j = 0, p = 0;
      while (Date.now() - t1 < 180e3 && !(j && p)) { if (!j && !javas().length) { j = Date.now(); log(at(), 'its java has ended', Math.round((j - t1) / 1000), 's after Quit'); } let on = true; try { process.kill(panelPid, 0); } catch (_) { on = false; } if (!p && !on) { p = Date.now(); log(at(), 'Craft Conductor has ended', Math.round((p - t1) / 1000), 's after Quit'); } await sleep(1000); }
      if (!j || !p) log(at(), 'three minutes after Quit: java still there:', !j, ', Craft Conductor still there:', !p);
    }
  } finally { fs.writeFileSync(goOn, ''); }
  return id;
};
run('9996', async (u) => {
  await u.browser.close(); const done = [];
  for (const [n, L] of [['5', 'new'], ['4', '0.31.4']].filter((x) => which.includes(x[0]))) {
    if (L === '0.31.4') { panel.down(); process.env.CC_EXE = ROOT + '/release-0.31.4/craft-conductor-windows-x64.exe'; await panel.up(); } const v = await open(); let id = '';
    try { id = await phase(v, L, P[done.length]); done.push(id); } finally { await v.browser.close().catch(() => {}); for (let i = 0; i < 60 && javas().length; i++) await sleep(2000); log(L, 'java left:', javas()); slot.free('9996'); panel.down(); delete process.env.CC_EXE; await panel.up(); }
  }
  const w = await open(); for (const id of done) { for (let i = 0; i < 90; i++) { const s = await w.status(id); if (!s.job && s.state === 'stopped') break; if (!s.job) await w.stop(id).catch((e) => log(e.message)); await sleep(2000); } await w.remove(id).catch((e) => log(e.message)); } await w.browser.close();
});
