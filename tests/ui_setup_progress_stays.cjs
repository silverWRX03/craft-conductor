// Create my server was pressed on the page of a server whose first setup failed: the page shows that it's being made until it is
// (see test_ui_setup_progress_stays.py, #690). argv: the control panel, the server's id, the owner's password, the file that lets the
// setup go on, and what happens: "the first answer" (how the server is, asked for before the button was pressed, comes after it),
// "the next one lost" (the same, and the look right after the button gets no answer), "opened again" (the page is opened while the
// second try runs), "the lists" (the modpack's, and the newest Minecraft, come after the button), "another window" (starts it, and it
// fails: what was chosen here is still in the form) or "fails at once" (before the page looks at the server: that's said).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
const fs = require('node:fs');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const [base, sid, password, go, what] = process.argv.slice(2);
  const errors = [], wait = (ms) => new Promise((ok) => setTimeout(ok, ms));
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
  await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  assert.equal((await context.request.post(base + '/api/login', { data: { password }, headers: { 'X-CRAFT-CONDUCTOR': '1' } })).status(), 200);
  const until = async (fn, why) => { for (let i = 0; !fn(); i++) { assert.ok(i < 400, why); await wait(50); } };
  const later = () => { let let_go; const p = new Promise((ok) => { let_go = ok; }); return [p, let_go]; };

  // A window at the list of servers. ``hub``: when what the page asks for first is answered; ``status``: when its next question
  // how the server is gets its answer, which is looked up right away.
  const open = async () => {
    const page = await context.newPage(), w = { page, hub: null, status: null, held: 0 };
    page.setDefaultTimeout(60000);
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto(base + '/#servers');
    await page.getByText('Your servers', { exact: true }).first().waitFor();
    await page.route(/\/api\/hub(\?|$)/, async (route) => {
      if (w.lost) { w.lost = false; return route.abort(); }
      await w.hub;
      await route.continue().catch(() => {});
    });
    await page.route((url) => url.pathname === `/api/servers/${sid}/status`, async (route) => {
      const wait_for = w.status;
      w.status = null;
      const response = await route.fetch().catch(() => null);
      if (wait_for) { w.held += 1; await wait_for; }
      await (response ? route.fulfill({ response }) : route.abort()).catch(() => {});
    });
    w.setup = () => page.evaluate((id) => { location.hash = `#s/${id}/setup`; }, sid);
    w.button = page.getByRole('button', { name: 'Create my server', exact: true });
    w.making = page.getByText('Creating your server…');
    w.box = page.locator('.notice.bad', { hasText: "Setup didn't finish:" });
    w.stays = async () => {
      for (const ms of [400, 2600]) {  // (at once, and after the page's next look at the server)
        await wait(ms);
        assert.deepEqual([await w.making.count(), await w.button.count(), await w.box.count()], [1, 0, 0], `the form is back after ${ms} ms, though the server is being made`);
      }
    };
    return w;
  };
  const a = await open();

  if (what === 'the first answer' || what === 'the next one lost') {
    const [hub, hubAnswers] = later(), [status, statusAnswers] = later();
    a.hub = hub;
    await a.setup();
    await a.button.waitFor();
    a.status = status;
    hubAnswers();
    await until(() => a.held, 'the page never asked how the server is');
    if (what === 'the next one lost') a.lost = true;
    await a.button.click();
    await a.making.waitFor();
    statusAnswers();
    await a.stays();
  } else if (what === 'fails at once') {
    await a.setup();
    await a.box.waitFor();
    a.hub = wait(1500);  // (it's over before the page looks at the server)
    await a.button.click();
    await wait(4500);
    assert.deepEqual([await a.making.count(), await a.button.count(), await a.box.count()], [0, 1, 1], "it failed, and the page doesn't say so");
  } else if (what === 'the lists') {
    const [lists, listsAnswer] = later();
    let asked = 0;
    const late = (url, change) => a.page.route(url, async (route) => {
      asked += 1;
      const response = await route.fetch(), json = change(await response.json());
      await lists;
      await route.fulfill({ response, json }).catch(() => {});
    });
    await late(/\/api\/hub\/modpack\/preview/, (x) => x);
    await late(/\/api\/hub\/setup\/newest/, (x) => ({ ...x, minecraft: '1.21.0' }));  // (another one than the page had)
    await a.setup();
    await a.button.waitFor();
    await until(() => asked >= 2, "the page didn't ask for the lists");
    await a.button.click();
    await a.making.waitFor();
    listsAnswer();
    await a.stays();
  } else {
    const b = await open();
    if (what === 'another window') {
      await a.setup();
      await a.box.waitFor();
      await a.page.getByLabel('Server name (shown in the server list)').fill('My own choice');
      await a.page.locator('button.choice', { hasText: 'Flat' }).click();
    }
    await b.setup();
    await b.box.waitFor();  // (the first try's failure)
    await b.button.click();
    await b.making.waitFor();
    if (what === 'opened again') {
      const [hub, hubAnswers] = later();
      a.hub = hub;
      await a.setup();
      await a.making.waitFor();
      hubAnswers();
      await a.stays();
      await b.stays();
    } else {
      await a.making.waitFor({ timeout: 10000 });
      await a.stays();
      fs.writeFileSync(go, '');
      for (const w of [a, b]) {
        await w.box.waitFor();
        assert.deepEqual([await w.box.count(), await w.button.count(), await w.making.count()], [1, 1, 0]);
      }
      assert.equal(await a.page.getByLabel('Server name (shown in the server list)').inputValue(), 'My own choice');
      assert.match(await a.page.locator('button.choice.selected', { hasText: 'Flat' }).innerText(), /Flat/);
    }
  }
  if (!['another window', 'fails at once'].includes(what)) {
    fs.writeFileSync(go, '');
    await a.page.waitForFunction(() => !location.hash.endsWith('/setup'));
  }
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
