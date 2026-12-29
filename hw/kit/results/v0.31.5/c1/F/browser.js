// Headless Edge "devices" driven line by line from Python (flib.py): {"id":n,"code":"...","page":"name"} in, {"id":n,"ok":true,"value":...} out.
// Each device is an Edge of its own with its own profile folder (so real push, cookies and storage stay between runs), or a plain page.
const { chromium } = require('E:/craft-conductor/craft-conductor/node_modules/playwright');
const path = require('node:path'); const rl = require('node:readline').createInterface({ input: process.stdin });
const OUT = process.env.PW_OUT; const Fn = Object.getPrototypeOf(async () => {}).constructor;
require('node:os').setPriority(process.pid, 10);
const PHONE = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2,
  userAgent: 'Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Mobile Safari/537.36' };
(async () => {
  const S = { ctx: {}, pages: {}, dialogs: [], errors: [], answer: true, browser: null };
  const watch = (p, name) => {
    p.on('dialog', async (d) => { S.dialogs.push([name, d.type(), d.message()]); if (d.type() === 'beforeunload' || S.answer) await d.accept(); else await d.dismiss(); });
    p.on('pageerror', (e) => S.errors.push(name + ': ' + e.message));
    p.setDefaultTimeout(45000); return p;
  };
  // A device: its own Edge with the profile folder <profile>. o.phone: a phone's size, touch and name.
  S.open = async (name, profile, o = {}) => {
    const { phone, origin, ...more } = o;
    const c = await chromium.launchPersistentContext(profile, { channel: 'msedge', headless: true, locale: 'en-US', viewport: { width: 1440, height: 950 }, ...(phone ? PHONE : {}), ...more });
    if (origin) await c.grantPermissions(['notifications'], { origin });
    S.ctx[name] = c; S.pages[name] = watch(c.pages()[0] || await c.newPage(), name); return name;
  };
  S.shut = async (name) => { const c = S.ctx[name]; delete S.ctx[name]; delete S.pages[name]; if (c) await c.close(); };
  // A plain page in one shared Edge (no profile of its own kept).
  S.plain = async (name, o = {}) => {
    S.browser ||= await chromium.launch({ channel: 'msedge', headless: true });
    const { phone, ...more } = o;
    S.ctx[name] = await S.browser.newContext({ locale: 'en-US', viewport: { width: 1440, height: 950 }, ...(phone ? PHONE : {}), ...more });
    S.pages[name] = watch(await S.ctx[name].newPage(), name); return name;
  };
  S.shot = async (file, page, full = false) => { await page.screenshot({ path: path.join(OUT, 'shots', file + '.png'), fullPage: full }); return file; };
  console.log(JSON.stringify({ id: 0, ok: true }));
  for await (const line of rl) {
    const m = JSON.parse(line); if (m.quit) break;
    try { const v = await new Fn('S', 'page', 'arg', m.code)(S, S.pages[m.page], m.arg); console.log(JSON.stringify({ id: m.id, ok: true, value: v === undefined ? null : v })); }
    catch (e) { console.log(JSON.stringify({ id: m.id, ok: false, error: String(e.message || e).split('\n').slice(0, 8).join('\n') })); }
  }
  for (const n of Object.keys(S.ctx)) await S.ctx[n].close().catch(() => null);
  if (S.browser) await S.browser.close(); process.exit(0);
})().catch((e) => { console.log(JSON.stringify({ id: -1, ok: false, error: String(e) })); process.exit(1); });
