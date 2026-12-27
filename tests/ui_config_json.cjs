// The config editor with a .json file (see test_ui_config_json.py): <base> <password> <text to save> <text with a mistake>
// Prints the line under the editor, what's said after Save, and whether anything was asked.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const [base, password, ...texts] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch({ headless: true, channel: process.platform === 'win32' ? 'msedge' : undefined });
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  const signIn = await page.request.post(`${base}/api/login`, { data: { password }, headers: { 'X-CRAFT-CONDUCTOR': '1' } });
  if (signIn.status() !== 200) throw new Error(`can't sign in: ${signIn.status()}`);
  await page.goto(`${base}/#s/alpha/mods`);
  await page.locator('#main h1').waitFor();
  await page.evaluate(() => openConfigEditor('Config files', ['config/goodmod.json'], 'config/goodmod.json'));
  const editor = page.locator('#config-editor'), text = editor.locator('textarea'), status = editor.locator('.modal > .row').last().locator('span').first();
  await text.waitFor();
  const out = { opened: await status.innerText() };
  for (const [i, name] of ['good', 'broken'].entries()) {
    await text.fill(texts[i]);
    await text.press('End');
    const o = out[name] = { status: await status.innerText() };
    await editor.getByRole('button', { name: 'Save', exact: true }).click();
    const toast = page.locator('.toast'), question = page.getByRole('alertdialog');
    await toast.or(question).first().waitFor();
    o.questions = await question.count();
    o.said = o.questions ? await question.innerText() : (await toast.innerText()).replace(/^[^A-Za-z]+/, '');
    o.kept = await text.inputValue();
    await toast.evaluateAll((all) => all.forEach((x) => x.remove()));
    if (o.questions) break;
  }
  console.log(JSON.stringify(out));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
