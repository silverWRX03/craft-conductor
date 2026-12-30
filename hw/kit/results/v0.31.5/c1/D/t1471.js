// 1471: a Fabric server whose Minecraft file was cut in half fails in its first step: no window opens, and the page says within 30 s that it didn't start, and why; with the whole file back it runs (#865). node t1471.js
// Only on GitHub's computers: on 579cc0ef and older builds Fabric Loader's error window opens and the start hangs behind it (there this test has to FAIL; it gives up after 3 minutes and ends that server's java).
// node t1471.js wrong: feeds what a run saw (seen-1471.json) to the same judge with one value wrong at a time; starts nothing.
const trying = process.argv[2] === 'wrong'; if (!process.env.GITHUB_ACTIONS && !trying) { console.log("only on GitHub's computers"); process.exit(1); }
const d = require('./d.js'), crypto = require('node:crypto'), fs = d.fs; const GIVE_UP = 180, LIMIT = 30;
const hash = (f) => { try { return { size: fs.statSync(f).size, sha: crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex').slice(0, 12) }; } catch (e) { return { size: -1, sha: e.code }; } };
const secs = (t) => Math.round((Date.now() - t) / 100) / 10, NOT_STARTED = /(didn.t|did not) (finish )?start/i;

const see = async () => {
  const sid = await d.make('Test 1471', 16, { loader: 'fabric' }); if ((await d.status(sid)).state !== 'stopped') await d.stop(sid);
  const folder = `${d.dir(sid)}/server/.fabric/server`, jars = fs.readdirSync(folder).filter((x) => /^\d[\w.-]*-server\.jar$/.test(x)); if (jars.length !== 1) throw new Error(`Minecraft's file isn't where the test looks for it: ${fs.readdirSync(folder).join(', ')}`);
  const jar = `${folder}/${jars[0]}`, kept = `${d.D}/upd/1471-whole.jar`, whole = hash(jar), o = { jar: jars[0], whole }; fs.mkdirSync(`${d.D}/upd`, { recursive: true }); fs.copyFileSync(jar, kept); if (hash(kept).sha !== whole.sha) throw new Error('the copy of the whole file is not the same');
  const page = await d.open(); await d.go(page, `#s/${sid}/dashboard`); await page.waitForTimeout(2500); const watch = d.winWatch('1471', 1500); await watch.ready(); d.take('D-1471'); let stopped = false;
  // what the page says now: its messages (each one is kept as it comes), and the Dashboard's card about a server that didn't start, with what's folded in under "What Minecraft said"
  const says = async () => { const said = (await d.seen(page, false)).filter((x) => NOT_STARTED.test(x)), c = page.locator('#main .problem'); const card = await c.count() ? (await c.first().evaluate((e) => e.textContent)).replace(/\s+/g, ' ').trim() : ''; return { message: said.join(' // ').slice(0, 1500), card: card.slice(0, 1500) }; };
  try {
    fs.truncateSync(jar, Math.floor(whole.size / 2)); o.cut = hash(jar); d.log('cut in half', jars[0], whole, '->', o.cut);
    const before = JSON.stringify((await d.status(sid)).last_job); let busy = false; await d.seen(page); const t = Date.now(), pids = new Set(); await page.click('#btn-start'); o.said = null; o.ended = null; o.gaveUp = false; o.title = '';
    while (secs(t) < GIVE_UP && (!o.said || o.ended === null)) {
      const p = d.javaPid(sid); if (p) pids.add(p); const s = await says(); if (!o.said && (s.message || NOT_STARTED.test(s.card))) { o.said = { after: secs(t), ...s }; d.log('the page says so', o.said); await d.shot(page, '1471-said'); }
      const st = await d.status(sid); busy = busy || !!st.job || JSON.stringify(st.last_job) !== before; if (o.ended === null && busy && !st.job && st.state !== 'running') { o.ended = secs(t); d.log('the start has ended', o.ended, st.state, st.last_job); } if (st.state === 'running' && !st.job) { d.log('it runs, with half a file'); break; }
      await d.sleep(250);
    }
    if (o.ended === null && (await d.status(sid)).state !== 'running') { // (the fault: it hangs behind the window. Only this server's own java is ended)
      o.gaveUp = true; const p = d.javaPid(sid); if (p) pids.add(p); d.log('gave up after', secs(t), 's; its java:', p); await d.shot(page, '1471-hangs');
      if (p && /java/i.test(d.ps(`(Get-Process -Id ${p}).ProcessName`))) { o.title = d.ps(`(Get-Process -Id ${p}).MainWindowTitle`); d.log('its window is called', o.title); d.kill(p); }
      await d.idle(sid, 200).catch((e) => d.log('still busy:', e.message));
    }
    await page.waitForTimeout(4000); o.final = await says(); const s = await d.status(sid); o.state = s.state; o.pill = await d.pill(page); o.job = s.last_job && { ok: s.last_job.ok, message: String(s.last_job.message).slice(0, 1500) }; await d.shot(page, '1471-after', true);
    if (s.state !== 'stopped') await d.stop(sid).catch((e) => d.log(e.message)); o.pids = [...pids]; o.after = hash(jar); o.left = [...pids].filter((x) => d.alive(x)).length; d.log('the file after the start', o.after);
    // the whole file again
    fs.copyFileSync(kept, jar); o.back = hash(jar); await page.click('#btn-start'); o.asked = await d.answer(page, /^(Start|OK|Yes)/, 1500); const t2 = Date.now();
    o.again = await d.stateIs(sid, 'running', 600).then(() => 'running', async (e) => `${(await d.status(sid)).state} (${e.message.slice(0, 200)})`); o.againAfter = secs(t2); await page.waitForTimeout(2500); o.againPill = await d.pill(page); await d.shot(page, '1471-runs', true);
    const w = await watch.stop(); stopped = true; o.windows = w.all; o.looked = String(w.looked).trim(); o.whose = d.whose(w.all, o.pids); d.log(o.looked, o.whose);
  } finally {
    if (!stopped) await watch.stop().then((w) => d.log('windows', w.all), () => null);
    if ((await d.status(sid)).state !== 'stopped') await d.stop(sid).catch((e) => d.log(e.message)); if (hash(jar).sha !== whole.sha) fs.copyFileSync(kept, jar); fs.rmSync(kept, { force: true }); d.free('D-1471');
  }
  return o;
};

const judge = (o) => {
  const java = o.windows.filter((x) => /pid \d+ javaw?\.exe/i.test(x)), mine = [...new Set([...java, ...o.whose.ours])], said = o.said || { after: null, message: '', card: '' }, words = [o.final.card, o.final.message, said.card, said.message].join(' ');
  // the page names the start's log; the reason has to be in it (the page itself has no words of its own for this cause: an idea for 0.31.6)
  const file = (/details are in ([^\n]+?\.txt)/i.exec(words) || [])[1] || '', text = o.log !== undefined ? o.log : (file && fs.existsSync(file) ? fs.readFileSync(file, 'utf8') : '');
  const why = file ? (/[^\n]*(ZipException|error reading)[^\n]{0,160}/i.exec(text) || [''])[0].trim().slice(0, 260) : '';
  d.ok("Minecraft's file was cut in half before Start", o.cut.size === Math.floor(o.whole.size / 2) && o.cut.sha !== o.whole.sha, `${o.jar}: ${o.whole.size} bytes, then ${o.cut.size}`);
  d.ok('it stayed cut during the start (else the program or Fabric put it right by itself, and the first step has to be made to fail another way)', o.after.sha === o.cut.sha, `after the start ${o.after.size} bytes, ${o.after.sha === o.whole.sha ? 'the whole file again' : o.after.sha === o.cut.sha ? 'the same half' : 'another file'}`);
  d.ok('no window opened: none of a java.exe, none of the panel or what it started', mine.length === 0 && / looked [1-9]\d* times/.test(o.looked) && !/NOT LISTENING/.test(o.looked), `${o.looked}; ${mine.join(' ; ') || 'none'}${o.title ? `; the window is called "${o.title}"` : ''}`);
  d.ok('nor one that nobody can say whose it was', o.whose.unclear.length === 0, o.whose.unclear.join(' ; ') || 'none');
  d.ok(`within ${LIMIT} s the page says that the server didn't start`, said.after !== null && said.after <= LIMIT, said.after === null ? `not said in ${GIVE_UP} s` : `after ${said.after} s: ${(said.card || said.message).slice(0, 260)}`);
  d.ok('and where the details are; the reason is in that file', !!why, why ? `${file}: ${why}` : `message: ${o.final.message.slice(0, 200) || 'none'}; card: ${o.final.card.slice(0, 200) || 'none'}`);
  d.ok('the start ended by itself: the server is off, its java is gone', !o.gaveUp && o.ended !== null && o.state === 'stopped' && o.pill === 'stopped' && o.left === 0, `${o.gaveUp ? `hung, given up after ${GIVE_UP} s` : `ended after ${o.ended} s`}; ${o.state}, on the page "${o.pill}", java left: ${o.left}`);
  d.ok('the whole file back and Start: the server runs', o.back.sha === o.whole.sha && o.again === 'running' && o.againPill === 'running', `${o.back.size} bytes; ${o.again} after ${o.againAfter} s, on the page "${o.againPill}"`);
  return d.result(1471, `Fabric, ${o.jar} cut from ${o.whole.size} to ${o.cut.size} bytes (nothing put it right by itself). Start: the page said it after ${said.after} s, the start had ended after ${o.ended} s. The Dashboard's card: ${o.final.card ? `"${o.final.card.slice(0, 400)}"` : 'none'}; the message: ${said.message ? `"${said.message.slice(0, 400)}"` : 'none'}. No window (${o.looked}; other programs' windows: ${o.whose.others.length}). The whole file back, Start: running after ${o.againAfter} s.`, { files: 't1471.js, windows-1471.txt, shots/1471-said.png, shots/1471-after.png, shots/1471-runs.png' });
};

const FRAME = 'NEW 12:00:03 pid 5 java.exe class SunAwtFrame told by Windows | from java.exe:5*<craft-conductor-windows-x64.exe:4*<gone';
const run = () => d.judged(1471, see, judge, {
  "Fabric Loader's window": (o) => { o.windows.push(FRAME); }, "a black window of the panel's": (o) => { o.whose.ours.push(FRAME.replace('java.exe class SunAwtFrame', 'cmd.exe class ConsoleWindowClass')); }, 'a window of nobody knows whom': (o) => { o.whose.unclear.push('NEW 12:00:03 pid 0 ? class  already gone'); }, 'the watcher never looked': (o) => { o.looked = 'done 12:00:00, looked 0 times'; },
  'said after 31 s': (o) => { o.said.after = 31; }, 'never said': (o) => { o.said = null; }, 'no reason given': (o) => { o.said.card = o.said.message = o.final.card = o.final.message = "The server didn't start"; }, 'the log has no reason': (o) => { o.log = 'nothing'; }, 'it hung': (o) => { o.gaveUp = true; o.ended = null; }, 'the page still says starting': (o) => { o.pill = 'starting'; }, 'its java still runs': (o) => { o.left = 1; },
  'the file was put right by itself': (o) => { o.after = o.whole; }, 'the file was never cut': (o) => { o.cut = o.whole; }, "it doesn't run with the whole file": (o) => { o.again = 'stopped'; } });
if (trying) run().then(() => process.exit(), (e) => { console.log(e.message); process.exit(1); }); else d.main(run);
