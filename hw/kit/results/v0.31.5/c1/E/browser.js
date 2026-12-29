// A headless Edge driven line by line from Python: {"id":n,"code":"..."} in, {"id":n,"ok":true,"value":...} out.
// The code sees S: {browser, ctx, page, pages, dialogs, newPage(name, opts), shot(name, page)}.
const { chromium } = require('E:/craft-conductor/craft-conductor/node_modules/playwright');
const path = require('node:path'); const rl = require('node:readline').createInterface({ input: process.stdin });
const OUT = process.env.PW_OUT; const Fn = Object.getPrototypeOf(async () => {}).constructor;
require('node:os').setPriority(process.pid, 10);
(async () => {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const S = { browser, pages: {}, dialogs: [], errors: [], answer: true };
  const watch = (p, name) => {
    p.on('dialog', async (d) => { S.dialogs.push([d.type(), d.message()]); if (d.type() === 'beforeunload' || S.answer) await d.accept(); else await d.dismiss(); });
    p.on('pageerror', (e) => S.errors.push(name + ': ' + e.message));
    p.setDefaultTimeout(30000);
    return p;
  };
  S.newCtx = (o = {}) => browser.newContext({ viewport: { width: 1440, height: 950 }, locale: 'en-US', ...o });
  S.ctx = await S.newCtx();
  S.newPage = async (name, ctx = S.ctx) => (S.pages[name] = watch(await ctx.newPage(), name));
  S.page = await S.newPage('main');
  S.shot = async (name, p = S.page, full = false) => { await p.screenshot({ path: path.join(OUT, 'shots', name + '.png'), fullPage: full }); return name; };
  console.log(JSON.stringify({ id: 0, ok: true }));
  for await (const line of rl) {
    const m = JSON.parse(line); if (m.quit) break;
    try { const v = await new Fn('S', 'page', 'arg', m.code)(S, S.pages[m.page || 'main'], m.arg); console.log(JSON.stringify({ id: m.id, ok: true, value: v === undefined ? null : v })); }
    catch (e) { console.log(JSON.stringify({ id: m.id, ok: false, error: String(e.message || e).split('\n').slice(0, 8).join('\n') })); }
  }
  await browser.close(); process.exit(0);
})().catch((e) => { console.log(JSON.stringify({ id: -1, ok: false, error: String(e) })); process.exit(1); });
