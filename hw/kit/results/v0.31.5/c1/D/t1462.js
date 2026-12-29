// 1462: the setup form is drawn again while someone types in it (a modpack's list is there, the newest Minecraft is known, the mods were checked again): the cursor stays, every letter counts (#845). node t1462.js   (only on GitHub's computers, after get314.js)
// The ways to the form, each with real keys, one every 80 ms, in a tab of its own:
//   pack   New server, a big modpack picked with real clicks. The browser reads the pack's list first; the form comes back with it, and is drawn again when the newest Minecraft for NeoForge is known.
//   again  the setup page of a server whose setup failed (the same pack, and Phosphor, which has no build for it: it stops before anything of Minecraft is fetched): the form is there while the pack's list still loads. The words' first case.
//   card   New server, a Quick start card pressed (Vanilla: the form is there), then another one with mods (Smooth survival), and typing right away until "Starting point: Smooth survival." has been there for two seconds: its mods are checked meanwhile, and the form is drawn again.
//   first  the card with mods as the first one: the form only comes with "Starting point", and is drawn again if one of the mods has no build for the newest Minecraft yet (they're all checked once more, for an older one).
// The answers are the program's own, unchanged. One that would come before ten keys were pressed (in the middle of the name: ten more there) waits for them (in the page: its service worker hides requests from page.route), and the evidence says how long.
// The published 0.31.4 (a home of its own, panel on 127.0.0.1:30142) goes the same ways and must lose the cursor: else this proves nothing.
const d = require('./d.js'), crypto = require('node:crypto'), fs = d.fs;
const OLD = `${d.ROOT}/release-0.31.4/craft-conductor-windows-x64.exe`, OLDSHA = 'fa7e7a7b2c3f110e82d0da858df707e3dd1dd3f9bd8876cc482eb0040fff3d72', R = `${d.D}/upd/run-1462`, home = `${R}/home`, PORT = 30142, w = (p) => d.path.win32.normalize(p);
const NAME = 'Server name (shown in the server list)', MOST = 'Max players', SEED = 'Seed', PACK = 'Cobblemon Official Modpack [NeoForge]', GATE = 10, EVERY = 80;

