// A friend's computer on this PC (after tester E's idea): own Minecraft, launchers', Program Files and user folders; what the
// program would open (browser, Explorer, launchers) are stand-ins that only write it down.
const d = require('./d.js'); const { fs, path, cp } = d; const STUB = `${d.ROOT}/helpers/stub/stub.exe`;
class Friend {
  constructor(tag, exe = d.EXE) {
    this.dir = `${d.D}/friends/${tag}`; this.exe = exe; const w = (p) => { fs.mkdirSync(`${this.dir}/${p}`, { recursive: true }); return `${this.dir}/${p}`; };
    if (fs.existsSync(this.dir)) fs.rmSync(this.dir, { recursive: true, force: true });
    for (const p of ['_appdata', '_local/Programs/PrismLauncher', '_user/Downloads', 'home', 'pf', 'pf86/Minecraft Launcher', 'cwd', '_appdata/PrismLauncher/instances']) w(p);
    for (const to of ['cwd/explorer.exe', 'pf86/Minecraft Launcher/MinecraftLauncher.exe', 'browser.exe', '_local/Programs/PrismLauncher/prismlauncher.exe']) fs.copyFileSync(STUB, `${this.dir}/${to}`);
    fs.writeFileSync(`${this.dir}/_appdata/PrismLauncher/prismlauncher.cfg`, '[General]\nConfigVersion=1.2\nInstanceDir=instances\n');
    this.log = `${this.dir}/opened.log`; this.mc = `${this.dir}/_appdata/.minecraft`; this.prism = `${this.dir}/_appdata/PrismLauncher/instances`;
    const x = (p) => path.win32.normalize(`${this.dir}/${p}`), e = { ...process.env }; for (const k of Object.keys(e)) if (/^(NODEFAULTCURRENTDIRECTORYINEXEPATH|APPDATA|LOCALAPPDATA|USERPROFILE|PROGRAMFILES|PROGRAMFILES\(X86\)|BROWSER|STUB_LOG)$/i.test(k)) delete e[k];
    this.env = { ...e, CRAFT_CONDUCTOR_HOME: x('home'), APPDATA: x('_appdata'), LOCALAPPDATA: x('_local'), USERPROFILE: x('_user'), ProgramFiles: x('pf'), 'ProgramFiles(x86)': x('pf86'), BROWSER: x('browser.exe'), STUB_LOG: x('opened.log') };
  }
  url() { try { const r = JSON.parse(fs.readFileSync(`${this.mc}/craft-conductor/join-running.json`, 'utf8')); return `http://127.0.0.1:${r.port}/${r.token}/`; } catch { return ''; } }
  opened() { try { return fs.readFileSync(this.log, 'utf8').trim().split('\n').map((l) => l.split('\t')); } catch { return []; } }
  async join(invite) {
    this.p = cp.spawn(this.exe, ['join', invite], { cwd: `${this.dir}/cwd`, env: this.env, windowsHide: true, stdio: 'ignore' });
    return d.wait("the friend's page", () => this.url() && this.opened().some((l) => /browser/i.test(l[1])) && this.url(), 90, 400);
  }
  // the friend's page offers to set the game up: resolves with the name at its top; what it says instead is an error
  async offer(page) {
    await page.goto(this.url()); await page.waitForFunction(() => document.querySelector('.join-head h1') && document.querySelector('input[name=launcher]') || document.querySelector('#join .notice.bad'), null, { timeout: 60000 });
    if (!(await page.locator('input[name=launcher]').count())) { await d.shot(page, `friend-${path.basename(this.dir)}-refused`, true); throw new Error(`the friend's page says: ${(await page.locator('#join').innerText()).replace(/\s*\n\s*/g, ' / ').slice(0, 400)}`); }
    return page.locator('.join-head h1').innerText();
  }
  // on the page: only Prism ticked, Add to my launchers; resolves with what it says at the end
  async setUp(page) {
    const head = await this.offer(page); for (const x of await page.locator('input[name=launcher]').all()) await x.setChecked(await x.getAttribute('value') === 'prism');
    await page.getByRole('button', { name: 'Add to my launchers' }).click(); await page.waitForTimeout(1500);
    await d.wait('the setup to end', async () => await page.locator('#results > ul > li').count() > 0 && !(await page.evaluate(() => setupRunning)), 600, 1000);
    return { head, results: (await page.locator('#results').innerText()).replace(/\s*\n\s*/g, ' / ') };
  }
  // the name in Prism's instance.cfg, and in the game's multiplayer list (servers.dat; Java's own UTF-8)
  names() {
    const out = []; for (const i of fs.readdirSync(this.prism).filter((n) => fs.existsSync(`${this.prism}/${n}/instance.cfg`))) {
      const cfg = fs.readFileSync(`${this.prism}/${i}/instance.cfg`, 'utf8'), g = ['.minecraft', 'minecraft'].map((x) => `${this.prism}/${i}/${x}/servers.dat`).find((x) => fs.existsSync(x)); const list = [];
      if (g) { const b = fs.readFileSync(g); for (let at = 0; (at = b.indexOf(Buffer.from('\x08\x00\x04name', 'latin1'), at)) >= 0; at += 7) { const n = b.readUInt16BE(at + 7), raw = b.subarray(at + 9, at + 9 + n); let s = ''; for (let k = 0; k < raw.length;) { const c = raw[k]; if (c < 0x80) { s += String.fromCharCode(c); k++; } else if (c < 0xe0) { s += String.fromCharCode((c & 31) << 6 | raw[k + 1] & 63); k += 2; } else { s += String.fromCharCode((c & 15) << 12 | (raw[k + 1] & 63) << 6 | raw[k + 2] & 63); k += 3; } } list.push(s); } }
      out.push({ folder: i, prism: (cfg.match(/^name=(.*)$/m) || [])[1], list });
    } return out;
  }
  async quit() { const u = this.url(); if (u) await fetch(u + 'api/quit', { method: 'POST', body: '{}', headers: { 'X-CRAFT-CONDUCTOR': '1', 'Content-Type': 'application/json' } }).catch(() => null); if (this.p) { await d.wait("the friend's program ends", () => this.p.exitCode !== null, 30, 400).catch(() => { d.log('ending it:', d.run('taskkill', ['/F', '/T', '/PID', String(this.p.pid)])); }); } this.p = null; }
}
module.exports = { Friend };
