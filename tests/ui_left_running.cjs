// A server whose Minecraft was left running from before (see test_ui_left_running.py): nowhere does the page say
// that nobody is on, and Stop, Delete, Quit and Uninstall say that there may be players.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const base = process.argv[2];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  const posts = [];
  page.on('request', (r) => { if (r.method() === 'POST' && /(server\/stop|hub\/(quit|delete|uninstall))$/.test(r.url())) posts.push(r.url()); });
  const shot = async (name) => { if (process.env.CRAFT_UI_SHOTS) await page.screenshot({ path: `${process.env.CRAFT_UI_SHOTS}/${name}.png` }); };
  const maybe = /still running from before, and players may still be on it/;
  const asked = async (press, button) => {  // (what's asked, and Cancel)
    await press();
    const question = page.getByRole('alertdialog').filter({ hasText: maybe });
    await question.waitFor({ timeout: 15000 });
    const text = await question.innerText();
    assert.equal(await question.getByRole('button', { name: button, exact: true }).count(), 1, text);
    await shot(`left-${button}`);
    await question.getByRole('button', { name: 'Cancel' }).click();
    await question.waitFor({ state: 'detached' });
    return text;
  };

  await page.goto(base + '/#servers');
  const card = page.locator('.server-card', { hasText: 'Alpha' });
  await card.locator('.pill', { hasText: 'still running' }).waitFor({ timeout: 20000 });
  const text = await card.innerText();
  assert.ok(!/players/.test(text) && /port \d+/.test(text) && !/null|NaN/.test(text), text);
  assert.match(await asked(() => card.getByRole('button', { name: 'Stop Alpha' }).click(), 'Stop'), /^Stop Alpha\? Players will be disconnected\./);
  assert.match(await asked(() => page.locator('#quit').click(), 'Quit'), /This doesn't stop Alpha: /);

  await card.getByRole('button', { name: /^Delete/ }).click();
  const del = page.getByRole('dialog', { name: 'Delete Alpha?' });
  const notice = await del.locator('.notice.warn').innerText();
  assert.ok(maybe.test(notice) && /Stop the server first\./.test(notice), notice);
  await shot('left-Delete');
  await del.getByRole('button', { name: 'Cancel' }).click();

  await page.goto(base + '/#s/alpha/dashboard');
  await page.locator('.players-card', { hasText: "Players may still be on it, but they can't be seen here." }).waitFor({ timeout: 20000 });
  const seen = [await page.locator('.players-card').innerText(), await page.locator('.meter', { hasText: 'Players' }).innerText()];
  assert.ok(seen.every((s) => /—/.test(s) && !/Nobody online|\d+ *\/ *\d+/.test(s)), seen.join(' | '));
  await shot('left-dashboard');
  await asked(() => page.locator('#btn-stop').click(), 'Stop');
  const before = 'Its Minecraft is still running from before';
  await page.locator(`.cc-perf-card[title="${before}"]`).waitFor({ timeout: 20000 });
  await page.locator(`[data-fkey="find-lag"][title="${before}"]:disabled`).waitFor({ timeout: 20000 });
  assert.equal(await page.locator('#pc-broadcast input').getAttribute('title'), before);
  await page.getByRole('textbox', { name: 'Server command' }).fill('list');
  await page.locator('.cc-send-btn').click();
  await page.locator('.toast', { hasText: /still running from before .*: stop it first/ }).waitFor({ timeout: 15000 });

  // The Players page: not stopped, no number, and nothing to press that would be refused (a friend asks to join, and
  // people have played long enough for a quietest time)
  const gives = (what, body) => page.route((u) => u.pathname.endsWith(what), (r) => r.fulfill({ json: body }));
  await gives('/api/servers/alpha/join-requests', { requests: [{ name: 'Alex', time: Date.now() / 1000 - 60, via: 'invite' }], whitelist_on: true });
  await gives('/api/servers/alpha/players/activity', { players: [{ name: 'Steve', seconds: 3600, visits: 2, last_seen: Date.now() / 1000 - 9000, online: false }],
    week: Array.from({ length: 7 }, () => Array(24).fill(0)), enough: true, quiet: { hour: 5, average: 0, cron: '0 5 * * *' }, busiest: null,
    schedule_restart: '', schedule_restart_words: '' });
  await page.goto(base + '/#s/alpha/players');
  await page.locator('.notice', { hasText: "nothing here can be changed until it has stopped." }).waitFor({ timeout: 20000 });
  const players = await page.locator('#main').innerText();
  assert.ok(/Online now \(—\)/.test(players) && /they can't be seen here\./.test(players), players);
  assert.ok(!/Online now \(\d|[Ss]erver is stopped|when it starts|Nobody online/.test(players), players);
  const off = (name) => page.locator('#main').getByRole('button', { name, exact: true }).first().isDisabled();
  for (const name of ['Op', 'De-op', 'Whitelist', 'Un-whitelist', 'Kick', 'Pardon', 'Ban', 'Ban IP', 'Turn on', 'Allow', 'Restart every day at this time'])
    assert.equal(await off(name), true, name);
  assert.equal(await off('Ignore'), false);  // (that works)
  await shot('left-players');

  await page.goto(base + '/#s/alpha/settings');
  await page.getByText(/^Its Minecraft is still running from before\. Stop it and start the server again to change game rules/).waitFor({ timeout: 20000 });
  assert.equal(await page.getByText(/^Start the server to/).count(), 0);

  await page.goto(base + '/#craft-conductor');
  await page.getByRole('button', { name: 'About & updates' }).click();
  await page.getByRole('button', { name: 'Uninstall Craft Conductor…' }).click();
  const dialog = page.getByRole('dialog', { name: 'Uninstall Craft Conductor' });
  await dialog.getByText("Alpha (still running from before: its players can't be told first)").waitFor({ timeout: 20000 });
  await dialog.getByText("(players on them are told in game and given a minute, except where it says they can't be told):").waitFor({ timeout: 5000 });
  assert.equal(await dialog.getByRole('checkbox', { name: "Stop them anyway, also where players can't be told first" }).isChecked(), false);
  await shot('left-uninstall');
  await dialog.getByLabel('Type your PIN again').fill('2468');
  await dialog.getByRole('button', { name: 'Uninstall', exact: true }).click();
  await dialog.getByText(/Players may still be on Alpha: /).waitFor({ timeout: 15000 });
  assert.equal(posts.filter((u) => !/uninstall/.test(u)).length, 0, posts.join(' '));
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