// In the page, before its own scripts: when each late answer was asked for, came and was passed on; every time the field in question is another element than before; and for every key whether the cursor was in the field.
const inPage = (hold) => {
  const T = window.T1462 = { hold, go: false, saidAt: 0, say: /Starting point: Smooth survival/, answers: [], redraws: [], keys: [], keep: null, label: '', modals: [] }, f = window.fetch, now = () => Math.round(performance.now());
  window.fetch = async (u, o) => {
    const s = String(u && u.url || u), kind = /\/api\/hub\/modpack\/preview/.test(s) ? 'list' : /\/api\/hub\/setup\/newest/.test(s) ? 'newest' : /\/api\/hub\/mods\/requires/.test(s) ? 'mods' : ''; if (!kind) return f(u, o);
    const a = { kind, asked: now() }; T.answers.push(a); const r = await f(u, o); a.came = now(); a.status = r.status; r.clone().json().then((j) => { a.says = kind === 'list' ? `${(j.mods || []).length} mods` : j.minecraft || ''; }, () => null);
    while (!T.go && (T.hold.includes(kind) || (T.hold.includes('once drawn') && T.drawn()))) await new Promise((k) => setTimeout(k, 15)); a.given = now(); return r;
  };
  T.find = () => { const l = [...document.querySelectorAll('#main label')].find((x) => x.textContent.trim().startsWith(T.label)); return l ? l.querySelector('input') : null; };
  T.drawn = () => [...document.querySelectorAll('#main label')].some((x) => /^Server name/.test(x.textContent.trim()));
  T.begin = (label) => { T.label = label; T.keep = T.find(); };
  T.what = (e) => { if (!e || e === document.body) return 'nothing'; const l = e.closest('label'); return `${e.tagName.toLowerCase()} "${(l ? l.textContent : e.getAttribute('aria-label') || e.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 45)}"`; };
  document.addEventListener('keydown', (e) => { if (T.keep) T.keys.push({ key: e.key, at: now(), on: document.activeElement === T.keep }); }, true);
  // (the form is drawn in one go: this runs right after it, before the next key)
  new MutationObserver(() => {
    if (!T.saidAt && T.say.test((document.querySelector('#toasts') || {}).textContent || '')) T.saidAt = now();
    const m = document.querySelector('.modal-backdrop'); if (m && T.keep) { const x = m.innerText.trim().slice(0, 80); if (!T.modals.includes(x)) T.modals.push(x); }
    if (!T.keep || T.keep.isConnected) return; const el = T.find(); if (!el) return; const pack = document.querySelector('#main .pack'), last = T.keys[T.keys.length - 1];
    T.redraws.push({ at: now(), typed: T.keys.length, before: !!last && last.on, on: document.activeElement === el, now: T.what(document.activeElement), caret: el.selectionStart, value: el.value, list: !pack ? '' : /Reading the modpack/.test(pack.innerText) ? 'loading' : (/Adds \d+ mods/.exec(pack.innerText) || ['no list'])[0] }); T.keep = el;
  }).observe(document, { childList: true, subtree: true });
};
// What the field must have in it, key by key, as any text field does it.
const typist = (max) => { let t = '', c = 0; return { key: (k) => { if (k === 'Backspace') { if (c) { t = t.slice(0, c - 1) + t.slice(c); c--; } } else if (k === 'ArrowLeft') c = Math.max(0, c - 1); else if (t.length < max) { t = t.slice(0, c) + k + t.slice(c); c++; } }, get text() { return t; }, get caret() { return c; } }; };
// first: the keys to begin with; then letters go on and on (a long text loses its last ten letters now and then, by Backspace) until every answer has been there for two seconds
const PHRASE = 'the big cobblemon server for all our friends and family ';
const typeThrough = async (tab, { label, first = [], digits = false, max = 59, said = false }) => {
  const gate = first.length + GATE;  // (the middle of a text: there first, then ten keys)
  const field = tab.locator('#main label', { hasText: label }).locator('input').first(); await field.waitFor({ timeout: 90000 }); await field.click(); await tab.keyboard.press('Control+A'); await tab.keyboard.press('Backspace');
  await tab.evaluate((l) => window.T1462.begin(l), label); const t = typist(max), fill = function* () { if (digits) for (let i = 0; ; i++) { yield String(1 + i % 9); yield 'Backspace'; } let back = 0; for (let i = 0; ; i++) { if (t.text.length >= max - 6) back = 10; while (back) { back--; yield 'Backspace'; } yield PHRASE[i % PHRASE.length]; } };
  const keys = (function* () { yield* first; yield* fill(); })(), t0 = Date.now(); let n = 0, s;
  for (;;) {
    const k = keys.next().value; await tab.keyboard.press(k === ' ' ? 'Space' : k); t.key(k); n++;
    if (n === gate) await tab.evaluate(() => { window.T1462.go = performance.now(); });
    if (n >= gate && n % 4 === 0) { s = await tab.evaluate((said) => { const T = window.T1462, x = performance.now(), A = T.answers.filter((a) => a.asked <= Math.max(T.go, T.saidAt)); return { waiting: A.filter((a) => !a.given).length + (said && !T.saidAt ? 1 : 0), quiet: x - Math.max(T.go, T.saidAt, ...A.map((a) => a.given || 0)) }; }, said);  // (a space beside the field presses a card, and asks for more: that isn't waited for)
       if (!s.waiting && s.quiet > 2000) break; }
    if (Date.now() - t0 > 240000) throw new Error(`still typing after four minutes: ${JSON.stringify(s)}`);
    await d.sleep(Math.max(0, t0 + n * EVERY - Date.now()));
  }
  await tab.waitForTimeout(400); const o = await tab.evaluate(() => { const T = window.T1462, el = T.find(); return { value: el.value, caret: el.selectionStart, on: document.activeElement === el, cursor: T.what(document.activeElement), answers: T.answers, redraws: T.redraws, keys: T.keys, modals: T.modals, go: T.go, saidAt: T.saidAt }; });
  const during = o.redraws.filter((r) => r.typed > 0 && r.typed < o.keys.length), lost = o.keys.filter((k) => !k.on).length;
  const late = o.answers.map((a) => `${a.kind}${a.says ? ` (${a.says})` : ''} came after ${((a.came - a.asked) / 1000).toFixed(1)} s${a.given - a.came > 50 ? `, waited ${((a.given - a.came) / 1000).toFixed(1)} s for the keys` : ', passed on at once'}`);
  return { ...o, want: t.text, wantCaret: t.caret, during, lost, late, n, stays: o.on && !lost && during.every((r) => r.on), whole: o.value === t.text, place: o.caret === null || o.caret === t.caret };
};
const modals = async (tab) => { for (let i = 0; i < 4; i++) { for (const n of ['Later', 'Use these folders', 'Got it', 'Not now']) { const b = tab.locator('.modal-backdrop').getByRole('button', { name: n, exact: true }); if (await b.count()) { d.log('a window was in the way:', n); await b.last().click().catch(() => null); } } await tab.waitForTimeout(250); } };
module.exports = { inPage, typeThrough, typist };

