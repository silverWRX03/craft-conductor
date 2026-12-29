// 1450 (#814): two files with the same mod in them (mod id controlify): Controlify 4.1.0 (Controller support) of my small pack, and "Controlify (Controller profiles)" 2.5.2 picked in Manage Mods, both the real files from Modrinth. Which one does the page blame?
const { run, slot, quiet, fs, check, verdict, OUT, has, short } = require('./lib.js'); const P = require('./lib.js').ports(1), SUP = 'Controlify (Controller support)', PRO = 'Controlify (Controller profiles)';
run('1450', async (u) => {
  await u.newServer(); await u.type('NeoForge'); await u.version('26.2'); await u.mods([['controlify', PRO]]); const line = await u.pack('cc-test client', 'CC-Test Client Mod Pack', '1.0'); await u.fill({ name: 'Test 1450', port: P[0] });
  await u.ready(); quiet(); slot.take('1450'); const { id, ...r } = await u.make(); slot.free('1450'); await u.settle(4000); await u.shot('t1450-failed', u.page, true);
  const lg = fs.existsSync(u.server(id) + '/logs/latest.log') ? fs.readFileSync(u.server(id) + '/logs/latest.log', 'utf8') : '', box = await u.failBox(), buttons = await u.page.locator('.players-only button').allInnerTexts(); fs.writeFileSync(OUT + '/t1450-box.txt', box);
  check('the first start', { ok: r.ok, message: short(r.message, 200) }, (x) => x.ok === false && has(x.message, 'stopped the server'), { ok: true, message: 'your server is ready' });
  check('what NeoForge\'s log says', (/Found \d+ mod files for modid controlify[^\n]*/.exec(lg) || [''])[0], (x) => /^Found 2 .*selecting controlify-4\.1\.0/.test(x), 'Found 2 mod files for modid controlify, selecting controlify-2.5.2+26.2-neoforge.jar');
  check('the mod that the page names', (/finish starting[.:] ([^:]+) stopped the server/i.exec(box) || ['', ''])[1], (x) => x === SUP, PRO);
  check('the buttons', buttons, (b) => b.length === 2 && b.includes(`Move ${SUP} to players' mods`) && b.includes(`Leave ${SUP} out`), [`Move ${PRO} to players' mods`, `Leave ${PRO} out`]);
  verdict(1450, `own small pack "${line}" (through the stand-in for Modrinth) with the real Controlify 4.1.0, and the real "${PRO}" from Modrinth picked in Manage Mods`, '', 't1450.js, t1450-failed.png, t1450-box.txt'); await u.remove(id);
});
