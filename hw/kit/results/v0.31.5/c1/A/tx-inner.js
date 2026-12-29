// A bug found with 1264, 1276 and 1237 (not a test of the list): mods whose file has other mods in it that don't fit this Minecraft or its Java. Fabric leaves those out and starts (tools/plainfabric.py); what does the setup page do?
const { run, slot, quiet, check, short, log } = require('./lib.js'); const P = require('./lib.js').ports(1);
run('9999', async (u) => {
  const out = {}; for (const [L, list] of [['ViaFabric', [['viafabric', 'ViaFabric']]], ['C2ME', [['c2me-fabric', /Concurrent Chunk Management Engine \(Fabric\)|C2ME/i]]]]) {
    await u.newServer(); await u.type('Fabric'); await u.version('1.21.5'); await u.mods(list); await u.fill({ name: 'Bug inner ' + L, port: P[0] }); await u.shot('tx-inner-form-' + L); await u.ready(); quiet(); slot.take('9999'); const { id, ...r } = await u.make(); if ((await u.status(id)).state !== 'stopped') await u.stop(id).catch((e) => log(e.message)); slot.free('9999'); await u.settle(3000); await u.shot('tx-inner-' + L, u.page, true);
    check(`Fabric 1.21.5 with ${L}`, { ok: r.ok, message: short(r.message, 700) }, (x) => x.ok === true, { ok: false, message: 'the mods wouldn\'t start together' }); await u.remove(id); }
});
