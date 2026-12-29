// 9229 (found with 1229): Iris and Sodium, newest of each, don't work together today: what Manage Mods offers for it. Not a hand test of its own. Uses the server that 1229 left.
const { test, flat, sleep } = require('./lib.js');
test(9229, async (t) => {
  t.sid = 'test-1229'; await t.manage(); await sleep(6000); const read = async (n) => { const r = t.row(n); return { text: flat(await r.innerText()), buttons: (await r.getByRole('button').allInnerTexts()).map(flat) }; };
  const iris = await read(/^Iris/), sod = await read(/^Sodium/); t.fact('the row of Iris', iris); t.fact('the row of Sodium', sod); await t.row(/^Sodium/).scrollIntoViewIfNeeded(); await t.shot('1-rows');
  const offer = [...sod.buttons, ...iris.buttons].filter((x) => /^Use /i.test(x)); t.check('a version that works is offered', offer.length > 0, offer); if (!offer.length) return;
  const from = t.since(), where = sod.buttons.some((x) => /^Use /i.test(x)) ? /^Sodium/ : /^Iris/; await t.row(where).getByRole('button', { name: /^Use / }).first().click(); await t.maybe(/^(Use|Yes|OK|Change|Pick)/, 4); await sleep(6000); t.fact('after the press', [t.said(from), await read(/^Sodium/)]); await t.shot('2-pressed');
  const f = await t.friend('9'); t.check('a friend can set up now, with one Iris and one Sodium', f.code === 0 && Object.keys(f.mods).filter((x) => /^iris/i.test(x)).length === 1 && Object.keys(f.mods).filter((x) => /^sodium/i.test(x)).length === 1, [f.code, Object.keys(f.mods)]);
});
