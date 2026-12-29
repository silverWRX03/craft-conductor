// 1247's last sentence on GitHub's computers: makes the "0.31.6" that can't start, then runs tupd.js fail with the build under test.
// Not on this PC: tupd.js starts a copy of the program from a new folder, and Windows would ask the owner about its firewall.
const d = require('./d.js'), cp = require('child_process'), crypto = require('crypto'), fs = d.fs;
if (!process.env.GITHUB_ACTIONS) { console.log('only on GitHub\'s computers'); process.exit(1); }
const U = `${d.D}/upd`, F = `${U}/gh/fail`, N = 'craft-conductor-windows-x64.exe'; fs.mkdirSync(F, { recursive: true });
fs.writeFileSync(`${U}/Fail.cs`, `using System;
static class Fail { static int Main(string[] a) { foreach (var x in a) if (x == "--version") { Console.WriteLine("craft-conductor 0.31.6"); return 0; } Console.Error.WriteLine("this version can't start"); return 3; } }`);
const run = (c, a) => cp.spawnSync(c, a, { windowsHide: true, encoding: 'utf8' });
const c = run('C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe', ['-nologo', '-target:winexe', `-out:${d.path.win32.normalize(`${F}/${N}`)}`, d.path.win32.normalize(`${U}/Fail.cs`)]); console.log(c.stdout, c.stderr);
const says = run(`${F}/${N}`, ['--version']).stdout.trim(), ends = run(`${F}/${N}`, ['start']).status; if (says !== 'craft-conductor 0.31.6' || ends !== 3) throw new Error(`the stand-in version isn't right: ${says}, ${ends}`);
// a windowed program, as every real version is: a console program gets a window of its own from Windows, and that would be the stand-in's window
const kind = (p) => { const b = fs.readFileSync(p); return b.readUInt16LE(b.readUInt32LE(0x3c) + 24 + 68); }; if (kind(`${F}/${N}`) !== 2 || kind(d.EXE) !== 2) throw new Error(`not both windowed programs: stand-in ${kind(`${F}/${N}`)}, program ${kind(d.EXE)}`);
fs.writeFileSync(`${F}/SHA256SUMS.txt`, `${crypto.createHash('sha256').update(fs.readFileSync(`${F}/${N}`)).digest('hex')}  ${N}\n`);
const r = cp.spawnSync('node', [`${d.D}/tupd.js`, 'fail'], { windowsHide: true, stdio: 'inherit', cwd: d.D, env: { ...process.env, FROM: d.EXE, PATH: `${process.env.PATH || process.env.Path};C:\\Program Files\\Git\\usr\\bin` } }); process.exit(r.status === null ? 1 : r.status);
