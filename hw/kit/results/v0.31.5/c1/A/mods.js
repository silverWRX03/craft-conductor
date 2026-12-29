// A server's Mods, Players, Backups and Settings pages by their buttons, for 1443, 1445 and 1447; and the released 0.31.4.
const { slot, quiet, log, fs, py, ROOT, OUT, sleep } = require('./lib.js'); const crypto = require('node:crypto');
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), since = async (u, n) => (await u.toasts()).slice(n).map((t) => t.replace(/\s*\n\s*/g, ' '));
// a Fabric 26.1.2 server made on the setup page, and stopped
const fabric = async (u, name, port, id) => {
  await u.newServer(); await u.type('Fabric'); await u.version('26.1.2'); await u.fill({ name, port }); await u.ready(); quiet(); slot.take(id);
  const { id: sid, ...r } = await u.make(); if (!r.ok) throw new Error(`${name} wasn't made: ${r.message}`); await u.only(sid); if ((await u.status(sid)).state !== 'stopped') await u.stop(sid); slot.free(id); return sid;
};
// a mod's file of my own: only the page that says what it is (Fabric loads it, it does nothing); made here, so no site knows it
const ownJar = (file, id, name) => { const f = `${OUT}/${file}`; py(['-I', '-c', 'import zipfile,sys,json\nwith zipfile.ZipFile(sys.argv[1],"w") as z: z.writestr("fabric.mod.json",json.dumps({"schemaVersion":1,"id":sys.argv[2],"version":"1.0.0","name":sys.argv[3],"environment":"*","description":"Made by tester A for hand tests","depends":{}}))', f, id, name]); return f; };
// ---- Mods page
const drawer = (u) => u.page.locator('.mod-manager-drawer').first();
const row = (u, name) => drawer(u).locator('.mod-manager-row').filter({ has: u.page.locator('.mod-manager-name strong', { hasText: new RegExp(`^\\s*${esc(name)}\\s*$`) }) });
const manage = async (u, sid) => { await u.go(`#s/${sid}/mods`); await u.page.locator('#main').getByRole('button', { name: 'Manage Mods', exact: true }).first().click(); await drawer(u).waitFor(); await u.settle(3000); };
const rows = (u) => drawer(u).locator('.mod-manager-row').evaluateAll((els) => els.map((e) => ({ name: (e.querySelector('.mod-manager-name strong') || {}).innerText || '', side: ((e.querySelector('.side-tag') || {}).innerText || '').replace(/[▾?\s]/g, '').toLowerCase(), buttons: [...e.querySelectorAll('button:not(.side-tag)')].map((b) => b.innerText.trim()).filter(Boolean) })));
const local = async (u, sid, file) => { await u.go(`#s/${sid}/mods`); await u.settle(1500); const n = (await u.toasts()).length;
  const [c] = await Promise.all([u.page.waitForEvent('filechooser'), u.page.locator('#main .source-buttons').getByRole('button', { name: /Local files/ }).click()]); await c.setFiles(file); for (let i = 0; i < 120 && (await u.toasts()).length === n; i++) await u.settle(500); await u.settle(1500); return since(u, n); };
// the side button of a mod in Manage Mods and what's picked in its menu; what the page said then
const side = async (u, sid, name, to) => { await manage(u, sid); const n = (await u.toasts()).length; await row(u, name).first().locator('button.side-tag').click(); await u.page.locator('#side-menu .side-item').filter({ has: u.page.locator('strong', { hasText: new RegExp(`^${to}$`) }) }).click();
  for (let i = 0; i < 120 && (await u.toasts()).length === n; i++) await u.settle(500); await u.settle(3000); return since(u, n); };
// Download mods: search, tick, Add selected mods; what the page said
const download = async (u, sid, search, title) => { const { page } = u; await u.go(`#s/${sid}/mods`); await u.settle(1500); const n = (await u.toasts()).length; await page.locator('#main .source-buttons').getByRole('button', { name: /Download mods/ }).click(); const b = page.locator('.mod-browser'); await b.waitFor();
  await b.getByLabel('Search', { exact: true }).fill(search); const box = b.getByLabel(`Select ${title}`, { exact: true }).first(); await box.waitFor({ timeout: 90000 }); await box.check(); await u.settle(1500); await b.getByRole('button', { name: 'Add selected mods', exact: true }).click();
  for (let i = 0; i < 240 && (await b.count() || (await u.toasts()).length === n); i++) { const any = page.getByRole('alertdialog').getByRole('button', { name: 'Add anyway', exact: true }); if (await any.count()) await any.click().catch(() => {}); await u.settle(500); } await u.settle(2500); return since(u, n); };
// ---- Players page: a name typed, and Whitelist
const whitelist = async (u, sid, who) => { await u.go(`#s/${sid}/players`); await u.settle(1500); const n = (await u.toasts()).length; await u.page.getByLabel('Player name', { exact: true }).fill(who); await u.page.locator('#main .card', { hasText: 'Add or manage a player' }).last().getByRole('button', { name: 'Whitelist', exact: true }).click();
  for (let i = 0; i < 180 && (await u.toasts()).length === n; i++) await u.settle(500); await u.settle(1000); return since(u, n); };
