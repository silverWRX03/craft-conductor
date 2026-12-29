// Issue 810: the message after changing the side of a mod that isn't installed yet has its name, not its key. (Not a test of the catalog.)
const { test } = require('./lib.js');
test(9810, async (t) => {
  await t.slot(); await t.make('Test 9810', 'fabric', '26.1.2', { mods: ['fabric-api'], friends: true }); await t.unslot(); await t.autoUpdate(false); await t.download(['AppleSkin', 'Jade 🔍']);
  for (const [name, to] of [['AppleSkin', 'Players'], ['AppleSkin', 'Both'], ['Jade 🔍', 'Server']]) { const s = await t.side(name, to); t.check(`${name} to ${to}: the message has its name`, s.said.includes(name), s.said); t.check(`${name} to ${to}: no key in it`, !/modrinth:|curseforge:/.test(s.said), s.said); }
});
