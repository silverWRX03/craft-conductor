// 1304: the panel's first request blocked, as in the browser's developer tools (Network.setBlockedURLs is what they use).
const d = require('./d.js');
const see = async () => {
  const o = {}, page = await d.open(), cdp = await page.context().newCDPSession(page); await cdp.send('Network.enable');
  const block = (on) => cdp.send('Network.setBlockedURLs', { urls: on ? ['*/api/hub'] : [] });
  const card = page.locator('#pairing'), app = page.locator('#app:not(.hidden)');
  const blocked = async (act) => { const t = Date.now(); await act(); await card.waitFor({ timeout: 20000 }); const s = (Date.now() - t) / 1000, words = (await card.innerText()).replace(/\s*\n\s*/g, ' / '); return { s, words }; };
  const opens = async () => { let nav = 0; const f = () => { nav++; }; page.on('framenavigated', f); const t = Date.now(); await block(false); await app.waitFor({ timeout: 20000 }); page.off('framenavigated', f); return { s: (Date.now() - t) / 1000, nav, gone: !(await card.count()) }; };
  await block(true); const a = await blocked(() => page.reload()); await d.shot(page, '1304-blocked'); const a2 = await opens(); await page.waitForTimeout(800); await d.shot(page, '1304-open');
  o.a = a; o.a2 = a2;
  await block(true); let shown = false; await page.reload(); await page.waitForTimeout(600); await block(false);
  const t = Date.now(); while (Date.now() - t < 9000 && !(await app.count())) { shown = shown || !!(await card.count()); await page.waitForTimeout(50); }
  o.quick = { shown, open: await app.count(), s: +((Date.now() - t) / 1000).toFixed(1) };
  await page.waitForTimeout(8000); o.later = await card.count();
  await page.click('#logout'); await page.waitForSelector('#login:not(.hidden)'); await block(true);
  await page.fill('#login-password', d.ownerPw()); const b = await blocked(() => page.click('#login-form button[type=submit]')); await d.shot(page, '1304-signin-blocked'); const b2 = await opens();
  o.b = b; o.b2 = b2;
  await page.waitForTimeout(1000); await page.click('#logout'); await page.waitForSelector('#login:not(.hidden)'); await page.reload(); await page.waitForSelector('#login:not(.hidden)', { timeout: 8000 });
  await page.waitForTimeout(8000); o.out = { login: await page.locator('#login:not(.hidden)').count(), card: await card.count(), app: await app.count() }; await d.shot(page, '1304-signin');
  o.errors = page.errors; return o;
};
const SAYS = (x) => x.s > 5 && x.s < 10 && /didn't answer/.test(x.words) && /reconnecting/i.test(x.words);  // (drawn with a capital: "Reconnecting")
const judge = (o) => {
  d.ok("after about 7 s it says Craft Conductor didn't answer, reconnecting under it", SAYS(o.a), o.a);
  d.ok('unblocked: opens by itself within a few seconds, no reload', o.a2.s < 6 && o.a2.nav === 0 && o.a2.gone === true, o.a2);
  d.ok('unblocked right after the reload: opens without the message', o.quick.shown === false && o.quick.open === 1, o.quick);
  d.ok('and the message does not come later', o.later === 0, o.later);
  d.ok('signed out, blocked, signed in: the same message', SAYS(o.b), o.b);
  d.ok('then the control panel', o.b2.s < 6 && o.b2.gone === true, o.b2);
  d.ok('signed out and not blocked: the sign-in page as always', o.out.login === 1 && o.out.card === 0 && o.out.app === 0, o.out);
  d.ok('no errors on the page', o.errors.length === 0, o.errors);
  return d.result(1304, `Edge, /api/hub blocked with the developer tools' own call. Reload: after ${o.a.s.toFixed(1)} s "${o.a.words}"; unblocked: the panel opened by itself after ${o.a2.s.toFixed(1)} s without a reload. Unblocked right after a reload: opened ${o.quick.shown ? 'WITH' : 'without'} the message. Signed out, blocked and signed in: "${o.b.words}" after ${o.b.s.toFixed(1)} s, then the panel ${o.b2.s.toFixed(1)} s after unblocking. Signed out and not blocked: ${o.out.login === 1 ? 'the sign-in page' : 'NOT the sign-in page'}.`, { files: 't1304.js, shots/1304-*.png' });
};
d.main(() => d.judged(1304, see, judge, {
  'the message without its second line': (o) => { o.a.words = o.a.words.replace(/ \/ Reconnecting$/i, ''); }, 'the message after 25 s': (o) => { o.a.s = 25; }, 'opens only with a reload': (o) => { o.a2.nav = 1; },
  'the message right after a quick unblock': (o) => { o.quick.shown = true; }, 'the message comes later': (o) => { o.later = 1; }, 'another message at sign-in': (o) => { o.b.words = 'Wrong password'; },
  'the panel does not come after it': (o) => { o.b2.gone = false; }, 'signed out: no sign-in page': (o) => { o.out.login = 0; }, 'an error on the page': (o) => { o.errors = ['x is undefined']; }, 'a value missing': (o) => { delete o.a2.gone; } }));
