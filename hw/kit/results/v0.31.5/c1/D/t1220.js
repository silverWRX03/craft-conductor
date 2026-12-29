// 1220: a frozen Minecraft (its java suspended) can still be stopped, and started again. node t1220.js
const d = require('./d.js');
const see = async () => {
  const sid = await d.make('Test 1220', 0); d.take('D-1220');
  await d.start(sid); const pid = d.javaPid(sid);
  const page = await d.open(); await d.go(page, `#s/${sid}/console`);
  const fr = d.run('python', [`${d.D}/suspend.py`, 'suspend', String(pid)]); d.log(fr.trim()); if (!/suspend status 0\b/.test(fr)) throw new Error("java wasn't frozen, so nothing can be said: " + fr.trim());
  const box = page.getByLabel('Server command'), long = 'say ' + 'x'.repeat(4000); let n = 0, said = '';
  const t = Date.now();
  while (n < 400 && !said && Date.now() - t < 240000) {
    await box.fill(long); await d.press(page, 'Send'); n++; await page.waitForTimeout(250);
    said = (await d.seen(page, false)).find((x) => /console|frozen/i.test(x)) || '';
  }
  d.log(`after ${n} commands, ${((Date.now() - t) / 1000).toFixed(0)} s:`, said || '(nothing said)');
  await d.shot(page, '1220-frozen');
  const ts = Date.now(); await page.click('#btn-stop'); const q = await d.answer(page, 'Stop', 2000); d.log('question:', q);
  await d.stateIs(sid, 'stopped', 300).catch((e) => d.log(e.message)); const took = Math.round((Date.now() - ts) / 1000);
  await page.waitForTimeout(3000); const pill = await d.pill(page), msgs = await d.seen(page);
  const java = d.alive(pid);
  await d.shot(page, '1220-stopped');
  await page.click('#btn-start'); await d.stateIs(sid, 'running', 240); await page.waitForTimeout(2500);
  const again = await d.pill(page), pid2 = d.javaPid(sid);
  await d.stop(sid); d.free('D-1220');
  return { n, said, took, pill, msgs: msgs.slice(-2), java, again, newJava: pid2 !== pid && !!pid2 };
};
const judge = (o) => {
  d.ok("the page says the server isn't reading its console and may be frozen", /isn't reading its console/.test(o.said) && /frozen/.test(o.said), o.said);
  d.ok('Stop: stopped after about two minutes', o.pill === 'stopped' && o.took > 60 && o.took < 200, `${o.took} s, "${o.pill}", ${JSON.stringify(o.msgs)}`);
  d.ok('its java is gone', o.java === false, o.java);
  d.ok('Start works again', o.again === 'running' && o.newJava === true, `"${o.again}", a new java: ${o.newJava}`);
  return d.result(1220, `Real vanilla 26.1.2, java suspended (NtSuspendProcess). After ${o.n} commands of 4,000 letters typed in the console: "${o.said}". Stop: "${o.pill}" after ${o.took} s, java ${o.java ? 'STILL THERE' : 'gone'}. Start: "${o.again}".`, { files: 't1220.js, shots/1220-frozen.png, shots/1220-stopped.png' });
};
d.main(() => d.judged(1220, see, judge, {
  'nothing said about the console': (o) => { o.said = ''; }, 'still stopping': (o) => { o.pill = 'stopping'; }, 'stopped only after 290 s': (o) => { o.took = 290; }, 'its java still runs': (o) => { o.java = true; },
  "Start doesn't bring it up": (o) => { o.again = 'stopped'; }, 'a value missing': (o) => { delete o.again; } }));
