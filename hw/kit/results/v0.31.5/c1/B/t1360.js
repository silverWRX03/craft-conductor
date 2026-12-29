// 1360 (#717): another mod with the same name, from CurseForge. Needs the published build (its CurseForge key: every user's, so one search for each mod ticked, no looking around).
// The pair: Crawl by fewizz (Modrinth) and Crawl by Diesse (CurseForge). Modrinth has Diesse's too, so rows are picked by their id. Others: SAME, SAME_MR, SAME_CF.
const { test, sleep, log } = require('./lib.js');
test(1360, async (t) => {
  const DRY = !!process.env.DRY, src = DRY ? 'modrinth' : 'curseforge', N = process.env.SAME || 'Crawl', MR = process.env.SAME_MR || 'H1JOVjhn', CF = DRY ? 'Y7WvlnCO' : process.env.SAME_CF || '1177338', OTHER = DRY ? 'gvQqBUqZ' : '360438', MC = process.env.MC1360 || '1.21.1';
  await t.needsCurseForge(); const keys = async () => (await t.get('/api/mods')).configured.map((x) => x.key), has = async (k) => (await keys()).includes(k);
  const fresh = async (name) => { await t.slot(); await t.make(name, 'fabric', MC, { mods: [] }); await t.unslot(); };
  // Search, wait for that source's answer, tick the row of the mod with this id.
  const pick = async (b, source, name, id) => {
    const answer = t.page.waitForResponse((r) => { const u = new URL(r.url()); return u.pathname.endsWith('/browse/search') && u.searchParams.get('source') === source && u.searchParams.get('q') === name; }, { timeout: 60000 });
    await b.locator('input[type=search]').fill(name); const from = b.getByLabel('Source'); if ((await from.inputValue()) !== source) { await sleep(1500); await from.selectOption(source); }
    const r = await answer, found = ((await r.json()).results || []), m = found.find((x) => String(x.id) === id); if (!m) throw new Error(`${name} (${id}) isn't among ${source}'s results: ${r.status()} ${found.map((x) => `${x.name} ${x.id}`).slice(0, 8).join(', ')}`);
    await sleep(1500); const row = b.locator('.result').filter({ has: t.page.getByLabel(`Select ${m.name}`, { exact: true }) }).filter({ hasText: `by ${m.author}` }).first(); await row.getByRole('checkbox').check(); await sleep(2500); log('  ticked:', source, m.id, m.slug, '|', m.name, 'by', m.author);
  };
  const add = async (b, answer) => { const f = t.since(); await b.getByRole('button', { name: /^Add selected/ }).click(); const end = Date.now() + 45000; while (Date.now() < end && !(await t.dialog().isVisible()) && !/Added \d|skipped/.test(t.said(f))) await sleep(300); const q = answer && (await t.dialog().isVisible()) ? await t.answer(answer, 5) : ''; await sleep(3000); return { q, said: t.said(f) }; };
  const one = async (source, name, id, answer) => { const b = await t.modBrowser(); await pick(b, source, name, id); return add(b, answer); };

  await fresh('Test 1360'); const a = await one('modrinth', N, MR); t.check('the one from Modrinth is on the list', await has('modrinth:' + MR), [a.said, await keys()]);
  const first = await one(src, N, CF, 'Cancel'), after = await keys(); await t.shot('1');
  if (!DRY) {
    const q = first.q; t.check('it asks, saying that a mod with that name is on the server already, from Modrinth', q.includes(N) && /on this server already, from Modrinth/.test(q), [q, first.said]); t.check("Cancel: it isn't added", q !== '' && !after.includes('curseforge:' + CF), [q, after]);
    const again = after.includes('curseforge:' + CF) ? { q: '', said: '(on the list already, without a question)' } : await one(src, N, CF, 'Add anyway'), now = await keys(); t.check("Add anyway: it's on the mod list", again.q !== '' && now.includes('curseforge:' + CF) && now.includes('modrinth:' + MR), [again, now]);
  }
  await fresh('Test 1360 two'); await one('modrinth', N, MR); const b = await t.modBrowser(); await pick(b, src, N, CF); await pick(b, src, 'Lithium', OTHER); const both = await add(b), list = await keys(); await t.shot('2');
  t.check("ticked together with another one: it's left out", DRY || (list.includes('modrinth:' + MR) && !list.includes('curseforge:' + CF)), [both.said, list]); t.check('the other one is added', list.includes(`${src}:${OTHER}`), list); t.check('and the message says why', DRY || (both.said.includes(N) && /on this server already, from Modrinth/.test(both.said)), both.said);

  // #848: one mod on both sites, while a third one on Modrinth has CurseForge's address of it (bookshelf there; bookshelf-lib and another bookshelf here).
  if (!DRY) {
    await fresh('Test 1360 three'); await one('modrinth', 'Bookshelf', 'uy4Cnpcm'); const had = await keys(), b3 = await one('curseforge', 'Bookshelf', '228525', 'Cancel'), now = await keys();
    t.check("the same mod from CurseForge isn't added without a word: it's asked about, or already listed", had.includes('modrinth:uy4Cnpcm') && !now.includes('curseforge:228525') && /already/i.test(b3.q + b3.said), [b3, now]);
  }
});
