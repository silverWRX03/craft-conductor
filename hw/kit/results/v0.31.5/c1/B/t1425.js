// 1425 (#779): the button beside a plugin's name: Open on Hangar, Open on Modrinth.
const { test, sleep, flat } = require('./lib.js');
test(1425, async (t) => {
  await t.slot(); await t.make('Test 1425', 'paper', '26.1.2', { mods: [] }); await t.unslot();
  for (const [source, site, host] of [['hangar', 'Hangar', /^https:\/\/hangar\.papermc\.io\/[\w.-]+\/[\w.-]+/], ['modrinth', 'Modrinth', /^https:\/\/modrinth\.com\/(plugin|mod|project)\/[\w.-]+/]]) {
    const b = await t.modBrowser(source); await b.locator('.result').first().waitFor({ timeout: 40000 }); await sleep(1500); const list = await b.getByLabel('Source').locator('option').allInnerTexts(); t.fact('sources', list);
    const card = b.locator('.result').first(), name = flat(await card.locator('.name').evaluate((x) => x.firstChild.textContent)); t.fact(`${site}: the plugin opened`, name); await card.locator('.info').click(); await sleep(2500); await t.shot(site); const link = t.page.locator('a, button').filter({ hasText: /^\s*(↗\s*)?Open on / }).first(); await link.waitFor({ timeout: 20000 }); const label = flat(await link.innerText()), href = (await link.getAttribute('href')) || '';
    t.check(`${site}: the button says Open on ${site}`, new RegExp(`Open on ${site}`).test(label), label); t.check(`${site}: it leads to its page there`, host.test(href), href); const a = await fetch(href, { headers: { 'User-Agent': 'release-testing' } }).then((x) => x.text().then((y) => [x.status, (/<title[^>]*>([^<]*)/.exec(y) || ['', ''])[1]])).catch((e) => [0, e.message]); t.check(`${site}: and that page is the plugin's`, a[0] === 200 && a[1].toLowerCase().includes(name.toLowerCase().slice(0, 12)), [name, a]); await t.page.keyboard.press('Escape'); await t.reload();
  }
  t.not('the click itself (a new tab with the site): its address was opened by the script instead');
});
