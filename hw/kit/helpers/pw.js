// node pw.js <steps.js> [port] [stateName]: runs steps.js (module.exports = async ({page, ctx, base, shot, log}) => {...})
// in Edge with the saved sign-in (results/v0.31.1/pw-<stateName>.json), then saves it again.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT || 'E:/craft-conductor/craft-conductor/node_modules/playwright');
const fs = require('node:fs');
const path = require('node:path');
require('node:os').setPriority(process.pid, 10);  // (below normal, its browser too: the owner uses this PC)
const OUT = process.env.PW_OUT || 'E:/craft-conductor/results/v0.31.1';
(async () => {
  const [script, port = '29970', stateName = 'main'] = process.argv.slice(2);
  const statePath = path.join(OUT, `pw-${stateName}.json`);
  const vp = process.env.PW_PHONE ? { width: 390, height: 844 } : { width: 1440, height: 950 };
  const browser = await chromium.launch({ headless: !process.env.PW_HEADED, channel: 'msedge' });
  const ctx = await browser.newContext({
    viewport: vp, locale: process.env.PW_LOCALE || 'en-US', ...(process.env.PW_PHONE ? { isMobile: true, hasTouch: true, deviceScaleFactor: 3 } : {}),
    ...(fs.existsSync(statePath) ? { storageState: statePath } : {}),
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const base = `http://localhost:${port}`;
  const shot = async (name, full = false) => { await page.screenshot({ path: path.join(OUT, 'shots', `${name}.png`), fullPage: full }); console.log('shot', name); };
  const log = (...a) => console.log(...a);
  fs.mkdirSync(path.join(OUT, 'shots'), { recursive: true });
  try {
    await require(path.resolve(script))({ page, ctx, base, shot, log, browser });
  } catch (e) {
    console.log('FAILED:', e.message.split('\n').slice(0, 6).join('\n'));
    await shot('_failure').catch(() => null);
    process.exitCode = 1;
  } finally {
    await ctx.storageState({ path: statePath }).catch(() => null);
    if (errors.length) console.log('page errors:', errors);
    await browser.close();
  }
})();
