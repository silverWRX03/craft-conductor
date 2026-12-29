// 1272: a Start pressed on Home that fails says so, with the server's name, once; the same on a phone for an invited person; also from Help.
const d = require('./d.js'); const A = 'Test 1220', B = 'Test 1258', C = 'Test 1262';
d.main(async () => {
  const a = await d.make(A, 0), b = await d.make(B, 4, { loader: 'fabric' }), c = await d.make(C, 1, { loader: 'fabric' }); for (const x of [a, b, c]) await d.stop(x); await d.api.post('/api/settings', { hours_on: false }, b);
  const portB = d.props(b)['server-port'], portA = d.props(a)['server-port'], ev = []; let unseen = ''; d.setProps(b, { 'server-port': portA }); let phil = null;
  try {
    d.take('D-1272'); await d.start(a); const page = await d.open(); await d.go(page, '#servers', true); await page.waitForTimeout(3000); await d.seen(page);
    const press = (p, sid) => p.locator(`[data-act=start][data-sid="${sid}"]`).first().click(), red = (p) => p.locator('#toasts .toast.bad, #toasts .bad').allInnerTexts();
    const fail = async (p, who, name, other = A) => { await press(p, b); await d.wait('the message', async () => (await p.locator('#toasts').innerText()).includes('already used by'), 30, 200); const t = (await red(p)).join(' | ').replace(/\s*\n\s*/g, ' / '); await d.shot(p, name); d.ok(`${who}: a red message with its name, the port is used by the one that runs`, new RegExp(`${B}.*port ${portA} is already used by ${other}, which is running`).test(t), t); return t; };
    const t1 = await fail(page, 'Home', '1272-home'); ev.push(`"${t1}"`); await d.seen(page);
    await page.locator(`.server-card:has-text("${B}")`).getByRole('link').first().click().catch(() => d.go(page, `#s/${b}/dashboard`)); await page.waitForTimeout(6000); if (!page.url().includes(`#s/${b}/`)) await d.go(page, `#s/${b}/dashboard`), await page.waitForTimeout(5000); let s = await d.seen(page); d.ok('opening that server: not said a second time', !s.some((x) => /already used by/.test(x)), s);
    await d.go(page, '#servers', true); await page.waitForTimeout(6000); s = await d.seen(page); d.ok('Home again, reloaded: nothing about it', !s.some((x) => /already used by/.test(x)), s);
    // on a phone, someone invited for the second server only
    await d.forget('Phil'); const link = await d.invite(page, 'Phil', { [b]: { role: 'Operator' } }).catch((e) => { d.log(e.message); return null; }); if (!link) { unseen = 'on a phone, signed in as someone invited (no invite link: the panel only listens on this PC)'; await d.go(page, '#servers', true); } else { phil = await d.accept(link, 'phil', { phone: true }); await d.go(phil, '#servers'); await phil.waitForTimeout(3000); const cards = await phil.locator('.server-card').count(), names = (await d.text(phil)).slice(0, 300); d.ok('the invited person sees the second server only', cards <= 1 && !names.includes(A), names);
    await d.seen(phil); if (await phil.locator(`[data-act=start][data-sid="${b}"]`).count()) { const t2 = await fail(phil, 'on a phone, invited', '1272-phone', 'another server here'); ev.push(`phone: "${t2}" (the same, but instead of the other server's name "another server here": this person wasn't invited to it, access.py _OWNERS)`); d.ok("the other server's name isn't told to someone not invited to it", !t2.includes(A), t2); await d.seen(phil); await d.go(phil, `#s/${b}/dashboard`); await phil.waitForTimeout(5000); s = await d.seen(phil); d.ok('phone: opening the server says it no second time', !s.some((x) => /already used by/.test(x)), s); await d.go(phil, '#servers', true); await phil.waitForTimeout(6000); s = await d.seen(phil); d.ok('phone: Home reloaded, nothing about it', !s.some((x) => /already used by/.test(x)), s); }
    else d.ok('the phone has a Start button on Home for it', false, `page ${phil.url().replace(/.*#/, '#')}: ${names}`); }
    await d.stop(a);
    // a mod that needs another one that isn't there
    const jar = process.env.JAR || await modThatNeeds(), to = `${d.dir(c)}/server/mods/${d.path.basename(jar)}`; d.fs.mkdirSync(d.path.dirname(to), { recursive: true }); d.fs.copyFileSync(jar, to);
    try { await d.go(page, '#servers', true); await page.waitForTimeout(3000); await d.seen(page); const t0 = Date.now(); await press(page, c); await page.waitForTimeout(600); await d.go(page, '#help'); d.log('on', page.url().replace(/.*#/, '#'), 'the server is', (await d.status(c)).state);
      await d.wait('the message on Help', async () => (await red(page)).some((x) => x.includes(C)), 240, 300); const sec = Math.round((Date.now() - t0) / 1000), t3 = (await red(page)).join(' | ').replace(/\s*\n\s*/g, ' / '); await d.shot(page, '1272-help'); d.ok('Help: the message with its name comes when the start fails', t3.includes(C) && page.url().endsWith('#help') && (await d.status(c)).state !== 'running', `${sec} s: ${t3}`); ev.push(`${d.path.basename(jar)} put in the mods folder of "${C}", Start on Home, Help opened: after ${sec} s "${t3.slice(0, 260)}"`);
    } finally { d.fs.rmSync(to, { force: true }); }
  } finally { d.setProps(b, { 'server-port': portB }); if (phil) await d.forget('Phil').catch(() => null); }
  for (const x of [a, b, c]) await d.stop(x); d.free('D-1272'); d.result(1272, ev.join('; ') + '.', { not_seen: unseen, status: d.checks.some((c) => !c.good) ? 'fail' : unseen ? 'blocked' : 'pass', files: 't1272.js, shots/1272-*.png' });
});
// Mod Menu needs Text Placeholder API: from Modrinth, for this Minecraft
async function modThatNeeds() {
  const f = `${d.D}/tools`; d.fs.mkdirSync(f, { recursive: true });
  for (const slug of ['ledger', 'styled-chat', 'universal-graves', 'polymer', 'carpet-extra']) {
    const v = JSON.parse(d.run('curl', ['-s', '-A', 'hand-test', `https://api.modrinth.com/v2/project/${slug}/version?game_versions=%5B%2226.1.2%22%5D&loaders=%5B%22fabric%22%5D`]) || '[]')[0];
    if (!v || !v.dependencies.some((x) => x.dependency_type === 'required')) continue; const file = v.files.find((x) => x.primary) || v.files[0], to = `${f}/${file.filename}`;
    d.run('curl', ['-s', '-o', to, file.url]); if (d.fs.statSync(to).size === file.size) { d.log('mod', slug, v.version_number, 'needs', v.dependencies.length); return to; }
  }
  throw new Error('no such mod found');
}
