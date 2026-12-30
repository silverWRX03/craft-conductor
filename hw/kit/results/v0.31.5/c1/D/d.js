// Shared by tester D's scripts (node t<id>.js). PHASE=real writes to D/results.jsonl, otherwise D/practice/results.jsonl.
const { chromium } = require('E:/craft-conductor/craft-conductor/node_modules/playwright');
const fs = require('node:fs'), path = require('node:path'), cp = require('node:child_process'), crypto = require('node:crypto');
require('node:os').setPriority(process.pid, 10);  // (below normal, and so is what it starts: the owner works on this PC)
const ROOT = 'E:/craft-conductor', PORT = 30140, SHARE = 30141, MC = 25760, HOME = `${ROOT}/servers/v0.31.3-win11-813/home`;
const D = `${ROOT}/results/v0.31.5/c1/D`, REAL = process.env.PHASE === 'real', OUT = REAL ? D : `${D}/practice`;
const EXE = process.env.CC_EXE || `${ROOT}/release-0.31.4-c10/craft-conductor-windows-x64.exe`;
const BASE = `http://127.0.0.1:${PORT}`;
fs.mkdirSync(`${OUT}/shots`, { recursive: true });
const t0 = Date.now();
const log = (...a) => console.log(`[${((Date.now() - t0) / 1000).toFixed(0).padStart(4)}s]`, ...a.map((x) => typeof x === 'string' ? x : JSON.stringify(x)));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const run = (exe, args, o = {}) => { const r = cp.spawnSync(exe, args, { windowsHide: true, encoding: 'utf8', ...o }); return ((r.stdout || '') + (r.stderr || '')).trim(); };
const kit = (...a) => run('python', [`${ROOT}/helpers/kit0315.py`, ...a]);
const ps = (c) => run('powershell', ['-NoProfile', '-Command', c]);
const sha = () => crypto.createHash('sha256').update(fs.readFileSync(EXE)).digest('hex').slice(0, 8);
const wait = async (what, fn, sec = 120, every = 500) => {
  const end = Date.now() + sec * 1000; let last;
  for (;;) {
    try { const r = await fn(); if (r) return r; last = undefined; } catch (e) { last = e.message; }
    if (Date.now() > end) throw new Error(`waited ${sec}s for: ${what}${last ? ` (last: ${last})` : ''}`);
    await sleep(every);
  }
};
const quiet = () => log(run('python', [`${ROOT}/helpers/quiet.py`, '80', '240', '5']));
const slots = new Set();
const take = (name, n = 1) => { for (let i = 0; i < n; i++) { const r = run('python', [`${ROOT}/helpers/mcslot.py`, 'take', name, '1800']); log('slot:', r); if (!/took/.test(r)) throw new Error('no slot'); slots.add(name); } };
const holds = (name) => slots.add(name);  // (taken by the script itself: given back at its end whatever happens)
// both slots, asked for together (two places next to each other in the line). The first is held three minutes at most while the second is waited for: then both go back, and it asks again.
const take2 = async (name, tries = 12) => { slots.add(name); for (let k = 0; k < tries; k++) { const ps2 = []; let firstAt = 0, got = 0; const one = () => new Promise((ok) => { const p = cp.spawn('python', [`${ROOT}/helpers/mcslot.py`, 'take', name, '2400'], { windowsHide: true }); ps2.push(p); let o = ''; p.stdout.on('data', (b) => { o += b; }); p.on('exit', () => { if (/took/.test(o)) { got++; firstAt = firstAt || Date.now(); log('slot:', o.trim()); } ok(/took/.test(o)); }); });
  const all = [one()]; await sleep(150); all.push(one()); let over = false; Promise.all(all).then(() => { over = true; }); while (!over && !(firstAt && Date.now() - firstAt > 180000)) await sleep(1000); if (got === 2) return; for (const p of ps2) p.kill(); await sleep(1500); log('slot: the second did not come in time;', run('python', [`${ROOT}/helpers/mcslot.py`, 'free', name])); await sleep(90000); }
  slots.delete(name); throw new Error('no two slots'); };
// a slot within `sec` seconds, or false
const tryTake = (name, sec) => { const r = run('python', [`${ROOT}/helpers/mcslot.py`, 'take', name, String(Math.max(0, Math.round(sec)))]); log('slot:', r); if (!/took/.test(r)) return false; slots.add(name); return true; };
const free = (name) => { log('slot:', run('python', [`${ROOT}/helpers/mcslot.py`, 'free', name])); slots.delete(name); };
process.on('exit', () => { for (const n of slots) run('python', [`${ROOT}/helpers/mcslot.py`, 'free', n]); });

