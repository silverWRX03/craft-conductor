module.exports = async (page, u, a) => {
  await u.go(a.sid, 'mods'); const add = await u.addMod('AppleSkin'); await page.waitForTimeout(1500);
  await u.go(a.sid, 'mods'); await u.manage(); const rows = async () => (await u.rows()).map((r) => r.text).filter((x) => /AppleSkin/.test(x)); const before = await rows();
  await u.row('AppleSkin').locator('button.danger', { hasText: 'Remove' }).click(); const asks = [];
  for (let i = 0; i < 3 && await u.box().waitFor({ timeout: 5000 }).then(() => true, () => false); i++) { asks.push(await u.box().innerText()); await u.box().locator('button').first().click(); await page.waitForTimeout(500); }
  const seen = []; for (const s of [1, 2, 5, 10, 20, 40]) { await page.waitForTimeout(s * 1000); seen.push([s, await rows()]); }
  await u.shot('remove-stale'); const toasts = await u.toasts(); await u.go(a.sid, 'mods'); await u.manage(); return { add, before, asks, seen, toasts, reloaded: await rows() };
};
