// 1258's update of Craft Conductor with a player on, on GitHub's computers: makes Test 1220 (the server that's copied), puts the kit's second build
// (next/, the same commit, calls itself 0.31.6) where the stand-in for GitHub offers it, then runs tupd.js stop with the build under test.
// Whatever stops it leaves a "blocked" line that says so: never nothing, never a pass. (Its name has "tupd.js" in it: that's what makes the kit build next/.)
// Not on this PC: tupd.js starts a copy of the program from a new folder, and Windows would ask the owner about its firewall.
const d = require('./d.js'), cp = require('child_process'), crypto = require('crypto'), fs = d.fs;
if (!process.env.GITHUB_ACTIONS) { console.log('only on GitHub\'s computers'); process.exit(1); }
const N = 'craft-conductor-windows-x64.exe', NEXT = `${d.ROOT}/next/${N}`, U = `${d.D}/upd`, G = `${U}/gh/good`, LOG = `${d.D}/practice/tupd-stop.log`, RES = `${d.OUT}/results.jsonl`;
const hash = (p) => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex'), lines = () => { try { return fs.readFileSync(RES, 'utf8').split('\n').filter(Boolean); } catch { return []; } };
const notRun = (why) => { const line = { id: 1258, status: 'blocked', exe: d.sha(), evidence: `NOT SEEN: an update of Craft Conductor with a player on. ${why}`, not_seen: 'an update of Craft Conductor itself with a player on', files: 'stop-tupd.js, tupd.js, practice/tupd-stop.log' }; fs.appendFileSync(RES, JSON.stringify(line) + '\n'); console.log('RESULT', JSON.stringify(line)); process.exit(1); };
const version = (p) => { const r = cp.spawnSync(p, ['--version'], { windowsHide: true, encoding: 'utf8', timeout: 120000 }); return `${r.stdout || ''}`.trim().split('\n').pop().trim(); };
(async () => {
  if (!fs.existsSync(NEXT)) notRun(`The build that calls itself 0.31.6 isn't there (${NEXT}).`);
  const now = version(d.EXE), next = version(NEXT); console.log('under test:', now, '| next:', next); if (!/\b0\.31\.6$/.test(next) || !/\b0\.31\.5$/.test(now)) notRun(`The two builds call themselves "${now}" and "${next}", not 0.31.5 and 0.31.6.`);
  const sid = await d.make('Test 1220', 0); if (sid !== 'test-1220') notRun(`The server to copy is ${sid}, not test-1220.`);
  fs.mkdirSync(G, { recursive: true }); fs.mkdirSync(`${d.D}/practice`, { recursive: true }); fs.copyFileSync(NEXT, `${G}/${N}`); fs.writeFileSync(`${G}/SHA256SUMS.txt`, `${hash(`${G}/${N}`)}  ${N}\n`);
  const before = lines().length, out = fs.openSync(LOG, 'w'), r = cp.spawnSync('node', [`${d.D}/tupd.js`, 'stop'], { windowsHide: true, stdio: ['ignore', out, out], cwd: d.D, env: { ...process.env, FROM: d.EXE, PATH: `${process.env.PATH || process.env.Path};C:\\Program Files\\Git\\usr\\bin` } }); fs.closeSync(out);
  const said = fs.readFileSync(LOG, 'utf8'); console.log(said); if (!lines().slice(before).some((l) => JSON.parse(l).id === 1258)) notRun(`tupd.js ended without a result (exit ${r.status}): ${(said.match(/FAILED: .*/) || ['see its log'])[0].slice(0, 300)}`);
  process.exit(r.status === null ? 1 : r.status);
})().catch((e) => notRun(`${e.message}`.slice(0, 400)));