// (a connection of its own for each call: one kept open is closed by the panel while a script waits)
const http1 = (method, url, headers, body) => new Promise((ok, no) => {
  const u = new URL(url), r = require('node:http').request({ host: u.hostname, port: u.port, path: u.pathname + u.search, method, headers: { ...headers, Connection: 'close', ...(body ? { 'Content-Length': Buffer.byteLength(body) } : {}) }, agent: false, timeout: 120000 },
    (x) => { const b = []; x.on('data', (c) => b.push(c)); x.on('end', () => ok({ status: x.statusCode, headers: x.headers, text: Buffer.concat(b).toString('utf8') })); });
  r.on('error', no); r.on('timeout', () => r.destroy(new Error('no answer in 120 s'))); r.end(body || undefined);
});
// ---- the panel's own calls (for getting ready and for looking, not for the thing being tested)
class Api {
  constructor(cookie = '') { this.cookie = cookie; }
  static owner() { return new Api(fs.existsSync(`${HOME}/_session.txt`) ? fs.readFileSync(`${HOME}/_session.txt`, 'utf8').trim() : ''); }
  async call(method, p, body, sid, retry = true) {
    const r = await http1(method, BASE + (sid ? `/api/servers/${sid}/${p.slice(5)}` : p), { 'X-CRAFT-CONDUCTOR': '1', 'Content-Type': 'application/json', Cookie: this.cookie },
      method === 'POST' ? JSON.stringify(body || {}) : null);
    const txt = r.text; let d; try { d = JSON.parse(txt); } catch { d = txt; }
    if (r.status === 401 && retry && p !== '/api/login') { await this.login(); return this.call(method, p, body, sid, false); }
    if (r.status >= 400) { const e = new Error(d && d.error || `HTTP ${r.status}: ${txt.slice(0, 200)}`); e.status = r.status; e.data = d; throw e; }
    if (r.headers['set-cookie']) this.cookie = r.headers['set-cookie'][0].split(';')[0];
    return d;
  }
  async login() { await this.call('POST', '/api/login', { password: ownerPw() }, null, false); fs.writeFileSync(`${HOME}/_session.txt`, this.cookie); }
  get(p, sid) { return this.call('GET', p, null, sid); }
  post(p, b, sid) { return this.call('POST', p, b, sid); }
}
const ownerPw = () => fs.readFileSync(`${HOME}/test-panel-password.txt`, 'utf8').trim();
const api = Api.owner();
const status = (sid) => api.get('/api/status', sid);
const idle = (sid, sec = 900) => wait(`${sid} idle`, async () => { const s = await status(sid); return !s.job && s; }, sec, 1000);
const stateIs = (sid, st, sec = 300) => wait(`${sid} ${st}`, async () => { const s = await status(sid); return s.state === st && !s.job && s; }, sec, 700);
const start = async (sid, sec = 600) => { await api.post('/api/server/start', {}, sid); await sleep(800); const s = await idle(sid, sec); if (s.state !== 'running') throw new Error(`${sid} didn't start: ${JSON.stringify(s.last_job)}`); return s; };
const stop = async (sid) => { const s = await status(sid); if (s.state === 'stopped' && !s.job) return s; await api.post('/api/server/stop', {}, sid); return stateIs(sid, 'stopped', 300); };
const con = async (sid) => (await api.get('/api/console?since=0', sid)).lines.map((l) => l.text.replace(/\x1b\[[0-9;]*m/g, ''));
const events = async (sid) => (await api.get('/api/events?since=0', sid)).events;
const cmd = async (sid, command, re, sec = 10) => { const n = (await api.get('/api/console?since=0', sid)).last; await api.post('/api/command', { command }, sid); return re ? wait(`answer to ${command}`, async () => (await api.get(`/api/console?since=${n}`, sid)).lines.map((l) => l.text.replace(/\x1b\[[0-9;]*m/g, '')).find((l) => re.test(l)), sec, 300) : null; };
const servers = async () => (await api.get('/api/hub')).servers;
const find = async (name) => ((await servers()).find((s) => s.name === name) || {}).id;
const dir = (sid) => `${HOME}/servers/${sid}`;
const toml = (sid) => `${dir(sid)}/craft-conductor.toml`, propsFile = (sid) => `${dir(sid)}/server/server.properties`;
const props = (sid) => Object.fromEntries(fs.readFileSync(propsFile(sid), 'utf8').split(/\r?\n/).filter((l) => l.includes('=') && !l.startsWith('#')).map((l) => [l.slice(0, l.indexOf('=')), l.slice(l.indexOf('=') + 1)]));
const setProps = (sid, o) => { let s = fs.readFileSync(propsFile(sid), 'utf8'); for (const [k, v] of Object.entries(o)) { const re = new RegExp(`^${k.replace(/[.]/g, '\\.')}=.*$`, 'm'); s = re.test(s) ? s.replace(re, () => `${k}=${v}`) : `${s.trimEnd()}\n${k}=${v}\n`; } fs.writeFileSync(propsFile(sid), s); };
const forBots = (sid) => setProps(sid, { 'online-mode': 'false', 'enforce-secure-profile': 'false', 'server-ip': '127.0.0.1' });
// "Minecraft servers stay on 127.0.0.1" (main agent, 12:16): the setup has no field for it, and its first start would listen on every address.
// So while a script runs, a server of this home whose settings file has no address gets 127.0.0.1, right after the setup writes the file (it downloads Minecraft after that).
const guarded = new Set(), home = `${HOME}/servers`;
const guardIp = () => { for (const s of fs.existsSync(home) ? fs.readdirSync(home) : []) { const f = `${home}/${s}/server/server.properties`; if (guarded.has(f)) continue; let t; try { t = fs.readFileSync(f, 'utf8'); } catch { continue; }
  if (!/^server-port=/m.test(t)) continue; if (/^server-ip=(?!0\.0\.0\.0)\S/m.test(t)) { guarded.add(f); continue; }
  const nl = t.includes('\r\n') ? '\r\n' : '\n', u = /^server-ip=/m.test(t) ? t.replace(/^server-ip=[^\r\n]*/m, 'server-ip=127.0.0.1') : t.replace(/[\r\n]*$/, nl) + 'server-ip=127.0.0.1' + nl;
  try { fs.writeFileSync(f, u); guarded.add(f); log('address 127.0.0.1 for', s); } catch (e) { log('address:', e.message); } } };
setInterval(guardIp, 100).unref(); guardIp();
// every start of a Minecraft of this home since `from` that listened on more than 127.0.0.1 (from Minecraft's own logs)
const openStarts = (from = 0) => { const bad = []; for (const s of fs.existsSync(home) ? fs.readdirSync(home) : []) { const l = `${home}/${s}/server/logs`; if (!fs.existsSync(l)) continue; for (const x of fs.readdirSync(l)) { const f = `${l}/${x}`; if (fs.statSync(f).mtimeMs < from || !/^(latest\.log|\d.*\.log\.gz)$/.test(x)) continue;
  let t; try { t = x.endsWith('.gz') ? require('node:zlib').gunzipSync(fs.readFileSync(f)).toString('utf8') : fs.readFileSync(f, 'utf8'); } catch { continue; } for (const m of t.matchAll(/^\[([\d:]{8})\].*Starting Minecraft server on (?!127\.0\.0\.1)(\S+)/gm)) bad.push(`${s} ${x} ${m[1]} ${m[2]}`); } } return bad; };
// A new server, made with the same call as the setup page's button (2 GB). One of that name already there is used again.
const make = async (name, nth, o = {}) => {
  const old = await find(name); if (old && !((await status(old)).setup_pending)) return old;
  if (!old) quiet();
  const slot = `D-${name}`; take(slot);
  try {
    const r = await api.post('/api/hub/create', { loader: 'vanilla', minecraft: '26.1.2', motd: name, port: MC + nth, accept_eula: true, memory_gb: 2, whitelist_off_ok: true, reach: 'home', ...o });
    await sleep(2000); const s = await idle(r.id, 1800); log('made', r.id, s.state, s.last_job && s.last_job.message);
    if (!o.keep_running && s.state !== 'stopped') await stop(r.id);
    if (!o.keep_running) forBots(r.id);  // (a new server lets the bots in; on this PC's own home the older ones have it already)
    return r.id;
  } finally { if (!o.keep_running) free(slot); }
};
// A mod on the server in an older build, put in by the app itself (Change version, then an update), then left to follow the
// newest again: the Updates page offers the newer one. Updates wait for a press (auto-update off). Holds a slot of its own.
const LITHIUM = 'modrinth:gvQqBUqZ';
const lithiums = async (sid) => { const v = await api.get(`/api/mods/versions?key=${encodeURIComponent(LITHIUM)}`, sid); return { v, here: v.versions.filter((x) => x.here) }; };
const lithium = async (sid) => { const { v } = await lithiums(sid), x = v.versions.find((y) => y.id === v.installed); return x ? x.number : v.installed; };
const older = async (sid, slot = 'D-older') => {
  await api.post('/api/settings', { auto_upgrade: false, strategy: 'mods-only', warn_minutes: [1] }, sid);  // (an update of a server that runs waits for its warnings: 1 minute instead of 10)
  const cfg = fs.readFileSync(toml(sid), 'utf8'); if (!/^\s*id\s*=\s*"(lithium|gvQqBUqZ)"/mi.test(cfg)) log(await api.post('/api/mods/add-many', { mods: [{ source: 'modrinth', id: 'gvQqBUqZ', slug: 'lithium', name: 'Lithium', environment: 'server' }] }, sid));
  const { v, here } = await lithiums(sid); if (here.length < 2) throw new Error('no older Lithium for this Minecraft'); const want = here[Math.min(2, here.length - 1)];
  if (v.installed !== want.id) {
    await api.post('/api/mods/pin', { key: LITHIUM, version: want.id }, sid); const own = !slots.has(slot); if (own) take(slot);
    try { await api.post('/api/updates/apply', { target: (await status(sid)).minecraft }, sid); await sleep(1500); const s = await idle(sid, 600); log('older build:', s.last_job && s.last_job.message, '| state', s.state); if (own) await stop(sid); } finally { if (own) free(slot); }
  }
  await api.post('/api/mods/pin', { key: LITHIUM, version: null }, sid); await api.post('/api/updates/check', {}, sid); await sleep(1000); await idle(sid, 300);
  const now = await lithium(sid); log('Lithium now', now, '| newest', here[0].number); if (now !== want.number) throw new Error(`the older Lithium didn't go in: ${now}`); return { now, newest: here[0].number };
};
const note = (sid) => { try { return JSON.parse(fs.readFileSync(`${dir(sid)}/.craft-conductor/server-process.json`, 'utf8')); } catch { return null; } };
const javaPid = (sid) => (note(sid) || {}).pid || 0;
const alive = (pid) => !!pid && new RegExp(`\\b${pid}\\b`).test(run('tasklist', ['/FI', `PID eq ${pid}`, '/NH']));
const kill = (pid) => run('taskkill', ['/F', '/PID', String(pid)]);
// every java.exe that runs from this home or works in one of its servers' folders
const homeJavas = () => ps("Get-CimInstance Win32_Process -Filter \"Name='java.exe'\" | % { \"$($_.ProcessId)|$($_.ExecutablePath)|$($_.CommandLine)\" }").split(/\r?\n/).filter((l) => l.includes('v0.31.3-win11-813')).map((l) => +l.split('|')[0]);
// Quit on the page, as a person does; resolves once the program has ended
const quit = async (page, sec = 260) => {
  const pid = panelPid(); await page.click('#quit'); const q = await answer(page, /^(Quit|OK|Stop them and quit|Yes)/, 4000); const t = Date.now();
  await wait('the program to close', () => !alive(pid), sec, 700); return { q, s: Math.round((Date.now() - t) / 1000) };
};
const panelPid = () => +fs.readFileSync(`${D}/panel.pid`, 'utf8');
const panelProcs = () => ps(`Get-CimInstance Win32_Process -Filter "Name like '%craft-conductor%'" | ? { $_.CommandLine -match 'web-port ${PORT}' } | % { $_.ProcessId }`).split(/\s+/).filter(Boolean).map(Number);
const killPanel = () => { const p = panelProcs(); for (const x of p) kill(x); return p; };
const up = () => { if (fs.existsSync(`${D}/down.flag`)) { log('down.flag is there (a new build is being put in): panel D stays closed'); return ''; } const r = kit('up', 'D'); log(r.split('\n').pop()); return r; };

// ---- players: mineflayer from bots\
const mf = require(`${ROOT}/bots/node_modules/mineflayer`);
const bot = (name, port, version = '26.1') => new Promise((ok, no) => {
  const b = mf.createBot({ host: '127.0.0.1', port, username: name, auth: 'offline', version, logErrors: false }); b.heard = []; b.gone = null;
  b.on('messagestr', (m) => b.heard.push(m));
  b.on('kicked', (r) => { b.kickedFor = typeof r === 'string' ? r : JSON.stringify(r); });
  b.on('end', (r) => { b.gone = r || 'ended'; no(new Error(`${name}: ${b.kickedFor || r}`)); });
  b.on('error', (e) => no(e));
  b.once('spawn', () => ok(b));
});

// ---- the page
let browser;
const open = async ({ phone = false, user = null, state = null, locale = 'en-US' } = {}) => {
  browser = browser || await chromium.launch({ headless: true, channel: 'msedge' });
  const ctx = await browser.newContext({ viewport: phone ? { width: 390, height: 844 } : { width: 1440, height: 950 }, locale, acceptDownloads: true, ...(phone ? { isMobile: true, hasTouch: true, deviceScaleFactor: 2 } : {}) });
  const page = await ctx.newPage(); page.errors = []; page.on('pageerror', (e) => page.errors.push(e.message));
  if (state !== 'signed-out') await signIn(page, user);
  return page;
};
const signIn = async (page, user) => {  // on the sign-in page, as a person does
  await page.goto((page.base || BASE) + '/'); await page.waitForSelector('#login:not(.hidden), #app:not(.hidden)'); page.again = { user };
  if (await page.locator('#app:not(.hidden)').count()) return;
  if (await page.locator('#login-user-row').isVisible()) await page.fill('#login-username', user ? user.name : '');
  await page.fill('#login-password', user ? user.password : ownerPw());
  await page.click('#login-form button[type=submit]'); await page.waitForSelector('#app:not(.hidden)', { timeout: 30000 }).catch(async (e) => { throw new Error('sign-in: ' + await page.locator('#login-error').innerText() + ' ' + e.message.split('\n')[0]); });
  await watch(page);
  if (!user) await firstQuestions(page);
};
// What a new home asks once: where files go (left as it is), and the first-time guide (not now).
const firstQuestions = async (page) => {
  if ((await api.get('/api/hub/locations')).chosen !== false) return;
  const use = page.locator('#locations').getByRole('button', { name: /^(Use these folders|Diese Ordner verwenden|Usar estas carpetas)$/ });
  await use.waitFor({ timeout: 8000 }).catch(() => null); if (await use.count()) { await use.click(); await page.waitForTimeout(3000); }
};
// Every message (toast or question) that shows up is kept in window.__seen, with its time.
const watch = (page) => page.evaluate(() => {
  if (window.__seen) return; window.__seen = [];
  const take = () => document.querySelectorAll('#toasts > *, [role=alertdialog]').forEach((el) => { const x = (el.innerText || '').replace(/\s*\n\s*/g, ' / ').trim(); if (x && el.__said !== x) { el.__said = x; window.__seen.push({ t: Date.now(), x, bad: el.classList.contains('bad') }); } });
  new MutationObserver(take).observe(document.body, { childList: true, subtree: true, characterData: true }); take();
});
// (not being watched is an error, never "nothing was said")
const seen = (page, clear = true) => page.evaluate((c) => { const s = window.__seen; if (!s) throw new Error('the messages of this page are not being watched'); if (c) window.__seen = []; return s.map((x) => x.x); }, clear);
const go = async (page, hash, reload = false) => { const base = page.base || BASE, here = page.url().startsWith(base);
  // (going to an address that only differs after the # stays on the same page: a reload has to be asked for)
  if (reload || !here) { await page.goto(base + '/' + hash); if (here) await page.reload(); } else await page.evaluate((h) => { location.hash = h; }, hash); await page.waitForTimeout(700); await page.waitForSelector('#app:not(.hidden), #login:not(.hidden)');
  // (a panel that was closed and opened again asks everybody to sign in again: done as the person of this page)
  const out = async () => await page.locator('#login:not(.hidden)').count() > 0 && await page.locator('#app:not(.hidden)').count() === 0;
  if (page.again && await out()) { await page.waitForTimeout(800); if (await out()) { log('signing in again', page.again.user ? page.again.user.name : 'as the owner'); await signIn(page, page.again.user); await page.goto(base + '/' + hash); await page.waitForTimeout(700); } }
  await page.waitForSelector('#app:not(.hidden)'); await watch(page); };
const text = async (page, sel = '#main') => (await page.locator(sel).first().innerText()).replace(/\s*\n\s*/g, ' / ');
const press = (page, name, sel = '#main', o = {}) => page.locator(sel).getByRole('button', { name, exact: typeof name === 'string', ...o }).first().click();
// A question's button (Yes, OK, Stop …), when one is asked within `ms`
const answer = async (page, label, ms = 3000) => { const box = page.locator('[role=alertdialog]').last(), b = box.getByRole('button', { name: label, exact: true }); try { await b.waitFor({ timeout: ms }); } catch { return null; } const q = (await box.innerText()).replace(/\s*\n\s*/g, ' / '); await b.click(); return q; };
// New server's port: filled in and read back (without it a server would take Minecraft's usual port, which isn't mine to use); what the page says about it
const portField = async (page, port) => { const l = page.locator('#main label', { hasText: 'Port (players connect to this)' }).first(), i = l.locator('input[type=number]'); await i.fill(String(port)); await page.waitForTimeout(1500); if (await i.inputValue() !== String(port)) throw new Error('the port was not filled in'); return (await l.innerText()).replace(/\s*\n\s*/g, ' / '); };
const shot = async (page, name, full = false) => { await page.screenshot({ path: `${OUT}/shots/${name}.png`, fullPage: full }); return `shots/${name}.png`; };
const close = async () => { if (browser) await browser.close().catch(() => null); browser = null; };

// ---- the panel for this PC's home-network address too: the main agent's yes for panel D, only for tests that invite people. Off again at the end of each script.
let lanOn = false;
const listens = () => run('netstat', ['-ano', '-p', 'TCP']).split(/\r?\n/).filter((l) => /LISTENING/.test(l) && new RegExp(`:${PORT}\\s`).test(l)).map((l) => l.trim().split(/\s+/)[1]);
const lan = async (on) => {
  if (on) {
    const exe = ps(`(Get-Process -Id ${panelPid()}).Path`); if (exe.toLowerCase() !== path.win32.normalize(`${ROOT}/release-0.31.4-c10/craft-conductor-windows-x64.exe`).toLowerCase()) throw new Error('not switched on: the panel runs from ' + exe);
    const auth = (await api.get('/api/hub')).auth || {}; if (auth.default !== false || ownerPw().length < 16 || ownerPw() === 'PASSWORD') throw new Error("not switched on: the panel's own password isn't set");
  }
  await api.post('/api/hub/network', { enabled: on }); await api.post('/api/hub/network/apply', {}).catch((e) => log('apply:', e.message)); await sleep(2500);
  const l = await wait(on ? 'the panel to listen on the network' : 'the panel to listen on this PC only', async () => { const x = listens(); return x.length && (on ? x.some((a) => !a.startsWith('127.')) : x.every((a) => a.startsWith('127.'))) && x; }, 30, 1000);
  lanOn = on; fs.appendFileSync(`${D}/network-times.txt`, `${new Date().toLocaleString('sv')} ${on ? 'ON ' : 'OFF'} ${path.basename(process.argv[1])}: netstat ${l.join(', ')}\n`); log('home network', on ? 'ON' : 'off', l);
};

// ---- people: invited on the page, and signed in as them in a browser of their own ("another device")
const PEOPLE = `${HOME}/test-people.json`;
const people = () => { try { return JSON.parse(fs.readFileSync(PEOPLE, 'utf8')); } catch { return {}; } };
// grants: {sid: {role: 'Viewer', caps: ['Change Java, memory', …starts of the labels]}}
const invite = async (page, name, grants) => {
  if (!lanOn) { await lan(true); await page.reload(); await page.waitForSelector('#app:not(.hidden)'); await watch(page); }
  const names = Object.fromEntries((await servers()).map((s) => [s.id, s.name]));
  await go(page, '#craft-conductor'); await press(page, 'Sign-in & security'); await press(page, 'People…');
  await page.locator('#people').getByRole('button', { name: 'Invite someone' }).click(); const box = page.locator('#person');
  await box.getByLabel('Their name', { exact: false }).fill(name);
  for (const [sid, g] of Object.entries(grants)) {
    const row = box.locator('.grant-row').filter({ has: page.getByLabel(`Give access to ${names[sid]}`, { exact: true }) });
    const inc = row.getByLabel(`Give access to ${names[sid]}`, { exact: true }); if (!(await inc.isChecked())) await inc.check();
    if (g.role) await row.locator('select').selectOption({ label: g.role });
    if (g.all) { await row.locator('details.customize').evaluate((e) => { e.open = true; }); const l = row.locator('label.cap input'); for (let i = 0; i < await l.count(); i++) if (await l.nth(i).isEnabled()) await l.nth(i).check(); }
    if (g.caps && g.caps.length) { await row.locator('details.customize').evaluate((e) => { e.open = true; }); for (const c of g.caps) await row.locator('label.cap', { hasText: c }).locator('input').check(); }
  }
  await box.getByRole('button', { name: 'Make the invite link' }).click(); await answer(page, 'Give them', 2500); const t0 = Date.now();
  await page.locator('#person-link input').waitFor({ timeout: 40000 }).catch(async () => { throw new Error('no invite link: ' + JSON.stringify(await seen(page))); });
  if (Date.now() - t0 > 3000) log('the invite link took', ((Date.now() - t0) / 1000).toFixed(1), 's');
  const url = await page.locator('#person-link input').inputValue(); await page.locator('#person-link').getByRole('button', { name: 'Close' }).click();
  await page.locator('#people').getByRole('button', { name: 'Close' }).first().click();
  return url;
};
// Someone's permissions changed under People: Edit. grants: {sid: {role: 'Manager'} | {only: [starts of labels]} | {role, caps}}; resolves with what it said
const regrant = async (page, name, grants) => {
  const names = Object.fromEntries((await servers()).map((s) => [s.id, s.name]));
  await go(page, '#craft-conductor'); await press(page, 'Sign-in & security'); await press(page, 'People…');
  await page.locator('#people li', { has: page.locator('strong', { hasText: name }) }).getByRole('button', { name: 'Edit', exact: true }).click(); const box = page.locator('#person');
  for (const [sid, g] of Object.entries(grants)) {
    const row = box.locator('.grant-row').filter({ has: page.getByLabel(`Give access to ${names[sid] || sid}`, { exact: true }) }), inc = row.getByLabel(`Give access to ${names[sid] || sid}`, { exact: true });
    if (g.role === null) { await inc.uncheck(); continue; } if (!(await inc.isChecked())) await inc.check();
    if (g.role) await row.locator('select').selectOption({ label: g.role });
    if (g.only || g.caps) { await row.locator('details.customize').evaluate((e) => { e.open = true; }); const labels = row.locator('label.cap');
      if (g.only) for (let i = 0; i < await labels.count(); i++) { const b = labels.nth(i).locator('input'); if (await b.isEnabled() && await b.isChecked()) await b.uncheck(); }
      for (const c of [...(g.only || []), ...(g.caps || [])]) await row.locator('label.cap', { hasText: c }).locator('input').check(); }
  }
  await seen(page); await box.getByRole('button', { name: 'Save', exact: true }).click(); await answer(page, 'Give them', 2000); await box.waitFor({ state: 'detached', timeout: 15000 }); const said = await seen(page);
  await page.locator('#people').getByRole('button', { name: 'Close' }).first().click(); return said;
};
const accept = async (url, username, o = {}) => {  // opens the link on "another device" and chooses the sign-in there
  const page = await open({ ...o, state: 'signed-out' }); page.base = new URL(url).origin; const password = 'Test-' + crypto.randomBytes(9).toString('base64url') + 'aA!';
  await page.goto(url);  // (the address in the link: this PC's own on the home network)
  await page.locator('input[autocomplete=username]:visible').first().fill(username);
  await page.locator('input[autocomplete=new-password]').nth(0).fill(password); await page.locator('input[autocomplete=new-password]').nth(1).fill(password);
  await page.locator('button.primary:visible').last().click(); await page.waitForSelector('#app:not(.hidden)'); await watch(page);
  fs.writeFileSync(PEOPLE, JSON.stringify({ ...people(), [username]: { name: username, password } })); page.again = { user: { name: username, password } }; return page;
};
const forget = async (name) => { for (const p of (await api.get('/api/hub/users')).people.filter((x) => x.name === name)) await api.post('/api/hub/users/remove', { id: p.id }); };

// Every window that opens on this PC meanwhile (winwatch.py): {stop(): lines about new windows, and how often it looked}
// the invite link's secret; a server that has none yet (a new home) gets a link first
const linkToken = async (sid) => { const read = () => (/\[client\][\s\S]*?^token\s*=\s*"([^"]+)"/m.exec(fs.readFileSync(toml(sid), 'utf8')) || [])[1]; if (!read()) { await api.post('/api/client', { enabled: true }, sid); await sleep(1500); } if (!read()) await api.post('/api/client/new-link', { days: 7 }, sid); return wait('an invite link', () => read(), 20, 500); };
const winWatch = (name, sec = 900) => {
  const out = `${OUT}/windows-${name}.txt`; for (const f of [out, out + '.stop']) fs.rmSync(f, { force: true });
  const p = cp.spawn('python', [`${D}/winwatch.py`, String(sec), out, ROOT], { windowsHide: true, stdio: 'ignore' });
  return { p, ready: () => wait('window watcher', () => fs.existsSync(out) && fs.readFileSync(out, 'utf8').includes('watching'), 20, 100),
    stop: async () => { fs.writeFileSync(out + '.stop', ''); await wait('watcher ends', () => /^done/m.test(fs.readFileSync(out, 'utf8')), 20, 200); const l = fs.readFileSync(out, 'utf8').split(/\r?\n/), all = l.filter((x) => x.startsWith('NEW')); return { all, fresh: all.map((x) => x.split(' | from ')[0]), looked: l.find((x) => x.startsWith('done')) }; } };
};
// Whose each new window is (the lines of winWatch().stop().all). ours: a program of the test folder (*), one that such a program started, or one below a pid of
// `roots`. unclear: nobody can say (it ended before it could be asked; a black window shown by Windows Terminal, which Windows starts itself; a console
// program whose starter has ended). others: everything else, the programs of the person at this PC.
const whose = (all, roots = []) => { const r = { ours: [], unclear: [], others: [] }; for (const x of all) {
  const [line, up = 'gone'] = x.split(' | from '), c = up.trim().split('<').map((y) => { const m = /^(.*?):(\d+)(\*?)$/.exec(y); return m ? { name: m[1].toLowerCase(), pid: +m[2], own: !!m[3] } : null; });
  const tool = (y) => /^(cmd|powershell|pwsh|conhost|python|pythonw|py|java|javaw|tasklist|taskkill|netsh|reg|wmic|where|sc|schtasks|icacls)\.exe$/.test(y.name), first = c[0];
  if (c.some((y) => y && (y.own || roots.includes(y.pid)))) r.ours.push(x);
  else if (!first || (/^(windowsterminal|openconsole|wt)\.exe$/.test(first.name) && !(c[1] && c[1].name === 'explorer.exe')) || (tool(first) && c.every((y) => !y || tool(y)))) r.unclear.push(line);
  else r.others.push(line);
} return r; };
// The program in a terminal, for this home (hidden)
const cli = (args, cwd) => { const e = { ...process.env, CRAFT_CONDUCTOR_HOME: HOME, APPDATA: `${HOME}/_appdata`, BROWSER: `${ROOT}/helpers/stub/stub.exe`, STUB_LOG: `${D}/opened.log` };
  const r = cp.spawnSync(EXE, args, { windowsHide: true, encoding: 'utf8', env: e, cwd: cwd || HOME, timeout: 120000, input: '' }); return { code: r.status, out: ((r.stdout || '') + (r.stderr || '')).trim() }; };

// the time drums of a day's sheet: the keyboard, as a person can (Home, then Down)
const drums = async (page, day, which, slot) => {
  const set = async (label, i) => { const x = page.locator('#day-sheet').getByLabel(`${day} ${which}: ${label}`); await x.focus(); await page.keyboard.press('Home'); for (let n = 0; n < i; n++) { await page.keyboard.press('ArrowDown'); await page.waitForTimeout(30); } await page.waitForTimeout(250); };
  const end = slot === 48, hr = end ? 0 : Math.floor(slot / 2), ampm = await page.locator('#day-sheet').getByLabel(`${day} ${which}: AM/PM`).count();
  if (ampm) { await set('hour', ((hr % 12) || 12) - 1); await set('minutes', slot % 2); await set('AM/PM', hr >= 12 ? 1 : 0); } else { await set('hour', end ? 24 : hr); await set('minutes', slot % 2); }
};
// The Schedule page: hours of today only, from slot a to slot b (half hours; 48 is midnight), saved
const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const setHours = async (page, sid, a, b) => {
  await go(page, `#s/${sid}/schedule`); await page.waitForTimeout(2000); await page.getByRole('radio', { name: 'Use a schedule' }).click(); await page.waitForTimeout(300);
  await page.locator('#main').getByRole('button', { name: 'Clear', exact: true }).first().click(); await page.waitForTimeout(300); const day = DAYS[new Date().getDay()];
  await page.locator('#main').getByRole('button', { name: `Edit ${day}` }).click(); await page.locator('#day-sheet').getByRole('button', { name: '+ Add hours' }).click();
  await drums(page, day, 'from', a); await drums(page, day, 'to', b); await page.locator('#day-sheet').getByRole('button', { name: 'Done' }).click(); await press(page, 'Save schedule'); await page.waitForTimeout(2500);
  const st = (await status(sid)).hours; log('hours', st); return st;
};

// The state shown at the top, in small letters: the page's style draws its first letter as a capital ("Stopped"), and innerText gives it as drawn.
const pill = async (page) => (await page.locator('#state-pill').innerText()).trim().toLowerCase();
const checks = [];
const ok = (what, good, more = '') => { checks.push({ what, good: !!good, seen: more === '' ? '' : (typeof more === 'string' ? more : JSON.stringify(more)).slice(0, 500) }); log(good ? 'OK  ' : 'BAD ', what, more === '' ? '' : more); return !!good; };
const result = (id, evidence, { not_seen = '', files = '', status = null, exe = null } = {}) => {
  const bad = checks.filter((c) => !c.good).map((c) => c.what), st = bad.length ? 'fail' : status || 'pass';
  // (the script's sentence says how it goes when all is well: with a bad check the line says what was seen instead, never that sentence)
  if (bad.length) { const list = (g) => checks.filter((c) => c.good === g).map((c) => c.what + (c.seen ? ` [seen: ${c.seen}]` : '')).join('; '); evidence = `NOT as the test says: ${list(false)}. As it says: ${list(true) || 'nothing'}.`; }
  if (!checks.length) throw new Error('a result without a single check');
  const line = { id, status: st, exe: exe || sha(), evidence, not_seen, files: files || `t${id}.js` }; if (bad.length) line.bad = bad;
  fs.appendFileSync(trying ? `${D}/practice/selftest.jsonl` : `${OUT}/results.jsonl`, JSON.stringify(line) + '\n'); log('RESULT', line); checks.length = 0; return line;
};
// What a run saw (o) is kept, and judged by judge(o): the checks and the result line. "node t<id>.js wrong" feeds the kept one to the
// same judge, first as it was and then with one value wrong at a time (wrongs: {name: (o) => change}); those lines go to practice/selftest.jsonl.
let trying = process.env.D_SELFTEST === '1';
const judged = async (id, see, judge, wrongs) => {
  const f = `${OUT}/seen-${id}.json`; if (process.argv[2] !== 'wrong') { const o = await see(); fs.writeFileSync(f, JSON.stringify(o, null, 1)); return judge(o); }
  trying = true; const out = []; const go1 = (name, change) => { const o = JSON.parse(fs.readFileSync(f, 'utf8')); change(o); const r = judge(o); out.push([name, r.status, r.bad || []]); };
  go1('as it was seen', () => null); for (const [n, c] of Object.entries(wrongs)) go1(n, c); trying = false; log('-----'); for (const [n, st, bad] of out) log(n.padEnd(46), '->', st, bad.join('; '));
  if (out[0][1] === 'fail' || out.slice(1).some((x) => x[1] !== 'fail')) { log('SELF-TEST FAILED'); process.exitCode = 1; } else log(`self-test good: ${out.length - 1} wrong values, each one gives "fail"`);
};
const main = async (f) => { try { await f(); } catch (e) { log('FAILED:', e.stack.split('\n').slice(0, 5).join('\n')); process.exitCode = 1;
  let i = 0; for (const c of browser ? browser.contexts() : []) for (const pg of c.pages()) await pg.screenshot({ path: `${OUT}/shots/failed-${path.basename(process.argv[1], '.js')}-${++i}.png` }).catch(() => null);
  if (!panelProcs().length) { log('the panel was closed: opening it again for the next script'); up(); }
  for (const x of await servers().catch(() => [])) await api.post('/api/settings', { hours_on: false }, x.id).catch(() => null);  // (hours left on would start a server later, without a slot)
  // (a failed try leaves none of this tester's servers on: their slot goes back)
  if (slots.size) for (const x of await servers().catch(() => [])) if (x.state !== 'stopped') { log('stopping', x.id); await stop(x.id).catch((e2) => log('  ', e2.message)); }
  // (one that is busy, an update's countdown say, can't be stopped so: Quit stops it, and the panel is opened again. No Minecraft of mine runs without its slot)
  if (homeJavas().length) { log('Minecraft still runs: closing the panel', kit('down', 'D')); if (homeJavas().length) log('STILL RUNNING:', homeJavas()); up(); }
  } finally { const o = openStarts(Date.now() - process.uptime() * 1000); if (o.length) log('A MINECRAFT LISTENED ON MORE THAN 127.0.0.1:', o);
    if (lanOn) await lan(false).catch((e) => { log('THE PANEL MAY STILL LISTEN ON THE NETWORK:', e.message); process.exitCode = 3; }); await close(); setTimeout(() => process.exit(), 500); } };
module.exports = { openStarts, guardIp, ROOT, PORT, SHARE, MC, HOME, D, OUT, REAL, EXE, BASE, log, sleep, run, kit, ps, sha, wait, quiet, take, take2, tryTake, holds, free, Api, api, ownerPw, status, idle, stateIs, start, stop, con, events, cmd, servers, find, dir, toml, propsFile, props, setProps,
  forBots, make, linkToken, winWatch, whose, drums, setHours, cli, older, lithium, lan, listens, invite, regrant, accept, forget, people, note, javaPid, alive, kill, panelPid, panelProcs, killPanel, up, quit, homeJavas, bot, open, signIn, watch, seen, go, text, press, answer, portField, shot, close, ok, checks, result, judged, pill, main, fs, path, cp };
