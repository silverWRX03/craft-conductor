// Tester A's helpers: the panel (kit0315.py), the two Minecraft slots, a headless Edge signed in to it, and the setup page by its buttons.
const { chromium } = require('E:/craft-conductor/craft-conductor/node_modules/playwright');
const { execFileSync, spawn } = require('node:child_process');
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
require('node:os').setPriority(process.pid, 10);  // (below normal, and what it starts with it: the owner works here)
const ROOT = 'E:/craft-conductor', H = ROOT + '/helpers', A = __dirname, HOME = ROOT + '/servers/v0.31.3-win11/home', SERVERS = HOME + '/servers';
const BASE = 'http://127.0.0.1:30110', REAL = !!process.env.A_REAL, OUT = REAL ? A : A + '/practice';
const TOOLS = A + '/tools', STATE = TOOLS + '/state.json';
const EXE = process.env.CC_EXE || ROOT + '/release-0.31.4-c10/craft-conductor-windows-x64.exe';
fs.mkdirSync(OUT + '/shots', { recursive: true });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = (...x) => console.log(new Date().toTimeString().slice(0, 8), ...x);
const py = (args, env = {}, ms = 300000) => execFileSync('python', args, { windowsHide: true, encoding: 'utf8', env: { ...process.env, ...env }, timeout: ms, stdio: ['ignore', 'pipe', 'pipe'] });
const proxied = { HTTPS_PROXY: 'http://127.0.0.1:30112', HTTP_PROXY: 'http://127.0.0.1:30112', NO_PROXY: '127.0.0.1,localhost', SSL_CERT_FILE: (TOOLS + '/certs/ca.pem').replaceAll('/', '\\') };
const net = (state) => fs.writeFileSync(STATE, JSON.stringify(state || {}));  // the panel's internet: {} on, {offline:true} off, {slow:{...}}
const alive = (pid) => { try { process.kill(pid, 0); return true; } catch (_) { return false; } };

// ------------------------------------------------------------ the panel
const panel = {
  proxyUp: () => {
    const f = TOOLS + '/standin.pid';
    if (fs.existsSync(f) && alive(+fs.readFileSync(f, 'utf8'))) return;
    const o = fs.openSync(TOOLS + '/standin.out', 'a');
    spawn('python', [TOOLS + '/standin.py', 'serve'], { detached: true, windowsHide: true, stdio: ['ignore', o, o] }).unref();
  },
  proxyDown: () => { const f = TOOLS + '/standin.pid'; if (fs.existsSync(f)) { try { process.kill(+fs.readFileSync(f, 'utf8')); } catch (_) {} fs.rmSync(f, { force: true }); } },
  up: async (viaProxy = true, extra = {}) => { if (viaProxy) { if (!fs.existsSync(STATE)) net(); panel.proxyUp(); await sleep(700); } const r = py([H + '/kit0315.py', 'up', 'A'], viaProxy ? { ...proxied, ...extra } : extra); log(r.trim(), viaProxy ? '(through the proxy)' : ''); },
  down: () => { const f = A + '/panel.pid'; if (fs.existsSync(f) && !alive(parseInt(fs.readFileSync(f, 'utf8'), 10))) return log('panel A: not running (its process is gone)'); log(py([H + '/kit0315.py', 'down', 'A']).trim()); },
  kill: () => log(py([H + '/kit0315.py', 'kill', 'A']).trim()),
};
const quiet = () => { try { log(py([H + '/quiet.py', '75', '300', '5'], {}, 400000).trim()); } catch (e) { log('not quiet:', String(e.stdout || e).trim()); } };
const slot = {
  take: (id, n = 1) => { for (let i = 0; i < n; i++) log(py([H + '/mcslot.py', 'take', 'A-' + id, '1500'], {}, 1600000).trim()); },
  free: (id) => log(py([H + '/mcslot.py', 'free', 'A-' + id]).trim() || 'no slot held'),
};
const written = [];
const record = (id, status, evidence, not_seen = '', files = '') => {
  written.push(Number(id));
  const exe = crypto.createHash('sha256').update(fs.readFileSync(EXE)).digest('hex').slice(0, 8);
  const line = JSON.stringify({ id, status, exe, evidence, not_seen, files });
  fs.appendFileSync(OUT + '/results.jsonl', line + '\n'); log('RESULT', line);
};

