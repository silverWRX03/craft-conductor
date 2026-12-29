// 1247: hub.pid holding another program's number doesn't keep Craft Conductor from opening; a second one while it runs says so.
const d = require('./d.js');
d.main(async () => {
  for (const s of await d.servers()) if (s.state !== 'stopped') await d.stop(s.id);
  const st = `${d.HOME}/.craft-conductor`, a = `${st}/hub.pid`, b = `${st}/hub.pid.started`; d.log('ended by force:', d.killPanel()); await d.sleep(1500);
  const pid = d.fs.readFileSync(a, 'utf8').trim(), started = d.fs.readFileSync(b, 'utf8'); d.log('hub.pid', pid, '| hub.pid.started', started);
  d.ok('hub.pid holds a number, hub.pid.started the same after "pid"', /^\d+$/.test(pid) && new RegExp(`"pid":\\s*${pid}\\b`).test(started), started);
  const other = d.cp.spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { windowsHide: true, stdio: 'ignore' }); await d.sleep(800);
  d.fs.writeFileSync(a, d.fs.readFileSync(a, 'utf8').replace(pid, String(other.pid))); d.fs.writeFileSync(b, started.replace(new RegExp(`("pid":\\s*)${pid}\\b`), `$1${other.pid}`));
  d.log('now', d.fs.readFileSync(a, 'utf8'), d.fs.readFileSync(b, 'utf8'));
  const n = d.fs.statSync(`${d.D}/panel.out`).size, t = Date.now(); const r = d.up(), out = d.fs.readFileSync(`${d.D}/panel.out`).subarray(n).toString();
  d.ok('the control panel opens, nothing says that it is already running', /panel D: http/.test(r) && !/already running/.test(out) && (await d.servers()).length > 0, `${((Date.now() - t) / 1000).toFixed(0)} s`);
  d.ok('the other program is still open', d.alive(other.pid) && other.exitCode === null);
  const page = await d.open(); await d.go(page, '#servers'); await d.shot(page, '1247-open'); d.ok('its page shows the servers', await page.locator('.server-card').count() > 1);
  const log = `${d.D}/opened.log`, before = d.fs.existsSync(log) ? d.fs.readFileSync(log, 'utf8') : ''; const again = d.cli(['start', '--web-port', String(d.PORT)]); await d.sleep(1500);
  const opened = (d.fs.existsSync(log) ? d.fs.readFileSync(log, 'utf8') : '').slice(before.length).trim();
  d.ok("a second one says it's already running", /already running/.test(again.out), again); d.ok('and shows the page (the browser is asked to open it)', opened.includes(`localhost:${d.PORT}`) || opened.includes(`127.0.0.1:${d.PORT}`), opened.replace(/[?#].*/, '…'));
  d.ok('the first one goes on', (await d.servers()).length > 0); other.kill();
  d.result(1247, `Panel ended by force with no server running; hub.pid and hub.pid.started both held ${pid}, changed in both to the pid of another open program (a hidden node of the test's own). Opened again: the panel came up, no "already running", the other program stayed open. A second start: "${again.out.split('\n')[0].replace(/http\S+/, '<address>')}", and the page's address went to the browser (a stand-in that only writes it down).`,
    { not_seen: 'the last sentence: an update to a version that fails to start, put back without a command window (needs a newer version than this build)', status: d.checks.some((c) => !c.good) ? 'fail' : 'blocked', files: 't1247.js, shots/1247-open.png' });
});
