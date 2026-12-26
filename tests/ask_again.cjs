// How the page asks for what it needs before it's drawn (askAgain in webui/i18n.js), by itself, with a clock of its own (see
// test_ask_again.py). Reads [[tries, pause, [what happens to each request: ["ok" or "lost", after ms] or null (never)]]] as JSON on
// its input; the last one happens to the later ones too. Prints for each: when it asked, how many were under way at once at most,
// and what came out: [when, which request's answer, or "lost"], or null when nothing did in a minute.
// node ask_again.cjs <webui folder>
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const settle = async () => { for (let i = 0; i < 30; i++) await null; };
async function run([tries, pause, plan]) {
  let now = 0, last = 0, timers = [], open = 0, most = 0, end = null;
  const asked = [];
  const ctx = vm.createContext({
    navigator: { language: 'en' }, localStorage: { getItem: () => null }, document: {}, location: {},
    setTimeout: (fn, ms) => { timers.push({ id: ++last, at: now + ms, fn }); return last; },
    clearTimeout: (id) => { timers = timers.filter((x) => x.id !== id); },
  });
  vm.runInContext(fs.readFileSync(path.join(process.argv[2], 'i18n.js'), 'utf8') + '\nthis.askAgain = askAgain;', ctx);
  ctx.askAgain(() => new Promise((ok, no) => {
    const n = asked.length, what = plan[Math.min(n, plan.length - 1)];
    asked.push(now);
    most = Math.max(most, ++open);
    if (what) ctx.setTimeout(() => { open--; if (what[0] === 'ok') ok(n + 1); else no(new Error('lost')); }, what[1]);
  }), { tries: tries || Infinity, pause }).then((x) => { end = [now, x]; }, (e) => { end = [now, e.message]; });
  await settle();
  while (timers.length && now < 60000) {
    timers.sort((a, b) => a.at - b.at || a.id - b.id);
    const next = timers.shift();
    now = next.at;
    next.fn();
    await settle();
  }
  return { asked, most, end };
}
(async () => {
  const out = [];
  for (const x of JSON.parse(fs.readFileSync(0, 'utf8'))) out.push(await run(x));
  process.stdout.write(JSON.stringify(out));
})();
