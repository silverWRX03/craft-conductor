// Create my server was pressed on the page of a server whose first setup failed: the page shows that it's being made until it is
// (see test_ui_setup_progress_stays.py, #690). argv: the control panel, the server's id, the owner's password, the file that lets the
// setup go on, and what happens: "the first answer" (how the server is, asked for before the button was pressed, comes after it),
// "the next one lost" (the same, and the look right after the button gets no answer), "opened again" (the page is opened while the
// second try runs), "the lists" (the modpack's, and the newest Minecraft, come after the button), "another window" (starts it, and it
// fails: what was chosen here is still in the form) or "fails at once" (before the page looks at the server: that's said).
// And ends the page isn't told of the usual way: "the button's answer late" (the try has failed, and the page knows, before the button
// has its answer), "the first look late" (the page is opened while it's tried again, and what it asked first is answered after the news
// that it failed), "the end beside the job" (one answer says that it's running, and has its end already), "another job after it"
// (between two looks), "no job known" (Craft Conductor was closed meanwhile, and a paired phone is still signed in) and "without the
// form" (the end beside the job, then no job known, for someone invited with Manage mods, whose password is the last of argv).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
const fs = require('node:fs');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const [base, sid, password, go, what, sams] = process.argv.slice(2);
  const errors = [], wait = (ms) => new Promise((ok) => setTimeout(ok, ms));
  const signedIn = async (data) => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
    await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
    assert.equal((await context.request.post(base + '/api/login', { data, headers: { 'X-CRAFT-CONDUCTOR': '1' } })).status(), 200);
    return context;
  };
  const owner = await signedIn({ password });
  const until = async (fn, why) => { for (let i = 0; !fn(); i++) { assert.ok(i < 400, why); await wait(50); } };
  const later = () => { let let_go; const p = new Promise((ok) => { let_go = ok; }); return [p, let_go]; };

  // A window at the list of servers. ``hub``: when what the page asks for first is answered; ``status``: when its next question
  // how the server is gets its answer, which is looked up right away. ``change``: what's told instead of that answer.
  const open = async (context = owner) => {
    const page = await context.newPage(), w = { page, hub: null, status: null, held: 0, change: null };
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
      const json = response && w.change ? w.change(await response.json()) : undefined;
      if (wait_for) { w.held += 1; await wait_for; }
      await (response ? route.fulfill({ response, json }) : route.abort()).catch(() => {});
    });
    w.setup = () => page.evaluate((id) => { location.hash = `#s/${id}/setup`; }, sid);
    w.button = page.getByRole('button', { name: 'Create my server', exact: true });
    w.making = page.getByText('Creating your server…');
    w.box = page.locator('.notice.bad', { hasText: "Setup didn't finish:" });
    // (also for a moment, until the page's next look at the server)
    w.watch = () => page.evaluate(() => new MutationObserver(() => { window.formSeen = window.formSeen || !!document.querySelector('#main button[type=submit]'); })
      .observe(document.querySelector('#main'), { childList: true, subtree: true }));
    w.stays = async () => {
      for (const ms of [400, 2600]) {  // (at once, and after the page's next look at the server)
        await wait(ms);
        assert.deepEqual([await w.making.count(), await w.button.count(), await w.box.count()], [1, 0, 0], `the form is back after ${ms} ms, though the server is being made`);
      }
      assert.ok(!(await page.evaluate(() => window.formSeen)), 'the form came back for a moment, though the server is being made');
    };
    w.failed = async (why) => {  // (the form with why, once, and it stays)
      await w.box.waitFor({ timeout: 10000 }).catch(() => {});
      for (const ms of [0, 2600]) {
        await wait(ms);
        assert.deepEqual([await w.making.count(), await w.button.count(), await w.box.count()], [0, 1, 1], "it's over, and the page doesn't say so");
        assert.match(await w.box.innerText(), why);
      }
    };
    return w;
  };
  const a = await open();
  const status = async () => (await owner.request.get(`${base}/api/servers/${sid}/status`, { headers: { 'X-CRAFT-CONDUCTOR': '1' } })).json();
  const over = async () => { for (let i = 0; (await status()).job; i++) { assert.ok(i < 400, "the try isn't over"); await wait(50); } };
  // One answer that says that the setup is running, and has its end already.
  const beside = () => { let once = 0; return (s) => (s.job || once++ ? s : { ...s, job: { name: 'set up server', started: s.last_job.finished - 5 } }); };
  const unknown = (s) => ({ ...s, job: null, last_job: null });

  if (what === 'the first answer' || what === 'the next one lost') {
    const [hub, hubAnswers] = later(), [old, statusAnswers] = later();
    a.hub = hub;
    await a.setup();
    await a.button.waitFor();
    a.status = old;
    hubAnswers();
    await until(() => a.held, 'the page never asked how the server is');
    if (what === 'the next one lost') a.lost = true;
    await a.button.click();
    await a.making.waitFor();
    await a.watch();
    statusAnswers();
    await a.stays();
  } else if (what === 'fails at once') {
    await a.setup();
    await a.box.waitFor();
    a.hub = wait(1500);  // (it's over before the page looks at the server)
    await a.button.click();
    await wait(4500);
    assert.deepEqual([await a.making.count(), await a.button.count(), await a.box.count()], [0, 1, 1], "it failed, and the page doesn't say so");
  } else if (what === "the button's answer late") {
    await a.setup();
    await a.box.waitFor();
    const { finished } = (await status()).last_job, [answer, letGo] = later();
    let known = false;  // (the page was told that it's over)
    a.change = (s) => { known = known || (!s.job && s.last_job.finished !== finished); return s; };
    await a.page.route((url) => url.pathname === `/api/servers/${sid}/setup`, async (route) => {
      const response = await route.fetch();
      if (route.request().method() === 'POST') await answer;
      await route.fulfill({ response });
    });
    await a.button.click();
    await until(() => known, 'the page never looked at the server');
    await wait(500);
    letGo();
    await wait(2500);
    await a.failed(/the second try broke/);
  } else if (what === 'the first look late') {
    const b = await open(), [old, letGo] = later();
    await b.setup();
    await b.box.waitFor();
    await b.button.click();
    await b.making.waitFor();
    a.hub = wait(1500);  // (so the first question how the server is, is the setup page's own)
    a.status = old;
    await a.setup();
    await until(() => a.held, 'the page never asked how the server is');
    fs.writeFileSync(go, '');
    await over();
    await a.box.waitFor();
    letGo();
    await wait(500);
    await a.failed(/the second try broke/);
  } else if (['the end beside the job', 'another job after it', 'no job known'].includes(what)) {
    await a.setup();
    await a.box.waitFor();
    await a.button.click();
    await a.making.waitFor();
    await a.stays();
    if (what === 'no job known') {
      a.change = unknown;
      await a.failed(/^Setup didn't finish:\s*Change your choices below and try again\.$/);
      a.change = null;  // (and a setup that runs is shown again)
      await a.making.waitFor();
      await a.stays();
    } else {
      a.change = what === 'the end beside the job' ? beside()
        : (s) => (s.job ? s : { ...s, last_job: { name: 'back up', ok: true, message: 'backed up', finished: s.last_job.finished + 1 } });
      fs.writeFileSync(go, '');
      await over();
      await a.failed(what === 'the end beside the job' ? /the second try broke/ : /^Setup didn't finish:\s*Change your choices below and try again\.$/);
    }
  } else if (what === 'without the form') {
    const sam = await open(await signedIn({ username: 'sam', password: sams }));
    const notSetUp = sam.page.getByRole('heading', { name: "This server isn't set up yet" });
    await a.setup();
    await a.box.waitFor();
    await sam.setup();
    await notSetUp.waitFor();
    await a.button.click();
    await sam.making.waitFor({ timeout: 10000 });
    await sam.stays();
    sam.change = unknown;
    await notSetUp.waitFor({ timeout: 10000 });
    assert.deepEqual([await sam.making.count(), await sam.box.count()], [0, 0]);
    sam.change = beside();
    await sam.making.waitFor({ timeout: 10000 });
    fs.writeFileSync(go, '');
    await over();
    await sam.box.waitFor({ timeout: 10000 });
    await wait(2600);
    assert.deepEqual([await sam.making.count(), await sam.box.count(), await notSetUp.count()], [0, 1, 1]);
    await a.failed(/the second try broke/);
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
    await a.watch();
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
  if (['the first answer', 'the next one lost', 'opened again', 'the lists', 'no job known'].includes(what)) {  // (it goes through)
    fs.writeFileSync(go, '');
    await a.page.waitForFunction(() => !location.hash.endsWith('/setup'));
  }
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
