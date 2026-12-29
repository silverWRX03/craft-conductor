// 1463: two looks at World tools at the same moment, right after the server's start: both Settings pages show all the game rules, and so does one opened a minute later (#850). node t1463.js   (only on GitHub's computers, after get314.js)
// A round: the server is started; two windows, already open on the server list, go to its Settings in the same moment; the first one is reloaded while its World tools still loads (seen in the page itself: asked, not answered yet).
// The published 0.31.4 (a home of its own, panel on 127.0.0.1:30142) goes the same way and must lose rules: else this proves nothing. The published 0.31.5 of 2026-12-29 (63c31bc3) lost them too (run as this version).
const d = require('./d.js'), crypto = require('node:crypto'), fs = d.fs;
const OLD = `${d.ROOT}/release-0.31.4/craft-conductor-windows-x64.exe`, OLDSHA = 'fa7e7a7b2c3f110e82d0da858df707e3dd1dd3f9bd8876cc482eb0040fff3d72', R = `${d.D}/upd/run-1463`, home = `${R}/home`, PORT = 30142, w = (p) => d.path.win32.normalize(p);
const RULES = ['keep_inventory', 'advance_time', 'advance_weather', 'spawn_mobs', 'mob_griefing', 'spawn_phantoms', 'natural_health_regeneration', 'players_sleeping_percentage', 'show_advancement_messages', 'show_death_messages', 'respawn_radius'];
const modals = async (tab) => { for (let i = 0; i < 4; i++) { for (const n of ['Later', 'Use these folders', 'Got it', 'Not now']) { const b = tab.locator('.modal-backdrop').getByRole('button', { name: n, exact: true }); if (await b.count()) { d.log('a window was in the way:', n); await b.last().click().catch(() => null); } } await tab.waitForTimeout(250); } };
// in the page, before its own scripts: when World tools was asked for and when the answer came; the window that is to be reloaded does it itself, 150 ms after it asked, and notes whether the answer was still out
const inPage = () => { const L = window.T1463 = [], f = window.fetch; window.fetch = async (u, o) => { if (!/\/world\/tools/.test(String(u && u.url || u))) return f(u, o); const x = { asked: Date.now(), came: 0 }; L.push(x); if (sessionStorage.T1463 === 'reload') { sessionStorage.T1463 = ''; setTimeout(() => { sessionStorage.T1463 = JSON.stringify({ asked: x.asked, loading: !x.came }); location.reload(); }, 150); } try { return await f(u, o); } finally { x.came = Date.now(); } }; };

