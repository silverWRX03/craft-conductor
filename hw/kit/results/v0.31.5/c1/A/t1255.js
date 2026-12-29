// 1255: twenty real Fabric mods; the panel's processes ended the moment craft-conductor.lock.json is there; then PowerShell holding the before-install backup open.
const { run, slot, quiet, log, fs, check, verdict, panel, open, sleep, SERVERS, has } = require('./lib.js'); const { spawn, execFileSync } = require('node:child_process');
// [search, title, its id in Minecraft's own list of loaded mods]
const MODS = [['lithium', 'Lithium', 'lithium'], ['ferritecore', 'FerriteCore', 'ferritecore'], ['krypton', 'Krypton', 'krypton'], ['clumps', 'Clumps', 'clumps'], ['spark', 'spark', 'spark'], ['chunky', 'Chunky', 'chunky'], ['appleskin', 'AppleSkin', 'appleskin'], ['jade', 'Jade 🔍', 'jade'], ['simple voice chat', 'Simple Voice Chat', 'voicechat'], ['collective', 'Collective', 'collective'],
  ['konkrete', 'Konkrete', 'konkrete'], ['balm', 'Balm', 'balm'], ['let me despawn', 'Let Me Despawn', 'letmedespawn'], ['netherportalfix', 'NetherPortalFix', 'netherportalfix'], ['packet fixer', 'Packet Fixer', 'packetfixer'], ['no chat reports', 'No Chat Reports', 'nochatreports'], ['almanac', 'Almanac', 'almanac'], ['midnightlib', 'MidnightLib', 'midnightlib'], ['terralith', 'Terralith', 'terralith'], ['debugify', 'Debugify', 'debugify']];
