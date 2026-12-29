// 1459: the Friends page opened in two tabs at once, in a home where no invite link was ever made: one certificate, links that work (#841). node t1459.js   (only in a new home: GitHub's computers. DRY=1: the way through it, in any home)
const d = require('./d.js'), { Friend } = require('./friend.js'); const NAME = 'Test 1459', CERT = `${d.HOME}/.craft-conductor/tls/share-cert.pem`, DRY = process.env.DRY === '1';
// an invite's parts (address, port, secret, fingerprint); the secret is never logged
const parts = (link) => Buffer.from((link.match(/craft-conductor-([\w-]{40,400})/) || [])[1] || '', 'base64url').toString().split('|'), fp = (link) => (parts(link)[3] || 'none').slice(0, 8);
const otherPrint = (link) => { const p = parts(link); p[3] = (p[3][0] === 'A' ? 'B' : 'A') + p[3].slice(1); return link.replace(/craft-conductor-[\w-]{40,400}/, 'craft-conductor-' + Buffer.from(p.join('|')).toString('base64url')); };
// in a tab, before the Friends page is opened: every link and every line about sharing it ever shows is kept, and when /api/client was asked and answered
const keep = (page) => page.evaluate(() => {
  window.kept = { links: [], lines: [], asked: [], posted: 0 }; const f = window.fetch, k = window.kept;
  window.fetch = async (u, q) => { const s = String(u && u.url || u), mine = /\/api\/(servers\/[^/]+\/)?client(\?|$)/.test(s); if (!mine) return f(u, q); const t = Date.now(), how = q && q.method || 'GET'; if (how === 'POST') k.posted = t; const r = await f(u, q), j = await r.clone().json().catch(() => ({})); k.asked.push({ how, at: t, ms: Date.now() - t, status: r.status, enabled: j.enabled, running: j.share && j.share.running }); return r; };
  setInterval(() => { const l = [...document.querySelectorAll('#main .invite input')].map((x) => x.value).join(' '), m = /Sharing (starts in a few seconds|on port \d+)\./.exec((document.querySelector('#main') || {}).innerText || ''); if (l && k.links[k.links.length - 1] !== l) k.links.push(l); if (m && k.lines[k.lines.length - 1] !== m[0]) k.lines.push(m[0]); }, 50);
});
const offered = async (tag, link) => { const f = new Friend(tag, d.EXE), p = await (await d.open({ state: 'signed-out' })).context().newPage(); try { await f.join(link); const head = await f.offer(p); await d.shot(p, `1459-${tag}`, true); return { head }; } catch (e) { return { no: e.message.replace(/\d+\.\d+\.\d+\.\d+(:\d+)?/g, '<address>').slice(0, 300) }; } finally { await f.quit(); await p.context().close(); } };
d.main(async () => {
  if (!DRY && d.fs.existsSync(CERT)) throw new Error('an invite link was made in this home before: 1459 needs a new one');
  const sid = await d.make(NAME, 7); if (!DRY && d.fs.existsSync(CERT)) throw new Error('making the server made the certificate already'); d.log('a certificate is there:', d.fs.existsSync(CERT));
  const one = await d.open(), two = await one.context().newPage(); await two.goto(d.BASE + '/'); await two.waitForSelector('#app:not(.hidden)'); await one.waitForTimeout(2000);
  for (const p of [one, two]) await keep(p); const open = (p) => p.evaluate((h) => { window.openedAt = Date.now(); location.hash = h; }, `#s/${sid}/friends`);
  await open(one); await one.waitForFunction(() => window.kept.posted, null, { polling: 10, timeout: DRY ? 500 : 5000 }).catch(() => d.log('the first tab asked for no new link')); await d.sleep(100); await open(two);
  const at = [await one.evaluate(() => window.openedAt), await two.evaluate(() => window.openedAt)]; d.ok('both tabs opened the Friends page within a second', at[1] - at[0] < 1000, `${at[1] - at[0]} ms`);
  for (const p of [one, two]) await p.locator('#main .invite input').first().waitFor({ timeout: 60000 });
  const lineOf = (p) => d.wait('the line about sharing', () => p.evaluate(() => /Sharing on port \d+/.test(window.kept.lines[window.kept.lines.length - 1] || '')), 30, 200).then(() => true, () => false), port = [await lineOf(one), await lineOf(two)]; await one.waitForTimeout(3000);
  const k = [await one.evaluate(() => window.kept), await two.evaluate(() => window.kept)]; for (const [i, x] of k.entries()) d.log(`tab ${i + 1}: asked`, x.asked.map((y) => `${y.how} after ${y.at - at[0]} ms, ${y.ms} ms, ${y.status}, enabled ${y.enabled}, sharing ${y.running}`), 'fingerprints shown', x.links.map(fp), x.lines);
  await d.shot(one, '1459-tab1', true); await d.shot(two, '1459-tab2', true); const all = [...new Set(k.flatMap((x) => x.links))];
  d.ok('both tabs show the same invite links, and never showed others', all.length === 1 && k.every((x) => x.links.length === 1), `${all.length} different; fingerprints ${all.map(fp)}`);
  d.ok('the line under them says which port is shared, without a reload', port[0] && port[1] && k.every((x) => x.lines[x.lines.length - 1] === `Sharing on port ${d.SHARE}.`), k.map((x) => x.lines));
  const link = await two.locator('#main .invite input').first().inputValue(), wrong = await offered('wrong', otherPrint(link)); d.ok("(the check can fail: with another fingerprint in the link the friend's program doesn't offer it)", !!wrong.no, wrong);
  const a = await offered('first', link); d.ok("a friend's Craft Conductor reaches the server and offers to set up the game", (a.head || '').trim() === NAME, a);
  const firstShown = await one.evaluate(() => window.kept.links[0].split(' ')[0]); if (firstShown !== link) { const b = await offered('first-shown', firstShown); d.ok('the link that the first tab showed at first works too', (b.head || '').trim() === NAME, b); }
  await two.close(); const q = await d.quit(one); d.log('closed after', q.s, 's'); await one.context().close(); d.up(); await d.wait('it shares again', async () => (await d.api.get('/api/hub')).share.running, 60, 1000);
  const c = await offered('again', link); d.ok('closed and opened again: the same link still works', (c.head || '').trim() === NAME, c);
  const p3 = await d.open(); await d.go(p3, `#s/${sid}/friends`); await p3.locator('#main .invite input').first().waitFor({ timeout: 60000 }); const now = await p3.locator('#main .invite input').first().inputValue(); d.ok('and the Friends page still shows that link', now === link, `fingerprint ${fp(link)} -> ${fp(now)}`);
  if (DRY) { d.log('DRY RUN: no result line'); return; }
  d.result(1459, `A home without a certificate. Friends page opened in two tabs, ${at[1] - at[0]} ms apart: ${all.length === 1 ? 'the same links in both' : `${all.length} different sets of links`}; the line: "${k[1].lines.join('" then "')}"; a friend's program: "${a.head || a.no}"; after closing and opening again with the same link: "${c.head || c.no}"; with a changed fingerprint: "${wrong.no || wrong.head}"`, { files: 't1459.js, friend.js, shots/1459-*.png' });
});
