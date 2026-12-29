// What can a person do with a server whose first setup failed: which buttons are there, and can one of them start it, or stop a start that hangs? (node tx-busy.js test-1295)
const { open, log } = require('./lib.js'); const id = process.argv[2];
(async () => { const u = await open(), { page } = u; const s = await u.status(id); log({ state: s.state, setup_pending: s.setup_pending, want: s.want_running });
  const buttons = async () => page.evaluate(() => [...document.querySelectorAll('button, a.btn')].filter((b) => b.offsetParent && /start|stop|restart|cancel|delete|end/i.test(b.innerText + (b.getAttribute('aria-label') || ''))).map((b) => `${b.innerText.trim() || b.getAttribute('aria-label')}${b.disabled ? ' (greyed out)' : ''}`));
  await page.goto(`${require('./lib.js').BASE}/#servers`); await page.reload(); await u.settle(6000); await u.shot('tx-busy-servers'); log('Servers page:', await buttons()); log((await u.text()).replace(/\s+/g, ' ').slice(0, 500));
  for (const p of ['dashboard', 'setup']) { await page.goto(`${require('./lib.js').BASE}/#s/${id}/${p}`); await page.reload(); await u.settle(3000); log(p, '->', page.url().split('#')[1], await buttons()); await u.shot('tx-busy-' + p); }
  await u.close(); })();
