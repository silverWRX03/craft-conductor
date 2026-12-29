// 1318: hours that begin while an update tries the server: it's started again after it. node t1318.js [1|2|3]: 2 = Stop just before the hours begin, and Minecraft is still saving when they do (held still for 12 s: a big world); 3 = the same, but it's off already when they begin.
const d = require('./d.js'); const NAME = 'Test 1258', part = process.argv[2] || '12';
const slotNow = () => { const n = new Date(); return n.getHours() * 2 + (n.getMinutes() >= 30 ? 1 : 0); };
const until = (slot) => { const n = new Date(); return new Date(n.getFullYear(), n.getMonth(), n.getDate(), 0, slot * 30, 0).getTime() - Date.now(); };
const clock = () => new Date().toTimeString().slice(0, 8);
// Minecraft held still for some seconds, as one that saves a big world; it always goes on again
const nt = (what, pid) => d.log(d.run('python', [`${d.D}/suspend.py`, what, String(pid)]).trim()); let held = 0; const goOn = () => { if (held) { nt('resume', held); held = 0; } }, hold = (pid, sec) => { nt('suspend', pid); held = pid; setTimeout(goOn, sec * 1000); };
d.main(async () => {
  const sid = await d.make(NAME, 4, { loader: 'fabric' }); await d.stop(sid); await d.api.post('/api/settings', { hours_on: false }, sid); const v = await d.older(sid), ev = [];
  // how long this computer takes from the press to "Minecraft starting", and until it's done: from the update just made (an older one comes the same way)
  const said = async (x) => ((await d.events(sid)).filter((y) => y.message.startsWith(x)).pop() || {}).time, t0 = await said('downloading Lithium'), t1 = await said('starting server'), t2 = await said('Updated: mod'); const measured = t0 && t1 > t0 && t2 > t1 ? Math.round((t1 - t0 + (t2 - t0)) / 2) + 1 : 0; d.log('this computer: starting after', t1 - t0, 's, done after', t2 - t0, 's; pressed', measured || 'at the usual', 's before the hours'); const page = await d.open();
  // The next half hour for which there's a slot in time. The hours are set only once the slot is there: a server that its hours start must never run without one.
  const next = async (page, need) => { for (;;) { let s = slotNow() + 1; if (until(s) < need * 1000) s += 1; if (s > 46) throw new Error('too late in the day for hours that begin today'); d.log(`for ${Math.floor(s / 2)}:${s % 2 ? '30' : '00'}, now ${clock()}`); await d.sleep(Math.max(0, until(s) - (need + (process.env.GITHUB_ACTIONS ? 540 : 60)) * 1000)); if (d.tryTake('D-1318', (until(s) - need * 1000) / 1000)) return s; await d.sleep(Math.max(0, until(s) + 5000)); } };
  try {
  if (part.includes('1')) {
    const at = await next(page, 100), h = await d.setHours(page, sid, at, 48); d.ok('hours that begin at the next half hour are on, the server is off', h.active && !h.on && (await d.status(sid)).state === 'stopped', h);
    d.log(`waiting for ${Math.round(until(at) / 1000)} s, now ${clock()}`); await d.sleep(Math.max(0, until(at) - 60000));
    await d.go(page, `#s/${sid}/updates`, true); await page.waitForTimeout(3000); const btn = page.locator('#main').getByRole('button', { name: 'Apply update' }); await btn.waitFor({ timeout: 30000 }); d.ok('the Updates page offers the update', !(await btn.isDisabled()), await d.text(page, '#main .notice'));
    // (how long before: this PC's own time from the press to "Minecraft starting", LEAD seconds; the test says about a minute)
    const lead = +(process.env.LEAD || measured || 25); while (until(at) > lead * 1000) await d.sleep(200); const pressed = clock(); await btn.click(); await d.answer(page, 'Update', 3000);
    let atHours = null; const seenStates = []; const n = (await d.events(sid)).length; await d.wait('the update to be done', async () => { const s = await d.status(sid); const x = `${s.state}/${s.job ? s.job.name : '-'}`; if (seenStates[seenStates.length - 1] !== x) { seenStates.push(x); d.log(clock(), x, s.last_job && s.last_job.message); } if (atHours === null && until(at) <= 0) { atHours = x; } return !s.job && until(at) < -5000; }, 600, 400);
    d.ok('the hours began while the update was trying the server', /starting|running/.test(atHours) && /update/.test(atHours), `at the half hour: ${atHours}`);
    await d.wait('started by its hours', async () => (await d.status(sid)).state === 'running', 200, 1000); const st = clock(); { const s = await d.status(sid), x = `${s.state}/${s.job ? s.job.name : '-'}`; if (seenStates.at(-1) !== x) seenStates.push(x); } const e = (await d.events(sid)).slice(n).map((x) => x.message); d.log(seenStates, e); await d.shot(page, '1318-after'); const pid = await d.wait('its java, alive', async () => { const x = d.javaPid(sid); return x > 0 && d.alive(x) && x; }, 30, 300).catch(() => 0); d.log('its java:', pid); await d.sleep(130000);
    d.ok('the update went in', (await d.lithium(sid)) === v.newest, `${v.now} -> ${await d.lithium(sid)}`); // (stopped after the try: its job may still be the update's, or none, or already the hours')
    const still = (await d.status(sid)).state, pidNow = d.javaPid(sid), tried = seenStates.indexOf('running/update'), off = seenStates.findIndex((x, i) => i > tried && /^stopped\//.test(x)), again = seenStates.findIndex((x, i) => i > off && /^(starting|running)\//.test(x) && !/update/.test(x)); const line = e.filter((x) => /server hours: starting the server/.test(x)).length;
    d.ok('after the try the server was stopped, and then started again', tried >= 0 && off > tried && again > off, seenStates);
    d.ok('it was started by its hours (Activity says so, once)', line === 1, { lines: line, e: e.map((x) => x.slice(0, 60)) });
    d.ok('two minutes later it is still running', still === 'running', still);
    d.ok('with the same Java all the time', pid > 0 && pidNow === pid && d.alive(pid), { 'just after its start': pid, 'two minutes later': pidNow, 'that one runs': d.alive(pid) });
    ev.push(`hours from the half hour, Apply update pressed at ${pressed} (${v.now} -> ${v.newest}); at the half hour the server was "${atHours}"; after the update it was stopped, started by itself by ${st} and still on 2 minutes later`); await d.stop(sid); d.free('D-1318');
  }
  for (const slow of [true, false]) if (part.includes(slow ? '2' : '3')) {
    await d.api.post('/api/settings', { hours_on: false }, sid); const at = await next(page, 130); await d.setHours(page, sid, at, 48); d.log(`waiting for ${Math.round(until(at) / 1000)} s, now ${clock()}`);
    await d.go(page, `#s/${sid}/dashboard`, true); await page.waitForTimeout(2500); await page.click('#btn-start'); await page.locator('#keep-on .keep-choice', { hasText: 'Until I stop it' }).click(); await d.stateIs(sid, 'running', 100); const pid = d.javaPid(sid);
    while (until(at) > 4000) await d.sleep(100); const pressed = clock(); if (slow) hold(pid, 12); await page.click('#btn-stop'); await d.answer(page, 'Stop', 800); while (until(at) > -300) await d.sleep(50); const then = d.alive(pid); d.log('at the half hour its Minecraft', then ? 'still ran' : 'had ended');
    if (then !== slow) throw new Error(`not the case this part is for: at the half hour its Minecraft ${then ? 'still ran' : 'had ended'}`);
    let back = ''; const from = Date.now(); while (Date.now() - from < 200000 && !back) { const s = await d.status(sid); if (!d.alive(pid) && s.state !== 'stopped' && s.state !== 'stopping') back = `${s.state} at ${clock()}`; await d.sleep(1000); } d.ok(`Stop 4 seconds before the hours begin, ${slow ? 'and it still saves when they do' : "and it's off already when they do"}: it stays off`, !back && !d.alive(pid), back || `off until ${clock()}`); await d.shot(page, `1318-stopped-${slow ? 'saving' : 'off'}`);
    ev.push(`running, Stop pressed at ${pressed}, 4 s before its hours began, ${slow ? 'its Minecraft held still for 12 s so that it still saved then' : 'off before they began'}: ${back || `still off at ${clock()}`}`); if (back) { await d.stateIs(sid, 'running', 100).catch(() => null); await d.stop(sid); } d.free('D-1318');
  }
  } finally { goOn(); await d.api.post('/api/settings', { hours_on: false }, sid); }
  d.result(1318, `Fabric 26.1.2, ${ev.join('; ')}.`, { not_seen: ['1', '2'].filter((x) => !part.includes(x)).map((x) => `part ${x}`).join(', '), files: 't1318.js, shots/1318-*.png' });
});
