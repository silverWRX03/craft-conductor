// The friend's page going from one server to another (see test_ui_join_switch.py, #475, #476).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const url = process.argv[2];
  const errors = [];
  const page = await browser.newPage({ viewport: { width: 1100, height: 1000 } });
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(url);
  // The second server of the name: the friend names it, and sets it up with the Minecraft Launcher only.
  const name = page.getByLabel('Name for this server on this computer');
  await name.waitFor({ timeout: 20000 });
  assert.equal(await name.inputValue(), 'A Minecraft Server (2)');
  for (const box of await page.locator('input[name=launcher]').all()) await box.setChecked(await box.getAttribute('value') === 'minecraft');
  await page.getByRole('button', { name: 'Add to my launchers' }).click();
  await page.locator('#results').getByText('ready').first().waitFor({ timeout: 20000 });
  assert.equal(await page.locator('.join-head h1').innerText(), 'A Minecraft Server (2)');

  // Servers you've joined, then Update on the first server: its own name, an empty Progress box of its own.
  await page.getByRole('button', { name: /Servers you've joined/ }).click();
  const row = (n) => page.locator('li').filter({ has: page.locator('strong').getByText(n, { exact: true }) });
  await row('A Minecraft Server').getByRole('button', { name: 'Update' }).click();
  await page.getByRole('button', { name: 'Add to my launchers' }).waitFor({ timeout: 20000 });
  assert.equal(await page.locator('.join-head h1').innerText(), 'A Minecraft Server', 'the previous server\'s name');
  await page.getByRole('button', { name: 'Add to my launchers' }).click();
  await page.locator('#results').getByText('ready').first().waitFor({ timeout: 20000 });
  const log = await page.locator('#log').innerText();
  assert.ok(/Setting up Minecraft .* for A Minecraft Server\s*$/m.test(log) || /for A Minecraft Server\n/.test(log + '\n'), log);
  assert.ok(!log.includes('(2)'), 'the other server\'s lines are in the Progress box: ' + log);
  // A reload shows the current setup only too.
  await page.reload();
  await page.locator('#log').waitFor({ timeout: 20000 });
  await page.waitForTimeout(1500);
  assert.ok(!(await page.locator('#log').innerText()).includes('(2)'), 'a reload shows the other server\'s lines');

  // Update on the second server again: ticked are the launchers it was set up with.
  await page.getByRole('button', { name: /Servers you've joined/ }).click();
  await row('A Minecraft Server (2)').getByRole('button', { name: 'Update' }).click();
  await page.getByRole('button', { name: 'Add to my launchers' }).waitFor({ timeout: 20000 });
  const ticked = await page.locator('input[name=launcher]:checked').evaluateAll((xs) => xs.map((x) => x.value));
  assert.deepEqual(ticked, ['minecraft']);
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
