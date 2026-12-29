// 1442 (#803): the first-run notice accepted in the control panel only, the panel closed: check and backup typed in a command window in the server's folder, and firewall list in an
// empty one, don't ask for it. The counter-check: accepted nowhere, all three do. (service uninstall is for Linux: not here.)
const { test, sdir, fs, path, sleep, log, flat, py, HOME, OUT, DIR } = require('./lib.js');
test(1442, async (t) => {
  if (!process.env.GITHUB_ACTIONS || process.platform !== 'win32') throw new Error("1442 is for GitHub's Windows computers only");  // (it waits until no Craft Conductor runs at all)
  const exe = path.resolve(process.env.CC_EXE || 'E:/craft-conductor/release-0.31.4-c10/craft-conductor-windows-x64.exe'), name = path.basename(exe, '.exe'), NOTICE = /what Craft Conductor does and doesn't do|Accept it first|Type 'yes' to accept/;
  const sid = await t.make('Test 1442', 'fabric', '26.1.2', { mods: ['fabric-api'] }); await t.autoUpdate(false);
  const r = await t.start(); t.check('the server ran once (so that it has a world)', r.state === 'running', r.message); if (r.state !== 'running') return; await t.stop();
  // Where an accepted notice is kept: the panel's own folder; the account's (what the command line writes); the server's.
  const at = { panel: path.join(HOME, '.craft-conductor', 'notice-accepted.json'), account: path.join(HOME, '_appdata', 'craft-conductor', 'notice-accepted.json'), server: sdir(sid, '.craft-conductor', 'notice-accepted.json') };
  const where = () => Object.keys(at).filter((x) => fs.existsSync(at[x])).join(', '), aside = at.panel + '.aside', empty = fs.mkdtempSync(path.join(require('node:os').tmpdir(), 'empty-1442-'));
  // ---- accepted in the panel only, on its page
  fs.unlinkSync(at.panel); await t.page.reload(); const box = t.page.locator('#notice'); await box.waitFor({ timeout: 30000 }); const words = flat(await box.innerText()); await t.shot('a1-notice');
  await box.getByRole('button', { name: 'I understand and accept', exact: true }).click(); await t.until('the notice is accepted', () => fs.existsSync(at.panel), 20, 200); await sleep(500);
  const by = JSON.parse(fs.readFileSync(at.panel, 'utf8')).by, kept = where(); t.check("the notice was shown on the panel's page and accepted there, and nowhere else", /Before you start/.test(words) && by === 'web' && kept === 'panel', [by, kept]);
  const backups = () => { const d = sdir(sid, 'backups'); return fs.existsSync(d) ? fs.readdirSync(d).filter((x) => x.endsWith('.tar.gz')) : []; };
  // The three commands, typed in one command window: two in the server's folder, one in the empty folder.
  const typed = async (tag) => {
    const out = path.join(OUT, `1442-${tag}.json`), steps = [{ cd: sdir(sid), line: `${name} check` }, { cd: '', line: `${name} backup` }, { cd: empty, line: `${name} firewall list` }].map((x) => ({ ...x, cd: x.cd && path.resolve(x.cd), secs: 300 }));
    const env = { CRAFT_CONDUCTOR_HOME: path.resolve(HOME), APPDATA: path.resolve(HOME, '_appdata'), PATH: path.dirname(exe) + ';' + process.env.PATH }; if (fs.existsSync(out)) fs.unlinkSync(out);
    const x = await py(path.join(DIR, 'conwin.py'), out, JSON.stringify({ program: path.basename(exe), env, steps })); if (x.code) throw new Error('the command window: ' + flat(x.out).slice(-400));
    const got = JSON.parse(fs.readFileSync(out, 'utf8')); if (got.length !== 3 || got.some((g) => !g.seen || g.left)) throw new Error('the command window: ' + JSON.stringify(got.map((g) => [g.line, g.seen, g.left, flat(g.text).slice(-250)])));
    for (const g of got) log(`typed (${tag}): ${g.line} (${g.secs} s)\n${g.text}`); return got.map((g) => g.text);
  };
  await t.kit('down'); let up = false;
  try { up = await fetch('http://127.0.0.1:30120/').then(() => true, () => false); t.check('the control panel is closed', up === false, up);
    // ---- the test itself
    const had = backups(), [check, backup, firewall] = await typed('accepted'), fresh = backups().filter((x) => !had.includes(x)), said = flat((/created (.+?\.tar\.gz)/.exec(backup) || ['', ''])[1]);
    t.check("check in the server's folder doesn't ask for the notice", !NOTICE.test(check), check); t.check('check does its work: what is installed, and whether there is an update', /installed: Minecraft 26\.1\.2/.test(check) && /up to date \(Minecraft|ready to update to Minecraft|no installable combination found/.test(check), check);
    t.check("backup in the server's folder doesn't ask for the notice", !NOTICE.test(backup), backup); t.check('backup does its work: one new backup, the one it names', fresh.length === 1 && said !== '' && path.basename(said) === fresh[0], [said, fresh]);
    if (fresh.length === 1) { const x = await py('-c', "import json,sys,tarfile\nn=tarfile.open(sys.argv[1]).getnames();print(json.dumps([len(n),[x for x in n if x.endswith('world/level.dat')]]))", sdir(sid, 'backups', fresh[0])), [files, level] = x.code ? [0, []] : JSON.parse(x.out); t.check("the backup opens and the server's world is in it", files > 1 && level.length === 1, [files, level, x.code ? x.out : '']); }
    t.check("firewall list in an empty folder doesn't ask for the notice", !NOTICE.test(firewall), firewall); t.check('firewall list does its work', /Craft Conductor has no rules in Windows Firewall|Rules Craft Conductor made in Windows Firewall:/.test(firewall), firewall);
    const now = where(), rest = fs.readdirSync(empty); t.check('nothing was noted as accepted by the commands, and the empty folder is still empty', now === 'panel' && rest.length === 0, [now, rest]);
    // ---- the counter-check: accepted nowhere
    fs.renameSync(at.panel, aside); const none = where(), had2 = backups(), [check2, backup2, firewall2] = await typed('not-accepted'), more = backups().filter((x) => !had2.includes(x)), after = where();
    t.check('counter-check: the notice is accepted nowhere, before and after', none === '' && after === '', [none, after]);
    t.check('counter-check: then check asks for it and does nothing', NOTICE.test(check2) && !/installed: Minecraft/.test(check2), check2); t.check('counter-check: then backup asks for it and makes none', NOTICE.test(backup2) && !/created .+?\.tar\.gz/.test(backup2) && more.length === 0, [backup2, more]);
    t.check('counter-check: then firewall list asks for it and lists nothing', NOTICE.test(firewall2) && !/in Windows Firewall/.test(firewall2), firewall2);
  } finally { if (fs.existsSync(aside)) fs.renameSync(aside, at.panel); try { fs.rmdirSync(empty); } catch { /* (something is in it: it stays) */ } await t.panelBack(); }
  t.not("craft-conductor service uninstall on Linux: the main agent's own part");
});