const listed = (u, sid) => { const f = u.server(sid) + '/whitelist.json'; return fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, 'utf8') || '[]').map((x) => String(x.name).toLowerCase()).sort() : []; };
// ---- Backups page: Back up now; the new backup's name
const backups = async (u, sid) => (await u.api('/api/backups', undefined, sid)).backups.map((b) => b.name);
const backup = async (u, sid) => { const had = await backups(u, sid), before = (await u.status(sid)).last_job; await u.go(`#s/${sid}/backups`); await u.page.locator('#main').getByRole('button', { name: 'Back up now', exact: true }).click(); await sleep(1500); const j = await u.jobEnd(sid, before);
  const now = (await backups(u, sid)).filter((x) => !had.includes(x)); if (!j.ok || now.length !== 1) throw new Error(`Back up now: ${j.message} (${now.length} new)`); await u.settle(); return now[0]; };
// Restore... on it, Roll back the whole server: only what the question says (Cancel pressed)
const question = async (u, sid, name, shot) => { const { page } = u; await u.go(`#s/${sid}/backups`); const r = page.locator('.backup-table tbody tr', { hasText: name }).first(); await r.waitFor(); await r.getByRole('button', { name: 'Restore…', exact: true }).click(); await page.locator('#restore-choice .choice').first().click(); const q = page.getByRole('alertdialog'); await q.waitFor(); const said = await q.innerText(); await u.shot(shot); await q.getByRole('button', { name: 'Cancel', exact: true }).click(); return said; };
// Settings page: Auto-update off, and Save settings; {before, now}
const autoUpdateOff = async (u, sid) => { await u.go(`#s/${sid}/settings`); const box = u.page.locator('#main label.check-row', { hasText: 'Auto-update' }).locator('input[type=checkbox]').first(); await box.waitFor(); const before = await box.isChecked(), n = (await u.toasts()).length;
  if (before) { await box.setChecked(false); await u.page.locator('#main').getByRole('button', { name: 'Save settings', exact: true }).first().click(); for (let i = 0; i < 60 && (await u.toasts()).length === n; i++) await u.settle(500); await u.settle(1000); } return { before, now: (await u.api('/api/settings', undefined, sid)).auto_upgrade }; };
// ---- after another version made a server in this home: this build leaves a folder that it didn't make alone until nothing in it has changed for 15 s (#753). Until then the list
// says "unavailable" and why, and every page of that server goes back to the list ("there's no server with that id"). Waits on the list, as a person has to: {state, waited, meanwhile}
const takenUp = async (u, sid, shot) => { const t0 = Date.now(), said = new Set(); let s = {}; await u.go('#servers');
  for (let n = 0; Date.now() - t0 < 180000; n++) { s = (await u.api('/api/hub')).servers.find((x) => x.id === sid) || { state: 'not on the list' }; if (!['unavailable', 'not on the list'].includes(s.state)) break; said.add(`${s.state}: ${s.problem || ''}`); if (!n) await u.shot(shot); await sleep(1000); }
  return { state: s.state, 'waited (s)': Math.round((Date.now() - t0) / 1000), meanwhile: [...said] }; };
// ---- something broke off: where the page was, what it said, and its picture, before anything is closed
const broke = async (u, id, e) => { const p = u.page; log('BROKE OFF', id, String(e.message).split('\n')[0]); try { log('the page:', new URL(p.url()).hash, '|', (await u.text('#main')).replace(/\s+/g, ' ').slice(0, 700), '| messages:', (await u.toasts()).slice(-6), '| errors:', p.errors); } catch (x) { log('the page can\'t be read:', x.message.split('\n')[0]); } await u.shot(`t${id}_failure`); };
// ---- the released 0.31.4, from this project's own release page, its checksum looked at (as in t1237.js); throws when it can't be had
const OLD = ROOT + '/release-0.31.4/craft-conductor-windows-x64.exe', SUM = 'fa7e7a7b2c3f110e82d0da858df707e3dd1dd3f9bd8876cc482eb0040fff3d72', sha = (d) => crypto.createHash('sha256').update(d).digest('hex');
const old = async () => { if (!fs.existsSync(OLD)) { const repo = process.env.GITHUB_REPOSITORY; if (!repo) throw new Error('no 0.31.4 at ' + OLD); const r = await fetch(`https://github.com/${repo}/releases/download/v0.31.4/craft-conductor-windows-x64.exe`); if (!r.ok) throw new Error('0.31.4: ' + r.status);
  const d = Buffer.from(await r.arrayBuffer()); if (sha(d) !== SUM) throw new Error('0.31.4: another checksum, ' + sha(d)); fs.mkdirSync(ROOT + '/release-0.31.4', { recursive: true }); fs.writeFileSync(OLD, d); log('0.31.4 downloaded,', d.length, 'bytes'); }
  if (sha(fs.readFileSync(OLD)) !== SUM) throw new Error('0.31.4: another checksum'); return OLD; };
module.exports = { fabric, ownJar, drawer, row, manage, rows, local, side, download, whitelist, listed, backup, question, autoUpdateOff, takenUp, broke, old };
