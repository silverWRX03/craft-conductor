// node ui.js <script.js>: signs in to tester C's panel in headless Edge and runs the script with (page, u, a). Prints RESULT <json>.
const { chromium } = require('E:/craft-conductor/craft-conductor/node_modules/playwright');
const fs = require('node:fs'), path = require('node:path');
const base = process.env.C_BASE, OUT = process.env.C_OUT, a = JSON.parse(process.env.C_ARGS || '{}');
require('node:os').setPriority(process.pid, 10);  // (the owner works on this PC)
(async () => {
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 950 }, locale: 'en-US', acceptDownloads: true });
  const page = await ctx.newPage(), errors = []; page.setDefaultTimeout(180000);  // (at low priority on a busy PC a click can take long)
  page.on('pageerror', (e) => errors.push(e.message));
  await page.addInitScript(() => {
    window.__toasts = [];
    new MutationObserver((ms) => { for (const m of ms) for (const n of m.addedNodes) if (n.classList && n.classList.contains('toast')) window.__toasts.push(n.innerText); })
      .observe(document, { childList: true, subtree: true });
  });
  if (process.env.C_LANG) await page.addInitScript((l) => { try { localStorage.setItem('craft-conductor-lang', l); } catch (_) {} }, process.env.C_LANG);
  const r = await ctx.request.post(base + '/api/login', { headers: { 'X-CRAFT-CONDUCTOR': '1' }, data: { password: fs.readFileSync(process.env.C_PW, 'utf8').trim() } });
  if (!r.ok()) { console.log('login', r.status()); process.exit(2); }
  const u = {
    base, ctx, browser,
    shot: async (n, full = false) => { await page.evaluate(() => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); for (let t; (t = w.nextNode());) if (/@[\w-]+\.\w/.test(t.data)) t.data = t.data.replace(/[\w.+-]+@[\w.-]+/g, '[account]'); }).catch(() => {}); return page.screenshot({ path: path.join(OUT, 'shots', n + '.png'), fullPage: full }); },
    log: (...x) => console.log(...x),
    go: async (sid, view = 'dashboard') => {
      await page.goto(base + '/' + (sid ? `#s/${sid}/${view}` : `#${view}`)); await page.reload();
      await page.locator('#main h1, #main .view-title, #main .server-list').first().waitFor({ timeout: 180000 });  // (the server list has its title outside)
      if (sid) await page.waitForFunction(() => { try { return !!status; } catch (_) { return false; } }, null, { timeout: 60000 });
      await page.waitForTimeout(700);
      const use = page.getByRole('button', { name: 'Use these folders' }).first(); if (await use.isVisible().catch(() => false)) { await use.click(); await page.waitForTimeout(1200); }  // (asked once, in a new home)
    },
    toasts: () => page.evaluate(() => window.__toasts.slice()),
    bell: (n = 5) => page.evaluate((n) => bell.items.slice(0, n).map((i) => (i.more || i.text)), n),
    status: () => page.evaluate(() => status),
    // press something that starts a job, wait for its end: the job's own words and what the page showed
    job: async (press, ms = 1800000) => {
      const before = await page.evaluate(() => (status && status.last_job || {}).finished || 0);
      const seen = (await u.toasts()).length;
      await press();
      const end = Date.now() + ms;
      for (;;) {
        await page.waitForTimeout(700);
        const s = await page.evaluate(() => status && { job: status.job, last: status.last_job, state: status.state });
        const t = (await u.toasts()).slice(seen), bad = t.find((x) => x.startsWith('⚠'));
        if (s && s.last && s.last.finished > before && !s.job) { await page.waitForTimeout(600); return { ok: s.last.ok, name: s.last.name, message: s.last.message, toasts: (await u.toasts()).slice(seen) }; }
        if (bad && !(s && s.job)) { await page.waitForTimeout(1500); return { ok: false, message: bad, toasts: t }; }
        if (Date.now() > end) throw new Error('job not done: ' + JSON.stringify(s) + JSON.stringify(t));
      }
    },
    backup: async (label = '') => {
      await page.getByLabel('Backup label (optional)').fill(label);
      const r = await u.job(() => page.getByRole('button', { name: 'Back up now', exact: true }).click());
      const names = await page.evaluate(async () => (await api('/api/backups')).backups);
      names.sort((x, y) => y.time - x.time || (y.name > x.name ? 1 : -1));
      return { ...r, backup: names[0] };
    },
    box: () => page.locator('.modal-backdrop .toast-dialog').last(),
    // Restore… on that backup's row, "Roll back the whole server", the question's words; then Cancel or yes
    restore: async (name, answer = 'cancel') => {
      const row = page.locator('table.backup-table tr', { has: page.locator('code', { hasText: name }) }).first();
      await row.locator('button[data-fkey^="restore:"]').waitFor({ timeout: 180000 });
      const btn = row.locator('button[data-fkey^="restore:"]');
      for (let i = 0; i < 40 && await btn.isDisabled(); i++) await page.waitForTimeout(500);
      await btn.click();
      const choice = page.locator('#restore-choice .choice').first();
      const choiceText = await page.locator('#restore-choice').innerText();
      await choice.click();
      const box = u.box(); await box.waitFor({ timeout: 180000 });
      const question = await box.innerText();
      if (answer === 'cancel') { await box.locator('button').nth(1).click(); return { choiceText, question }; }
      const r = await u.job(() => box.locator('button').first().click());
      return { choiceText, question, ...r, bell: await u.bell(3) };
    },
    area: async (name, x1, z1, x2, z2, dim = 'overworld') => {
      const row = page.locator('table.backup-table tr', { has: page.locator('code', { hasText: name }) }).first();
      const btn = row.locator('button[data-fkey^="restore:"]'); await btn.waitFor({ timeout: 180000 });
      for (let i = 0; i < 40 && await btn.isDisabled(); i++) await page.waitForTimeout(500);
      await btn.click(); await page.locator('#restore-choice .choice').nth(1).click();
      const m = page.locator('#area-restore'), n = m.locator('input[type=number]');
      for (const [i, v] of [x1, z1, x2, z2].entries()) await n.nth(i).fill(String(v));
      await m.locator('select').selectOption(dim);
      await m.getByRole('button', { name: 'Put it back' }).click();
      const box = u.box(); await box.waitFor({ timeout: 180000 }); const question = await box.innerText();
      return { question, ...(await u.job(() => box.locator('button').first().click())), bell: await u.bell(3) };
    },
    // Backups (or Settings) page: Export server… with the boxes given ticked; the job's words
    exportServer: async ({ backups = false, untick = [] } = {}) => {
      const open = page.getByRole('button', { name: 'Export server…', exact: true }).first();
      await open.waitFor(); for (let i = 0; i < 40 && await open.isDisabled(); i++) await page.waitForTimeout(500);
      await open.click();
      const box = page.locator('#export-choices'); await box.waitFor({ timeout: 30000 });
      const choices = await box.innerText();
      if (backups) await box.getByRole('checkbox', { name: /Include backups/ }).check();
      for (const x of untick) await box.getByRole('checkbox', { name: x }).uncheck();
      return { choices, ...(await u.job(() => box.getByRole('button', { name: 'Export', exact: true }).click())) };
    },
    // Updates page: Check now
    check: async () => { const b = page.getByRole('button', { name: 'Check now', exact: true }).first(); await b.waitFor({ timeout: 180000 }); const r = await u.job(() => b.click()); await page.waitForTimeout(1500); return { ...r, page: await u.text() }; },
    // Updates page: Apply update, and yes
    apply: async () => {
      const b = page.getByRole('button', { name: /^(Apply update|Install server)/ }).first(); await b.waitFor({ timeout: 180000 });
      return u.job(async () => { await b.click(); const box = u.box(); if (await box.waitFor({ timeout: 8000 }).then(() => true, () => false)) await box.locator('button').first().click(); });
    },
    // Updates page: Test the update on a copy, for n minutes; the report's words
    rehearse: async (n = 1) => {
      const b = page.getByRole('button', { name: /^Test (the update|again)$/ }); await b.waitFor({ timeout: 180000 });
      await page.getByLabel('How long to watch the copy').selectOption(String(n)); await b.click();
      const box = u.box(); if (await box.waitFor({ timeout: 8000 }).then(() => true, () => false)) await box.getByRole('button', { name: 'Test it' }).click();
      await page.waitForTimeout(3000); const steps = [];
      for (let i = 0; i < 900; i++) {
        const st = await page.evaluate(async () => api('/api/updates/rehearsal'));
        const j = st.rehearsal; if (j && j.state === 'running') { if (steps.at(-1) !== j.step) steps.push(j.step); }
        else { await page.waitForTimeout(2500); return { steps, rehearsal: j, report: st.report, page: await page.locator('.card', { hasText: 'Test it on a copy first' }).first().innerText() }; }
        await page.waitForTimeout(1000);
      }
      throw new Error('the test on a copy never ended');
    },
    // Mods page: Local files (the page's own file box), one file after another
    addJars: async (files) => {
      const seen = (await u.toasts()).length;
      await page.locator('#main input[type=file][accept=".jar"]').first().setInputFiles(files);
      for (let i = 0; i < 60; i++) { await page.waitForTimeout(500); if ((await u.toasts()).length >= seen + [].concat(files).length) break; }
      await page.waitForTimeout(800); return (await u.toasts()).slice(seen);
    },
    // Mods page: Manage Mods open; its rows {key, side, text}
    manage: async () => {
      if (!await page.locator('.mod-manager-drawer').count()) { const b = page.getByRole('button', { name: /^Manage (Mods|Plugins)/ }).first(); await b.waitFor({ timeout: 180000 }); await b.click(); }
      await page.locator('.mod-manager-drawer').waitFor(); await page.waitForTimeout(1200);
      return u.rows();
    },
    rows: () => page.evaluate(() => [...document.querySelectorAll('.mod-manager-row')].map((r) => ({ key: r.dataset.key, side: (r.querySelector('.side-tag') || {}).innerText || '',
      text: r.innerText.replace(/\s*\n\s*/g, ' | ') }))),
    row: (name) => page.locator('.mod-manager-row', { hasText: name }).first(),
    // the side button of a mod in Manage Mods, and the side picked in its menu; what the page said
    side: async (name, to) => {
      await u.manage(); const seen = (await u.toasts()).length;
      await u.row(name).locator('button.side-tag').click();
      await page.locator('#side-menu .side-item', { hasText: to }).first().click();
      for (let i = 0; i < 40 && (await u.toasts()).length === seen; i++) await page.waitForTimeout(500);
      await page.waitForTimeout(1200); return { toasts: (await u.toasts()).slice(seen), rows: await u.rows() };
    },
    // Remove in Manage Mods, yes to its question if it asks
    remove: async (name) => {
      await u.manage(); const seen = (await u.toasts()).length;
      await u.row(name).locator('button.danger', { hasText: 'Remove' }).click();
      const box = u.box(); if (await box.waitFor({ timeout: 3000 }).then(() => true, () => false)) await box.locator('button').first().click();
      for (let i = 0; i < 40 && (await u.toasts()).length === seen; i++) await page.waitForTimeout(500);
      const asks = []; for (let i = 0; i < 3 && await u.box().waitFor({ timeout: 2500 }).then(() => true, () => false); i++) { asks.push(await u.box().innerText()); await u.box().locator('button').first().click(); await page.waitForTimeout(1500); }  // (from your friends' mods too: yes)
      await page.waitForTimeout(1200); return { toasts: (await u.toasts()).slice(seen), asks, rows: await u.rows() };
    },
    // Servers page: Import a server…, that export (by the start of its file name); the new server's id and what was said
    importServer: async (file) => {
      await u.go(null, 'servers'); const had = await page.evaluate(() => api('/api/hub').then((r) => r.servers.map((s) => s.id)));
      await page.getByRole('button', { name: 'Import a server…' }).first().click();
      const list = page.locator('#exports-list'); await list.waitFor();
      await list.locator('.mod-manager-row', { hasText: file }).first().getByRole('button', { name: 'Import' }).click();
      for (let i = 0; i < 600; i++) {
        await page.waitForTimeout(1000);
        const s = await page.evaluate(() => api('/api/hub').then((r) => r.servers.map((s) => ({ id: s.id, name: s.name, job: s.job, state: s.state }))));
        const fresh = s.filter((x) => !had.includes(x.id)); const t = await u.toasts();
        if (fresh.length && !fresh[0].job) { await page.waitForTimeout(2500); return { id: fresh[0].id, name: fresh[0].name, toasts: await u.toasts(), page: (await u.text()).slice(0, 1500) }; }
        if (t.some((x) => x.startsWith('⚠'))) return { id: null, toasts: t };
      }
      throw new Error('import never ended');
    },
    // Mods page: Download mods, search, tick the one with that exact name, Add selected mods
    addMod: async (name) => {
      const seen = (await u.toasts()).length;
      await page.getByRole('button', { name: /Download (mods|plugins)/ }).first().click();
      const q = page.locator('input[type=search][aria-label="Search"]').last(); await q.waitFor(); await q.fill(name);
      const box = page.locator('.browse-results').getByRole('checkbox', { name: `Select ${name}`, exact: true }).first(); await box.waitFor({ timeout: 180000 });
      await box.check(); await page.waitForTimeout(2500);
      await page.getByRole('button', { name: /^Add selected/ }).click();
      for (let i = 0; i < 120 && (await u.toasts()).length === seen; i++) await page.waitForTimeout(500);
      await page.waitForTimeout(2500); await u.shot('addmod');
      const asks = []; for (let i = 0; i < 3 && await u.box().isVisible().catch(() => false); i++) { asks.push(await u.box().innerText()); await u.box().locator('button').first().click(); await page.waitForTimeout(2000); }
      return { toasts: (await u.toasts()).slice(seen), asks };
    },
    // Settings page: {label: value} (boxes: true/false; "adv:" before a label: one of the Advanced server settings), then Save settings
    settings: async (what) => {
      const form = page.locator('#main form').first(); await form.locator('button[type=submit]').waitFor({ timeout: 180000 }); await page.waitForTimeout(500);
      if (Object.keys(what).some((k) => k.startsWith('adv:'))) await form.locator('details.advanced > summary').click();
      for (const [k, v] of Object.entries(what)) {
        const where = k.startsWith('adv:') ? form.locator('.props') : form, label = k.replace(/^adv:/, '');
        const l = where.locator('label', { hasText: label }).first(), sel = l.locator('select'), box = l.locator('input');
        await l.waitFor({ timeout: 20000 });  // (a setting the page doesn't have: said soon)
        if (await sel.count()) await sel.selectOption(String(v)); else if (typeof v === 'boolean') await box.setChecked(v); else await box.fill(String(v));
      }
      const seen = (await u.toasts()).length; await form.locator('button[type=submit]').click();
      for (let i = 0; i < 60 && (await u.toasts()).length === seen; i++) await page.waitForTimeout(500);
      await page.waitForTimeout(1500); return (await u.toasts()).slice(seen);
    },
    // Backups page, Backup settings: parts ticked/unticked and "Also copy every backup to", then Save backup settings
    backupSettings: async (parts = {}, copyTo = null, { keep = null, copyKeep = null, cloud = null, cloudKeep = null } = {}) => {
      const card = page.locator('.card', { has: page.getByRole('button', { name: 'Save backup settings' }) }).last(); await card.waitFor();
      for (const [k, v] of Object.entries(parts)) await card.getByRole('checkbox', { name: k, exact: true }).setChecked(v);
      if (copyTo !== null) await card.getByLabel('Also copy every backup to', { exact: true }).fill(copyTo);
      if (keep !== null) await card.locator('label', { hasText: 'Backups to keep' }).locator('input').fill(String(keep));
      if (copyKeep !== null) await card.locator('label.self-start', { hasText: 'Copies to keep there' }).locator('input').fill(String(copyKeep));
      if (cloud !== null) await card.locator('.cloud-setting input[type=checkbox]').setChecked(cloud);
      if (cloudKeep !== null) await card.locator('input.cloud-keep').fill(String(cloudKeep));
      const seen = (await u.toasts()).length; await card.getByRole('button', { name: 'Save backup settings' }).click();
      for (let i = 0; i < 60 && (await u.toasts()).length === seen; i++) await page.waitForTimeout(500);
      await page.waitForTimeout(1500); return (await u.toasts()).slice(seen);
    },
    // the Start button at the top, as a person presses it: the state it ends in and all that was said
    start: async (ms = 900000) => {
      const seen = (await u.toasts()).length; await page.locator('#btn-start').click();
      const end = Date.now() + ms; let calm = 0;
      while (Date.now() < end) {
        await page.waitForTimeout(1000); const s = await u.status(), t = (await u.toasts()).slice(seen);
        if (s.state === 'running' && !s.job) return { state: s.state, toasts: t, bell: await u.bell(4) };
        if (s.state === 'stopped' && !s.job) { if (++calm > 8 || t.some((x) => x.startsWith('⚠'))) { await page.waitForTimeout(1500); return { state: s.state, toasts: (await u.toasts()).slice(seen), bell: await u.bell(4), last: s.last_job, page: (await u.text()).slice(0, 1200) }; } } else calm = 0;
      }
      throw new Error('start never ended');
    },
    // Updates page of a modpack's server: look for a new version, pick the one with that number, see what changes, Update the pack, yes. wait=false: only started
    packUpdate: async (version, wait = true) => {
      const card = page.locator('.card', { has: page.getByRole('button', { name: 'Look for a new version of the pack' }) }).last();
      await card.getByRole('button', { name: 'Look for a new version of the pack' }).click();
      const pick = card.getByLabel('Version of the pack'); await pick.waitFor({ timeout: 90000 });
      const id = await pick.evaluate((el, v) => ([...el.options].find((o) => o.textContent.includes(v)) || {}).value, version);
      if (!id) throw new Error('no such version offered: ' + await pick.innerText());
      await pick.selectOption(id); await card.getByRole('button', { name: 'See what changes' }).click();
      const go = card.getByRole('button', { name: 'Update the pack', exact: true }); await go.waitFor({ timeout: 180000 });
      const changes = await card.innerText();
      const press = async () => { await go.click(); const b = u.box(); await b.waitFor(); await b.locator('button').first().click(); };
      if (!wait) { await press(); await page.waitForTimeout(1500); return { changes, toasts: await u.toasts() }; }
      const r = await u.job(press); return { changes, ...r, bell: await u.bell(3) };
    },
    // Friends page: the links shown (their text isn't printed: only a check sum of each), and what the page says
    links: async () => {
      await page.waitForTimeout(2500);
      return page.evaluate(async () => {
        const out = []; for (const i of document.querySelectorAll('.invite input')) {
          const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(i.value)).catch(() => null);
          out.push({ label: (i.closest('.invite').querySelector('strong') || {}).innerText, sum: d ? [...new Uint8Array(d)].slice(0, 5).map((x) => x.toString(16).padStart(2, '0')).join('') : String(i.value.length) }); }
        return { links: out, buttons: [...document.querySelectorAll('#main button')].map((b) => b.innerText).filter((x) => /links/i.test(x)), text: document.querySelector('#main').innerText.replace(/craft-conductor-\S+|https?:\S+/g, '<link>').slice(0, 900) };
      });
    },
    pressLinks: async (button, yes) => {
      const seen = (await u.toasts()).length; await page.getByRole('button', { name: button, exact: true }).first().click();
      const b = u.box(); await b.waitFor(); const q = await b.innerText(); await b.getByRole('button', { name: yes, exact: true }).click();
      for (let i = 0; i < 40 && (await u.toasts()).length === seen; i++) await page.waitForTimeout(500);
      return { question: q, toasts: (await u.toasts()).slice(seen), ...(await u.links()) };
    },
    // Craft Conductor settings, Folders: Change… at Servers / Backups / Exports, that folder typed and opened, Use this folder, and yes.
    // seen: a text to wait for while it moves ("Moving"), then come back at once
    place: async (kind, to, { until = null } = {}) => {
      await page.goto(base + '/#craft-conductor'); await page.reload(); await page.getByRole('button', { name: 'Folders', exact: true }).click();
      const row = page.locator('.place-row', { hasText: kind }).filter({ has: page.locator('strong', { hasText: new RegExp('^' + kind + '$') }) }).first(); await row.waitFor();
      const seen = (await u.toasts()).length; await row.getByRole('button', { name: 'Change…' }).click();
      const m = page.locator('#folder-browser'); await m.waitFor(); await page.waitForTimeout(1200);
      const up = to.replace(/[\\/][^\\/]+$/, ''), leaf = to.slice(up.length + 1);
      await m.locator('input').first().fill(up); await m.getByRole('button', { name: 'Open', exact: true }).click(); await page.waitForTimeout(1200);
      if (await m.locator('.folder-row', { hasText: leaf }).count()) { await m.locator('input').first().fill(to); await m.getByRole('button', { name: 'Open', exact: true }).click(); }
      else { await m.getByRole('button', { name: 'New folder…' }).click(); const b = u.box(); await b.locator('input').fill(leaf); await b.locator('button').first().click(); }
      await page.waitForTimeout(1500); await m.getByRole('button', { name: 'Use this folder' }).click();
      const b = u.box(); let question = ''; if (await b.waitFor({ timeout: 180000 }).then(() => true, () => false)) { question = await b.innerText(); await b.locator('button').first().click(); }
      const words = [];
      for (let i = 0; i < 3000; i++) {
        await page.waitForTimeout(300); const line = await page.locator('.place-rows ~ .notice, .notice[role=status]').allInnerTexts().catch(() => []);
        for (const x of line) if (/Moving/.test(x) && words.at(-1) !== x) words.push(x);
        if (until && words.some((x) => x.includes(until))) return { question, words };
        const t = (await u.toasts()).slice(seen); if (t.length && !(line.some((x) => /Moving/.test(x)))) return { question, words, toasts: t, rows: await page.locator('.place-rows').first().innerText() };
      }
      throw new Error('moving never ended');
    },
    // the server list: Delete on that server's card, Delete everything, its name, and the button; what the window or the page says
    deleteServer: async (sid, name, go = true) => {
      await u.go(null, 'servers'); const seen = (await u.toasts()).length;
      await page.locator(`button[data-act="delete"][data-sid="${sid}"]`).first().click();
      const m = page.locator('#delete-server'); await m.waitFor(); await page.waitForTimeout(1500);
      await m.locator('.choice').nth(1).click(); const dialog = await m.innerText();
      if (!go) return { dialog };
      await m.locator('form input').fill(name); await m.getByRole('button', { name: 'Delete everything', exact: true }).last().click();
      for (let i = 0; i < 600; i++) {
        await page.waitForTimeout(500); const t = (await u.toasts()).slice(seen);
        if (!await m.count()) { await page.waitForTimeout(1500); return { dialog, gone: true, said: (await u.toasts()).slice(seen).join(' | ') }; }
        const e = await m.locator('p.error').innerText({ timeout: 3000 }).catch(() => ''); if (e) { await u.shot('delete-refused'); return { dialog, gone: false, said: e, toasts: t }; }
      }
      throw new Error('delete never ended');
    },
    // Backups page: each backup's row as text, and the list "In <cloud>" ([{text, download}]) when there's one
    backupRows: async () => { for (let i = 0; i < 40; i++) { const n = await page.evaluate(() => api('/api/backups').then((r) => r.backups.length).catch(() => -1)), m = await page.locator('table.backup-table').first().locator('tbody tr').count().catch(() => 0); if (n >= 0 && m >= n) break; await page.waitForTimeout(500); } await page.waitForTimeout(2500);
      await page.waitForFunction(() => ![...document.querySelectorAll('.cloud-st, .card p.muted.small')].some((x) => x.textContent.trim() === 'Looking…' && x.offsetParent), null, { timeout: 90000 }).catch(() => {});  // (the cloud's list is asked beside the page since #843: read once it's there)
      return page.evaluate(() => { const t = [...document.querySelectorAll('table.backup-table')], rows = (x) => x ? [...x.querySelectorAll('tbody tr')].map((r) => r.innerText.replace(/\s*[\n\t]\s*/g, ' | ')) : [];
      const cloud = [...document.querySelectorAll('.card')].filter((c) => c.querySelector('h3') && /^\s*In /.test(c.querySelector('h3').innerText)).pop(); const ct = cloud && cloud.querySelector('table');
      return { here: rows(t.find((x) => x !== ct)), cloud: cloud ? rows(ct) : null, cloudText: cloud ? cloud.innerText.slice(0, 300) : '' }; }); },
    text: () => page.locator('#main').innerText(),
  };
  let code = 0;
  try { const out = await require(path.resolve(process.argv[2]))(page, u, a); console.log('RESULT ' + JSON.stringify(out === undefined ? null : out)); }
  catch (e) {
    console.log('FAILED:', String(e.stack || e).split('\n').slice(0, 9).join('\n'));
    try { await u.shot('_failure'); console.log('toasts:', JSON.stringify(await u.toasts())); } catch (_) { /* gone */ }
    code = 1;
  }
  if (errors.length) console.log('page errors:', JSON.stringify(errors));
  await browser.close(); process.exit(code);
})();
