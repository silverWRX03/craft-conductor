// Loaded before each browser test when CRAFT_UI_FAILURES names a folder (CI's browser job:
// NODE_OPTIONS=--require this file): when a test fails (it calls process.exit with a non-zero code),
// a screenshot and the text of every page still open are saved there first, so a timeout says what
// the page showed (#451). The tests themselves don't change.
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');

const dir = process.env.CRAFT_UI_FAILURES;
if (dir && process.env.CRAFT_UI_PLAYWRIGHT) {
  const browsers = new Set();
  const load = Module._load;
  Module._load = function (request) {
    const m = load.apply(this, arguments);
    if (request === process.env.CRAFT_UI_PLAYWRIGHT && m && m.chromium && !m.__onFailure) {
      m.__onFailure = true;
      for (const type of [m.chromium, m.firefox, m.webkit].filter(Boolean)) {
        const launch = type.launch.bind(type);
        type.launch = async (...args) => {
          const browser = await launch(...args);
          browsers.add(browser);
          browser.on('disconnected', () => browsers.delete(browser));
          return browser;
        };
      }
    }
    return m;
  };
  const exit = process.exit.bind(process);
  let saving = false;
  process.exit = (code) => {
    if (!code || saving || !browsers.size) return exit(code);
    saving = true;
    const name = path.basename(process.argv[1] || 'test', '.cjs');
    const save = async () => {
      fs.mkdirSync(dir, { recursive: true });
      let n = 0;
      for (const browser of browsers) for (const context of browser.contexts()) for (const page of context.pages()) {
        const file = path.join(dir, `${name}-${++n}`);
        await page.screenshot({ path: `${file}.png`, fullPage: true, timeout: 5000 }).catch(() => {});
        const text = await page.evaluate(() => document.body ? document.body.innerText : '').catch((e) => `(no text: ${e.message})`);
        fs.writeFileSync(`${file}.txt`, `${page.url()}\n\n${text}`);
      }
    };
    // (at most 20 seconds: a page that's stuck mustn't hold the test up)
    Promise.race([save(), new Promise((done) => setTimeout(done, 20000))]).catch(() => {}).finally(() => exit(code));
  };
}
