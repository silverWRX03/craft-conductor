// The pictures in the user manual, the Help page, the wiki and the README (run by test_screenshots.py,
// which makes the example servers). Each picture is a real page of the control panel.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const path = require('node:path');
const fs = require('node:fs');
const { pathToFileURL } = require('node:url');

const base = process.argv[2];
const out = process.env.CRAFT_UI_SCREENSHOTS;
const home = process.env.CRAFT_UI_HOME;
const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
const DESKTOP = {width: 1440, height: 1000}, PHONE = {width: 390, height: 844};
const HEADERS = {'X-CRAFT-CONDUCTOR': '1'};

(async () => {
  fs.mkdirSync(out, {recursive: true});
  const browser = await chromium.launch({headless: true, ...(channel ? {channel} : {})});
  const context = await browser.newContext({viewport: DESKTOP, reducedMotion: 'reduce', locale: 'en-US', timezoneId: 'UTC'});
  await context.addInitScript(() => {
    localStorage.setItem('craft-conductor-theme', 'night');
    localStorage.setItem('craft-conductor-sounds', 'off');
    localStorage.setItem('craft-conductor-skip-warnings', JSON.stringify(['closing-tip']));
  });
  let page = await context.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));

  // The example servers live in a test folder: show them where Craft Conductor keeps servers on Windows.
  // (and Java "installed" in a test folder, where Windows keeps programs)
  const places = [[home, 'C:\\Users\\you\\craft-conductor']];
  if (process.env.CRAFT_UI_PROGRAMS) places.push([process.env.CRAFT_UI_PROGRAMS, 'C:\\Program Files']);
  if (process.env.CRAFT_UI_USER) places.push([process.env.CRAFT_UI_USER, 'C:\\Users\\you']);  // (Downloads, the folder browser)
  const tidy = () => page.evaluate((places) => {
    for (const [folder, shown] of places) {
      const swap = s => s.split(folder).map((part, i) => i ? part.replace(/^[^\s,;)]*/, p => p.replace(/\//g, '\\')) : part).join(shown);
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      for (let n; (n = walker.nextNode());) if (n.nodeValue.includes(folder)) n.nodeValue = swap(n.nodeValue);
      for (const el of document.querySelectorAll('input, textarea')) if (el.value.includes(folder)) el.value = swap(el.value);
    }
  }, places);
  const shot = async (name, {full = false} = {}) => {
    await page.waitForFunction(() => !document.querySelector('#toasts .toast:not(.sticky)'), null, {timeout: 15000});
    await tidy();
    await page.screenshot({path: path.join(out, name + '.png'), fullPage: full});
    console.log('took', name);
  };
  const go = async hash => {
    await page.goto(base + '/#' + hash);
    await page.locator('#app').waitFor({state: 'visible'});
    await page.waitForLoadState('networkidle').catch(() => null);
    await page.waitForTimeout(800);
  };
  const scrollTo = async text => {
    const h = page.getByRole('heading', {name: new RegExp('^' + text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))}).first();
    await h.scrollIntoViewIfNeeded();
    await h.evaluate(el => el.scrollIntoView({block: 'start'}));
    await page.waitForTimeout(400);
  };
  const close = async () => { await page.keyboard.press('Escape'); await page.waitForTimeout(400); };

  // Getting started: signing in the first time, and choosing a password.
  await page.goto(base + '/');
  await page.locator('#login-password').waitFor({state: 'visible'});
  await page.waitForTimeout(500);
  await shot('sign-in');
  await page.fill('#login-password', 'PASSWORD');
  await page.keyboard.press('Enter');
  await page.locator('#security').waitFor();
  const boxes = page.locator('#security input[type=password]');
  await boxes.nth(0).fill('Creeper-Proof-42');
  await boxes.nth(1).fill('Creeper-Proof-42');
  await page.waitForTimeout(300);
  await shot('choose-password');
  await page.locator('#security').getByRole('button', {name: 'Save', exact: true}).click();
  await page.locator('#security').waitFor({state: 'detached'});
  // Then, once: where files are kept (the example hub has answered, so it's shown on purpose).
  await page.evaluate(() => { locationsOffered = false; return offerLocations({...hubInfo, locations: {chosen: false, choosable: true}}); });
  await page.locator('#locations .place-row').first().waitFor();
  await page.waitForTimeout(300);
  await shot('choose-folders');
  await page.evaluate(() => $('#locations').remove());

  // Your servers, and New server.
  await go('servers');
  await shot('servers');
  // Import a server…: the exports in the exports folder.
  await page.getByRole('button', {name: 'Import a server…'}).click();
  await page.locator('#exports-list .mod-manager-row').first().waitFor();
  await page.waitForTimeout(300);
  await shot('import-list');
  await page.locator('#exports-list').getByRole('button', {name: 'Cancel'}).click();
  await page.evaluate(() => startGuide());
  await page.locator('.guide-bar').waitFor();
  await page.locator('button.choice', {hasText: 'Vanilla Minecraft with friends'}).click();
  await page.locator('.guide-open', {hasText: 'World'}).waitFor();
  await page.waitForTimeout(600);
  await shot('guided-setup');
  await page.evaluate(async () => { await guideAct('stop'); resetSetup(); });
  await go('new');
  await page.evaluate(() => current.refresh());
  await shot('new-server');
  await page.evaluate(() => openBrowser({target: 'setup', loader: 'fabric', version: '1.21.1'}));
  await page.locator('.result').first().waitFor();
  await page.locator('.result').first().click();
  await page.waitForTimeout(800);
  await shot('mod-browser');
  await close();
  await page.getByRole('tab', { name: 'Headless install' }).click();
  await page.locator('#ssh-install').waitFor();
  await page.locator('#ssh-install input').first().fill('192.168.1.60');
  await page.waitForTimeout(300);
  await shot('ssh-install');
  if (process.env.CRAFT_UI_WORLD) {  // (the map needs a real world: see test_screenshots.py)
    const id = await page.evaluate(async () => (await api('/api/hub/preview', {method: 'POST', body: {loader: 'fabric',
      minecraft: '1.21.1', mods: ['terralith'], seed: '25698412121455', level_type: 'minecraft:normal', structures: true,
      radius: 128}})).id);
    let map;
    for (let i = 0; i < 240 && !(map && ['done', 'failed'].includes(map.state)); i++) {
      await page.waitForTimeout(250);
      map = await page.evaluate(id => api(`/api/hub/preview?id=${id}`), id);
    }
    if (!map || map.state !== 'done') throw new Error('the map preview failed: ' + JSON.stringify(map));
    await page.evaluate(async m => {
      setupState.loader = 'fabric'; setupState.minecraft = '1.21.1';
      await setupAddMod('terralith', 'Terralith');
      setupState.previews = [m];
      openWorldPanel();
    }, map);
    await page.waitForFunction(() => [...document.querySelectorAll('.map-tile')].some(img => img.complete && img.naturalWidth > 0));
    await page.waitForTimeout(500);
    await shot('map-preview');
    await close();
  }

  // The server pages, on the example server friends play on.
  await go('s/survival/dashboard');
  await page.locator('.cc-telemetry-grid').waitFor();
  await page.waitForTimeout(2500);  // (CPU use needs two readings)
  await shot('dashboard');
  // The Connected Players card on its own: a row's actions open, and the Whitelist panel under the list.
  const players = page.locator('.players-card');
  await players.locator('.prow button.prow-open').nth(4).click();
  await players.getByRole('button', {name: 'Whitelist', exact: true}).click();
  await page.waitForTimeout(1500);
  await tidy();
  await players.screenshot({path: path.join(out, 'connected-players.png')});
  console.log('took', 'connected-players');
  await players.getByRole('button', {name: 'Whitelist', exact: true}).click();
  await players.locator('.prow button.prow-open').nth(4).click();
  await page.setViewportSize(PHONE);  // (on a phone)
  await page.waitForTimeout(1500);
  await shot('phone');
  await page.setViewportSize(DESKTOP);
  await page.waitForTimeout(800);
  // Performance: its card in the Dashboard's top row
  await page.locator('.cc-perf-card').screenshot({path: path.join(out, 'performance.png')});
  console.log('took', 'performance');
  await page.locator('#btn-stop').click();
  await page.locator('.toast-dialog').waitFor();
  await page.waitForTimeout(400);
  await shot('question');
  await close();
  // The bell: messages that went by, the newest unread (an afternoon's worth, as they'd have shown).
  await page.evaluate(() => {
    const now = Date.now() / 1000;
    bellNote('Backup made', { time: now - 3 * 3600 });
    bellNote('Started', { time: now - 2 * 3600 });
    bellNote('Mod test finished', { more: 'These mods start together.', sid: null, time: now - 95 * 60 });
    bellNote('Survival with friends stopped unexpectedly', { more: 'Craft Conductor restarts it if it can. Open Craft Conductor to see why.', from: 'browser', time: now - 40 * 60 });
    bell.seen = now - 30 * 60;
    bellNote('Steve asks to join', { from: 'phone', time: now - 6 * 60 });
    bellNote('the world couldn\'t be saved: the disk is full', { bad: true, time: now - 60 });
  });
  await page.locator('#bell-dot').waitFor({state: 'visible'});
  await page.locator('#bell').click();
  await page.locator('#bell-list').waitFor({state: 'visible'});
  await page.waitForTimeout(300);
  await shot('bell');
  await close();
  await page.evaluate(() => openDoctor());
  await page.waitForFunction(() => document.querySelectorAll('.doctor-list li').length > 1);
  await page.waitForTimeout(500);
  await shot('check-my-setup');
  await close();
  await go('s/survival/dashboard');  // (the console is the Dashboard's Live console)
  await page.locator('.console-input input').fill('list');
  await page.keyboard.press('Enter');
  await page.waitForTimeout(1500);
  await shot('console');
  await go('s/survival/players');
  await shot('players');
  await scrollTo('Player activity');
  await shot('player-activity');
  await go('s/survival/updates');
  await shot('updates');
  // Mods whose authors don't let other apps download them: the panel that slides open (two example mods).
  await page.evaluate(() => openManualDownloads({items: [
    {name: 'Cozy Furniture', filename: 'cozy-furniture-fabric-1.21.1-3.2.0.jar',
     url: 'https://www.curseforge.com/minecraft/mc-mods/cozy-furniture/files/5550001'},
    {name: 'Lantern Lights', filename: 'lantern-lights-1.21.1-2.0.4.jar',
     url: 'https://www.curseforge.com/minecraft/mc-mods/lantern-lights/files/5550002'}]}));
  await page.locator('.drop-zone').waitFor();
  await page.getByText('Craft Conductor looks for them by itself in your Downloads folder').waitFor();
  await page.waitForTimeout(400);
  await shot('manual-downloads');
  // Saved somewhere else: Choose the folder… opens the folder browser (in Downloads); open Documents.
  await page.locator('.mod-manager-drawer').getByRole('button', {name: 'Choose the folder…'}).click();
  const chooser = page.locator('#folder-browser');
  await chooser.locator('.folder-row').first().waitFor();
  await chooser.locator('input').fill(path.join(process.env.CRAFT_UI_USER, 'Documents'));
  await chooser.getByRole('button', {name: 'Open', exact: true}).click();
  await chooser.locator('.folder-row', {hasText: 'Minecraft mods'}).waitFor();
  await page.waitForTimeout(300);
  await shot('folder-browser');
  await chooser.getByRole('button', {name: 'Cancel'}).click();
  await close();
  await page.evaluate(() => openReadiness(['1.21.4', '1.21.1'], '1.21.1'));
  await page.locator('.ready-row').first().waitFor();
  await page.waitForTimeout(500);
  await shot('update-readiness');
  await close();
  await go('s/survival/mods');
  await shot('mods');
  // Change version and the file check: a players' mod that wouldn't start, the version that works,
  // and its builds, on the setup page.
  await go('new');
  await page.getByRole('tab', { name: 'Custom setup' }).click();
  await page.locator('button.choice', {hasText: 'Lightweight and quick to update'}).click();
  await page.locator('#setup-version').selectOption('1.21.1');
  await page.evaluate(async () => {
    setupState.friends = true;
    setupState.clientMods.set('iris', 'Iris Shaders');
    await setupCheckFriendMods();
    setupState.rerender();
  });
  await page.waitForFunction(() => document.querySelector('#setup-manage-mods.attention'), null, {timeout: 30000});
  await page.locator('#setup-manage-mods').click();
  const versionsDrawer = page.locator('.mod-manager-drawer');
  await versionsDrawer.locator('.mod-manager-row.has-problem').first().waitFor();
  const irisRow = versionsDrawer.locator('.mod-manager-row.has-problem').first();
  await irisRow.getByRole('button', {name: /^Change version/}).click();
  await irisRow.locator('.version-picker select').waitFor();
  await page.waitForTimeout(500);
  await shot('mod-versions');
  await close();
  await page.evaluate(() => { resetSetup(); });
  await go('s/survival/backups');
  await page.evaluate(() => document.querySelectorAll('#main details').forEach(d => { d.open = true; }));
  await page.waitForTimeout(300);
  await shot('backups');
  await go('s/survival/java');
  await shot('java');
  await go('s/survival/settings');
  await shot('settings');
  await page.waitForFunction(() => [...document.querySelectorAll('#main h3')].some(el => el.textContent === 'World tools'
    && !el.parentElement.textContent.includes('Loading')), null, {timeout: 30000});
  await scrollTo('Web map');
  await shot('web-map');
  await go('s/survival/friends');
  await page.getByText("Get playit.gg's program.").waitFor();
  await shot('friends-outside');
  await scrollTo('Invite links');
  await shot('friends');

  // When something goes wrong: the modded server didn't start.
  await go('s/adventure/dashboard');
  await page.locator('.problem').waitFor();
  await shot('dashboard-problem');

  // Craft Conductor settings, remote access and Help.
  await go('craft-conductor');
  await page.getByRole('button', {name: 'Connections', exact: true}).click();
  await page.waitForTimeout(500);
  await shot('craft-conductor-settings');
  await page.getByRole('button', {name: 'Appearance', exact: true}).click();
  await page.waitForTimeout(400);
  await shot('display');
  await page.getByRole('button', {name: 'Folders', exact: true}).click();
  await page.locator('.card', {hasText: 'Where files are kept'}).locator('.place-row').first().waitFor();
  await page.waitForTimeout(400);
  await shot('folders');
  // Removing Craft Conductor: the plan with every box off and the backup lock key's warning, the whole
  // window in the picture (test_screenshots.py's runner only answers; Uninstall is never pressed).
  await page.getByRole('button', {name: 'About & updates'}).click();
  await page.getByRole('button', {name: 'Uninstall Craft Conductor…', exact: true}).click();
  await page.locator('#uninstall .uninstall-plan').first().waitFor();
  const tall = await page.locator('#uninstall .modal').evaluate(el => el.scrollHeight);
  await page.setViewportSize({width: DESKTOP.width, height: Math.max(DESKTOP.height, tall + 64)});
  await page.waitForTimeout(500);
  await shot('uninstall');
  await page.locator('#uninstall').getByRole('button', {name: 'Cancel', exact: true}).click();
  await page.setViewportSize(DESKTOP);
  await page.waitForTimeout(300);
  await page.evaluate(() => openRemoteAccess());
  await page.locator('.remote-step').first().waitFor();
  await page.waitForTimeout(500);
  await shot('remote-access');
  await close();
  // People: who may do what, and editing it (a role per server, Customize permissions, a risky one ticked).
  await page.evaluate(() => openPeople());
  await page.locator('#people ul.people').waitFor();
  await page.waitForTimeout(400);
  await shot('people');
  await page.locator('#people li', { hasText: 'Jordan' }).getByRole('button', { name: 'Edit' }).click();
  const survival = page.locator('#person .grant-row', { hasText: 'Survival with friends' });
  await survival.waitFor();
  await survival.locator('details.customize').evaluate((d) => { d.open = true; });
  await survival.evaluate((el) => {   // (its name and role at the top, below the dialog's title)
    el.scrollIntoView({ block: 'start' });
    let box = el.parentElement;
    while (box && !(box.scrollHeight > box.clientHeight && getComputedStyle(box).overflowY !== 'visible')) box = box.parentElement;
    if (box) box.scrollTop -= 90;
  });
  await page.waitForTimeout(400);
  await shot('person-edit');
  await close();
  await close();
  await go('s/survival/dashboard');
  await page.evaluate(() => openHelp());
  await page.locator('.help-overlay').waitFor();
  await page.waitForTimeout(500);
  await shot('help');
  await close();

  // A friend's side: the invite page (GitHub Pages), then their Craft Conductor setting up Minecraft.
  const site = pathToFileURL(process.env.CRAFT_UI_SITE).href + '#' + process.env.CRAFT_UI_INVITE;
  await page.goto(site);
  await page.waitForTimeout(800);
  await shot('invite-page');
  await page.goto(process.env.CRAFT_UI_FRIEND);
  await page.waitForLoadState('networkidle').catch(() => null);
  await page.waitForTimeout(1200);
  await shot('friend-setup');


  // Craft Conductor's own update: the message, the red dots, the update screen (and a restart that takes
  // a while), the new version offered to another tab, and an update that didn't work. The service is
  // played by the page's own requests here: nothing is installed.
  const release = {version: '0.25.0', tag: 'v0.25.0', prerelease: false, current: '0.24.0', can_install: true, reason: '',
    url: 'https://github.com/silverWRX03/craft-conductor/releases/tag/v0.25.0', phase: 'available', stage: '', error: '',
    in_progress: false, deferred: false, failure: null,
    notes: 'Added: a red dot while an update is waiting. Changed: Later lasts until Craft Conductor restarts. Fixed: the update no longer opens another browser tab.'};
  const fake = {self_update: release, down: false};
  await context.route(/\/api\/hub(?:\?|$)/, async route => {
    const response = await route.fetch();
    return route.fulfill({response, json: {...(await response.json()), self_update: fake.self_update, update_result: null}});
  });
  await context.route('**/api/self-update?*', async route => {
    if (fake.down) return route.abort('connectionrefused');
    return route.fulfill({json: {version: '0.24.0', matches: false, self_update: fake.self_update, update_result: null}});
  });
  await context.route('**/api/self-update/later', route => {
    fake.self_update = {...fake.self_update, deferred: true};
    return route.fulfill({json: {ok: true, self_update: fake.self_update}});
  });
  await go('servers');
  await page.locator('#self-update').waitFor();
  await shot('update-available');
  await page.locator('#self-update').getByRole('button', {name: 'Later', exact: true}).click();
  await go('craft-conductor');
  await page.getByRole('button', {name: 'About & updates'}).click();
  await page.waitForTimeout(500);
  await shot('update-dots');
  const stage = async (update, name, down = false) => {
    fake.self_update = {...release, in_progress: true, ...update};
    fake.down = down;
    await page.evaluate(() => { document.getElementById('self-updating') && document.getElementById('self-updating').remove(); updateWatch = null; });
    await page.evaluate(() => { sessionStorage.setItem('craft-conductor-updating', JSON.stringify({from: '0.24.0', to: '0.25.0'})); return refreshStatus(); });
    await page.locator('#self-updating').waitFor();
    await page.waitForTimeout(down ? 2500 : 1500);
    if (name) await shot(name);
  };
  await stage({phase: 'downloading', stage: 'downloading', progress: {done: 38000000, total: 52000000}}, 'updating');
  await stage({phase: 'restarting', stage: 'restarting'}, 'update-restarting', true);
  fake.down = false;
  await stage({phase: 'downloading', stage: 'verifying'}, null);
  fake.self_update = {...release, phase: 'failed', in_progress: false,
    error: "the download of craft-conductor-windows-x64.exe doesn't match the release's published checksum (it may be incomplete or tampered with), so nothing was changed",
    failure: {version: '0.25.0', message: 'the download does not match its checksum', log: ['10:02:11 updating Craft Conductor 0.24.0 -> 0.25.0', '10:02:12 downloading', '10:02:40 verifying', '10:02:41 failed: the download does not match its checksum'], reverted: false}};
  await page.getByText("The update didn't finish.").waitFor();
  await page.waitForTimeout(600);
  await shot('update-failed');
  await page.evaluate(() => { document.getElementById('self-updating').remove(); updateWatch = null; sessionStorage.removeItem('craft-conductor-updating'); });
  await page.evaluate(() => offerLaunch('0.25.0'));
  await page.locator('#self-updated').waitFor();
  await shot('update-launch');

  if (errors.length) throw new Error('page errors: ' + errors.join('; '));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
