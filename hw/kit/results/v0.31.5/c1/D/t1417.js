// 1417: a server's name of ~130 letters with an emoji as its 100th: this version's and 0.31.4's friends set up from its invite. node t1417.js [new] [old]
// "old": an invite of a server run by 0.31.4 (needs the main agent's go-ahead: OLD_INVITE_OK=1).
const G = require('E:/craft-conductor/results/v0.31.5/c1/E/ghgame.js'); const d = require('./d.js'), { Friend } = require('./friend.js'); const OLD = `${d.ROOT}/release-0.31.4-c10/craft-conductor-windows-x64-0.31.4.exe`;
const A99 = 'The very long name of a small server for my family and friends that has room for everybody who comes by'.slice(0, 99), FAMILY = '\u{1F468}\u200D\u{1F469}\u200D\u{1F467}\u200D\u{1F466}', FLAG = '\u{1F1F3}\u{1F1F1}', TAIL = ' and then goes on for a while!';
const clean = (s) => !/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(^|[^\uD800-\uDBFF])[\uDC00-\uDFFF]|\u200D|[\u{1F1E6}-\u{1F1FF}]|[\u{1F468}\u{1F469}\u{1F466}\u{1F467}]/u.test(s);
const parts = process.argv.slice(2).length ? process.argv.slice(2) : ['new'];
d.main(async () => {
  if (A99.length !== 99) throw new Error('99 letters wanted'); const ev = [], want = A99.trimEnd();
  const sid = await d.make('Test 1417', 6, { loader: 'fabric' }).catch(async (e) => { throw e; }); const was = d.props(sid).motd; await d.stop(sid); const page = await d.open();
  const linkOf = async () => { await d.go(page, `#s/${sid}/friends`, true); await page.waitForTimeout(3500); return page.locator('#main .invite input').first().inputValue(); };
  const friend = async (what, exe, link, full) => { const f = new Friend(what.replace(/\W+/g, '-'), exe), p = await (await d.open({ state: 'signed-out' })).context().newPage(); try { await f.join(link); const r = await f.setUp(p); await d.shot(p, `1417-${what.replace(/\W+/g, '-')}`, true); const n = f.names()[0] || {}; d.log(what, r.head.length, r.head, '|', r.results.slice(0, 200), '|', n, f.opened().map((x) => x[1])); d.ok(`${what}: it sets up for Prism`, /ready/i.test(r.results) && !!n.prism, r.results.slice(0, 200));
      if (full) { d.ok(`${what}: the page shows the first letters, up to the emoji`, r.head.trim() === want && clean(r.head), r.head); d.ok(`${what}: Prism's name too`, (n.prism || '').replace(/^"|"$/g, '').trim() === want, n.prism); d.ok(`${what}: the multiplayer list too`, n.list && n.list.some((x) => x === want), n.list); } return { r, n }; } finally { await f.quit(); await p.context().close(); } };
  if (parts.includes('new')) for (const [k, emoji] of [['family', FAMILY], ['flag', FLAG]]) {
    d.setProps(sid, { motd: A99 + emoji + TAIL }); d.take('D-1417'); await d.start(sid); const link = await linkOf(); d.log('motd now', d.props(sid).motd.length, 'letters'); const a = await friend(`0.31.5 friend, ${k}`, d.EXE, link, true); const b = await friend(`0.31.4 friend, ${k}`, OLD, link, false); await d.stop(sid); d.free('D-1417');
    ev.push(`${k} emoji as the 100th letter: page "${a.r.head.slice(-20)}" (${a.r.head.length} letters), Prism's instance.cfg "...${(a.n.prism || '').slice(-12)}", servers.dat the same; a 0.31.4 friend set up too ("...${(b.n.prism || '').slice(-12)}")`);
  }
  let screen = '';
  if (G.GH) {  // the server is off: the names in the real Prism's window and in the real game's own list
    const g = await G.game({ prism: `${d.D}/friends/0-31-5-friend-family/_appdata/PrismLauncher`, part: 'The very long name', java: G.java(d.HOME, 25), name: 't1417', more: ['names', 'list'], shots: `${d.D}/practice/shots`, log: d.log }); const n = g["on Prism's window"] || [];
    d.ok("the real Prism's window: the first letters, up to the emoji", n.length > 0 && n.every((x) => clean(x)) && n.some((x) => x.includes(want)), n); d.ok('the real game starts from it', (g.loading || []).length > 0, g.loading); screen = `The real Prism's window shows ${JSON.stringify(n)}; the real game's list: picture game-t1417.png`;
  }
  if (parts.includes('old')) { if (process.env.OLD_INVITE_OK !== '1') throw new Error("the main agent's go-ahead is needed for a 0.31.4 server's invite"); throw new Error('0.31.4 server: give its link as OLD_LINK'); }
  d.setProps(sid, { motd: was });
  d.result(1417, `Fabric 26.1.2, name of ${(A99 + FAMILY + TAIL).length} letters. ${ev.join('. ')}. ${screen}`, { not_seen: [screen ? '' : 'the name on the screen of the real Prism and the real game (their files were read)', parts.includes('old') ? '' : "an invite of a 0.31.4 server"].filter(Boolean).join('; '), status: d.checks.some((c) => !c.good) ? 'fail' : 'blocked', files: 't1417.js, friend.js, shots/1417-*.png' });
});
