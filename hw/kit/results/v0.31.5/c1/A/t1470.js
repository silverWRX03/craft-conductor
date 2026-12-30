// 1470 (#863): a version picked in Change version is still picked when the check of the mods gets on and ends, and it's the one that Use this version takes; then Newest in the same way.
// The check of a few mods is over in a moment, so it's made to last as a big modpack's does: the panel starts afresh (nothing kept in its memory) and what Modrinth and Fabric answer trickles
// (Lithium's own list of versions doesn't). Once the page has wanted to draw Manage Mods again twice while the list was open, the line is quick again and the check ends.
const { run, slot, quiet, log, check, verdict, sleep, has, short, panel, net, open } = require('./lib.js');
const P = require('./lib.js').ports(1), HOST = 'api.modrinth.com', MODS = [['lithium', 'Lithium'], ['ferritecore', 'FerriteCore'], ['krypton', 'Krypton'], ['chunky', 'Chunky'], ['spark', 'spark'], ['clumps', 'Clumps']];
const slow = (rate) => ({ slow: { [HOST + '/v2/project/gvQqBUqZ']: 5e7, [HOST + '/v2/project/lithium']: 5e7, [HOST]: rate, 'meta.fabricmc.net': Math.min(rate, 8000) } });
run('1470', async (u) => {
  let v = u, id; const row = () => v.page.locator('.mod-manager-row').filter({ has: v.page.locator('.mod-manager-name strong', { hasText: /^Lithium$/ }) }).first();
  const again = async (state) => { if (v !== u) await v.close().catch(() => {}); panel.down(); net(state); await panel.up(); v = await open(); };
  const mod = async () => { const r = row(), key = await r.getAttribute('data-key'), m = await v.api('/api/mods', undefined, id); return { tags: (await r.locator('.tag').allInnerTexts()).filter((x) => /held/i.test(x)).join(), 'the server holds it at': ((m.held || {})[key] || {}).version || 'nothing', installed: (m.installed.find((x) => x.key === key) || {}).version }; };
  // The Mods page while its check runs -> Manage Mods -> Change version -> pick(the options) -> wait until the check is through -> what's picked then -> Use this version
  const round = async (name, pick) => {
    for (const rate of [60000, 25000, 10000]) {
      await again(slow(rate)); const { page } = v, polls = []; let began = 0, ended = 0;
      page.on('response', async (r) => { const p = new URL(r.url()).pathname; if (/\/mods\/filecheck$/.test(p)) { began = Date.now(); const j = await r.json().catch(() => ({})); if (!j.id) ended = Date.now(); } else if (/\/hub\/mods\/check$/.test(p)) { const j = await r.json().catch(() => ({})); polls.push([Date.now(), j.state]); if (j.state !== 'running') ended = Date.now(); } });
      await v.go(`#s/${id}/mods`);
      // counts what the page does, and changes nothing in it: each time it wants Manage Mods drawn again while the version list is open, and each time it did
      await page.evaluate(() => { window.__n = { wanted: 0, drawn: 0 }; const f = window.refreshModManager; window.refreshModManager = (owner) => { if (document.querySelector('.version-picker select')) window.__n.wanted++; return f(owner); }; });
      for (const end = Date.now() + 400000; !began && Date.now() < end;) await sleep(200); if (!began) throw new Error('the Mods page never began its check');
      await page.locator('#main .mod-summary button', { hasText: 'Manage Mods' }).click(); const d = page.locator('.mod-manager-drawer'); await d.waitFor(); const says = short(((await d.innerText()).replace(/\s+/g, ' ').match(/Checking that the mods start together…?( \([^)]*\))?/) || ['nothing about a check'])[0], 80);
      const r = row(); await r.locator('button.mod-version, button:has-text("Change version")').first().click(); const sel = () => row().locator('.version-picker select'); await sel().waitFor({ timeout: 120000 });
      await page.evaluate(() => new MutationObserver(() => { window.__n.drawn++; }).observe(document.querySelector('.mod-manager-body'), { childList: true }));
      const o = await sel().locator('option').evaluateAll((l) => l.map((x) => ({ value: x.value, text: x.textContent }))), w = pick(o); if (!w) throw new Error('no such version: ' + short(o.map((x) => x.text)));
      const count = () => page.evaluate(() => ({ ...window.__n })), n0 = await count(), at = Date.now(), over = !!ended; await sel().selectOption(w.value); const first = await sel().inputValue(); await v.shot(`t1470-${name}-picked`);
      for (const end = Date.now() + 120000; !ended && (await count()).wanted - n0.wanted < 2 && Date.now() < end;) await sleep(200); net();
      for (const end = Date.now() + 600000; !ended && Date.now() < end;) await sleep(300); if (!ended) throw new Error('the check of the mods never ended'); await v.settle(1500);
      const n = await count(), wanted = n.wanted - n0.wanted, shown = await sel().evaluate((s) => ({ value: s.value, text: s.selectedOptions[0].textContent })); await v.shot(`t1470-${name}-check-over`);
      log(name, { rate, 'check over before the pick': over, wanted, drawn: n.drawn - n0.drawn, 'seconds from the pick to its end': Math.round((ended - at) / 100) / 10 });
      if (over || wanted < 2) { log('the check was too quick: this try says nothing, once more on a slower line'); continue; }
      const from = (await v.toasts()).length; await row().getByRole('button', { name: 'Use this version' }).click(); await v.settle(2500);
      return { says, picked: w, first, shown, wanted, drawn: n.drawn - n0.drawn, polls: polls.filter((x) => x[0] >= at && x[1] === 'running').length, toast: short((await v.toasts()).slice(from).join(' '), 200), mod: await mod(), shot: await v.shot(`t1470-${name}-used`) };
    }
    throw new Error('the check of the mods was over too soon in three tries: nothing seen');
  };
  const both = (name, r) => {
    check(`${name}: Manage Mods says that the check runs, and while the version list was open the page wanted the list drawn again (its own refreshModManager, counted), after this many answers "running" of the check`, { says: r.says, wanted: r.wanted, 'answers "running"': r.polls, 'really drawn again': r.drawn }, (x) => has(x.says, 'Checking that the mods start together') && x.wanted >= 2, { says: 'nothing about a check', wanted: 1, 'answers "running"': 0, 'really drawn again': 0 });
    check(`${name}: picked, and what is picked once the check is through`, { picked: r.picked.text, then: r.shown.text, same: r.first === r.picked.value && r.shown.value === r.picked.value }, (x) => x.same === true, { picked: 'a', then: 'b', same: false });
  };
  try {
    await u.newServer(); await u.type('Fabric'); await u.version('26.1.2'); await u.mods(MODS); await u.fill({ name: 'Test 1470', port: P[0] });
    await u.ready(); quiet(); slot.take('1470'); const m = await u.make(); id = m.id; if ((await u.status(id)).state !== 'stopped') await u.stop(id); slot.free('1470'); if (!m.ok) throw new Error('not made: ' + m.message); await u.only(id);
    // ---- an older version
    const a = await round('older', (o) => o.filter((x) => x.value && !/⚠/.test(x.text) && !/\(installed\)/.test(x.text))[0]), number = a.picked.text.split(' · ')[0]; both('older', a);
    check('older: after Use this version', { toast: a.toast, tag: a.mod.tags, 'the server holds it at': a.mod['the server holds it at'] }, (x) => has(x.toast, number, 'picked') && has(x.tag, 'held at') && x['the server holds it at'] === a.picked.value, { toast: 'It follows the newest build again, from the next update.', tag: '', 'the server holds it at': 'nothing' });
    if (a.mod['the server holds it at'] !== a.picked.value) { verdict(1470, `Lithium ${number} on Fabric 26.1.2 with ${MODS.length} mods picked; the check made to last by a slow line to Modrinth and Fabric`, 'Newest again, as nothing is held', 't1470.js, t1470-*.png'); return; }
    // (until it's installed the tag says "held at a picked version": the page has a version's number only from what's installed. So the update is done, and the tag read again)
    await again({}); await v.go(`#s/${id}/updates`); const b = (await v.status(id)).last_job; await v.page.getByRole('button', { name: 'Check now' }).first().click(); await sleep(1000); await v.jobEnd(id, b, 300000); await v.go(`#s/${id}/updates`); await v.settle(1500);
    quiet(); slot.take('1470'); const c = (await v.status(id)).last_job; await v.page.getByRole('button', { name: 'Apply update', exact: true }).click(); await v.page.getByRole('alertdialog').getByRole('button', { name: 'Update', exact: true }).click(); await sleep(500); const j = await v.jobEnd(id, c); if ((await v.status(id)).state !== 'stopped') await v.stop(id); slot.free('1470'); if (!j.ok) throw new Error('the update to the older version: ' + j.message);
    await v.go(`#s/${id}/mods`); await v.page.locator('#main .mod-summary button', { hasText: 'Manage Mods' }).click(); await row().waitFor(); const held = await mod(); await v.shot('t1470-held');
    check('older: the mod, once the update has put it in', held, (x) => has(x.tags, 'held at ' + number) && x.installed === number, { tags: 'held at a picked version', 'the server holds it at': 'x', installed: 'y' });
    // ---- Newest again
    const e = await round('newest', (o) => o.find((x) => !x.value)); both('newest', e);
    check('newest: after Use this version', { toast: e.toast, tag: e.mod.tags || 'none', 'the server holds it at': e.mod['the server holds it at'] }, (x) => has(x.toast, 'follows the newest') && x.tag === 'none' && x['the server holds it at'] === 'nothing', { toast: 'Version picked', tag: 'held at ' + number, 'the server holds it at': a.picked.value });
    verdict(1470, `Lithium ${number} on Fabric 26.1.2 with ${MODS.length} mods picked; the check made to last by a slow line to Modrinth and Fabric (the panel started afresh before it)`, '', 't1470.js, t1470-*.png');
  } finally { net(); if (id) { await v.stop(id).catch(() => {}); await v.remove(id); } if (v !== u) await v.close().catch(() => {}); }
});
