// Shared by tester B's scripts: node t<id>.js   (REAL=1: the published test build; else results go to practice\)
// Headless Edge on the panel's own page; the API only to get ready and to read back. Node's children: windowsHide.
const { chromium } = require('E:/craft-conductor/craft-conductor/node_modules/playwright');
const { execFile, spawnSync } = require('node:child_process');
{ // "node t1259.js" does the same as "node run.js 1259" (which proves that each check can fail)
  const m = /^t(\d+)\.js$/.exec(require('node:path').basename(process.argv[1] || '')); if (m) process.exit(spawnSync(process.execPath, [require('node:path').join(__dirname, 'run.js'), m[1]], { stdio: 'inherit', windowsHide: true }).status ?? 1);
  for (const d of ['practice', 'files']) require('node:fs').mkdirSync(require('node:path').join(__dirname, d), { recursive: true });
}
const GH = !!process.env.GITHUB_ACTIONS;  // (one of GitHub's computers: nothing else runs there)
const { prove } = require('./prove.js');
if (!GH) require('node:os').setPriority(process.pid, 10);  // (below normal, and what it starts with it: the owner works on this PC)
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const PY = 'E:/craft-conductor/craft-conductor/.venv/Scripts/python.exe', HELP = 'E:/craft-conductor/helpers';
const HOME = 'E:/craft-conductor/servers/v0.31.3-win11/gate-home', BASE = 'http://127.0.0.1:30120', DIR = __dirname, FILES = path.join(DIR, 'files');
const OUT = process.env.REAL ? DIR : path.join(DIR, 'practice');
const EXE = process.env.CC_EXE || 'E:/craft-conductor/release-0.31.4-c10/craft-conductor-windows-x64.exe';
const SHA = crypto.createHash('sha256').update(fs.readFileSync(EXE)).digest('hex').slice(0, 8);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const run = (file, args, opt = {}) => new Promise((ok) => execFile(file, args, { windowsHide: true, maxBuffer: 1 << 26, ...opt }, (e, out, err) => ok({ code: e ? e.code ?? 1 : 0, out: String(out) + String(err) })));
const py = (...args) => run(PY, args);
// (this PC's address isn't written into results)
const hide = (x) => String(x).replace(/\b(192\.168|172\.(1[6-9]|2\d|3[01]))(\.\d{1,3}){2}\b/g, '<address>')
  .replace(/(\\?"?(?:token|api_key|discord_webhook|password|secret)\\?"?\s*[:=]\s*\\?")[^"\\\s]{6,}/gi, '$1<hidden>').replace(/([#/?&](?:invite|friends?|join|pair|t)[=/])[\w-]{16,}/gi, '$1<hidden>');
const log = (...a) => console.log(new Date().toTimeString().slice(0, 8), ...a.map((x) => (typeof x === 'string' ? hide(x) : x)));
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const flat = (s) => String(s || '').replace(/\s*\n\s*/g, ' / ');
const sdir = (sid, ...p) => path.join(HOME, 'servers', sid, ...p);
const modsDir = (sid) => sdir(sid, 'server', 'mods');
const sha1 = (f) => crypto.createHash('sha1').update(fs.readFileSync(f)).digest('hex').slice(0, 10);
const folder = (dir) => Object.fromEntries((fs.existsSync(dir) ? fs.readdirSync(dir) : []).filter((f) => fs.statSync(path.join(dir, f)).isFile()).sort().map((f) => [f, sha1(path.join(dir, f))]));
const mods = (sid) => folder(modsDir(sid));

// A mod's file from Modrinth: {mc, loader, nth (0 = newest), number}. Kept in files\<slug>\, checked against Modrinth's checksum.
async function dl(slug, { mc, loader = 'fabric', nth = 0, number = null, release = false } = {}) {
  const q = new URLSearchParams({ loaders: JSON.stringify([loader]), ...(mc ? { game_versions: JSON.stringify([mc]) } : {}) });
  const r = await fetch(`https://api.modrinth.com/v2/project/${slug}/version?${q}`, { headers: { 'User-Agent': 'release-testing' } });
  if (!r.ok) throw new Error(`Modrinth ${slug}: ${r.status}`);
  const list = (await r.json()).filter((x) => !release || x.version_type === 'release'), v = number ? list.find((x) => x.version_number === number) : list[nth];
  if (!v) throw new Error(`no such build of ${slug} for ${mc} ${number || nth}`);
  const f = v.files.find((x) => x.primary) || v.files[0], to = path.join(FILES, slug, path.basename(f.filename));
  if (!fs.existsSync(to)) {
    fs.mkdirSync(path.dirname(to), { recursive: true });
    const data = Buffer.from(await (await fetch(f.url)).arrayBuffer());
    if (crypto.createHash('sha1').update(data).digest('hex') !== f.hashes.sha1) throw new Error('checksum of ' + f.filename);
    fs.writeFileSync(to, data);
  }
  return { path: to, filename: path.basename(to), id: v.id, number: v.version_number, project: v.project_id, all: list };
}
// A mod with a real class, made by mkmod.py: {id, version, name, do: nothing|throw|client|tick-throw|tick-client, java, base (a real mod's file it's put into), ...}
async function madeMod(filename, spec, sub = 'made') {
  const to = path.join(FILES, sub, filename); fs.mkdirSync(path.dirname(to), { recursive: true });
  const r = await py(DIR + '/mkmod.py', to, JSON.stringify(spec)); if (r.code) throw new Error(r.out); return to;
}
// A file damaged the way the tests say: 'half' (only its first half) or 'bytes' (every 250th byte from 100 to three quarters is 255).
function damage(file, how) {
  let b = fs.readFileSync(file); if (how === 'half') b = b.subarray(0, Math.round(b.length / 2) + 1); else { b = Buffer.from(b); for (let i = 100; i < b.length * 0.75; i += 250) b[i] = 255; } fs.writeFileSync(file, b); return sha1(file);
}
// Another program that uses a port (on 127.0.0.1 only): close() gives it free again.
const holdPort = (port) => new Promise((ok, no) => { const s = require('node:net').createServer((c) => c.destroy()); s.once('error', no); s.listen({ port, host: '127.0.0.1', exclusive: true }, () => { log('another program uses port', port); ok({ close: () => new Promise((r) => s.close(() => { log('port', port, 'is free again'); r(); })) }); }); });
// A Fabric mod of my own (its fabric.mod.json only): the loader lists it as loaded. depends: {id: range}.
async function ownMod(filename, id, version = '1.0.0', depends = {}, sub = 'own') {
  const to = path.join(FILES, sub, filename);
  fs.mkdirSync(path.dirname(to), { recursive: true });
  const r = await py('-c', "import sys,zipfile\nz=zipfile.ZipFile(sys.argv[1],'w');z.writestr('fabric.mod.json',sys.argv[2]);z.close()", to,
    JSON.stringify({ schemaVersion: 1, id, version, name: id, environment: '*', depends }));
  if (r.code) throw new Error(r.out);
  return to;
}

// Someone's own build of a real mod: the same file with one more line in it, so no mod site knows it.
async function ownBuild(src, filename, note = 'own build 1', sub = 'own') {
  const to = path.join(FILES, sub, filename); fs.mkdirSync(path.dirname(to), { recursive: true }); fs.copyFileSync(src, to);
  const r = await py('-c', "import sys,zipfile\nz=zipfile.ZipFile(sys.argv[1],'a');z.writestr('own-build.txt',sys.argv[2]);z.close()", to, note);
  if (r.code) throw new Error(r.out); return to;
}

class Test {
  constructor(id) { Object.assign(this, { id, bad: [], good: [], notSeen: [], toasts: [], checks: [], facts: [], logFrom: fs.existsSync(path.join(DIR, 'panel.out')) ? fs.statSync(path.join(DIR, 'panel.out')).size : 0, unproven: [], made: [], slots: 0, shots: [], also: [] }); }
  // Each check keeps what it read (that's all the evidence is made of), and whether a wrong value would have made it fail (run.js).
  check(what, ok, detail = undefined, proof = null) {
    if (!proof) throw new Error('run it with: node run.js ' + this.id);
    const read = detail !== undefined && detail !== '' ? detail : Object.fromEntries(proof.names.map((n, k) => [n, proof.values[k]]).filter(([, v]) => ['string', 'number', 'boolean'].includes(typeof v) || (v && typeof v === 'object' && !(v instanceof RegExp) && [Object.prototype, Array.prototype].includes(Object.getPrototypeOf(v)))));
    const value = hide(flat(typeof read === 'string' ? read : JSON.stringify(read))), p = ok ? prove(proof) : null;
    this.checks.push({ what, ok: !!ok, value: value === '{}' ? '' : value }); (ok ? this.good : this.bad).push(what);
    log(ok ? '  ok  ' : '  BAD ', what, value ? '| ' + value : '');
    if (p && !p.by.length) { this.unproven.push(what); log("  CAN'T FAIL:", what, '| names', proof.names.join(', ')); } else if (p && p.not.length) log('       (a wrong value makes it fail for:', p.by.join(', ') + '; never for:', p.not.join(', ') + ')');
    return !!ok;
  }
  // Something read that isn't a yes or no: it's in the evidence as it was read.
  fact(what, value) { const v = hide(flat(typeof value === 'string' ? value : JSON.stringify(value))); this.facts.push(`read: ${what} = ${v}`); log('  read ', what, '|', v); }
  // Where a person could see a word: the messages that came up, the bell's list, the Dashboard's Activity, and the program's log.
  async traces(re, from = 0) {
    const lines = (x) => [...new Set(String(x).split('\n').map((y) => y.trim()).filter((y) => re.test(y)))].map((y) => y.slice(0, 260));
    await this.go('dashboard'); await this.page.locator('.console-view label', { hasText: 'Activity' }).click(); await sleep(600); await this.shot('activity');
    const activity = await this.page.locator('.activity-log').innerText(); await this.page.locator('#bell').click(); await sleep(900); await this.shot('bell');
    const bell = await this.page.locator('#bell-list').innerText().catch(() => ''); await this.page.keyboard.press('Escape');
    const out = fs.readFileSync(path.join(DIR, 'panel.out'));  // (begun anew when the panel was restarted: then all of it)
    return { 'pop-up messages': lines(this.said(from)), bell: lines(bell), Activity: lines(activity), 'program log': lines(out.subarray(out.length < this.logFrom ? 0 : this.logFrom).toString('utf8')) };
  }
  not(what) { this.notSeen.push(what); log('  not seen:', what); }
  async open() {
    this.browser = await chromium.launch({ headless: true, channel: 'msedge' });
    this.ctx = await this.browser.newContext({ viewport: { width: 1440, height: 950 }, locale: 'en-US', acceptDownloads: true });
    await this.ctx.exposeBinding('__toast', (_, x) => { this.toasts.push(x); log('  toast:', flat(x)); });
    await this.ctx.addInitScript(() => document.addEventListener('DOMContentLoaded', () => {
      const box = document.querySelector('#toasts');
      if (box) new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes) if (n.nodeType === 1) window.__toast(n.innerText); }).observe(box, { childList: true });
    }));
    await this.signIn();
    this.page = await this.ctx.newPage();
    this.page.on('pageerror', (e) => log('  PAGE ERROR', e.message));
    await this.page.goto(BASE + '/#servers'); await this.page.locator('#app:not(.hidden)').waitFor({ timeout: 30000 });
    // A new home's one-time question (where to keep the files), and its first-time guide: answered once.
    const folders = this.page.getByRole('button', { name: 'Use these folders' });
    if (await folders.waitFor({ timeout: 2500 }).then(() => true, () => false)) { await folders.click(); log('answered: Use these folders'); await sleep(800); }
  }
  // A second person in a private window of their own: fn runs with this.page and this.ctx being theirs.
  async as(fn, url) {
    const mine = [this.ctx, this.page]; this.ctx = await this.browser.newContext({ viewport: { width: 1440, height: 950 }, locale: 'en-US', acceptDownloads: true });
    try { this.page = await this.ctx.newPage(); await this.page.goto(url); return await fn(this.page); } finally { await this.ctx.close().catch(() => null); [this.ctx, this.page] = mine; }
  }
  async signIn() {
    const secret = fs.readFileSync(path.join(HOME, 'test-panel-password.txt'), 'utf8').trim();
    const r = await this.ctx.request.post(BASE + '/api/login', { data: { password: secret }, headers: { 'X-CRAFT-CONDUCTOR': '1' } });
    if (!r.ok()) throw new Error('sign-in: ' + r.status());
  }
  async close() { if (this.browser) await this.browser.close().catch(() => null); this.browser = null; }
  async api(method, p, body, sid = this.sid) {
    const url = BASE + (sid && !p.startsWith('/api/hub') ? `/api/servers/${sid}/${p.slice(5)}` : p);
    const r = await this.ctx.request.fetch(url, { method, headers: { 'X-CRAFT-CONDUCTOR': '1' }, ...(body !== undefined ? { data: body } : method === 'POST' ? { data: {} } : {}), timeout: 120000 });
    const t = await r.text(); let d; try { d = JSON.parse(t); } catch { d = t; }
    if (!r.ok()) throw Object.assign(new Error(`${p}: ${r.status()} ${t.slice(0, 300)}`), { status: r.status(), data: d });
    return d;
  }
  get(p, sid) { return this.api('GET', p, undefined, sid); }
  post(p, b, sid) { return this.api('POST', p, b, sid); }
  status(sid) { return this.get('/api/status', sid); }
  async until(what, fn, secs = 60, every = 700) {
    const end = Date.now() + secs * 1000; let last;
    while (Date.now() < end) { try { const x = await fn(); if (x) return x; } catch (e) { last = e; } await sleep(every); }
    throw new Error(`waited ${secs}s for: ${what}${last ? ` (${last.message.split('\n')[0]})` : ''}`);
  }
  // No job runs (a press's job had time to begin); returns the status.
  async idle(secs = 900, sid = this.sid) {
    // (an automatic check for updates may come right after a job: then the job's own result is given, not the check's)
    const t0 = Date.now() / 1000 - 5; let mine = null; const own = (s) => { const l = s.last_job; if (l && l.name !== 'update check' && l.finished > t0) mine = l; return s; };
    for (let i = 0; i < 5; i++) { await sleep(500); await this.status(sid).then(own, () => null); }
    const s = await this.until('no job', async () => { const x = own(await this.status(sid)); return !x.job && x.state !== 'starting' && x.state !== 'stopping' && x; }, secs, 700);
    return mine && s.last_job.name === 'update check' ? { ...s, last_job: mine } : s;
  }
  // ---- Minecraft slots (all testers share two), then a quiet moment
  // (quiet first, the slot after: none is held while the PC is busy; busy again by then: given back, and from the start)
  async slot(n = 1) {
    const quiet = (secs) => (GH ? Promise.resolve({ code: 0, out: "quiet: not waited for on GitHub's computer" }) : py(HELP + '/quiet.py', '75', String(secs), '5'));
    for (const end = Date.now() + 5400000; ;) {
      const q = await quiet(300);
      if (!q.code) {
        while (this.slots < n) {
          const r = await py(HELP + '/mcslot.py', 'take', 'B-' + this.id, '1800');
          if (r.code) break;
          this.slots++; log('slot:', r.out.trim());
        }
        const again = this.slots === n ? await quiet(100) : { code: 1, out: 'no free slot' };
        log(again.out.trim()); if (!again.code) return;
        await this.unslot();
      } else log(q.out.trim());
      if (Date.now() > end) throw new Error('never quiet with a free slot in 90 minutes');
    }
  }
  async unslot() { if (this.slots) { log((await py(HELP + '/mcslot.py', 'free', 'B-' + this.id)).out.trim()); this.slots = 0; } }
  // ---- servers
  async freePort() {  // (25720 to 25739 are tester B's; a failed test's server is kept, so its port is taken)
    const used = (await this.get('/api/hub', null)).servers.map((s) => Number(s.port || s.minecraft_port || (/^server-port=(\d+)/m.exec(fs.readFileSync(sdir(s.id, 'server/server.properties'), 'utf8').toString()) || [])[1]));
    for (let p = 25720; p < 25740; p++) if (!used.includes(p)) return p;
    throw new Error('no free port left of 25720 to 25739');
  }
  async make(name, loader, minecraft, more = {}) {
    for (const s of (await this.get('/api/hub', null)).servers) if (s.name === name) { log('deleting the one from before:', s.id); await this.drop(s.id, name); }
    if (!this.slots) await this.slot();  // (a new server is started once to try it: never without a slot)
    this.port = await this.freePort();
    const r = await this.post('/api/hub/create', { loader, minecraft, motd: name, port: this.port, accept_eula: true, memory_gb: 2, whitelist_off_ok: true, reach: 'home', ...more }, null);
    this.sid = r.id; this.also.push(r.id);
    const s = await this.idle(1800, r.id);
    log('made', r.id, s.state, s.loader, s.loader_version, s.minecraft, '|', flat((s.last_job || {}).message));
    this.made.push(`server "${name}": ${s.loader} ${s.loader_version || ''}, Minecraft ${s.minecraft}`);
    if (s.setup_pending || !s.minecraft) throw new Error('setup: ' + JSON.stringify(s.last_job));
    return r.id;
  }
  async drop(sid, name) {  // one of this script's own test servers
    if (!/^Test \d{4}/.test(name)) throw new Error('not a test server: ' + name);
    const s = await this.status(sid).catch(() => null);
    if (s && s.state !== 'stopped') { await this.post('/api/server/stop', {}, sid); await this.idle(300, sid); }
    await this.post('/api/hub/delete', { id: sid, delete_files: true }, null);
    await this.until('deleted', async () => !(await this.get('/api/hub', null)).servers.some((x) => x.id === sid), 120);
  }
  // ---- the page
  async go(what, sid = this.sid) {
    await this.page.keyboard.press('Escape').catch(() => null); await sleep(300);
    const to = sid ? `#s/${sid}/${what}` : `#${what}`;
    // (already on it: loaded again, as the page only looks at the folder when it's opened)
    if (await this.page.evaluate((h) => { const same = location.hash === h; location.hash = h; return same; }, to)) await this.reload();
    await this.page.waitForFunction((h) => location.hash === h && (document.querySelector('#main h1, #main .view-title') || (h === '#servers' && /New server/.test((document.querySelector('#main') || {}).innerText || ''))), to);  // (the list of servers has its heading above #main)
    await sleep(1100);
  }
  async reload() { await this.page.reload(); await this.page.locator('#app:not(.hidden)').waitFor({ timeout: 30000 }); await sleep(900); }
  async shot(name, full = false) { const f = `${this.id}-${name}.png`; await this.page.screenshot({ path: path.join(OUT, 'shots', f), fullPage: full, mask: this.page.url().includes('/friends') ? [this.page.locator('#main input, #main code'), this.page.getByText(/\b192\.168\.|craft-conductor:\/\//)] : [] }).then(() => this.shots.push(f)).catch((e) => log('no shot', e.message)); }
  async text(sel = '#main') { return (await this.page.locator(sel).first().innerText()).replace(/[ \t]+/g, ' '); }
  dialog() { return this.page.locator('.modal-backdrop.blur .toast-dialog').last(); }
  // The question on the page: its words, then the button pressed.
  async answer(button, secs = 8) {
    const d = this.dialog(); await d.waitFor({ timeout: secs * 1000 });
    const words = flat(await d.innerText()); log('  asked:', words, '->', String(button));
    await d.getByRole('button', { name: button, ...(button instanceof RegExp ? {} : { exact: true }) }).first().click(); await sleep(400);
    return words;
  }
  async maybe(button, secs = 3) { return this.answer(button, secs).catch(() => ''); }
  // After Add: when a mod (or one it needs) only has early builds, the program asks. Only that question is answered with yes; any other stays open.
  async early(secs = 5) { const d = this.dialog(); try { await d.filter({ hasText: /only (has|have) (alpha|beta) builds/ }).waitFor({ timeout: secs * 1000 }); } catch { return ''; } return this.answer('Add anyway'); }
  since() { return this.toasts.length; }
  said(from = 0) { return this.toasts.slice(from).join('\n'); }
  async toast(re, from = 0, secs = 20) { return this.until('message ' + re, () => this.toasts.slice(from).find((x) => re.test(x)), secs, 300); }
  // The end of the job with this name (an automatic check may come right after it, with a message of its own).
  async job(name, before, secs) {
    let mine = null;
    await this.until(`the ${name} is over`, async () => { const s = await this.status(), l = s.last_job || {}; if (l.finished !== before && l.name === name) mine = l; return !s.job && l.finished !== before && !['starting', 'stopping'].includes(s.state); }, secs, 400);
    if (!mine) { const l = (await this.status()).last_job || {}; log('  (only the message of another job was there:', l.name + ')'); mine = l; } return mine;
  }
  // Start, as a person: the button at the top. Returns {state, message, problem}. (take the slot first)
  async start(secs = 900) {
    await this.go('dashboard'); const from = this.since();
    const before = ((await this.status()).last_job || {}).finished;
    await this.page.locator('#btn-start').click(); await this.maybe('Start anyway', 2);
    const j = await this.job('start', before, secs);
    await sleep(3500);
    const s = await this.status(), problem = await this.problem();
    const r = { state: s.state, message: j.message || '', ok: j.ok, problem, said: this.said(from) };
    log('start ->', r.state, '|', flat(r.message).slice(0, 500)); if (problem) log('  Dashboard:', flat(problem).slice(0, 700));
    return r;
  }
  async stop() {
    if ((await this.status()).state === 'stopped') return;
    await this.go('dashboard'); await this.page.locator('#btn-stop').click(); await this.maybe('Stop', 2);
    const s = await this.idle(300); if (s.state !== 'stopped') throw new Error('not stopped: ' + s.state); log('stopped');
  }
  async problem() { await this.go('dashboard'); const p = this.page.locator('#main .problem'); return (await p.count()) ? p.first().innerText() : ''; }
  async problemButtons() { return this.page.locator('#main .problem button').allInnerTexts(); }
  async pressProblem(re, confirm = null) {
    const b = this.page.locator('#main .problem button').filter({ hasText: re }).first(), from = this.since();
    const label = await b.innerText(); log('press', label); await b.click(); if (confirm) await this.maybe(confirm, 3);
    await sleep(2500); await this.idle(300); return { label, said: this.said(from), now: await this.problem() };
  }
  // A button in the box, and the question it asks (answered with ``button``; none: asked is '').
  async ask(re, button) {
    const b = this.page.locator('#main .problem button').filter({ hasText: re }).first(), from = this.since(); const label = await b.innerText(); log('press', label); await b.click();
    const asked = await this.maybe(button, 4); await sleep(2000); await this.idle(300); return { label, asked, said: this.said(from) };
  }
  // The mods on the list in Manage Mods (one that was taken off and is still there says "installed" instead of having Remove).
  async listed() { await this.manage(); return (await this.rows()).filter((x) => !x.tags.includes('installed')).map((x) => x.name); }
  async type(command) { await this.go('dashboard'); await this.page.locator('.cc-console-widget .cc-cmd-wrap input').fill(command); await this.page.locator('.cc-send-btn').click(); log('typed in the console:', command); }
  // A line of the running server's log since ``from`` (its length then).
  async logged(re, from = 0, secs = 30) { return this.until('log ' + re, () => { const m = re.exec(this.serverLog().slice(from)); return m && m[0]; }, secs, 500).catch(() => ''); }
  // The Dashboard's console box filled in, and Enter pressed the moment the server's new log says Done. press: what starts it (called
  // once the box is filled). Returns the job that ran at that moment ('' when it was over).
  async atDone(command, press, secs = 420) {
    await this.go('dashboard'); const old = this.serverLog().slice(0, 300); await press(); const box = this.page.locator('.cc-console-widget .cc-cmd-wrap input'); await box.waitFor();
    await this.until('Done in the new log', async () => { const s = this.serverLog(); return s.slice(0, 300) !== old && / Done \(/.test(s); }, secs, 60);
    await box.fill(command); await box.press('Enter'); const s = await this.status(), job = s.job ? s.job.name || 'a job' : ''; log('typed', command, 'as it said Done; the job then:', job || 'over', '| state', s.state); return job;
  }
  // The answer that a page's own press gives: what it says while something else is going on.
  async pressed(what) { const from = this.since(); await what(); await sleep(1800); return this.said(from); }
  // Waits until the server has given up restarting: what it said then.
  async givesUp(from, secs = 900) {
    const w = await this.until('it gives up', async () => (await this.events()).slice(from).reverse().find((x) => /not restarting/i.test(x)), secs, 1500); await sleep(3000); log('gave up:', flat(w).slice(0, 200)); return w;
  }
  // Puts a file in the server's folder each time it runs and the file is gone (a mod of mine that crashes on it): stop() ends that.
  feed(name) {
    let on = true, n = 0; const sid = this.sid, f = sdir(sid, 'server', name);
    (async () => { while (on) { try { if ((await this.get('/api/status', sid)).state === 'running' && !fs.existsSync(f)) { await sleep(3000); if (on && (await this.get('/api/status', sid)).state === 'running') { fs.writeFileSync(f, 'now'); log('crash', ++n, 'asked for'); } } } catch { /* the panel is busy */ } await sleep(2500); } })();
    return () => { on = false; try { fs.unlinkSync(f); } catch { /* used */ } return n; };
  }
  // The question that Start may ask outside the server's hours is left to the caller.
  async settings(values, sid = this.sid) { return this.post('/api/settings', values, sid); }
  toml(change = null, sid = this.sid) { const f = sdir(sid, 'craft-conductor.toml'), s = fs.readFileSync(f, 'utf8'); if (change) { const n = change(s); if (n === s) throw new Error('nothing changed in craft-conductor.toml'); fs.writeFileSync(f, n); } return s; }
  // Updates: another version of the modpack (its name), up to the press on Update the pack; the caller waits.
  async pack(re) {
    await this.go('updates'); await this.page.getByRole('button', { name: 'Look for a new version of the pack' }).click(); const sel = this.page.getByLabel('Version of the pack'); await sel.waitFor({ timeout: 60000 });
    const label = (await sel.locator('option').allInnerTexts()).find((x) => re.test(x)); await sel.selectOption({ label }); await this.page.getByRole('button', { name: 'See what changes' }).click();
    const go = this.page.getByRole('button', { name: 'Update the pack' }); await go.waitFor({ timeout: 90000 }); const what = flat(await this.text()); await go.click(); return { label, what, asked: await this.answer('Update the pack') };
  }
  // The tests with CurseForge as the source need a program file with its key (the published build).
  // DRY=1: a rehearsal of the script itself without a key: CurseForge is picked as the source (its question for a key is looked at),
  // then Modrinth answers instead. Its line in results.jsonl says "dry" and never counts as a result.
  // Access from other devices (an invite needs it): the panel answers on the whole network then, so only on GitHub's throwaway computer, never on a person's own.
  async network(on) {
    if (!GH) throw new Error("an invite needs access from other devices, which opens the panel to the network: this part runs only on GitHub's computer");
    await this.post('/api/hub/network', { enabled: on }, null); await this.post('/api/hub/network/apply', {}, null).catch((e) => log('  apply:', e.message)); await sleep(4000);
    await this.until('access from other devices is ' + (on ? 'on' : 'off'), async () => { const r = await this.get('/api/hub/remote', null).catch(() => null); return r && r.configured === on && r.running_on_network === on; }, 90, 1000); await this.reload();
  }
  async needsCurseForge() { const k = await this.get('/api/hub/curseforge', null); if (!k.set && !process.env.DRY) throw new Error('needs a CurseForge key: this program file has none'); }
  async pickSource(b, source) {
    await b.getByLabel('Source').selectOption(source); await sleep(1200); if (source !== 'curseforge' || !process.env.DRY) return;
    const asks = await b.getByText('CurseForge needs an API key').count(); log('  dry: CurseForge picked;', asks ? 'it asks for a key' : 'no question for a key'); await b.getByLabel('Source').selectOption('modrinth'); await sleep(1200);
  }
  // The mod browser, open on this server: search for n and tick it (the first result with that name).
  async modBrowser(source = null) { await this.go('mods'); await this.page.locator('#main .source-buttons button', { hasText: /Download (mods|plugins)/ }).click(); const b = this.page.locator('.mod-browser'); await b.waitFor(); if (source) await this.pickSource(b, source); return b; }
  async tick(b, n) { await b.locator('input[type=search]').fill(n); await sleep(1500); const box = await this.boxOf(b, n); await box.check(); await sleep(1200); return box; }
  // The box of the result with this name, or, when there's none, of the first one named "<n> (…)" ("Zoomify (Zoom)").
  async boxOf(b, n) {
    const exact = b.getByLabel(`Select ${n}`, { exact: true }).first(), longer = b.getByLabel(new RegExp('^Select ' + esc(n) + ' [(\\[]')).first();
    await exact.or(longer).first().waitFor({ timeout: 30000 }); await sleep(800); if (await exact.count()) return exact; log('  picked by the start of its name:', await longer.getAttribute('aria-label')); return longer;
  }
  // Settings: a box by its words, then Save.
  async setting(label, value) {
    await this.go('settings'); const f = this.page.locator('#main form').getByLabel(label).first(); await f.waitFor(); const from = this.since(); await f.fill(String(value)); await f.dispatchEvent('change');
    await this.page.locator('#main').getByRole('button', { name: /^Save/ }).first().click(); await this.maybe(/^(Yes|Save|Keep)/, 2); await sleep(2000); return this.said(from);
  }
  // Settings -> Replace the world: a .zip uploaded, and the question answered (when it comes to one).
  async world(zip) {
    await this.go('settings'); await this.page.getByRole('button', { name: 'Replace the world…' }).click(); const d = this.page.locator('#pick-world'); await d.waitFor(); await d.locator('input[type=file]').setInputFiles(zip);
    return this.maybe('Replace', 60);
  }
  // Settings -> Export server…: the .zip it made.
  async exported() {
    const had = (await this.get('/api/export')).exports.map((x) => x.name); await this.go('settings'); await this.page.getByRole('button', { name: 'Export server…' }).click(); await this.answer('Export'); await sleep(2000); await this.idle(600);
    const r = await this.get('/api/export'), one = r.exports.find((x) => !had.includes(x.name)); if (!one) throw new Error('no export was made'); return path.join(r.folder, one.name);
  }
  // Servers -> Import a server… -> Another file…
  async importServer(zip) {
    await this.go('servers', null); await this.page.getByRole('button', { name: 'Import a server…' }).click(); const d = this.page.locator('#exports-list'); await d.waitFor(); const pick = this.page.waitForEvent('filechooser'); await d.getByRole('button', { name: 'Another file…' }).click(); await (await pick).setFiles(zip); await sleep(1500);
    await this.until('the import is over', async () => this.page.getByRole('button', { name: 'Import a server…' }).isEnabled().catch(() => true), 600, 1000);
  }
  // Mods -> Mod config files, as text.
  async configs() { await this.go('mods'); const c = this.page.locator('#main .card').filter({ has: this.page.getByText('Mod config files') }).last(); return (await c.count()) ? flat(await c.innerText()) : ''; }
  async doctor() {  // Check my setup, as text
    await this.go('dashboard'); await this.page.locator('#main button', { hasText: 'Check my setup' }).click(); const d = this.page.locator('#doctor .doctor-list').first(); await d.locator('li').first().waitFor({ timeout: 60000 }); await this.until('the check is over', async () => !/^\s*Checking…\s*$/.test(await d.innerText()), 90); await sleep(1500); return flat(await d.innerText());
  }
  async autoUpdate(on) {  // Settings → Auto-update
    await this.go('settings'); const box = this.page.locator('#main label.check-row', { hasText: 'Auto-update' }).locator('input[type=checkbox]').first();
    await box.waitFor({ timeout: 15000 });
    if ((await box.isChecked()) !== on) { await box.setChecked(on); await sleep(300); const from = this.since(); await this.page.locator('#main').getByRole('button', { name: /^Save/ }).first().click(); await this.toast(/saved/i, from); }
    const now = (await this.get('/api/settings')).auto_upgrade; if (now !== on) throw new Error('Auto-update is ' + now); log('Auto-update', on ? 'on' : 'off');
  }
  // ---- Manage Mods (the drawer on the Mods page)
  async manage() {
    await this.go('mods'); await this.page.locator('#main .mod-summary button', { hasText: /Manage (Mods|Plugins)/ }).click();
    await this.page.locator('.mod-manager-drawer').waitFor(); await sleep(500);
  }
  async rows() {
    return this.page.locator('.mod-manager-row').evaluateAll((els) => els.map((e) => ({ key: e.dataset.key, name: e.querySelector('.mod-manager-name strong').innerText,
      side: ((e.querySelector('.side-tag') || {}).innerText || '').replace(/\s*▾\s*/, '').trim().toLowerCase().replace(/^./, (x) => x.toUpperCase()), tags: [...e.querySelectorAll('.tag')].map((x) => x.innerText.toLowerCase()), text: e.innerText.replace(/\s*\n\s*/g, ' / ') })));
  }
  row(name, nth = 0) { return this.page.locator('.mod-manager-row').filter({ has: this.page.locator('.mod-manager-name strong', { hasText: name instanceof RegExp ? name : new RegExp('^' + esc(name) + '$', 'i') }) }).nth(nth); }
  async remove(name, friends = null) {
    await this.manage(); const from = this.since(); await this.row(name).getByRole('button', { name: 'Remove', exact: true }).click();
    const asked = await this.answer('Remove'); await sleep(1800);
    if (friends !== null) await this.maybe(friends ? "Remove from friends' mods" : 'Cancel', 4);
    await sleep(1200); return { asked, said: this.said(from) };
  }
  async side(name, to) {
    await this.manage(); const from = this.since(), tag = this.row(name).locator('.side-tag');
    await tag.click(); await this.page.locator('#side-menu .side-item').filter({ has: this.page.locator('strong', { hasText: new RegExp(`^${to}$`) }) }).click();
    await sleep(2500); return { said: this.said(from), now: (await tag.innerText().catch(() => '')).replace(/\s*▾\s*/, '').trim().toLowerCase().replace(/^./, (x) => x.toUpperCase()) };
  }
  async press(name, button, nth = 0) { await this.manage(); const from = this.since(); await this.row(name, nth).getByRole('button', { name: button, exact: true }).click(); await sleep(1800); return this.said(from); }
  async version(name, pick) {  // Change version: pick(the options' texts) -> the one to use
    await this.manage(); const r = this.row(name); await r.locator('button.mod-version, button:has-text("Change version")').first().click();
    const sel = r.locator('.version-picker select'); await sel.waitFor({ timeout: 30000 });
    const all = await sel.locator('option').allInnerTexts(), want = typeof pick === 'function' ? pick(all) : all.find((x) => x.includes(pick));
    log('  version:', want); if (!want) throw new Error('that version is not offered: ' + all.slice(0, 6).join(' / ')); await sel.selectOption({ label: want }); const from = this.since();
    await r.getByRole('button', { name: 'Use this version' }).click(); await sleep(1800); return { picked: want, all, said: this.said(from) };
  }
  // The mod browser's own search, asked directly (for looking up which mods suit a test): a page of results for this server.
  async find(source, q = '', { sort = 'relevance', offset = 0 } = {}) { return this.get('/api/browse/search?' + new URLSearchParams({ source, type: 'mod', q, sort, offset: String(offset) })); }
  // (looking through CurseForge for a mod that fits a test is not done any more: it's every user's key. Name the mods in the test.)
  // Mods → Download mods: search each, tick it, Add selected mods.
  async download(names, { early = false, source = null } = {}) {
    await this.go('mods'); await this.page.locator('#main .source-buttons button', { hasText: /Download (mods|plugins)/ }).click();
    const b = this.page.locator('.mod-browser'); await b.waitFor();
    if (source) await this.pickSource(b, source);
    if (early) await b.locator('.early-opt input').check();
    for (const n of names) {
      await b.locator('input[type=search]').fill(n); await sleep(1200);
      const box = await this.boxOf(b, n); await box.check(); await sleep(1500);
    }
    const foot = flat(await b.locator('.browse-footer').innerText()); log('  picked:', foot); const from = this.since();
    await b.getByRole('button', { name: /^Add selected/ }).click();
    if (early) await this.maybe(/^(Add|Yes|OK|Use)/, 4); else if (/only (has|have) (alpha|beta) builds/.test(foot)) await this.early();
    await this.toast(/Added \d|skipped/, from, 60); await sleep(1500); return { foot, said: this.said(from) };
  }
  async local(files) { await this.go('mods'); const from = this.since(); await this.page.locator('#main .source-buttons input[type=file]').setInputFiles(files); await sleep(3500); return this.said(from); }  // Mods → Local files
  async saveList(name) { await this.go('mods'); const from = this.since(); await this.page.getByLabel('Name of the saved mod list').fill(name); await this.page.getByRole('button', { name: 'Save the current mods' }).click(); await sleep(1500); return this.said(from); }
  async lists() { return (await this.get('/api/modsets')).sets.map((x) => x.name); }
  async switchList(name, install) {
    await this.go('mods'); const from = this.since();
    await this.page.locator('#main li').filter({ has: this.page.locator('strong', { hasText: new RegExp('^' + esc(name) + '$') }) }).getByRole('button', { name: 'Switch to it' }).click();
    await this.answer('Switch'); await sleep(1500); const q = await this.maybe(install ? 'Install now' : 'Cancel', 6);
    if (install && !q) throw new Error('it did not ask to install'); if (install) await this.idle(900); await sleep(1500); return this.said(from);
  }
  // ---- Updates: Check now, then Apply update (when there is one)
  async look() { await this.go('updates'); await this.page.getByRole('button', { name: 'Check now' }).first().click(); await this.idle(300); await this.go('updates'); return this.text(); }
  async update({ wait = true } = {}) {
    const page = await this.look(), apply = this.page.getByRole('button', { name: 'Apply update', exact: true });
    if (!(await apply.count()) || await apply.isDisabled()) { log('nothing to update:', flat(page).slice(0, 200)); return { page, applied: false, message: '', said: '' }; }
    const from = this.since(), before = ((await this.status()).last_job || {}).finished; await apply.click(); await this.maybe('Update', 4);
    if (!wait) return { page, applied: true };
    const j = await this.job('update', before, 900); await sleep(1500); const s = await this.idle(900); log('update ->', s.state, '|', flat(j.message));
    return { page, applied: true, ok: j.ok, message: j.message || '', state: s.state, said: this.said(from) };
  }
  async events() { return (await this.get('/api/events?since=0')).events.map((e) => e.message); }
  // The time as in a backup's name: only one with a later name was made since.
  stamp() { const d = new Date(), p = (n) => String(n).padStart(2, '0'); return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`; }
  async backups() { return (await this.get('/api/backups')).backups; }
  serverLog(sid = this.sid) { try { return fs.readFileSync(sdir(sid, 'server', 'logs', 'latest.log'), 'utf8'); } catch { return ''; } }
  async friends() { await this.go('friends'); await sleep(2500); return hide(await this.text()); }
  // A friend's setup with the program file itself: hidden, its own Minecraft folder and account folders, no launcher, the
  // browser stub. (It writes the program's own craft-conductor:// key, as on any friend's PC: agreed with the main agent, who puts the
  // key back.) The invite is never logged. Returns what it said, and the mods it put there.
  async friend(who, sid = this.sid) {
    const c = await this.get('/api/client', sid), link = (c.links || {}).local; if (!link) throw new Error('no invite link');
    const code = link.split('#')[1].split('/')[0], home = path.join(DIR, 'friends', `${this.id}-${who}`), mc = path.join(home, 'minecraft');
    for (const d of ['cc', 'appdata', 'user', 'pf', 'pf86']) fs.mkdirSync(path.join(home, d), { recursive: true }); fs.mkdirSync(mc, { recursive: true });
    fs.writeFileSync(path.join(mc, 'launcher_profiles.json'), JSON.stringify({ profiles: {}, settings: {}, version: 3 }));  // (as the Minecraft Launcher leaves there after a first sign-in)
    const env = { ...process.env, CRAFT_CONDUCTOR_HOME: path.join(home, 'cc'), APPDATA: path.join(home, 'appdata'), LOCALAPPDATA: path.join(home, 'appdata'), USERPROFILE: path.join(home, 'user'),
      ProgramFiles: path.join(home, 'pf'), 'ProgramFiles(x86)': path.join(home, 'pf86'), BROWSER: path.join(HELP, 'stub', 'stub.exe'), STUB_LOG: path.join(home, 'opened.log') };
    const r = await run(EXE, ['join', '--yes', '--no-launcher', '--minecraft-dir', mc, code], { env, timeout: 300000 });
    const out = r.out.split(code).join('(invite)').replace(/\b\d+\.\d+\.\d+\.\d+\b/g, '(address)'), root = path.join(mc, 'craft-conductor');
    const game = fs.existsSync(root) ? fs.readdirSync(root).map((d) => path.join(root, d)).find((d) => fs.statSync(d).isDirectory() && fs.existsSync(path.join(d, 'mods'))) : null;
    const got = game ? folder(path.join(game, 'mods')) : {}; log(`friend ${who}: exit ${r.code},`, Object.keys(got).join(', ') || 'no mods'); if (r.code) log(flat(out).slice(-600));
    return { code: r.code, out, mods: got, game };
  }
  // The same friend with Prism instead (its folder, a stub in the place of its program), on the friend's page, as a person: only Prism ticked, a shader picked when asked for.
  async prismFriend(who, { shader = '', here = (x) => x, sid = this.sid } = {}) {
    const c = await this.get('/api/client', sid), link = here((c.links || {}).local || ''), home = path.join(DIR, 'friends', `${this.id}-${who}`), w = (...p) => path.join(home, ...p), prism = w('_appdata', 'PrismLauncher');
    for (const d of ['home', '_appdata/.minecraft', '_appdata/PrismLauncher/instances', '_local/Programs/PrismLauncher', '_user', 'pf', 'pf86']) fs.mkdirSync(w(d), { recursive: true });
    fs.copyFileSync(path.join(HELP, 'stub', 'stub.exe'), w('_local', 'Programs', 'PrismLauncher', 'prismlauncher.exe')); fs.writeFileSync(path.join(prism, 'prismlauncher.cfg'), '[General]\nConfigVersion=1.2\nInstanceDir=instances\n');
    const env = { ...process.env, CRAFT_CONDUCTOR_HOME: w('home'), APPDATA: w('_appdata'), LOCALAPPDATA: w('_local'), USERPROFILE: w('_user'), ProgramFiles: w('pf'), 'ProgramFiles(x86)': w('pf86'), BROWSER: path.join(HELP, 'stub', 'stub.exe'), STUB_LOG: w('opened.log') };
    const p = require('node:child_process').spawn(EXE, ['join', link], { env, cwd: home, windowsHide: true, stdio: 'ignore' }), url = () => { try { const d = JSON.parse(fs.readFileSync(w('_appdata', '.minecraft', 'craft-conductor', 'join-running.json'), 'utf8')); return `http://127.0.0.1:${d.port}/${d.token}/`; } catch { return ''; } };
    const page = await this.page.context().browser().newPage({ locale: 'en-US', viewport: { width: 1280, height: 950 } });
    try {
      await this.until("the friend's page", url, 90, 400); await page.goto(url()); await page.waitForSelector('input[name=launcher]', { timeout: 60000 }); for (const x of await page.locator('input[name=launcher]').all()) await x.setChecked((await x.getAttribute('value')) === 'prism');
      if (shader) { await page.getByRole('button', { name: 'Shaders' }).click(); const j = page.locator('.jpanel'); await j.waitFor(); await j.locator('input[type=search]').fill(shader); const row = j.locator('.result', { has: page.locator('.name', { hasText: shader }) }).first(); await row.waitFor({ timeout: 150000 }); await sleep(1500); await row.locator('input[type=checkbox]').check(); await sleep(2500); await j.getByRole('button', { name: /^Add selected/ }).click(); await sleep(6000); await j.getByRole('button', { name: 'Done' }).click(); }
      await page.getByRole('button', { name: 'Add to my launchers' }).click(); await sleep(1500);
      for (let i = 0; i < 600; i++) { if (await page.locator('.modal-backdrop').count()) { log('  asked:', flat(await page.locator('.modal-backdrop').innerText()).slice(0, 300)); await page.locator('.modal-backdrop button').first().click(); } if (!(await page.evaluate(() => setupRunning)) && (await page.locator('#results > ul > li').count())) break; await sleep(1000); }
      const said = flat(await page.locator('#results').innerText()); await page.screenshot({ path: path.join(OUT, 'shots', `${this.id}-prism-friend.png`), fullPage: true }); const i = fs.readdirSync(path.join(prism, 'instances')).find((x) => /^craft-conductor-/.test(x)), g = path.join(prism, 'instances', i || '?', '.minecraft'), list = (x) => (fs.existsSync(path.join(g, x)) ? fs.readdirSync(path.join(g, x)) : []);
      log('friend in Prism:', said.slice(0, 200)); return { said, prism, mods: i ? folder(path.join(g, 'mods')) : {}, shaders: list('shaderpacks').filter((x) => x.endsWith('.zip')) };
    } finally { const u = url(); if (u) await fetch(u + 'api/quit', { method: 'POST', body: '{}', headers: { 'X-CRAFT-CONDUCTOR': '1', 'Content-Type': 'application/json' } }).catch(() => {}); await page.close(); for (let i = 0; i < 40 && p.exitCode === null; i++) await sleep(500); if (p.exitCode === null) p.kill(); }
  }
  // ---- this server's Java, and the panel itself
  // The server's own Java, by the note the program keeps of each start (server-process.json; its command line names no folder of the server). One seen before is looked for
  // too, by its number and the moment it began, as the note goes when the program thinks it has ended.
  async javas(sid = this.sid) {
    this.seen ??= {}; const seen = this.seen[sid] ??= new Map(); let noted = 0;
    try { noted = Number(JSON.parse(fs.readFileSync(sdir(sid, '.craft-conductor', 'server-process.json'), 'utf8')).pid) || 0; } catch { /* (none runs) */ }
    const ask = [...new Set([...seen.keys(), noted])].filter(Boolean); if (!ask.length) return [];
    const r = await run('powershell', ['-NoProfile', '-Command', `Get-CimInstance Win32_Process -Filter "Name='java.exe'" | Where-Object { @(${ask.join(',')}) -contains $_.ProcessId } | ForEach-Object { "$($_.ProcessId)|$($_.CreationDate.Ticks)" }`]), pids = [];
    if (r.code) throw new Error('the list of processes could not be read: ' + r.out.slice(0, 200));
    for (const l of r.out.split(/\r?\n/)) { const [pid, began] = l.trim().split('|'), n = Number(pid); if (!n) continue; if (n === noted && !seen.has(n)) seen.set(n, began); if (seen.get(n) === began) pids.push(n); }
    return pids;
  }
  async killJava(pid) { if (!(await this.javas()).includes(pid)) throw new Error(`java ${pid} isn't this server's`); return (await run('taskkill', ['/F', '/PID', String(pid)])).out.trim(); }
  async kit(cmd, env = {}) { const r = await run(PY, cmd === 'up' && env.PLAIN && GH ? [path.join(DIR, 'plainup.py')] : [HELP + '/kit0315.py', cmd, 'B'], { env: { ...process.env, ...env } }); log('kit', cmd, '|', flat(r.out.trim()).slice(-200)); if (r.code) throw new Error(r.out); return r.out; }
  async panelBack(env = {}) { await this.kit('up', env); await this.signIn(); await this.page.goto(BASE + '/#servers'); await this.page.reload(); await this.page.locator('#app:not(.hidden)').waitFor({ timeout: 30000 }); await sleep(1500); }
  record(status, stopped) {
    const dry = !!process.env.DRY; if (dry) status = 'dry: ' + status;  // (a rehearsal: its own file, never a result)
    const short = (x) => (x.length > 260 ? x.slice(0, 257) + '...' : x);
    const evidence = [hide(stopped || ''), ...this.made, ...this.checks.map((c) => `${c.ok ? 'seen' : 'NOT SO'}: ${c.what}${c.value ? ' = ' + short(c.value) : ''}`), ...this.facts].filter(Boolean).join(' | ');
    const line = { id: this.id, status, exe: SHA, evidence, bad: this.bad, good: this.good.length, not_seen: [...this.notSeen, ...this.unproven.map((x) => 'a check that nothing could make fail: ' + x)].join('; '), files: [`t${this.id}.js`, ...this.shots.map((x) => 'shots/' + x)].join(', '), at: new Date().toISOString().slice(5, 16) };
    fs.appendFileSync(path.join(OUT, dry ? 'dry.jsonl' : 'results.jsonl'), JSON.stringify(line) + '\n'); log('RESULT', status, '|', this.good.length, 'good,', this.bad.length, 'bad', this.bad.length ? JSON.stringify(this.bad) : '', '| not seen:', line.not_seen || 'nothing', stopped ? '| ' + stopped : '');
  }
  async leftJava() { for (const sid of new Set(this.also)) if ((await this.javas(sid)).length) return true; return false; }
}
// test(id, async (t) => {...}): opens the page, runs it, writes its line; whatever happens it stops its servers, frees its slot and closes the browser.
async function test(id, fn) {
  fs.mkdirSync(path.join(OUT, 'shots'), { recursive: true });
  const t = new Test(id); let crash = null;
  try { await t.open(); await fn(t); if (!t.checks.length) throw new Error('no checks were made'); } catch (e) { crash = e; log('STOPPED:', e.stack.split('\n').slice(0, 6).join('\n')); if (t.page) await t.shot('stopped'); }
  try { for (const sid of new Set(t.also)) { const s = await t.status(sid).catch(() => null); if (s && s.state !== 'stopped') { await t.post('/api/server/stop', {}, sid); await t.idle(300, sid); } } } catch (e) { log('cleaning up:', e.message); }
  if (!(await t.leftJava())) await t.unslot(); else log('A JAVA OF THIS TEST STILL RUNS: the slot stays taken');
  if (!crash && !t.bad.length && !process.env.KEEP) try {  // (nothing to look into: its servers go; a failed one's stay)
    for (const x of (await t.get('/api/hub', null)).servers) if (t.also.includes(x.id) && /^Test \d{4}/.test(x.name)) { await t.drop(x.id, x.name); log('deleted', x.id); }
  } catch (e) { log('deleting its servers:', e.message); }
  await t.close();
  t.record(crash ? 'blocked' : t.bad.length ? 'fail' : t.notSeen.length || t.unproven.length ? 'partly' : 'pass', crash ? 'the script stopped: ' + crash.message.split('\n')[0] : '');
  process.exitCode = crash || t.bad.length ? 1 : 0;
}
module.exports = { madeMod, damage, holdPort, test, Test, dl, ownMod, ownBuild, mods, folder, modsDir, sdir, sha1, sleep, run, py, log, flat, fs, path, HOME, BASE, FILES, OUT, DIR, PY, HELP };