const PARTS = {
  name: { label: NAME },
  // nine letters, back over the last six, and on from there
  middle: { label: NAME, first: [...'my server', ...Array(6).fill('ArrowLeft')] },
  players: { label: MOST, digits: true, first: ['4'], max: 9 },
  seed: { label: SEED, max: 64 },
};
const CARDS = { card: { ...PARTS.name, said: true }, cardMiddle: { ...PARTS.middle, said: true }, first: PARTS.name };
if (require.main === module) d.main(async () => {
  if (!process.env.GITHUB_ACTIONS) throw new Error("only on GitHub's computers"); const ev = {}, notes = [];
  // one program, all its ways to the form: base, a page that's signed in, and how to ask its API
  const through = async (v, base, page, post, stat) => {
    const seen = {}, ctx = page.context(), visit = async (hash, hold) => { const tab = await ctx.newPage(); await tab.addInitScript(inPage, hold); await tab.goto(`${base}/${hash}`); await tab.waitForSelector('#app:not(.hidden)', { timeout: 60000 }); await modals(tab); return tab; };
    const say = (what, o) => { seen[what] = o; d.log(v, what, { keys: o.n, value: o.value, want: o.want, on: o.on, cursor: o.cursor, 'keys outside the field': o.lost, late: o.late, modals: o.modals }); for (const r of o.redraws) d.log('   drawn again', r); return o; };
    // New server, the pack picked with real clicks
    let tab, o; for (const [pk, part] of [['pack', PARTS.name], ['packPlayers', PARTS.players]]) {
    tab = await visit('#new', ['newest', 'mods']); const all = tab.getByRole('button', { name: 'Show all options' }); if (await all.count()) { await all.click(); await tab.waitForTimeout(800); }
    await tab.locator('#main .choice', { hasText: 'A modpack' }).first().click(); const b = tab.locator('.inpage-browser'); await b.getByLabel('Search', { exact: true }).click(); await tab.keyboard.type('Cobblemon Official Modpack', { delay: 40 }); const row = b.locator('.browse-results .result', { hasText: PACK }).first(); await row.waitFor({ timeout: 60000 }); await row.click();
    const use = b.getByRole('button', { name: 'Use this modpack' }); await use.waitFor({ timeout: 60000 }); const version = await b.getByLabel('Modpack version').evaluate((e) => ({ id: e.value, name: e.selectedOptions[0].textContent })); await use.click(); const t0 = Date.now(); await tab.waitForTimeout(300);
    const meanwhile = await tab.evaluate(() => ({ loading: /Loading modpack/.test(document.querySelector('.inpage-browser').innerText), closed: document.querySelector('#main').inert, name: !!window.T1462.find && [...document.querySelectorAll('#main label')].some((l) => /^Server name/.test(l.textContent.trim())) })); await d.shot(tab, `1462-${v}-${pk}-loading`);
    await b.waitFor({ state: 'detached', timeout: 180000 }); const sec = ((Date.now() - t0) / 1000).toFixed(1); d.log(v, 'the pack was read in', sec, 's; meanwhile', meanwhile, version); if (pk === 'pack') seen.loading = { ...meanwhile, sec, version };
    const releases = await tab.locator('#setup-version optgroup').last().locator('option').first().getAttribute('value'); o = say(pk, await typeThrough(tab, part)); o.newestDiffers = o.answers.some((a) => a.kind === 'newest' && a.says && a.says !== releases); await d.shot(tab, `1462-${v}-${pk}`); await tab.close(); } const version = seen.loading.version;
    // New server with Quick start's cards
    for (const [k, part] of Object.entries(CARDS)) {
      tab = await visit('#new', k === 'first' ? ['once drawn'] : ['newest', 'mods']); const show = tab.getByRole('button', { name: 'Show all options' }); if (await show.count()) { await show.click(); await tab.waitForTimeout(800); } const card = (n) => tab.locator('#main .choice', { hasText: n }).first(), there = () => tab.evaluate(() => window.T1462.drawn());
      if (k !== 'first') { await card('Vanilla Minecraft with friends').click(); await d.wait('the form', there, 60, 200); await tab.waitForTimeout(1500); }
      await card('Smooth survival').click(); const formAtOnce = await there(); o = say(k, await typeThrough(tab, part)); o.formAtOnce = formAtOnce; o.lateMods = o.answers.some((a) => a.kind === 'mods' && a.given > o.go); await d.shot(tab, `1462-${v}-${k}`); await tab.close();
    }
    // a server whose setup failed: its setup page, opened again for each field
    const made = await post('/api/hub/create', { loader: 'neoforge', minecraft: '1.21.1', motd: 'Test 1462', port: d.MC + 13, accept_eula: true, memory_gb: 4, whitelist_off_ok: true, reach: 'home', modpack_version: version.id, modpack_name: PACK, mods: ['phosphor'] }); await d.sleep(2000);
    const s = await d.wait('the setup to end', async () => { const x = await stat(made.id); return !x.job && x.last_job && x; }, 900, 1000); d.log(v, 'its setup:', s.setup_pending, s.state, s.last_job); if (!s.setup_pending || s.last_job.ok) throw new Error('the setup was to fail before Minecraft, and did not');
    for (const [k, part] of Object.entries(PARTS)) {
      tab = await visit(`#s/${made.id}/setup`, ['list', 'newest', 'mods']); o = say(k, await typeThrough(tab, part)); o.listCame = o.during.filter((r, i, a) => /^Adds/.test(r.list) && (i ? a[i - 1].list === 'loading' : true)).length;
      if (k === 'name') { await tab.keyboard.press('Tab'); o.tab = await tab.evaluate(() => window.T1462.what(document.activeElement)); d.log(v, 'Tab goes to', o.tab); }
      await d.shot(tab, `1462-${v}-${k}`); await tab.close();
    }
    return seen;
  };
  const times = (o) => `${o.during.length} times (after ${o.during.map((r) => r.typed).join(', ')} of ${o.keys.length} keys)`;

  // this version, on panel D
  const page = await d.open(), N = await through('new', d.BASE, page, (q, x) => d.api.post(q, x), (id) => d.status(id)); await page.context().close();
  for (const [k, what, all] of [['pack', 'the name', 'every letter is in it'], ['packPlayers', 'Max players', 'every digit is in it']]) {
    const o = N[k]; d.ok(`New server with the pack: the cursor stayed in ${what} and ${all}`, o.stays && o.whole && o.place, { value: o.value, want: o.want, cursor: o.cursor, 'drawn again': times(o), late: o.late });
    if (o.newestDiffers) d.ok(`New server with the pack, ${what}: the form was drawn again while typing`, o.during.length > 0, times(o)); else notes.push(`on New server with the pack nothing drew the form again (${what}): the newest Minecraft for NeoForge is the newest there is`);
  }
  for (const [k, what] of [['card', 'the name'], ['cardMiddle', 'the middle of the name'], ['first', 'the name, when the card is the first one pressed']]) {
    const o = N[k]; if (k !== 'first' || o.lateMods) d.ok(`Quick start card with mods, ${what}: the form was drawn again while typing`, o.during.length > 0 && !!o.saidAt, { 'drawn again': times(o), late: o.late, 'the form was there at once': o.formAtOnce }); else notes.push("after the first card nothing drew the form again: all its mods have a build for the newest Minecraft");
    d.ok(`Quick start card with mods, ${what}: the cursor stayed, and every letter is there, in its place`, o.stays && o.whole && o.place, { value: o.value, want: o.want, caret: [o.caret, o.wantCaret], cursor: o.cursor, 'keys outside the field': o.lost });
  }
  for (const [k, what] of [['name', 'the name'], ['middle', 'the middle of the name'], ['players', 'Max players'], ['seed', 'the seed']]) {
    const o = N[k]; d.ok(`${what}, while the pack's list loads: the form was drawn again while typing, by the list too`, o.during.length > 0 && o.listCame > 0, { 'drawn again': times(o), late: o.late });
    d.ok(`${what}: the cursor stayed in the field, and every ${k === 'players' ? 'digit' : 'letter'} is there, in its place`, o.stays && o.whole && o.place, { value: o.value, want: o.want, caret: [o.caret, o.wantCaret], cursor: o.cursor, 'keys outside the field': o.lost });
  }
  d.ok('Tab after that goes on to the next field, Max players', /^input "Max players/.test(N.name.tab), N.name.tab); d.ok('no window opened over the form meanwhile', Object.values(N).every((o) => !o.modals || !o.modals.length), Object.values(N).flatMap((o) => o.modals || []));

  // the published 0.31.4, the same ways
  if (crypto.createHash('sha256').update(fs.readFileSync(OLD)).digest('hex') !== OLDSHA) throw new Error('not the published 0.31.4'); fs.rmSync(R, { recursive: true, force: true }); fs.mkdirSync(home, { recursive: true });
  const base = `http://127.0.0.1:${PORT}`; let cookie = '', pw = 'PASSWORD', O; const call = async (method, q, body) => { const r = await fetch(base + q, { method, headers: { 'X-CRAFT-CONDUCTOR': '1', 'Content-Type': 'application/json', Cookie: cookie }, body: method === 'POST' ? JSON.stringify(body || {}) : undefined }), c = r.headers.getSetCookie(); if (c.length) cookie = c.map((x) => x.split(';')[0]).join('; '); const t = await r.text(); if (r.status >= 400) throw new Error(`${r.status} ${t.slice(0, 200)}`); return t ? JSON.parse(t) : {}; }, post = (q, x) => call('POST', q, x);
  const env = { ...process.env, CRAFT_CONDUCTOR_HOME: w(home), APPDATA: w(`${home}/_appdata`), BROWSER: w(`${d.ROOT}/helpers/stub/stub.exe`), STUB_LOG: w(`${R}/stub.log`) }, out = fs.openSync(`${R}/panel.out`, 'a'), p = d.cp.spawn(w(OLD), ['start', '--no-browser', '--web-port', String(PORT)], { env, cwd: w(home), windowsHide: true, stdio: ['ignore', out, out] });
  try {
    await d.wait('the panel of 0.31.4', () => fetch(base + '/').then((r) => r.ok), 90, 500); await post('/api/login', { password: pw }); const np = 'Test-' + crypto.randomBytes(18).toString('base64url') + 'aA!'; await post('/api/auth/change', { mode: 'password', secret: np }); pw = np; await post('/api/login', { password: pw }); await post('/api/notice/accept', { version: (await call('GET', '/api/notice')).version }); const v = (await call('GET', '/api/self-update')).version; d.ok('the other program is 0.31.4', v === '0.31.4', v);
    const first = await d.open({ state: 'signed-out' }); first.base = base; await first.goto(base + '/'); await first.waitForSelector('#login:not(.hidden)'); await first.fill('#login-password', pw); await first.click('#login-form button[type=submit]'); await first.waitForSelector('#app:not(.hidden)', { timeout: 30000 }); const use = first.locator('#locations').getByRole('button', { name: 'Use these folders' }); if (await use.waitFor({ timeout: 12000 }).then(() => true, () => false)) { await use.click(); await first.waitForTimeout(3000); } await modals(first);  // (what a new home asks once)
    O = await through('0.31.4', base, first, post, (id) => call('GET', `/api/servers/${id}/status`)); await first.context().close();
  } finally {
    await post('/api/hub/quit').catch(() => null); await d.wait('0.31.4 closes', () => !d.alive(p.pid), 60, 1000).catch(() => { d.log('ending', p.pid); d.run('taskkill', ['/F', '/T', '/PID', String(p.pid)]); }); await d.sleep(1500); try { fs.rmSync(home, { recursive: true, force: true }); } catch (e) { d.log('its home stays:', e.message.slice(0, 120)); }
  }
  const lost = (o) => o.during.some((r) => r.before && !r.on) && o.lost > 0 && !o.whole, how = (o) => `"${o.value}" instead of "${o.want}", the cursor went to ${(o.during.find((r) => r.before && !r.on) || { now: '?' }).now}`;
  const all = ['card', 'cardMiddle', ...(O.first.lateMods ? ['first'] : []), 'name', 'middle', 'players', 'seed'];
  for (const k of all) d.ok(`(the check can fail: 0.31.4 loses the cursor when the form is drawn again: ${k})`, lost(O[k]) && !O[k].modals.length, { how: how(O[k]), 'drawn again': times(O[k]), 'keys outside the field': O[k].lost, windows: O[k].modals });
  for (const k of ['pack', 'packPlayers']) if (O[k].newestDiffers) d.ok(`(the check can fail: 0.31.4 loses it on New server with the pack too: ${k})`, lost(O[k]) && !O[k].modals.length, { how: how(O[k]), 'drawn again': times(O[k]) }); d.log('0.31.4: Tab went to', O.name.tab);
  const one = (what, o) => `${what}: drawn again ${times(o)}, ${o.lost} keys outside the field, "${o.value}"; ${o.late.join(', ')}`;
  d.result(1462, `${PACK}, ${N.loading.version.name}, a key every 80 ms. New server, the pack picked with clicks: its list was read in ${N.loading.sec} s while the modpack browser covered the form (${N.loading.closed ? 'nothing could be typed there' : 'the form was not closed'}), then ${one('the name', N.pack)}. ${one('Max players there', N.packPlayers)}. Quick start's Smooth survival pressed after another card: ${one('the name', N.card)}. ${one('In the middle of it', N.cardMiddle)}. Pressed as the first card (the form ${N.first.formAtOnce ? 'was there at once' : 'came only with "Starting point"'}): ${one('the name', N.first)}. The setup page of a server whose setup had failed, where the form is there while the list loads: ${[['the name', N.name], ['in the middle of it', N.middle], ['Max players', N.players], ['the seed', N.seed]].map(([x, o]) => one(x, o)).join('. ')}. Tab went to ${N.name.tab}.${notes.length ? ` (${notes.join('; ')}.)` : ''} The published 0.31.4 fails it each time: ${[...['pack', 'packPlayers'].filter((k) => O[k].newestDiffers), ...all].map((k) => `${k}: ${how(O[k])}`).join('; ')}.`,
    { not_seen: '', files: 't1462.js, get314.js, shots/1462-*.png' });
});
