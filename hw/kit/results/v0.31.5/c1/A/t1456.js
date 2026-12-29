// 1456: Fabric 1.21.5 with ViaFabric and C2ME from Modrinth (their files have mods inside for other versions of Minecraft, and one for Java 22): setup, the first start, Check my setup; then a mod file for another Minecraft put in the mods folder by hand.
const { run, slot, quiet, log, fs, check, verdict, has, short, py } = require('./lib.js'); const crypto = require('node:crypto'); const P = require('./lib.js').ports(1), MC = '1.21.5';
// the mods inside a mod's file (and inside those): how many, and which say they want another Minecraft or a newer Java than this one's
const inside = (f) => JSON.parse(py(['-I', '-X', 'utf8', '-c', `import zipfile,sys,json,io
def look(data, depth=0):
    z = zipfile.ZipFile(io.BytesIO(data)); j = json.loads(z.read("fabric.mod.json").decode("utf-8", "replace"), strict=False) if "fabric.mod.json" in z.namelist() else {}
    out = [[depth, j.get("id"), j.get("depends", {}).get("minecraft"), j.get("depends", {}).get("java")]]
    for x in j.get("jars", []):
        if x.get("file") in z.namelist(): out += look(z.read(x["file"]), depth + 1)
    return out
print(json.dumps(look(open(sys.argv[1], "rb").read())))`, f]));
run('1456', async (u) => {
  const { page } = u; await u.newServer(); await u.type('Fabric'); await u.version(MC);
  // the two mods, with "Also show mods with only alpha/beta builds" ticked
  await page.getByRole('button', { name: /Download mods/ }).first().click(); const b = page.locator('.mod-browser'); await b.waitFor(); await b.locator('.early-opt input').check(); const picked = [];
  for (const [search, title] of [['viafabric', /^Select ViaFabric$/], ['c2me', /^Select .*(Concurrent Chunk Management Engine|C2ME).*$/]]) { await b.getByLabel('Search', { exact: true }).fill(search); const box = b.getByLabel(title).first(); await box.waitFor({ timeout: 60000 }); await box.check(); picked.push(((await box.getAttribute('aria-label')) || '').replace(/^Select /, '')); }
  await u.shot('t1456-picked'); await b.getByRole('button', { name: 'Add selected mods', exact: true }).click(); await b.waitFor({ state: 'detached', timeout: 60000 }).catch(() => {});
  for (let i = 0; i < 60; i++) { const ask = page.getByRole('button', { name: /^Add (anyway|them anyway)$/ }); if (await ask.count()) await ask.first().click().catch(() => {}); if (await page.evaluate(() => [...setupState.mods.values()].filter((x) => x.explicit).length >= 2 && [...setupState.mods.values()].every((x) => x.projectKey || x.bad))) break; await page.waitForTimeout(500); }
  await page.waitForTimeout(800); await u.fill({ name: 'Test 1456', port: P[0] }); await u.ready(); await u.shot('t1456-form', page, true); quiet(); slot.take('1456'); const { id, ...r } = await u.make(); await u.settle(3000); await u.shot('t1456-done', page, true);
  const M = u.server(id) + '/mods', files = fs.existsSync(M) ? fs.readdirSync(M).filter((f) => f.endsWith('.jar')) : [];
  check('setup, with ' + picked.join(' and '), { ok: r.ok, message: short(r.message, 900) }, (x) => x.ok === true && has(x.message, 'your server is ready'), { ok: false, message: 'the mods wouldn\'t start together' });
  const deep = files.filter((f) => /viafabric|c2me/i.test(f)).map((f) => { const l = inside(`${M}/${f}`).filter((x) => x[0] > 0); return { file: f, 'mods inside': l.length, 'for another Minecraft or Java (examples)': l.filter((x) => (x[2] && [].concat(x[2]).every((w) => /^~?\d+\.\d+(\.(\d+|x))?$/.test(w) && !/^~?1\.21(\.5|\.x)?$/.test(w))) || (x[3] && /2[2-9]/.test(JSON.stringify(x[3])))).sort((x, y) => (x[3] ? 0 : 1) - (y[3] ? 0 : 1)).slice(0, 4).map((x) => `${x[1]}: Minecraft ${JSON.stringify(x[2])}, Java ${JSON.stringify(x[3])}`) }; });
  check('their files, and the mods inside them', deep, (x) => x.length >= 2 && x.some((y) => y['for another Minecraft or Java (examples)'].length), [{ file: 'a.jar', 'mods inside': 0, 'for another Minecraft or Java (examples)': [] }]);
  if (!r.ok) { slot.free('1456'); return verdict(1456, 'ViaFabric and C2ME from Modrinth', 'everything after the setup', 't1456.js, t1456-*.png'); }
  // Check my setup on the Dashboard
  const doctor = async (shot) => { await u.go(`#s/${id}/dashboard`); await page.getByRole('button', { name: /Check my setup/ }).first().click(); const d = page.locator('#doctor'); await d.locator('.doctor-item').first().waitFor({ timeout: 120000 }); await page.waitForTimeout(800); await u.shot(shot); const l = (await d.locator('.doctor-item').allInnerTexts()).map((x) => x.replace(/\s+/g, ' ').trim()); await page.keyboard.press('Escape'); return l; };
  const s = await u.running(id); const one = await doctor('t1456-check'); check('the server', { state: s.state, says: (await u.say(id, 'list', /players online/)).slice(-1)[0] || '' }, (x) => x.state === 'running' && /players online/.test(x.says), { state: 'crashed', says: '' });
  check('Check my setup: its line about the mods, and every line that names one of these mods', { mods: one.filter((x) => has(x, 'mods work together')), 'names them': one.filter((x) => /viafabric|viaversion|c2me|concurrent chunk/i.test(x)) }, (x) => x.mods.length === 1 && /^✓/.test(x.mods[0]) && !x['names them'].length, { mods: ['✗ Mods work together ViaFabric is made for Minecraft 1.20'], 'names them': [] });
  await u.stop(id); slot.free('1456');
  // a mod's file for another Minecraft, put in the folder by hand: Lithium for 1.21.1, from Modrinth
  const h = { headers: { 'User-Agent': 'mod-test-script/1.0' } }, v = (await (await fetch('https://api.modrinth.com/v2/project/lithium/version?loaders=["fabric"]&game_versions=["1.21.1"]', h)).json())[0], f = v.files.find((x) => x.primary) || v.files[0], data = Buffer.from(await (await fetch(f.url, h)).arrayBuffer());
  if (crypto.createHash('sha1').update(data).digest('hex') !== f.hashes.sha1) throw new Error('Lithium\'s file came damaged'); fs.writeFileSync(`${M}/${f.filename}`, data); log('put in mods:', f.filename);
  const two = await doctor('t1456-check-other'); check(`Check my setup with ${f.filename} put in the mods folder`, two.filter((x) => has(x, 'mods work together')), (x) => x.length === 1 && /^✗/.test(x[0]) && has(x[0], 'lithium', 'minecraft', '1.21.5') && !/viafabric|viaversion|c2me|concurrent chunk/i.test(x[0]), ['✓ Mods work together Every mod has the mods and versions it says it needs.']);
  verdict(1456, 'ViaFabric and C2ME from Modrinth, picked with the box for alpha and beta builds ticked; Lithium for Minecraft 1.21.1 put in the mods folder by hand', '', 't1456.js, t1456-*.png'); await u.remove(id);
});
