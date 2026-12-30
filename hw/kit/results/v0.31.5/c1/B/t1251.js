// 1251 (#617): Make a modpack… right after a mod's side changed (its list is kept for five minutes).
const { test, py, path, OUT, flat, fs, DIR, HOME, log } = require('./lib.js'); const G = require('E:/craft-conductor/results/v0.31.5/c1/E/ghgame.js');
test(1251, async (t) => {
  await t.slot(); const sid = await t.make('Test 1251', 'fabric', '26.1.2', { mods: ['fabric-api', 'appleskin', 'jade', 'lithium'], friends: true }); await t.unslot();
  await t.side('AppleSkin', 'Server'); const T0 = Date.now();
  const look = async (shot) => { await t.go('mods'); await t.page.getByRole('button', { name: 'Make a modpack…' }).click(); const m = t.page.locator('#make-modpack'); await m.getByText(/mod\(s\) go in/).waitFor({ timeout: 60000 }); await t.shot(shot); return flat(await m.innerText()); };
  const a = await look('1-before'); await t.page.locator('#make-modpack').getByRole('button', { name: 'Close' }).click();
  t.fact('the box the first time', a);
  const s1 = await t.side('AppleSkin', 'Both'), s2 = await t.side(/^Jade/, 'Server'); t.check('the sides were changed on the Mods page', s1.now === 'Both' && s2.now === 'Server', [s1.now, s2.now]);
  const b = await look('2-after'), secs = Math.round((Date.now() - T0) / 1000);
  t.fact('the box the second time', b); t.check('made again within five minutes of the first look', secs < 300, secs);
  const [d] = await Promise.all([t.page.waitForEvent('download'), t.page.locator('#make-modpack a', { hasText: 'Download' }).click()]), file = path.join(OUT, 'Test-1251.mrpack'); await d.saveAs(file);
  const r = await py('-c', "import sys,zipfile,json\nd=json.loads(zipfile.ZipFile(sys.argv[1]).read('modrinth.index.json'));print(json.dumps([[f['path'],(f.get('env') or {}).get('client'),(f.get('env') or {}).get('server')] for f in d['files']]))", file), inside = JSON.parse(r.out);
  // (main agent, 14:19: the made pack's file has both mods with their new sides, and the box's number is right; the test's words change to that)
  const side = (re) => (inside.find(([p]) => re.test(p)) || [, 'not in it', 'not in it']).slice(1), n = Number((/(\d+) mod\(s\) go in/.exec(b) || [])[1]);
  t.check("the pack's file has AppleSkin with its new side, Both", JSON.stringify(side(/appleskin/i)) === '["required","required"]', inside); t.check("the pack's file has Jade with its new side, Server", JSON.stringify(side(/jade/i)) === '["unsupported","required"]', inside); t.check('the number in the box is how many mods are in the file', n === inside.length, [n, inside.length]); 
  if (G.GH) {  // the real Prism imports the pack, and the game starts from it
    const P = path.join(DIR, 'friends', '1251-import', 'PrismLauncher'); fs.mkdirSync(path.join(P, 'instances'), { recursive: true }); fs.writeFileSync(path.join(P, 'prismlauncher.cfg'), '[General]\nConfigVersion=1.2\nInstanceDir=instances\n');
    const g = await G.game({ prism: P, part: '-', java: G.java(HOME, 25), name: 't1251', more: ['import=' + file], shots: OUT + '/shots', log }), m = g.mods || [];
    t.check('imported in the real Prism: AppleSkin is in it, Jade is not', m.some((x) => /^appleskin/i.test(x)) && !m.some((x) => /^jade/i.test(x)), [g.imported, m]); t.check('the real game starts from it, with AppleSkin', (g.loading || []).length > 0 && (g['its list of mods'] || []).some((x) => /appleskin/.test(x)), [g.loading, (g['its list of mods'] || []).filter((x) => /appleskin|jade/i.test(x))]);
  } else t.not('importing the pack in a launcher (it opens a window: needs the main agent)');
});
