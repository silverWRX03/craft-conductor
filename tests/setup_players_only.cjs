// What the setup page makes of a failed test start (setupPlayersOnlyMod in app-setup.js), without a browser (see
// test_setup_players_only.py). Reads {"picked": [[key, {name, explicit}]], "pack": [mods] or null, "messages": [...]}
// as JSON on its input; prints, for each message, the mod it names and whether that says so itself, or null.
// node setup_players_only.cjs <webui folder>
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ctx = vm.createContext({ console, location: { hash: '' } });
vm.runInContext(fs.readFileSync(path.join(process.argv[2], 'app-setup.js'), 'utf8'), ctx);
ctx.given = JSON.parse(fs.readFileSync(0, 'utf8'));
process.stdout.write(vm.runInContext(`
  setupState.mods = new Map(given.picked);
  setupState.modpack = given.pack && { name: 'A Pack', mods: given.pack, removed: new Set() };
  JSON.stringify(given.messages.map((x) => { const m = setupPlayersOnlyMod(x); return m && [m.name, m.says]; }))`, ctx));
