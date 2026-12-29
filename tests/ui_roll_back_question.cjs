// The question before a roll back, for a whole backup and for one without the world (see test_ui_roll_back_question.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2], errors = [];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  assert.equal((await context.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await context.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
  const question = async (lang, label) => {
    const page = await context.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    await page.addInitScript((l) => { localStorage.setItem('craft-conductor-sounds', 'off'); localStorage.setItem('craft-conductor-lang', l); }, lang);
    await page.goto(base + '/#s/alpha/backups');
    const row = page.locator('.backup-table tr', { hasText: label });
    await row.locator('button.btn', { hasText: lang === 'es' ? /^Restaurar…$/ : /^Restore…$/ }).click({ timeout: 20000 });
    const choice = page.locator('#restore-choice button.choice').first();
    const offered = await choice.innerText();
    await choice.click();
    const box = page.locator('[id^="ask-"], .toast').filter({ has: page.locator('strong.pre-line') }).first();
    await box.waitFor({ timeout: 20000 });
    const text = await box.innerText();
    await page.close();
    return { offered, text };
  };
  const whole = await question('en', 'whole');
  assert.match(whole.offered, /Put the whole server \(world, mods and settings\) back/);
  assert.match(whole.text, /Minecraft 1\.20\.1 → 1\.21\.1/);
  assert.match(whole.text, /World changes since then are lost too\./);
  assert.doesNotMatch(whole.text, /in this backup/);
  const part = await question('en', 'noworld');
  assert.match(part.offered, /Put back what this backup holds; the rest stays as it is now\./);
  assert.match(part.text, /Minecraft 1\.20\.1 → 1\.21\.1/);
  assert.match(part.text, /it stays as Minecraft 1\.21\.1 saved it, and the server gets Minecraft 1\.20\.1\. Opening it in an older version can lose what 1\.21\.1 added/);
  assert.match(part.text, /Not in this backup, so it stays as it is now: Player lists \(ops, whitelist, bans\)/);
  assert.doesNotMatch(part.text, /World changes since then/);
  const es = await question('es', 'noworld');
  assert.match(es.offered, /Restaura lo que contiene esta copia de seguridad/);
  assert.match(es.text, /se queda como lo guardó Minecraft 1\.21\.1, y el servidor pasa a Minecraft 1\.20\.1/);
  assert.doesNotMatch(es.text, /Opening it|in this backup/);
  assert.match(whole.text, /Mod config files changed: config\/lithium\.properties/);  // (each change is said in the language, #838)
  assert.match(es.text, /• Archivos de configuración de mods cambiados: config\/lithium\.properties/);
  assert.match(es.text, /• cambiaron los ajustes de Craft Conductor para el servidor/);
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