// Ports: only 25700 to 25719 are tester A's. n of them that no server of this home has; 25708 to 25711 are kept for 1264 (its own pack asks for 25709).
const PORTS = [25700, 25719];
const ports = (n) => {
  const used = new Set(); if (fs.existsSync(SERVERS)) for (const d of fs.readdirSync(SERVERS)) { const f = `${SERVERS}/${d}/server/server.properties`; if (fs.existsSync(f)) used.add(+(/^server-port=(\d+)/m.exec(fs.readFileSync(f, 'utf8')) || [])[1]); }
  const free = []; for (let p = PORTS[0]; p <= PORTS[1]; p++) if (!used.has(p) && (p < 25708 || p > 25711)) free.push(p);
  if (free.length < n) throw new Error(`only ${free.length} of tester A's ports are free`); return free.slice(0, n);
};

// ------------------------------------------------------------ the page
async function open({ phone = false, storage } = {}) {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const context = async (o = {}) => {
    const ctx = await browser.newContext({ locale: 'en-US', ...(o.phone ? { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 } : { viewport: { width: 1440, height: 950 } }) });
    const r = await ctx.request.post(BASE + '/api/login', { headers: { 'X-CRAFT-CONDUCTOR': '1' }, data: { password: fs.readFileSync(HOME + '/test-panel-password.txt', 'utf8').trim() } });
    if (!r.ok()) throw new Error('sign-in: ' + r.status());
    await ctx.addInitScript(() => { try { localStorage.setItem('craft-conductor-sounds', 'off'); } catch (_) {} window.__toasts = [];
      new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes) if (n.classList && n.classList.contains('toast')) window.__toasts.push(n.innerText); }).observe(document, { childList: true, subtree: true }); });
    const page = await ctx.newPage(); page.setDefaultTimeout(90000); page.errors = [];
    page.on('pageerror', (e) => page.errors.push(e.message));
    page.on('dialog', (d) => d.accept());
    return Object.assign(page, { ctx });
  };
  const page = await context({ phone });
  const api = async (p, body, sid) => {
    const r = await page.ctx.request.fetch(BASE + (sid ? `/api/servers/${sid}/${p.slice(5)}` : p), { method: body === undefined ? 'GET' : 'POST', headers: { 'X-CRAFT-CONDUCTOR': '1' }, ...(body === undefined ? {} : { data: body }), timeout: 120000 });
    const d = await r.json().catch(() => null); if (!r.ok()) throw Object.assign(new Error(`${p}: ${r.status()} ${JSON.stringify(d)}`), { status: r.status(), data: d }); return d;
  };
  const u = {
    browser, page, context, api, log,
    shot: async (n, p = page, full = false) => { await p.screenshot({ path: `${OUT}/shots/${n}.png`, fullPage: full }).catch((e) => log('no shot', e.message)); return n + '.png'; },
    toasts: (p = page) => p.evaluate(() => window.__toasts.slice()),
    text: (sel = '#main', p = page) => p.locator(sel).first().innerText(),
    go: async (hash, p = page) => { await p.goto(BASE + '/' + hash); await p.reload(); await (/^#servers/.test(hash) ? p.getByRole('button', { name: 'Import a server…' }) : p.locator('#main h1, #main .view-title')).first().waitFor({ timeout: 60000 }); await p.waitForTimeout(700);  // (the server list has no heading of its own there)
     
      const f = p.getByRole('button', { name: 'Use these folders', exact: true }); if (await f.count()) await f.click(); },  // (asked once, at the first start)
    status: (sid) => api('/api/status', undefined, sid),
    // ---- the setup page
    newServer: async () => {
      await u.go('#new');
      await page.locator('.setup').waitFor();
      const all = page.getByRole('button', { name: 'Show all options', exact: true });
      await page.waitForTimeout(800); if (await all.count()) await all.click();  // (the first-time guide)
      await page.getByRole('tab', { name: 'Custom setup' }).click();
      await page.getByRole('button', { name: /^Fabric:/ }).waitFor();
    },
    type: async (label) => { await page.getByRole('button', { name: new RegExp('^' + label + ':') }).click(); await page.locator('#setup-version').waitFor(); },
    version: async (v) => { await page.locator('#setup-version').selectOption(v); await page.waitForTimeout(400); },
    field: (label) => page.locator('label', { hasText: new RegExp('^' + label.replace(/[()]/g, '\\$&')) }).locator('input, select').first(),
    fill: async (o) => {
      const names = { name: 'Server name (shown in the server list)', players: 'Max players', port: 'Port (players connect to this)', seed: 'Seed' };
      for (const [k, v] of Object.entries(o)) {
        if (k === 'port' && !(+v >= PORTS[0] && +v <= PORTS[1])) throw new Error(`port ${v} isn't tester A's`);
        if (names[k]) await u.field(names[k]).fill(String(v));
        else if (k === 'difficulty') await u.field('Difficulty').selectOption(v);
        else if (k === 'gamemode') await u.field('Game mode').selectOption(v);
        else if (k === 'memory') await u.field('Memory').selectOption(String(v));
        else if (k === 'owner') await u.field('Your Minecraft name').fill(v);
        else throw new Error('no field ' + k);
      }
    },
    form: async () => ({ name: await u.field('Server name (shown in the server list)').inputValue(), players: await u.field('Max players').inputValue(), port: await u.field('Port (players connect to this)').inputValue(),
      difficulty: await u.field('Difficulty').inputValue(), gamemode: await u.field('Game mode').inputValue(), memory: await u.field('Memory').inputValue(), version: await page.locator('#setup-version').inputValue(),
      type: await page.locator('.choice.selected strong').first().innerText(), world: await u.world(), pack: await u.packShown(), eula: await page.getByLabel(/I accept the/).isChecked() }),
    advanced: async () => { const d = page.locator('details.advanced'); if (!(await d.evaluate((x) => x.open))) await d.locator('summary').click(); return d; },
    whitelist: async (on) => { const d = await u.advanced(), b = d.locator('label.prop-bool', { hasText: /^Whitelist/ }).locator('input').first(); if (on !== undefined) await b.setChecked(on); return b.isChecked(); },
    localMod: async (...files) => { await page.locator('.source-buttons input[type=file]').setInputFiles(files); await page.waitForTimeout(1200); },
    worldZip: async (zip) => {
      await page.getByRole('button', { name: /^Import a world/ }).click();
      await page.locator('#pick-world input[type=file]').setInputFiles(zip);
      await page.locator('#pick-world').waitFor({ state: 'detached', timeout: 120000 }); await page.waitForTimeout(500);
      const any = page.getByRole('button', { name: 'Use it anyway', exact: true }); if (await any.count()) await any.click();
    },
    world: async () => { const n = page.locator('.notice', { hasText: 'Minecraft upgrades an older world' }); return await n.count() ? await n.locator('strong').first().innerText() : 'New world'; },
    newWorld: async () => page.getByRole('button', { name: /^New world/ }).click(),
    packShown: async () => { const n = page.locator('.notice.pack'); return await n.count() ? (await n.locator('strong').first().innerText()) + ' ' + (await n.locator('.tag').first().innerText()) : ''; },
    // the mod browser: "Modpacks", search, the pack, its version (by a part of the version's line), Use this modpack
    pack: async (search, title, version, source = 'modrinth') => {
      await page.getByRole('button', { name: /Modpacks/ }).first().click();
      const b = page.locator('.mod-browser'); await b.waitFor();
      if (source !== 'modrinth') await b.getByLabel('Source').selectOption(source);
      await b.getByLabel('Search', { exact: true }).fill(search);
      const row = b.locator('.result', { has: page.locator('.name', { hasText: title }) }).first(); await row.waitFor({ timeout: 60000 }); await row.click();
      const sel = b.getByLabel('Modpack version'); await sel.waitFor({ timeout: 60000 });
      if (version) { const o = sel.locator('option', { hasText: version }).first(); await sel.selectOption(await o.getAttribute('value')); }
      const line = await sel.evaluate((s) => s.selectedOptions[0].textContent);
      await b.getByRole('button', { name: 'Use this modpack', exact: true }).click();
      await page.locator('.notice.pack').waitFor({ timeout: 300000 }); await page.waitForTimeout(700); return line;
    },
    noPack: async () => { await page.getByRole('button', { name: 'Remove modpack', exact: true }).click(); await page.locator('.notice.pack').waitFor({ state: 'detached' }); },
    // the mod browser: Download mods, each ticked, Add selected mods
    mods: async (list, source = 'modrinth') => {
      await page.getByRole('button', { name: /Download mods/ }).first().click();
      const b = page.locator('.mod-browser'); await b.waitFor();
      if (source !== 'modrinth') await b.getByLabel('Source').selectOption(source);
      for (const m of list) {
        const [search, title] = Array.isArray(m) ? m : [m, m];
        await b.getByLabel('Search', { exact: true }).fill(search);
        const box = b.getByLabel(`Select ${title}`, { exact: true }).first(); await box.waitFor({ timeout: 60000 }); await box.check();
      }
      await b.getByRole('button', { name: 'Add selected mods', exact: true }).click(); await b.waitFor({ state: 'detached', timeout: 60000 }).catch(() => {});
      for (let i = 0; i < 60; i++) {  // (their needs are looked up; early builds are asked about)
        const ask = page.getByRole('button', { name: /^Add (anyway|them anyway)$/ }); if (await ask.count()) await ask.first().click().catch(() => {});
        if (await page.evaluate((n) => [...setupState.mods.values()].filter((x) => x.explicit).length + setupState.clientMods.size >= n && [...setupState.mods.values()].every((x) => x.projectKey || x.bad), list.length)) break;
        await page.waitForTimeout(500);
      }
      await page.waitForTimeout(800);
    },
    manage: async () => { await page.locator('#setup-manage-mods').click(); const m = page.locator('.mod-manager-drawer').first(); await m.waitFor(); return m; },
    // until Create my server can be pressed; when the page doesn't let it be (a minute long), the words beside it, as an error
    ready: async () => { await page.getByLabel(/I accept the/).check(); const btn = page.getByRole('button', { name: 'Create my server', exact: true }); for (let i = 0; i < 120 && await btn.isDisabled(); i++) await page.waitForTimeout(500); await page.waitForTimeout(1500);
      for (let i = 0; i < 40 && await btn.isDisabled(); i++) await page.waitForTimeout(500); if (await btn.isDisabled()) throw new Error('Create my server is switched off: ' + short(await btn.locator('xpath=../..').innerText(), 500)); },
    // Create my server, as pressed; answers "Create anyway"; the new server's id (or the words that came instead)
    create: async ({ whitelistOff } = {}) => {
      await page.getByLabel(/I accept the/).check();
      const btn = page.getByRole('button', { name: 'Create my server', exact: true });
      await u.ready();
      const seen = (await u.toasts()).length; await btn.click();
      for (let i = 0; i < 600; i++) {
        const any = page.getByRole('button', { name: 'Create anyway', exact: true }); if (await any.count()) await any.click().catch(() => {});
        if (await page.getByText('Creating your server…', { exact: true }).count()) { const m = /#s\/([^/]+)\/setup/.exec(page.url()); if (m) return { id: m[1] }; }
        const t = (await u.toasts()).slice(seen).filter((x) => !/friends' (mods|download)|Added |needed by/.test(x)); if (t.length) return { said: t };
        const q = page.getByRole('alertdialog'); if (await q.count()) return { asked: await q.first().innerText() };
        await page.waitForTimeout(100);
      }
      throw new Error('Create my server: nothing happened');
    },
    // until this try of setup is over: {ok, message, step names seen}
    setupEnd: async (sid, ms = 1500000, each) => {
      const steps = new Set(), end = Date.now() + ms; let last = '';
      for (;;) {
        const s = await u.status(sid).catch(() => null);
        if (s && s.job && s.job.progress) { const p = JSON.stringify([s.job.progress.step, s.job.progress.done, s.job.progress.total]); if (p !== last) { last = p; steps.add(s.job.progress.step); } }
        if (each) await each(s);
        if (s && !s.job && s.last_job && s.last_job.name === 'set up server') return { ok: s.last_job.ok, message: s.last_job.message, state: s.state, pending: s.setup_pending, steps: [...steps] };
        if (Date.now() > end) throw new Error('setup not over: ' + JSON.stringify(s && s.job));
        await sleep(1500);
      }
    },
    make: async (o = {}) => { const c = await u.create(o); if (!c.id) throw new Error('not made: ' + JSON.stringify(c)); return { id: c.id, ...(await u.setupEnd(c.id)) }; },
    // on the setup page: take a mod off by its row's Remove in Manage Mods
    unmod: async (name) => { const m = await u.manage(); await m.locator('.mod-manager-row', { hasText: name }).first().getByRole('button', { name: /Remove/ }).first().click(); await page.waitForTimeout(500);
      const q = page.getByRole('alertdialog'); if (await q.count()) await q.getByRole('button').first().click(); await page.keyboard.press('Escape'); await m.waitFor({ state: 'detached' }); await page.waitForTimeout(400); },
    managed: async () => { if (!(await page.locator('#setup-manage-mods').count())) return []; const m = await u.manage(); const r = await m.locator('.mod-manager-row .mod-manager-name strong').allInnerTexts(); await page.keyboard.press('Escape'); await m.waitFor({ state: 'detached' }); return r; },
    running: async (sid) => { const s = await u.status(sid); return s.state === 'running' ? s : u.start(sid); },
    seed: async (sid) => { const l = await u.say(sid, 'seed', /Seed/); return (/Seed: \[(-?\d+)\]/.exec(l.join('\n')) || [])[1] || l.join(' / '); },
    // the last job there, once it's over (``since``: the status' last_job from before)
    jobEnd: async (sid, since, ms = 1200000) => { for (let end = Date.now() + ms; ;) { const s = await u.status(sid); if (!s.job && s.last_job && (!since || s.last_job.finished !== since.finished || s.last_job.name !== since.name)) return s.last_job; if (Date.now() > end) throw new Error('job not over ' + JSON.stringify(s.job)); await sleep(1000); } },
    // Updates page -> Look for a new version of the pack -> (a version) -> See what changes -> Update the pack; the job's result
    updatePack: async (sid, version, shotName) => {
      await u.go(`#s/${sid}/updates`); await page.getByRole('button', { name: 'Look for a new version of the pack' }).click();
      const sel = page.getByLabel('Version of the pack'); await sel.waitFor({ timeout: 60000 }); if (version) await sel.selectOption(await sel.locator('option', { hasText: version }).first().getAttribute('value'));
      await page.getByRole('button', { name: 'See what changes' }).click(); const go = page.getByRole('button', { name: 'Update the pack', exact: true }).first(); await go.waitFor({ timeout: 300000 });
      const changes = await page.locator('.notice', { hasText: 'Updating to' }).first().innerText(); if (shotName) await u.shot(shotName + '-changes');
      const before = (await u.status(sid)).last_job; await go.click(); await page.getByRole('alertdialog').getByRole('button', { name: 'Update the pack', exact: true }).click();
      await sleep(1500); const j = await u.jobEnd(sid, before); await u.settle(); if (shotName) await u.shot(shotName + '-result'); return { changes, ok: j.ok, message: j.message };
    },
    // Export server… on the Backups page, as it's offered; the zip's name
    exportServer: async (sid) => {
      await u.go(`#s/${sid}/backups`); await page.getByRole('button', { name: 'Export server…' }).first().click(); const before = (await u.status(sid)).last_job;
      const box = page.locator('.toast, .toast-dialog', { hasText: 'What goes in the export?' }); await box.getByRole('button', { name: 'Export', exact: true }).click(); await sleep(800); const j = await u.jobEnd(sid, before);
      if (!j.ok) throw new Error('export: ' + j.message); return j.message.replace(/^exported to /, '');
    },
    // Import a server… on the Servers page (``file``: Another file…, one from elsewhere); the new server's id
    importServer: async (name, file) => {
      await u.go('#servers'); await page.getByRole('button', { name: 'Import a server…' }).click(); const d = page.locator('#exports-list'); await d.waitFor();
      if (file) { const [c] = await Promise.all([page.waitForEvent('filechooser'), d.getByRole('button', { name: 'Another file…' }).click()]); await c.setFiles(file); }
      else await d.locator('.mod-manager-row', { hasText: name }).getByRole('button', { name: 'Import' }).click();
      const bad = page.locator('.notice.bad', { hasText: "The import didn't happen" }); await Promise.race([page.waitForURL(/#s\/[^/]+\/dashboard/, { timeout: 300000 }), bad.waitFor({ timeout: 300000 }).then(async () => { throw new Error(await bad.innerText()); })]);
      return /#s\/([^/]+)\//.exec(page.url())[1];
    },
    // a player (mineflayer, no Microsoft account) joins 127.0.0.1:port and stays; .out has what it said. The server: forBots(sid) while it's stopped
    forBots: (sid) => { const f = `${SERVERS}/${sid}/server/server.properties`; let t = fs.readFileSync(f, 'utf8'); for (const [k, v] of [['online-mode', 'false'], ['enforce-secure-profile', 'false'], ['server-ip', '127.0.0.1'], ['white-list', 'false']]) t = new RegExp(`^${k}=`, 'm').test(t) ? t.replace(new RegExp(`^${k}=.*$`, 'm'), `${k}=${v}`) : t + `${k}=${v}\n`; fs.writeFileSync(f, t); },
    bot: async (port, prefix = 'bot', version = '26.1') => { const b = spawn('node', [ROOT + '/bots/bots.js', '1', prefix, '500', String(port)], { cwd: ROOT + '/bots', windowsHide: true, env: { ...process.env, MCV: version }, stdio: ['ignore', 'pipe', 'pipe'] }); b.out = ''; for (const o of [b.stdout, b.stderr]) o.on('data', (d) => { b.out += d; });
      for (let i = 0; i < 80 && !/joined|kicked|error|left/.test(b.out); i++) await sleep(500); log('bot:', b.out.trim().split('\n').slice(-2).join(' / ')); b.joined = /joined/.test(b.out); return b; },
    // Backups page: Restore… on a backup (a part of its name; the newest by default), Roll back the whole server
    rollBack: async (sid, part = '') => { await u.go(`#s/${sid}/backups`); const row = page.locator('.backup-table tbody tr', { hasText: part }).first(); await row.waitFor(); const name = await row.locator('code').first().innerText(); const before = (await u.status(sid)).last_job;
      await row.getByRole('button', { name: 'Restore…', exact: true }).click(); await page.locator('#restore-choice .choice').first().click(); const q = page.getByRole('alertdialog'); await q.waitFor(); const asked = await q.innerText(); await q.getByRole('button', { name: /^(Roll back|Restore)$/ }).click(); await sleep(1000); const j = await u.jobEnd(sid, before); return { name, asked, ok: j.ok, message: j.message }; },
    page_text: async (hash, wait = 2500) => { await u.go(hash); await page.waitForTimeout(wait); return u.text(); },
    // the job's own words on the page: its toast, and whole in the bell
    said: async (p = page) => ({ toasts: (await u.toasts(p)).slice(-6), bell: await p.evaluate(() => bell.items.slice(0, 4).map((i) => i.more || i.text)) }),
    settle: (ms = 2500) => page.waitForTimeout(ms),
    failBox: async () => { const n = page.locator('.setup .notice.bad').first(); await n.waitFor({ timeout: 60000 }); return n.innerText(); },
    packNote: async (p = page) => { const n = p.locator('.toast, .toast-dialog', { hasText: 'The modpack has its own server settings' }); return await n.count() ? n.first().innerText() : ''; },
    // ---- the server
    dir: (sid) => `${SERVERS}/${sid}`, server: (sid) => `${SERVERS}/${sid}/server`,
    props: (sid) => Object.fromEntries(fs.readFileSync(`${SERVERS}/${sid}/server/server.properties`, 'utf8').split(/\r?\n/).filter((l) => l && !l.startsWith('#') && l.includes('=')).map((l) => [l.slice(0, l.indexOf('=')), l.slice(l.indexOf('=') + 1)])),
    say: async (sid, command, want, ms = 15000) => {
      const n = (await api('/api/console?since=0', undefined, sid)).lines.length; await api('/api/command', { command }, sid);
      for (let end = Date.now() + ms; ;) { const l = (await api('/api/console?since=0', undefined, sid)).lines.slice(n).map((x) => x.text.replace(/\x1b\[[0-9;]*m/g, '')).filter((x) => !/^> /.test(x));  // (not the command itself)
        if (l.some((x) => want.test(x)) || Date.now() > end) return l; await sleep(500); }
    },
    stop: async (sid) => { const s = await u.status(sid); if (s.state !== 'stopped') await api('/api/server/stop', {}, sid); for (let i = 0; i < 200; i++) { const x = await u.status(sid); if (x.state === 'stopped' && !x.job) return; await sleep(1500); } throw new Error('not stopped'); },
    start: async (sid) => { await api('/api/server/start', {}, sid); await sleep(2000); for (let i = 0; i < 400; i++) { const x = await u.status(sid); if (x.state === 'running' && !x.job) return x; if (!x.job && x.state !== 'starting' && i > 5 && x.state !== 'running') return x; await sleep(1500); } throw new Error('not started'); },
    // where Minecraft itself says it listened at its last start; only(): anything but 127.0.0.1 ends the server and the test (the coordinator's condition for port 59990)
    listened: (sid) => { const f = `${SERVERS}/${sid}/server/logs/latest.log`, m = fs.existsSync(f) ? [...fs.readFileSync(f, 'utf8').matchAll(/Starting Minecraft server on (\S+)/g)] : []; return m.length ? m[m.length - 1][1] : 'not in its log'; },
    only: async (sid) => { const a = u.listened(sid); log(sid, 'listened on', a); if (a === 'not in its log') return a;  // (it never got that far: nothing listens; what the setup said is the test's own check)
      if (!/^127\.0\.0\.1:\d+$/.test(a)) { await u.stop(sid).catch((e) => log(e.message)); throw new Error(`${sid} listened on ${a}, not on 127.0.0.1 only: stopped`); } return a; },
    events: async (sid) => (await api('/api/events?since=0', undefined, sid)).events.map((e) => e.message),
    remove: async (sid) => api('/api/hub/delete', { id: sid, delete_files: true }).catch((e) => log('not removed:', e.message)),
    close: async () => { if (page.errors.length) log('page errors:', page.errors); await browser.close(); },
  };
  return u;
}
// What a test does, with what must always happen after it: the browser closed, the slot given back.
// A test that breaks off gets its line too (blocked, with the message and what was read until then); ``more``: other ids that the same script writes.
const run = async (id, fn, more = []) => {
  let u; const mine = [id, ...more].map(Number).filter((x) => x); written.length = 0;
  try { u = await open(); await fn(u); }
  catch (e) { log('FAILED', id, e.message.split('\n').slice(0, 8).join('\n')); if (u) await u.shot(`t${id}_failure`); process.exitCode = 1;
    const seen = [...((u && u.notes) || []), ...check.all].map((c) => `[${c.ok ? 'ok' : 'NOT'}] ${c.what}: ${c.seen}`).join(' | '), why = short(e.message.replace(/\u001b\[\d+m/g, ''), 500); for (const x of mine) if (!written.includes(x)) record(x, 'blocked', `The script broke off: ${why}${seen ? `. Read until then: ${seen}` : ''}`, 'everything after that point', `t${id}.js, t${id}_failure.png`); }
  finally { if (u) await u.close().catch(() => {}); slot.free(id); net(); }
};
// Every file below a folder with its checksum, to compare two moments
const tree = (dir, skip = /session\.lock$/) => { const out = {}; const walk = (d, r) => { for (const e of fs.readdirSync(d, { withFileTypes: true })) { const p = d + '/' + e.name, q = r ? r + '/' + e.name : e.name;
  if (e.isDirectory()) walk(p, q); else if (!skip.test(q)) out[q] = crypto.createHash('sha1').update(fs.readFileSync(p)).digest('hex'); } }; if (fs.existsSync(dir)) walk(dir, ''); return out; };
const differ = (a, b) => [...new Set([...Object.keys(a), ...Object.keys(b)])].filter((k) => a[k] !== b[k]);
const unzip = (zip, to) => py(['-c', 'import shutil,sys; shutil.unpack_archive(sys.argv[1], sys.argv[2])', zip, to]);
// One sentence of a test: what's looked at, the value that was read, whether that value is right, and a wrong value that has to be refused (else the check can't fail: an error).
// Nothing read (undefined, null, '') is never right. ``test`` gets the value only, so what's judged is what goes in the evidence.
const short = (x, n = 420) => (typeof x === 'string' ? x : JSON.stringify(x)).replace(/\s+/g, ' ').slice(0, n);
const check = (what, seen, test, wrong) => {
  // (a faulty check doesn't end a long run: the rest goes on, but there's no result until it's put right)
  const faulty = (why) => { log('  BAD CHECK', what, '|', why); check.bad.push(`${what}: ${why}`); };
  if (typeof test !== 'function' || wrong === undefined) faulty('it needs its test and a wrong value');
  else { let passes = false; try { passes = !!test(wrong); } catch (e) { faulty("the wrong value has another shape than what's read: " + e.message); } if (passes) faulty("it can't fail"); }
  let ok = false; if (seen !== undefined && seen !== null && seen !== '') try { ok = !!test(seen); } catch (e) { log('  (the check itself: ' + e.message + ')'); }
  const said = seen === undefined || seen === null || seen === '' ? 'nothing read' : seen;
  log(ok ? '  ok ' : '  NOT', what, '|', short(said, 1200)); check.all.push({ what, ok, seen: short(said) }); return ok;
};
check.bad = [];
check.all = [];
// The line of a test, made of what its checks read. ``used``: only what was used (packs, mods, stand-ins, how something was brought about), never how it ended.
const verdict = (id, used, not_seen = '', files = '') => {
  const all = check.all; check.all = []; if (check.bad.length) throw new Error('faulty checks, so no result for ' + id + ': ' + check.bad.join(' / ')); if (!all.length) throw new Error('no checks: no result for ' + id);
  const bad = all.filter((c) => !c.ok), line = (c) => `[${c.ok ? 'ok' : 'NOT'}] ${c.what}: ${c.seen}`;
  record(id, bad.length ? 'fail' : not_seen ? 'blocked' : 'pass', `${bad.length ? `${bad.length} of ${all.length} checks NOT true. ` : ''}Used: ${used}. Read: ${[...bad, ...all.filter((c) => c.ok)].map(line).join(' | ')}`, not_seen, files);
};
// Words of a page or message, without regard to capitals (the page draws some first letters as capitals) or line ends
const flat = (x) => String(x).replace(/\s+/g, ' ').toLowerCase();
const has = (text, ...parts) => parts.every((p) => flat(text).includes(flat(p)));
const lacks = (text, ...parts) => parts.filter((p) => !flat(text).includes(flat(p)));
const same = (x, y) => JSON.stringify(x) === JSON.stringify(y);
module.exports = { proxied, ports, short, flat, has, lacks, same, tree, differ, unzip, verdict, open, run, panel, quiet, slot, record, net, sleep, log, check, py, A, OUT, HOME, SERVERS, ROOT, H, BASE, REAL, TOOLS, fs, path, alive };
