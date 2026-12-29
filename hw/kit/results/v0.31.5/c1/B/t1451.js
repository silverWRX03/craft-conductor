// 1451 (#815): a mod that only friends have, set back to Both and to Server: its row says so at once, and its side can be changed again.
const { test, mods } = require('./lib.js');
test(1451, async (t) => {
  await t.slot(); const sid = await t.make('Test 1451', 'fabric', '26.1.2', { mods: ['fabric-api', 'lithium', 'appleskin'], friends: true }), name = 'AppleSkin', here = () => Object.keys(mods(sid)).filter((x) => /^appleskin.*\.jar$/i.test(x));
  const look = async () => { await t.manage(); return (await t.rows()).find((x) => x.name === name) || { side: '', text: 'no such row' }; };
  // the menu on the tag: which sides can be picked (closed again)
  const menu = async () => { await t.manage(); const tag = t.row(name).locator('.side-tag'), items = t.page.locator('#side-menu .side-item strong'); await tag.click(); await items.first().waitFor({ timeout: 4000 }).catch(() => null); const all = await items.allInnerTexts(); await t.page.keyboard.press('Escape'); return all; };
  for (const to of ['Both', 'Server']) {
    const p = await t.side(name, 'Players'), u = await t.update(); if (u.state === 'running') await t.stop(); const off = await look(); t.check(`${to}: first set to Players, after the update it's off the server`, u.ok && !here().length && off.side === 'Players', [p.said, u.message, here(), off.text]);
    const s = await t.side(name, to), at = (await t.rows()).find((x) => x.name === name) || { side: '', text: 'no such row' }; await t.shot(`${to}-at-once`); t.check(`${to}: its row says ${to} at once`, s.now === to && at.side === to, [s.said, at.text]); t.check(`${to}: and that it's installed with the next update`, /installed with the next update/i.test(at.text), at.text);
    await t.reload(); const again = await look(); await t.shot(`${to}-loaded-again`); t.check(`${to}: also after loading the page again`, again.side === to && /installed with the next update/i.test(again.text), again.text);
    const can = await menu(); t.check(`${to}: its side can be changed again`, ['Server', 'Both', 'Players'].every((x) => can.some((y) => y.toLowerCase() === x.toLowerCase())), can); const other = to === 'Both' ? 'Server' : 'Both', c = await t.side(name, other); t.check(`${to}: changed to ${other}, its row says so`, c.now === other, [c.now, c.said]);
    const u2 = await t.update(); if (u2.state === 'running') await t.stop(); const end = await look(); t.fact(`${to}: after the next update`, [u2.message, here(), end.text]);
  }
});
