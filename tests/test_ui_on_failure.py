"""A browser test that fails leaves a screenshot and the text of its page behind (ui_on_failure.cjs,
CI's browser job: #451), and still fails. Optional, like the other browser tests:

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_on_failure.py
"""
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")

FAILING = """
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const page = await browser.newPage();
  await page.setContent('<h1>Where files are kept</h1><p>Servers: the old folder</p>');
  await page.getByText('the new folder').waitFor({ timeout: 500 });
  await browser.close();
})().catch((e) => { console.error(e.message); process.exit(1); });
"""


def test_a_failed_browser_test_leaves_its_page_behind(tmp_path):
    script = tmp_path / "ui_waits_in_vain.cjs"
    script.write_text(FAILING, encoding="utf-8")
    out = tmp_path / "pages"
    hook = Path(__file__).with_name("ui_on_failure.cjs")
    env = {**os.environ, "CRAFT_UI_FAILURES": str(out), "NODE_OPTIONS": f"--require {hook.as_posix()}"}
    result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(script)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=env)
    assert result.returncode == 1, result.stdout + result.stderr  # (it still fails)
    assert (out / "ui_waits_in_vain-1.png").stat().st_size > 1000
    assert "Servers: the old folder" in (out / "ui_waits_in_vain-1.txt").read_text(encoding="utf-8")
    # A test that passes leaves nothing.
    script.write_text(FAILING.replace("'the new folder'", "'the old folder'"), encoding="utf-8")
    for f in out.iterdir():
        f.unlink()
    passing = subprocess.run([os.environ["CRAFT_UI_NODE"], str(script)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=env)
    assert passing.returncode == 0, passing.stdout + passing.stderr
    assert list(out.iterdir()) == []
