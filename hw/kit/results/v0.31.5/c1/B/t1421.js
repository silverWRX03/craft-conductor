// 1421 (#768): someone invited who may manage mods searches CurseForge as the owner does. Needs the published build (its CurseForge key).
const { test, sleep, flat, log, BASE } = require('./lib.js'); const crypto = require('node:crypto');
test(1421, async (t) => {
  await t.needsCurseForge(); await t.slot(); const sid = await t.make('Test 1421', 'fabric', '26.1.2', { mods: ['fabric-api'] }); await t.unslot(); const who = 'tester1421', secret = 'Aa-' + crypto.randomBytes(12).toString('hex'), P = t.page;  // (made for this run, never written down)
  for (const p of (await t.get('/api/hub/users', null)).people) if (p.name === who) await t.post('/api/hub/users/remove', { id: p.id }, null);
  const search = async (shot) => {
    const b = await t.modBrowser('curseforge'); await b.locator('input[type=search]').fill('JEI'); await sleep(4000); await t.shot(shot); const text = flat(await b.innerText()), key = await b.getByText(/API key/i).count(), names = await b.locator('input[type=checkbox][aria-label^="Select "]').evaluateAll((x) => x.map((e) => e.getAttribute('aria-label').slice(7))); return { b, names, key, text };
  };
  const own = await search('1-owner'); t.check('the owner gets results for JEI', own.names.length > 0 && !own.key, [own.names, own.key]); await t.reload();
  // the invite, on the page
  await t.network(true);
  await t.page.evaluate(() => openPeople()); const people = P.locator('#people'); await people.waitFor(); await people.getByRole('button', { name: 'Invite someone' }).click(); const d = P.locator('#person'); await d.waitFor(); await d.getByLabel('Their name').fill(who); const row = d.locator('.grant-row').filter({ has: P.getByText('Test 1421', { exact: true }) }); const on = row.getByLabel('Give access to Test 1421'); if (!(await on.isChecked())) await on.check();
  await row.getByLabel('Role on Test 1421').selectOption('viewer').catch(() => null); await row.locator('details.customize').evaluate((e) => { e.open = true; }); await row.getByLabel(/^Add, remove and upload mods and plugins/).check(); await t.shot('2-invite'); await d.getByRole('button', { name: 'Make the invite link' }).click(); const risk = await t.maybe('Give them', 5); t.fact('asked while inviting', risk);
  const code = P.locator('#person-link, .modal-backdrop').filter({ hasText: 'Invite link for' }).last(); await code.waitFor({ timeout: 20000 }); const link = await code.evaluate((e) => (/https?:\/\/\S+#invite=[\w-]+/.exec(e.innerText + ' ' + [...e.querySelectorAll('input,textarea')].map((x) => x.value).join(' ')) || [''])[0]); if (!link) throw new Error('no invite link on the page'); await P.keyboard.press('Escape'); await t.reload();
  try {
    await t.as(async (p) => {
      const form = p.locator('#pairing'); await form.waitFor({ timeout: 30000 }); await form.locator('input[aria-label="Username"]').fill(who); await form.locator('input[aria-label="Password"]').fill(secret); await form.locator('input[aria-label="Repeat it"]').fill(secret); await form.getByRole('button', { name: 'Create my sign-in' }).click(); await p.locator('#app:not(.hidden)').waitFor({ timeout: 30000 }); await sleep(1500);
      const list = flat(await p.locator('#main').innerText()); t.check('signed in as them, they see that server', /Test 1421/.test(list), list.slice(0, 400)); const his = await search('3-invited'); t.check('nothing asks for an API key', his.key === 0 && !/needs an API key/i.test(his.text), his.text.slice(0, 500)); t.check('the results are there as they are for the owner', his.names.length > 0 && JSON.stringify(his.names) === JSON.stringify(own.names), [own.names, his.names]);
      const pick = his.names.find((x) => /JEI|Just Enough Items/i.test(x)) || his.names[0]; await his.b.getByLabel(`Select ${pick}`, { exact: true }).first().check(); await sleep(1200); await his.b.getByRole('button', { name: /^Add selected/ }).click(); await t.early();
      // (the messages on their own page: the kit writes down only the owner's)
      const said = flat(await p.locator('#toasts .toast', { hasText: /Added \d|skipped/ }).first().innerText({ timeout: 30000 }).catch(() => '')); await sleep(3000); const l = (await t.get('/api/mods')).configured.map((x) => x.name); await t.shot('4-added'); t.check('adding the mod works', /Added 1/.test(said) && l.some((x) => x.startsWith(pick.slice(0, 12))), [pick, said, l]);
    }, BASE + '/' + link.slice(link.indexOf('#')));
  } finally { for (const p of (await t.get('/api/hub/users', null)).people) if (p.name === who) await t.post('/api/hub/users/remove', { id: p.id }, null); await t.network(false).catch((e) => log('access from other devices:', e.message)); }
});
