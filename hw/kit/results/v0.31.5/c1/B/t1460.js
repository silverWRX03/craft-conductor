// 1460 (#842): the Dashboard's button for the EULA and the one for server-ip answer within about a second, and Start pressed right after it starts the server; then Check my setup still has Windows Firewall's line.
// Only on GitHub's computer: Start comes right after "Clear the address", so the server may listen on every address for that run (the kit writes 127.0.0.1 back a moment later).
const { test, sdir, fs, sleep, log, flat } = require('./lib.js');
test(1460, async (t) => {
  if (!process.env.GITHUB_ACTIONS || process.platform !== 'win32') throw new Error("1460 is for GitHub's Windows computers only");
  const LIMIT = 2000;  // ("within about a second": two at most, the script's own click and look included; set before the first run)
  const top = (p) => p.split('What Minecraft said')[0], sid = await t.make('Test 1460', 'fabric', '26.1.2', { mods: ['fabric-api'] }); await t.autoUpdate(false);
  const eula = sdir(sid, 'server', 'eula.txt'), props = sdir(sid, 'server', 'server.properties'), line = (f, re) => (re.exec(fs.readFileSync(f, 'utf8')) || [''])[0].trim();
  let r = await t.start(); t.check('the server runs before anything is changed', r.state === 'running', r.message); if (r.state !== 'running') return; await t.stop(); const port = (await t.status()).port;
  // The button on the card (and its question's), timed until the card has its tick; Start at the top pressed at once, without loading the page again.
  const press = async (label, yes, done) => {
    const before = ((await t.status()).last_job || {}).finished, from = t.since(), btn = t.page.locator('#main .problem').first().getByRole('button', { name: label, exact: true });
    let asked = '', t0 = Date.now(); log('press', label); await btn.click();
    if (yes) { const d = t.dialog(), b = d.getByRole('button', { name: yes, exact: true }); await b.waitFor({ timeout: 8000 }); asked = flat(await d.innerText()); t0 = Date.now(); await b.click(); }
    const words = await t.page.waitForFunction((src) => { const p = document.querySelector('#main .problem'), x = p ? p.innerText : ''; return x.includes('✓') && new RegExp(src, 'i').test(x) && x; }, done.source, { polling: 50, timeout: 60000 }).then((x) => x.jsonValue(), () => '');
    const t1 = Date.now(), ms = words ? t1 - t0 : null; await t.page.locator('#btn-start').click(); const gap = Date.now() - t1; log('its message after', ms, 'ms; Start pressed', gap, 'ms later'); if (gap > 2000) t.not(`Start right after "${label}": it took ${gap} ms to press it`);
    await t.maybe('Start anyway', 2); const j = await t.job('start', before, 900); await sleep(3500); const s = await t.status(), left = await t.problem(); log('start ->', s.state, '|', flat(j.message).slice(0, 300));
    return { asked, ms, gap, words: flat(words), state: s.state, port: s.port, message: j.message || '', left, said: t.said(from) };
  };
  // ---- the EULA
  fs.writeFileSync(eula, fs.readFileSync(eula, 'utf8').replace(/eula\s*=\s*true/i, 'eula=false')); if (line(eula, /^eula=.*$/m) !== 'eula=false') throw new Error('eula.txt not changed');
  r = await t.start(); await t.shot('a1-eula'); let b = await t.problemButtons(); t.check("eula=false: the Dashboard says that Minecraft's EULA hasn't been accepted", r.state === 'stopped' && /EULA hasn't been accepted/.test(top(r.problem)), [r.state, r.problem]);
  const has = b.includes('Read and accept the EULA'); t.check('eula=false: with the button Read and accept the EULA', has, b); if (!has) return;
  const e = await press('Read and accept the EULA', 'I accept the EULA', /EULA accepted/), file = line(eula, /^eula=.*$/m); await t.shot('a2-started');
  t.fact('EULA: milliseconds from "I accept the EULA" to "EULA accepted"', e.ms); t.fact('EULA: milliseconds from there to Start pressed', e.gap);
  t.check('EULA: "EULA accepted" shows within about a second', e.ms !== null && e.ms <= LIMIT, [e.ms, e.words]);
  t.check('EULA: Start pressed right away: the server starts', e.state === 'running' && file === 'eula=true' && !/EULA/.test(e.message), [e.state, file, e.message]);
  t.check('EULA: nothing is left under What went wrong', e.left === '' && e.state === 'running', [e.left, e.state]); await t.stop();
  // ---- server-ip (an address for examples only, which no computer has)
  const text = fs.readFileSync(props, 'utf8'); fs.writeFileSync(props, /^server-ip=/m.test(text) ? text.replace(/^server-ip=.*$/m, 'server-ip=203.0.113.9') : text.trimEnd() + '\nserver-ip=203.0.113.9\n'); if (line(props, /^server-ip=.*$/m) !== 'server-ip=203.0.113.9') throw new Error('server-ip not written');
  r = await t.start(); await t.shot('b1-address'); b = await t.problemButtons(); t.check("server-ip: the Dashboard says that this computer doesn't have the address", r.state === 'stopped' && /address this computer doesn't have/.test(top(r.problem)) && /server-ip/.test(top(r.problem)), [r.state, r.problem]);
  const can = b.includes('Clear the address'); t.check('server-ip: with the button Clear the address', can, b); if (!can) return;
  const a = await press('Clear the address', null, /server-ip is empty now/), ip = line(props, /^server-ip=.*$/m); await t.shot('b2-started');
  t.fact('server-ip: milliseconds from Clear the address to its message', a.ms); t.fact('server-ip: milliseconds from there to Start pressed', a.gap); t.fact('server-ip in the file afterwards (the kit writes 127.0.0.1 back)', ip);
  t.check('server-ip: its message shows within about a second', a.ms !== null && a.ms <= LIMIT, [a.ms, a.words]);
  t.check('server-ip: Start pressed right away: the server starts, on the same port', a.state === 'running' && a.port === port && !/203\.0\.113\.9/.test(ip), [a.state, a.port, port, a.message]);
  t.check('server-ip: nothing is left under What went wrong', a.left === '' && a.state === 'running', [a.left, a.state]);
  // ---- Check my setup, after both
  const t2 = Date.now(), d = await t.doctor(), secs = Math.round((Date.now() - t2) / 100) / 10; await t.shot('c-check'); t.fact('Check my setup: seconds until its lines are there, the script\'s own waits included', secs);
  const fw = (/Windows Firewall \/ (Windows Firewall (lets|doesn't let|blocks|is off)[^/]*)/.exec(d) || ['', ''])[1].trim(); t.check("Check my setup: Windows Firewall's line is there", fw !== '' && (fw.includes(String(port)) || /is off/.test(fw)), [fw, d]);
  await t.page.keyboard.press('Escape'); await t.stop();
});
