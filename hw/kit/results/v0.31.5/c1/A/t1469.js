// 1469 (#858): PowerShell has the old mod's file open while an update replaces it: for about 3 seconds (the update goes through), then for a minute (it's undone, and the message names the file).
// The mod is Lithium: held at an older version first, then following the newest again, which makes the mod update that's ready.
const { run, slot, quiet, log, fs, check, verdict, sleep, has, short, tree, same } = require('./lib.js'); const { spawn } = require('node:child_process');
const P = require('./lib.js').ports(1);
// Open for reading, others may read too (so the backup before the update can), but not delete: as a virus scanner has it. It lets go ``seconds`` after the update's own note
// (update-in-progress.json, written just before the mods are replaced) is there. Its lines: held, began, let go; each with the time.
const hold = (file, note, seconds) => {
  const q = (x) => "'" + x.replaceAll('/', '\\').replaceAll("'", "''") + "'", now = '[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()';
  const p = spawn('powershell', ['-NoProfile', '-WindowStyle', 'Hidden', '-Command', `$f = [IO.File]::Open(${q(file)}, 'Open', 'Read', 'Read'); "held $(${now})"; $end = (Get-Date).AddMinutes(15); while (-not (Test-Path -LiteralPath ${q(note)}) -and (Get-Date) -lt $end) { Start-Sleep -Milliseconds 20 }; "began $(${now})"; Start-Sleep -Seconds ${seconds}; $f.Close(); "letgo $(${now})"`], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
  let out = ''; for (const o of [p.stdout, p.stderr]) o.on('data', (d) => { out += d; });
  const at = (w) => +(new RegExp(w + ' (\\d+)').exec(out) || [])[1] || 0;
  const until = async (w, ms) => { for (const end = Date.now() + ms; !at(w);) { if (Date.now() > end || (p.exitCode !== null && !at(w))) throw new Error(`the script that holds the file: no "${w}": ${short(out, 300)}`); await sleep(100); } return at(w); };
  return { at, until, end: () => { try { p.kill(); } catch (_) {} } };
};
run('1469', async (u) => {
  const { page } = u; let id, h; const mods = () => u.server(id) + '/mods', jars = () => fs.readdirSync(mods()).filter((x) => /^lithium.*\.jar$/i.test(x)), listed = async () => ((await u.api('/api/mods', undefined, id)).installed || []).filter((x) => /^lithium$/i.test(x.name)).map((x) => x.version).join();
  // Mods page -> Manage Mods -> the version's button -> (a version) -> Use this version
  const version = async (pick) => { await u.go(`#s/${id}/mods`); await page.locator('#main .mod-summary button', { hasText: 'Manage Mods' }).click(); await page.locator('.mod-manager-drawer').waitFor(); const r = page.locator('.mod-manager-row').filter({ has: page.locator('.mod-manager-name strong', { hasText: /^Lithium$/ }) }).first();
    await r.locator('button.mod-version, button:has-text("Change version")').first().click(); const sel = r.locator('.version-picker select'); await sel.waitFor({ timeout: 60000 }); const o = await sel.locator('option').evaluateAll((l) => l.map((x) => ({ value: x.value, text: x.textContent }))), w = pick(o); if (!w) throw new Error('no such version: ' + short(o.map((x) => x.text))); await sel.selectOption(w.value); await r.getByRole('button', { name: 'Use this version' }).click(); await u.settle(2000); log('version picked:', w.text); return w.text; };
  // Updates page -> Check now
  const look = async () => { await u.go(`#s/${id}/updates`); const b = (await u.status(id)).last_job; await page.getByRole('button', { name: 'Check now' }).first().click(); await sleep(1000); await u.jobEnd(id, b, 300000); await u.go(`#s/${id}/updates`); await u.settle(1500); return short((await u.text()).replace(/\s+/g, ' '), 260); };
  const apply = async () => { const b = (await u.status(id)).last_job, go = page.getByRole('button', { name: 'Apply update', exact: true }); await go.waitFor(); await go.click(); await page.getByRole('alertdialog').getByRole('button').last().waitFor(); await page.getByRole('alertdialog').getByRole('button', { name: /^(Update|OK|Yes)$/ }).first().click(); await sleep(500); const j = await u.jobEnd(id, b); await u.settle(1500); return { ok: j.ok, message: j.message, at: Date.now(), finished: Math.round(j.finished * 1000) || 0 }; };
  const update = async (seconds, name) => {
    const old = jars(); if (old.length !== 1) throw new Error('not one Lithium: ' + old); const before = { files: tree(mods()), list: await listed() }, page1 = await look(); await u.shot(`t1469-${name}-ready`);
    h = hold(mods() + '/' + old[0], `${u.dir(id)}/.craft-conductor/update-in-progress.json`, seconds); await h.until('held', 60000); const r = await apply(), there = fs.existsSync(mods() + '/' + old[0]); const letgo = await h.until('letgo', 120000), began = h.at('began'); await u.shot(`t1469-${name}`);
    return { ...r, page: page1, file: old[0], before, after: { files: tree(mods()), list: await listed() }, 'held after the replacing began (s)': Math.round((letgo - began) / 100) / 10, 'over before it let go': !!r.finished && r.finished < letgo, there, jars: jars() };
  };
  try {
    await u.newServer(); await u.type('Fabric'); await u.version('26.1.2'); await u.mods([['lithium', 'Lithium'], ['ferritecore', 'FerriteCore']]); await u.fill({ name: 'Test 1469', port: P[0] });
    await u.ready(); quiet(); slot.take('1469'); const m = await u.make(); id = m.id; if (!m.ok) throw new Error('not made: ' + m.message); if ((await u.status(id)).state !== 'stopped') await u.stop(id); await u.only(id);
    const newest = await listed(), older = async () => { const t = await version((o) => o.filter((x) => x.value && !/⚠/.test(x.text) && !/\(installed\)/.test(x.text) && !x.text.startsWith(newest + ' '))[0]); await look(); const r = await apply(); if (!r.ok || await listed() === newest) throw new Error(`the older version isn't in (${t}): ${r.message}`); if ((await u.status(id)).state !== 'stopped') await u.stop(id); return listed(); }, follow = () => version((o) => o.find((x) => !x.value));
    // ---- about 3 seconds
    const o1 = await older(); await follow(); const a = await update(3, 'short'); if ((await u.status(id)).state !== 'stopped') await u.stop(id); await u.only(id);
    check('a mod update is ready', { page: a.page, 'on the server': o1, newest }, (x) => has(x.page, 'Ready: mod updates') && x['on the server'] !== x.newest, { page: 'Up to date', 'on the server': '1', newest: '1' });
    check('the old file open for about 3 s from when the mods are replaced', { file: a.file, 'held after the replacing began (s)': a['held after the replacing began (s)'], 'the update was over before it let go': a['over before it let go'] }, (x) => /^lithium/i.test(x.file) && x['held after the replacing began (s)'] >= 2.8 && x['held after the replacing began (s)'] < 5 && !x['the update was over before it let go'], { file: 'lithium.jar', 'held after the replacing began (s)': 0, 'the update was over before it let go': true });
    check('the update', { ok: a.ok, message: short(a.message, 200) }, (x) => x.ok === true, { ok: false, message: '' });
    check('the server then', { version: a.after.list, files: a.jars, 'the old file': a.there ? 'there' : 'gone' }, (x) => x.version === newest && x.files.length === 1 && x['the old file'] === 'gone', { version: o1, files: ['a', 'b'], 'the old file': 'there' });
    // ---- a minute
    const o2 = await older(); await follow(); const b = await update(60, 'long'), said = await u.said(); slot.free('1469');
    check('the old file open for a minute', { file: b.file, 'held after the replacing began (s)': b['held after the replacing began (s)'], 'the update was over before it let go': b['over before it let go'] }, (x) => /^lithium/i.test(x.file) && x['held after the replacing began (s)'] >= 59, { file: 'lithium.jar', 'held after the replacing began (s)': 3, 'the update was over before it let go': false });  // (which of them is first isn't the test's: putting the backup back waits up to a minute for the file too, removal.py rename)
    check('the update is undone, and its message', { ok: b.ok, message: short(b.message, 400) }, (x) => x.ok === false && has(x.message, 'rolled back', b.file, 'open in another program'), { ok: false, message: 'Update failed and was rolled back: Access is denied' });
    check("the owner's bell", said.bell[0] || '', (x) => has(x, b.file, 'open in another program'), 'Update failed');
    check('the mods from before', { 'the list before': b.before.list, 'the list now': b.after.list, 'files before': Object.keys(b.before.files).length, 'every file the same': same(b.before.files, b.after.files) }, (x) => x['the list before'] === x['the list now'] && x['files before'] > 0 && x['every file the same'], { 'the list before': o2, 'the list now': newest, 'files before': 2, 'every file the same': false });
    verdict(1469, `Lithium ${o1} -> ${newest} on Fabric 26.1.2, both times; the other program is PowerShell, which has the file open for reading`, '', 't1469.js, t1469-*.png');
  } finally { if (h) h.end(); if (id) { await u.stop(id).catch(() => {}); await u.remove(id); } }
});