d.main(async () => {
  // one round on a panel: act = { start, stop } of the server there, a and b two signed-in windows
  const round = async (v, n, sid, act, a, b, minute) => {
    const base = a.base || d.BASE, set = `#s/${sid}/settings`, looks = (p) => p.evaluate(() => window.T1463.map((x) => ({ ...x })));
    for (const p of [a, b]) { await p.goto(base + '/#servers'); await p.reload(); await p.waitForSelector('#app:not(.hidden)'); await p.waitForTimeout(1500); }
    await act.start(sid);
    await a.evaluate(() => { sessionStorage.T1463 = 'reload'; }); await Promise.all([a, b].map((p) => p.evaluate((h) => { location.hash = h; }, set)));
    const at = await d.wait('the first window to reload', async () => { const x = await a.evaluate(() => sessionStorage.T1463 || '').catch(() => ''); return /asked/.test(x) && JSON.parse(x); }, 60, 100); await a.waitForLoadState('load'); await a.waitForSelector('#app:not(.hidden)', { timeout: 60000 }); const loading = at.loading, asked = [at.asked, (await looks(b))[0].asked];
    const read = async (p) => { await p.locator('#main label.rule code').first().waitFor({ timeout: 60000 }).catch(() => null); await p.waitForTimeout(1500); return { ids: (await p.locator('#main label.rule code').allInnerTexts()).map((x) => x.trim()), keep: await p.locator('#main label.rule', { hasText: 'Keep your items' }).count() }; };
    const A = await read(a), B = await read(b); for (const [k, p] of [['reloaded', a], ['other', b]]) await d.shot(p, `1463-${v}-${n}-${k}`, true);
    const o = { apart: Math.abs(asked[0] - asked[1]), loading, other: B, reloaded: A }; if (minute) { await d.sleep(60000); await b.goto(base + '/#servers'); await b.waitForTimeout(800); await b.goto(base + '/' + set); await b.reload(); o.later = await read(b); await d.shot(b, `1463-${v}-${n}-later`, true); }
    o.missing = Object.fromEntries(['other', 'reloaded', ...(minute ? ['later'] : [])].map((k) => [k, RULES.filter((r) => !o[k].ids.includes(r))])); await act.stop(sid); d.log(v, 'round', n, { ...o, other: B.ids.length, reloaded: A.ids.length, later: o.later && o.later.ids.length }); return o;
  };
  const whole = (x) => x.ids.length === 11 && RULES.every((r) => x.ids.includes(r)) && x.keep === 1;

  // this version, on panel D
  const sid = await d.make('Test 1220', 0); await d.stop(sid); d.take('D-1463'); const N = [], a = await d.open(), b = await d.open(); for (const p of [a, b]) await p.addInitScript(inPage);
  try { for (let n = 1; n <= 3; n++) N.push(await round('new', n, sid, { start: d.start, stop: d.stop }, a, b, true)); } finally { if ((await d.status(sid)).state !== 'stopped') await d.stop(sid); d.free('D-1463'); }
  await a.context().close(); await b.context().close();
  N.forEach((o, i) => {
    d.ok(`round ${i + 1}: both windows asked in the same moment, and the first was reloaded while World tools still loaded`, o.apart < 500 && o.loading, { 'ms apart': o.apart, 'not answered yet at the reload': o.loading });
    d.ok(`round ${i + 1}: both show 11 game rules, Keep your items too`, whole(o.other) && whole(o.reloaded), { other: o.other.ids.length, reloaded: o.reloaded.ids.length, missing: o.missing });
    d.ok(`round ${i + 1}: Settings opened again a minute later: still 11`, whole(o.later), { later: o.later.ids.length, missing: o.missing.later });
  });

  // the published 0.31.4, the same way
  if (crypto.createHash('sha256').update(fs.readFileSync(OLD)).digest('hex') !== OLDSHA) throw new Error('not the published 0.31.4'); fs.rmSync(R, { recursive: true, force: true }); fs.mkdirSync(home, { recursive: true });
  const base = `http://127.0.0.1:${PORT}`; let cookie = '', pw = 'PASSWORD', O; const call = async (method, q, body) => { const r = await fetch(base + q, { method, headers: { 'X-CRAFT-CONDUCTOR': '1', 'Content-Type': 'application/json', Cookie: cookie }, body: method === 'POST' ? JSON.stringify(body || {}) : undefined }), c = r.headers.getSetCookie(); if (c.length) cookie = c.map((x) => x.split(';')[0]).join('; '); const t = await r.text(); if (r.status >= 400) throw new Error(`${r.status} ${t.slice(0, 200)}`); return t ? JSON.parse(t) : {}; }, post = (q, x) => call('POST', q, x);
  const env = { ...process.env, CRAFT_CONDUCTOR_HOME: w(home), APPDATA: w(`${home}/_appdata`), BROWSER: w(`${d.ROOT}/helpers/stub/stub.exe`), STUB_LOG: w(`${R}/stub.log`) }, out = fs.openSync(`${R}/panel.out`, 'a'), p = d.cp.spawn(w(OLD), ['start', '--no-browser', '--web-port', String(PORT)], { env, cwd: w(home), windowsHide: true, stdio: ['ignore', out, out] });
  try {
    await d.wait('the panel of 0.31.4', () => fetch(base + '/').then((r) => r.ok), 90, 500); await post('/api/login', { password: pw }); const np = 'Test-' + crypto.randomBytes(18).toString('base64url') + 'aA!'; await post('/api/auth/change', { mode: 'password', secret: np }); pw = np; await post('/api/login', { password: pw }); await post('/api/notice/accept', { version: (await call('GET', '/api/notice')).version }); const v = (await call('GET', '/api/self-update')).version; d.ok('the other program is 0.31.4', v === '0.31.4', v);
    const first = await d.open({ state: 'signed-out' }); first.base = base; await first.goto(base + '/'); await first.waitForSelector('#login:not(.hidden)'); await first.fill('#login-password', pw); await first.click('#login-form button[type=submit]'); await first.waitForSelector('#app:not(.hidden)', { timeout: 30000 }); const use = first.locator('#locations').getByRole('button', { name: 'Use these folders' }); if (await use.waitFor({ timeout: 12000 }).then(() => true, () => false)) { await use.click(); await first.waitForTimeout(3000); }  // (what a new home asks once)
    const second = await first.context().newPage(); second.base = base; for (const p of [first, second]) await p.addInitScript(inPage);
    await modals(first); const st = (id) => call('GET', `/api/servers/${id}/status`), till = (id, state, sec) => d.wait(`0.31.4: ${state}`, async () => { const s = await st(id); return s.state === state && !s.job; }, sec, 500);
    d.take('D-1463-old'); try {
      const made = await post('/api/hub/create', { loader: 'vanilla', minecraft: '26.1.2', motd: 'Test 1463', port: d.MC + 14, accept_eula: true, memory_gb: 2, whitelist_off_ok: true, reach: 'home' }); await d.sleep(2000); await d.wait('0.31.4 sets the server up', async () => { const s = await st(made.id); return !s.job && !s.setup_pending; }, 900, 1500);
      const act = { start: async (id) => { await post(`/api/servers/${id}/server/start`); await till(id, 'running', 300); }, stop: async (id) => { if ((await st(id)).state !== 'stopped') await post(`/api/servers/${id}/server/stop`); await till(id, 'stopped', 300); } }; await act.stop(made.id);
      O = []; for (let n = 1; n <= 5 && !O.some((o) => o.missing.later && o.missing.later.length); n++) O.push(await round('0.31.4', n, made.id, act, first, second, true));
    } finally { d.free('D-1463-old'); } await first.context().close();
  } finally {
    await post('/api/hub/quit').catch(() => null); await d.wait('0.31.4 closes', () => !d.alive(p.pid), 60, 1000).catch(() => { d.log('ending', p.pid); d.run('taskkill', ['/F', '/T', '/PID', String(p.pid)]); }); await d.sleep(1500); try { fs.rmSync(home, { recursive: true, force: true }); } catch (e) { d.log('its home stays:', e.message.slice(0, 120)); }
  }
  const bad = O.find((o) => o.missing.later.length); d.ok('(the check can fail: 0.31.4 loses rules the same way, and they are still gone a minute later)', !!bad, O.map((o) => o.missing));
  d.result(1463, `Vanilla 26.1.2, three starts. Each time two windows opened Settings ${N.map((o) => o.apart).join(', ')} ms apart, one reloaded while World tools still loaded: ${N.map((o) => `${o.other.ids.length} and ${o.reloaded.ids.length} rules, ${o.later.ids.length} a minute later`).join('; ')}; "Keep your items" in all of them. The published 0.31.4 the same way: ${O.map((o) => `${o.other.ids.length} and ${o.reloaded.ids.length}, ${o.later.ids.length} a minute later${o.missing.later.length ? ` (gone: ${o.missing.later.join(', ')})` : ''}`).join('; ')}.`, { files: 't1463.js, get314.js, shots/1463-*.png' });
});