const ps = (cmd) => execFileSync('powershell', ['-NoProfile', '-Command', cmd], { windowsHide: true, encoding: 'utf8' }).trim().split(/\s+/).filter(Boolean).map(Number);
const zz = new Int32Array(new SharedArrayBuffer(4)), READY = [(x) => x.ok === true && has(x.message, 'your server is ready'), { ok: false, message: '' }];
const P = require('./lib.js').ports(5);
run('1255', async (u) => {
  let id, late = true, tries = 0, v = u, at = {}; const all = [];
  while (late && tries < 3) {
    tries++; await v.newServer(); await v.type('Fabric'); await v.version('26.1.2'); await v.mods(MODS); await v.fill({ name: 'Test 1255 ' + tries, port: P[tries] }); await v.shot('t1255-form');
    await v.ready(); quiet(); slot.take('1255'); const c = await v.create(); if (!c.id) throw new Error(JSON.stringify(c)); id = c.id; all.push(id); const L = v.dir(id) + '/craft-conductor.lock.json', PEND = v.dir(id) + '/.craft-conductor/setup-pending';
    const pids = ps(`Get-CimInstance Win32_Process -Filter "Name='craft-conductor-windows-x64.exe'" | ? { $_.CommandLine -match '--web-port 30110' } | % { $_.ProcessId }`); let page = '';
    for (;;) { if (fs.existsSync(L)) break; const s = await v.status(id); if (!s.job && s.last_job) throw new Error('setup ended without a lock: ' + s.last_job.message); if (s.job && s.job.progress && s.job.progress.step === 'boot') break; await sleep(300); }
    page = await v.text(); for (let end = Date.now() + 600000; !fs.existsSync(L) && Date.now() < end;) Atomics.wait(zz, 0, 0, 2);  // (nothing else is done while watching: every ms counts)
    for (const p of pids) try { process.kill(p); } catch (_) {}
    late = !fs.existsSync(PEND); at = { 'its page then': (/[^\n]*starting the server once[^\n]*/i.exec(page) || ['?'])[0], 'lock there': fs.existsSync(L), 'setup-pending there': !late, 'processes ended': pids.length, try: tries }; log(at); await sleep(1500);
    const java = ps(`Get-CimInstance Win32_Process -Filter "Name='java.exe'" | ? { $_.CommandLine -match 'v0.31.3-win11.home.' -or $_.ExecutablePath -match 'v0.31.3-win11.home.' } | % { $_.ProcessId }`); at['java ended'] = java.length; for (const p of java) try { process.kill(p); } catch (_) {}
    await v.browser.close().catch(() => {}); await sleep(1500); panel.down(); slot.free('1255'); await panel.up(); v = await open();
  }
  try {
    check('when it was ended', at, (x) => x['lock there'] && x['setup-pending there'] && x['processes ended'] > 0 && has(x['its page then'], 'starting the server'), { ...at, 'setup-pending there': false });
    await v.go(`#s/${id}/dashboard`); await v.settle(3000); const s = await v.status(id), text = await v.text(), seen = { url: v.page.url().split('#')[1], start: await v.page.getByRole('button', { name: /Start$/ }).count(), form: has(text, 'Create my server'), pending: s.setup_pending }; await v.shot('t1255-reopened');
    check('opened again', seen, (x) => /dashboard/.test(x.url) && x.start > 0 && !x.form && !x.pending, { url: 's/x/setup', start: 0, form: true, pending: true });
    quiet(); slot.take('1255'); await v.page.getByRole('button', { name: /Start$/ }).first().click(); let x = {}; for (let i = 0; i < 300; i++) { x = await v.status(id); if (x.state === 'running') break; await sleep(1500); }
    const text2 = fs.readFileSync(v.server(id) + '/logs/latest.log', 'utf8'), missing = MODS.filter((m) => !new RegExp('^\\s*- ' + m[2] + ' ', 'm').test(text2)).map((m) => m[1]);
    check('Start', { state: x.state, log: (/Loading \d+ mods/.exec(text2) || [''])[0], done: (/Done \([^)]*\)/.exec(text2) || [''])[0], 'of my 20 not in its list of mods': missing }, (y) => y.state === 'running' && y.log && y.done && !y['of my 20 not in its list of mods'].length, { state: 'running', log: 'Loading 60 mods', done: 'Done (1s)', 'of my 20 not in its list of mods': ['Jade'] }); await v.shot('t1255-running'); await v.stop(id); slot.free('1255');
    // ---- the before-install backup held open
    // (a setup that was cut off leaves its own before-install backup, and the test's PowerShell line would hold that one: is it on that server's Backups page? Then the first servers go, through the app)
    const old = fs.existsSync(v.dir(id) + '/backups') ? fs.readdirSync(v.dir(id) + '/backups').filter((f) => /before-install/.test(f)) : []; await v.page_text(`#s/${id}/backups`); await v.settle(2000); await v.shot('t1255-cut-off-backups'); log('the first server, whose setup was cut off: before-install files', old, 'its Backups page:', await v.page.locator('.backup-table code, .empty').allInnerTexts());
    while (all.length) await v.remove(all.shift());
    const w = SERVERS.replaceAll('/', '\\'), out = [], hold = spawn('powershell', ['-NoProfile', '-WindowStyle', 'Hidden', '-Command', `$f = $null; while (-not $f) { Get-ChildItem '${w}\\*\\backups\\*before-install*.tar.gz' -ErrorAction SilentlyContinue | ForEach-Object { try { $f = [IO.File]::Open($_.FullName, 'Open', 'Read', 'Read') } catch {} } }; 'held'; $f.Name; while ($true) { Start-Sleep 1 }`], { windowsHide: true });
    const there = fs.readdirSync(SERVERS).flatMap((n) => fs.existsSync(`${SERVERS}/${n}/backups`) ? fs.readdirSync(`${SERVERS}/${n}/backups`).filter((f) => /before-install/.test(f)) : []); hold.stdout.on('data', (d) => out.push([Date.now(), String(d).trim()]));
    try {
      await v.newServer(); await v.type('Fabric'); await v.version('26.1.2'); await v.mods(MODS.slice(0, 2)); await v.fill({ name: 'Test 1255 held', port: P[4] });
      quiet(); slot.take('1255'); const began = Date.now(), { id: id2, ...e } = await v.make(), ended = Date.now(); all.push(id2); await v.settle(); const said = await v.said(), red = await v.page.locator('.notice.bad, .toast.bad, .toast.error').allInnerTexts(); await v.shot('t1255-held'); if ((await v.status(id2)).state !== 'stopped') await v.stop(id2); slot.free('1255');
      const mine = out.map((y) => y[1]).join(' '); check('PowerShell\'s words, and when', { said: mine.slice(0, 200), 'during the setup': !!out.length && out[0][0] > began && out[0][0] < ended, 'files like it before': there }, (y) => /^held/.test(y.said) && y.said.includes(id2) && y['during the setup'] && !y['files like it before'].length, { said: 'held ' + id2, 'during the setup': false, 'files like it before': [] });
      check('the setup meanwhile', { ok: e.ok, message: e.message }, ...READY); check('red messages on the page', { red, toasts: said.toasts }, (y) => !y.red.length, { red: ['The backup couldn\'t be deleted'], toasts: [] });
      const t = await v.page_text(`#s/${id2}/backups`), B = v.dir(id2) + '/backups', files = () => fs.readdirSync(B).filter((y) => /before-install/.test(y)); await v.shot('t1255-backups'); const list = async () => v.page.locator('.backup-table code, .empty').allInnerTexts();
      check('the Backups page\'s list, and the folder', { list: await list(), folder: files() }, (y) => y.list.length > 0 && !y.list.some((l) => /before-install/i.test(l)) && y.folder.filter((l) => l.endsWith('.tar.gz')).length === 1, { list: ['No backups yet.'], folder: ['x-before-install-y.tar.gz.json'] });  // (its record, .json, is beside it)
      hold.kill(); await sleep(1500); const was = (await v.status(id2)).last_job; await v.page.getByRole('button', { name: /Back up now/ }).first().click(); await sleep(1000); const b = await v.jobEnd(id2, was); await v.settle(); check('PowerShell closed, Back up now', { ok: b.ok, message: b.message, list: await list(), 'before-install in the folder': files() }, (y) => y.ok && !y['before-install in the folder'].length, { ok: true, message: '', list: [], 'before-install in the folder': ['x'] });
      verdict(1255, `20 real mods from Modrinth (${MODS.map((m) => m[1]).join(', ')}) on Fabric 26.1.2; the panel's processes ended by process id, as Task Manager does; PowerShell without a window`, '', 't1255.js, t1255-*.png');
    } finally { hold.kill(); }
    for (const x2 of all) await v.remove(x2);
  } finally { await v.close().catch(() => {}); }
});
