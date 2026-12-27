// Deleting a server offers to remove its Windows Firewall rule (see test_ui_firewall_delete.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const base = process.argv[2];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); localStorage.setItem('craft-conductor-lang', 'en'); });

  // In Spanish the whole window is Spanish, the server's name kept as it is (#502).
  const es = await context.newPage();  // (signed in too)
  es.on('pageerror', (e) => errors.push(e.message));
  await es.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); localStorage.setItem('craft-conductor-lang', 'es'); });
  await es.goto(base + '/#servers');
  const esCard = es.locator('.server-card', { hasText: 'Alpha' });
  await esCard.waitFor();
  await esCard.locator('[data-act="delete"]').click();
  const esBox = es.locator('#delete-server');
  await esBox.getByText('Tiene una regla en el Firewall de Windows:').waitFor({ timeout: 20000 });
  await esBox.getByText('Eliminar todo', { exact: true }).first().click();
  await esBox.getByText('Escribe Alpha para confirmar').waitFor();
  // (copies of its backups in the second folder stay: said, and what was typed stays when the answer comes, #761)
  await esBox.getByText(/Los duplicados de sus copias de seguridad se quedan en .*usb/).waitFor({ timeout: 20000 });
  await esBox.locator('input').fill('Beta');
  await esBox.locator('button[type="submit"]').click();
  await esBox.getByText('Escribe el nombre del servidor, Alpha, para eliminarlo todo.').waitFor();
  const esText = await esBox.innerText();
  assert.match(esText, /¿Eliminar Alpha\?/);
  assert.match(esText, /Después de eliminarlo se te preguntará si quieres quitar también esa regla\./);
  assert.match(esText, /Se quita de la lista; el mundo y los mods se quedan en /);
  assert.match(esText, /No se puede deshacer\./);
  assert.doesNotMatch(esText, /Delete|Take it off|erased|undone|to confirm|It has|asked whether|server's name/);
  await es.close();

  await page.goto(base + '/#servers');
  const card = page.locator('.server-card', { hasText: 'Alpha' });
  await card.waitFor();
  await card.getByRole('button', { name: 'Delete Alpha', exact: true }).click();
  // The delete confirmation already says there's a rule, and that it will be asked about (#311).
  const confirm = page.locator('#delete-server');
  const note = confirm.getByText('It has a rule in Windows Firewall:');
  await note.waitFor({ timeout: 20000 });
  assert.match(await confirm.innerText(), /Craft Conductor: Alpha \(TCP 25599\)\. After it's deleted you'll be asked whether to remove that rule too\./);
  await confirm.getByText(/This can't be undone\. Copies of its backups stay in .*usb.*alpha\./).waitFor({ timeout: 20000 });
  if (process.env.CRAFT_UI_SHOT) await page.screenshot({ path: process.env.CRAFT_UI_SHOT });
  await page.getByRole('button', { name: 'Remove from the list' }).click();
  const question = page.getByRole('alertdialog').filter({ hasText: "Windows Firewall rule" });
  await question.waitFor({ timeout: 20000 });
  assert.match(await question.innerText(), /Craft Conductor: Alpha \(TCP 25599\)/);
  assert.equal(await question.getByRole('button', { name: 'Keep' }).count(), 1);
  await question.getByRole('button', { name: 'Remove', exact: true }).click();
  await page.locator('.toast', { hasText: 'Removed from Windows Firewall' }).waitFor({ timeout: 20000 });
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
