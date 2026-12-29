// A friend's computer on this one: its own Craft Conductor home, AppData, Program Files and Prism (a stub that opens nothing). join(invite) opens the program as the friend does.
const { spawn } = require('node:child_process'); const { chromium } = require('E:/craft-conductor/craft-conductor/node_modules/playwright'); const { fs, A, ROOT, sleep, log, alive, OUT, proxied } = require('./lib.js');
const STUB = ROOT + '/helpers/stub/stub.exe', EXE = process.env.CC_EXE || ROOT + '/release-0.31.4-c10/craft-conductor-windows-x64.exe';
class Friend {
  constructor(tag, fresh = true, extraEnv = {}) {
    const d = this.dir = A + '/friends/' + tag; if (fresh) fs.rmSync(d, { recursive: true, force: true });
    for (const p of ['_appdata/.minecraft', '_local/Programs/PrismLauncher', '_user/Downloads', 'home', 'pf', 'pf86/Minecraft Launcher', 'cwd', '_appdata/PrismLauncher/instances']) fs.mkdirSync(`${d}/${p}`, { recursive: true });
    for (const p of ['cwd/explorer.exe', 'pf86/Minecraft Launcher/MinecraftLauncher.exe', 'browser.exe', '_local/Programs/PrismLauncher/prismlauncher.exe']) if (!fs.existsSync(`${d}/${p}`)) fs.copyFileSync(STUB, `${d}/${p}`);
    if (!fs.existsSync(d + '/_appdata/PrismLauncher/prismlauncher.cfg')) fs.writeFileSync(d + '/_appdata/PrismLauncher/prismlauncher.cfg', '[General]\nConfigVersion=1.2\nInstanceDir=instances\n');
    this.running = d + '/_appdata/.minecraft/craft-conductor/join-running.json'; const w = (p) => `${d}/${p}`.replaceAll('/', '\\');
    this.env = { ...Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(HTTPS?_PROXY|SSL_CERT_FILE|ProgramFiles(\(x86\))?|NoDefaultCurrentDirectoryInExePath)$/i.test(k))), CRAFT_CONDUCTOR_HOME: w('home'), APPDATA: w('_appdata'), LOCALAPPDATA: w('_local'), USERPROFILE: w('_user'), ProgramFiles: w('pf'), 'ProgramFiles(x86)': w('pf86'), BROWSER: w('browser.exe'), STUB_LOG: w('opened.log'), ...proxied, ...extraEnv };  // (its internet goes through my stand-in too: its program asks Modrinth for the pack)
  }
  url() { try { const d = JSON.parse(fs.readFileSync(this.running, 'utf8')); return `http://127.0.0.1:${d.port}/${d.token}/`; } catch (_) { return ''; } }
  async join(invite) { fs.rmSync(this.running, { force: true }); this.p = spawn(EXE, ['join', ...(invite ? [invite] : [])], { cwd: this.dir + '/cwd', env: this.env, windowsHide: true, stdio: 'ignore' }); for (let i = 0; i < 300 && !this.url(); i++) await sleep(300); if (!this.url()) throw new Error('the friend\'s page didn\'t open');
    this.browser = await chromium.launch({ headless: true, channel: 'msedge' }); this.page = await (await this.browser.newContext({ locale: 'en-US', viewport: { width: 1280, height: 950 } })).newPage(); this.page.setDefaultTimeout(60000); await this.page.goto(this.url()); await this.page.waitForFunction(() => !/Loading the server/.test(document.querySelector('#join').innerText) && document.querySelector('#join .card')); return this.page; }
  // Add to my launchers (Prism only), until it's over: [[launcher, ready/failed, message]]
  async add() { const p = this.page; for (const x of await p.locator('input[name=launcher]').all()) await x.setChecked((await x.getAttribute('value')) === 'prism'); await p.getByRole('button', { name: 'Add to my launchers' }).click(); await sleep(1500);
    for (let i = 0; i < 900; i++) { if (await p.locator('.modal-backdrop').count()) return { asked: await p.locator('.modal-backdrop').innerText() }; if (!(await p.evaluate(() => setupRunning))) break; await sleep(1000); }
    return { results: await p.$$eval('#results > ul > li', (x) => x.map((e) => [e.querySelector('strong').innerText, e.querySelector('.tag').innerText, e.querySelector('.small.muted').innerText])), text: await p.locator('#join').innerText(), links: await p.$$eval('#results a', (x) => x.map((a) => [a.innerText, a.href])) }; }
  // what the friend's setup said: launcher: ready/failed, its words, and every line on the page about something that wasn't got
  static words(a) { const r = (a.results || [])[0] || []; return { setup: r.slice(0, 2).join(': '), says: String(r[2] || '').replace(/\s+/g, ' ').slice(0, 260), warned: String(a.text || '').split('\n').map((x) => x.trim()).filter((x) => /couldn't|could not|didn't|failed|missing|later/i.test(x)).slice(0, 5).map((x) => x.slice(0, 260)) }; }
  shot(n) { return this.page.screenshot({ path: `${OUT}/shots/${n}.png`, fullPage: true }); }
  game() { const i = this.dir + '/_appdata/PrismLauncher/instances', n = fs.readdirSync(i).find((x) => /^craft-conductor-/.test(x)); return `${i}/${n}/.minecraft`; }
  files(folder) { const d = `${this.game()}/${folder}`; return fs.existsSync(d) ? fs.readdirSync(d).sort().map((x) => { const s = fs.statSync(`${d}/${x}`); return { file: x, size: s.size, written: Math.round(s.mtimeMs) }; }) : []; }
  mods() { return fs.readdirSync(this.game() + '/mods').filter((x) => x.endsWith('.jar')).sort(); }
  async quit() { const u = this.url(); if (u) await fetch(u + 'api/quit', { method: 'POST', body: '{}', headers: { 'X-CRAFT-CONDUCTOR': '1', 'Content-Type': 'application/json' } }).catch(() => {}); if (this.browser) await this.browser.close().catch(() => {}); for (let i = 0; i < 60 && this.p && this.p.exitCode === null; i++) await sleep(500); if (this.p && this.p.exitCode === null) { log('the friend\'s program had to be ended'); this.p.kill(); } fs.rmSync(this.running, { force: true }); }
}
module.exports = { Friend };
