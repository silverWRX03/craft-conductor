module.exports = async (page, u, a) => {
await page.goto(u.base + '/#s/' + a.sid + '/setup'); await page.reload(); await page.waitForTimeout(3500); await u.shot('1317-setup', true);
          await page.locator('button.choice', { hasText: 'Import a world' }).first().click();
          await page.locator('#pick-world input[type=file]').setInputFiles(a.zip);
          await page.locator('#pick-world').waitFor({ state: 'detached', timeout: 180000 }); await page.waitForTimeout(1500);
          const eula = page.getByRole('checkbox', { name: /EULA/ }).first(); if (await eula.count() && !await eula.isChecked()) await eula.check();
          await u.shot('1317-form', true); const seen = (await u.toasts()).length;
          await page.getByRole('button', { name: 'Create my server', exact: true }).click();
          const asks = []; for (let i = 0; i < 4; i++) { const b = u.box(); if (await b.waitFor({ timeout: 6000 }).then(() => true, () => false)) { asks.push(await b.innerText()); await b.locator('button').first().click(); } else break; }
          for (let i = 0; i < 900; i++) { await page.waitForTimeout(1000); const s = await u.status(); if (s && !s.job && i > 8) break; }
          await page.waitForTimeout(4000); await u.shot('1317-done');
          return { asks, toasts: (await u.toasts()).slice(seen), bell: await u.bell(4), status: await u.status(), page: (await u.text()).slice(0, 1500) }
};
