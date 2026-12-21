// The pages in Spanish say it in Spanish, and keep names and a mod's own words as they are (see test_ui_names_kept.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const base = process.argv[2];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); localStorage.setItem('craft-conductor-lang', 'es'); });

  // The sign-in page's help line, filled in after the page loads: in Spanish too (#539).
  await page.goto(base + '/');
  await page.waitForFunction(() => (document.querySelector('#login-hint') || {}).textContent);
  const hint = await page.locator('#login-hint').innerText();
  assert.match(hint, /PASSWORD/);
  assert.doesNotMatch(hint, /First time|The password is|in capitals|choose your own|Forgot it|this works/, `the sign-in help line: ${hint}`);

  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);

  // A server busy with a job: its card says so in words (#537), and so does the server's "busy" answer.
  await page.goto(base + '/#servers');
  await page.reload();  // (signed in now: the same page, asked again)
  const card = page.locator('.server-card', { hasText: 'Haciendo copia de seguridad…' });
  await card.waitFor();
  assert.doesNotMatch(await page.locator('#main').innerText(), /backup…/);
  assert.equal(await page.evaluate(() => busyText('busy: update check is running')), 'Espera a que termine esto: Buscando actualizaciones…');
  // ... and what a job ends with, in the note when it's done (#542)
  assert.equal(await page.evaluate(() => `${jobName('update check')}: ${t('up to date (Minecraft 1.21.1)')}`), 'Buscando actualizaciones: al día (Minecraft 1.21.1)');
  assert.equal(await page.evaluate(() => t("Updated the pack to Pack 2: its files (used from the server's next start)\nkept your changes to config/a.txt")),
    'Paquete actualizado a Pack 2: sus archivos (se usan desde el próximo arranque del servidor)\nse conservaron tus cambios en config/a.txt');

  // A server's notice in the bell: in Spanish, its name as it is (#549).
  await page.locator('#bell').click();
  const notice = page.locator('#bell-items .bell-item', { hasText: 'A Minecraft server' });
  await notice.waitFor();
  assert.match(await notice.innerText(), /La lista blanca de A Minecraft server está activada ahora, porque se puede acceder a él desde internet \(se eligió playit\.gg para los amigos de fuera\)\. Añade a tus amigos en la página Jugadores\./);
  assert.match(await notice.locator('p.small.muted').innerText(), / · A Minecraft server$/);  // (whose it is: its name, #551)
  await page.keyboard.press('Escape');

  // A long one: its first lines, and under them only the rest, in Spanish (#557).
  await page.evaluate(() => noteNotices([{ sid: 'alpha', time: Date.now() / 1000 + 5, message: 'Updated: Minecraft (new install) -> 1.21.1\nloader (none) -> 0.16.9\n+ Fabric API 0.100.0\n+ Lithium 0.14.0\n+ Krypton 0.3.3' }]));
  await page.locator('#bell').click();
  const long = page.locator('#bell-items .bell-item', { hasText: 'Lithium' });
  await long.waitFor();
  const shown = await long.locator('.bell-text').innerText();
  assert.ok(shown.endsWith(['Actualizado: Minecraft (nueva instalación) -> 1.21.1', 'cargador (ninguno) -> 0.16.9', '+ Fabric API 0.100.0'].join(String.fromCharCode(10))), shown);
  assert.equal(await long.locator('.bell-more').innerText(), ['+ Lithium 0.14.0', '+ Krypton 0.3.3'].join(String.fromCharCode(10)));
  await page.keyboard.press('Escape');

  // Settings → Connections lists the servers by name, as they are (#540).
  await page.goto(base + '/#craft-conductor');
  await page.getByRole('button', { name: 'Conexiones', exact: true }).click();
  const reach = page.locator('details.reach-server summary');
  await reach.first().waitFor();
  assert.deepEqual(await reach.allInnerTexts(), ['A Minecraft server']);

  // About & updates: what each part is for, and the services, in Spanish (#533), none of them taken apart (#534).
  await page.getByRole('button', { name: 'Acerca de y actualizaciones', exact: true }).click();
  await page.getByText('Consulta de la IP pública y prueba del puerto desde internet', { exact: false }).waitFor();
  const about = await page.locator('body').innerText();
  assert.doesNotMatch(about, /Public IP lookups|puerto Public|runs Craft Conductor|each mod's own license|only if you set/);

  // The Help page: the word between two names (#536), and buttons by their Spanish names.
  await page.goto(base + '/#help');
  await page.getByText('Detener estos enlaces o Enlaces nuevos', { exact: false }).first().waitFor();
  const help = await page.locator('#main').innerText();
  assert.match(help, /Jugadores o Ambos/);
  assert.doesNotMatch(help, / or |Post to Discord|Connect with SSH|Check Minecraft/);

  // The mod browser: a mod's description is the author's own words, not half translated ("Añade a mod menu…", #538).
  await page.goto(base + '/#s/alpha/mods');
  await page.getByRole('button', { name: /Descargar mods/ }).click();
  const desc = page.locator('.browse-results .result .desc', { hasText: 'mod menu' });
  await desc.waitFor();
  assert.equal(await desc.innerText(), 'Adds a mod menu to view the list of mods you have installed.');
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
