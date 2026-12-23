"""The friend's page in a real browser (optional, like test_ui_browser.py): Servers you've joined says why a server can't
be updated (#599), and the end of a setup names the old files the friend has to delete (#598).

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_join_told.py
"""
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from craft_conductor import clipboard, join, joinui
from craft_conductor.http import HttpError

from test_friends import pack

pytestmark = pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")),
                                reason="optional browser verification")
I18N = Path(joinui.__file__).parent / "webui" / "i18n"
EXPIRED, REPLACED = "this invite has expired; ask the server's owner for a new link", "the server doesn't recognise this invite any more; ask for a new one"


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_page_says_why_and_names_old_files(language, tmp_path, http, monkeypatch):
    monkeypatch.setattr(clipboard, "invite", lambda: None)
    monkeypatch.setattr(join.Joiner, "run_targets", lambda self, p, targets, **kw: [
        {"launcher": t, "label": t, "ok": True, "message": "ok", "old_files": ["HandMod-1.0.jar"]} for t in targets])
    mc, now = tmp_path / ".minecraft", int(time.time())
    for n, (name, status, until) in enumerate((("Works", 200, None), ("Expired", 410, None), ("Replaced", 404, None),
                                               ("Ran out", None, now - 60), ("Away", None, now + 3600))):
        invite = join.Invite(f"s{n}.example.com", 8766, f"{n}" * 24, "F" * 43)
        url = f"{invite.url}/pack.json"
        http.json[url] = pack(name=name) if status == 200 else HttpError(url, status, f"HTTP {status}" if status else "timed out")
        joinui.remember(mc, name, invite.code, joinui.pack_digest(pack(name=name)), None, ["prism"], until)
    ui = joinui.JoinUI(None, mc_dir=mc, http=http, prism_dir=tmp_path / "prism", out_dir=tmp_path)
    ui.open_browser = lambda link: None
    try:
        r = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_join_told.cjs")), ui.start(), language,
                            os.environ.get("CRAFT_UI_SHOTS", "")], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        ui.stop()
    assert r.returncode == 0, r.stdout + r.stderr
    words = json.loads((I18N / f"{language}.json").read_text(encoding="utf-8")) if language != "en" else {}
    say, said = (lambda text: words[text] if words else text), json.loads(r.stdout)
    assert {k: said[k] for k in ("Works", "Expired", "Replaced", "Ran out", "Away")} == {
        "Works": say("up to date"), "Expired": say(EXPIRED), "Replaced": say(REPLACED), "Ran out": say(joinui.LINK_OVER),
        "Away": say("can't reach it right now")}
    assert said["wide"] <= 0   # (nothing sticks out on a phone's width)
    assert say("Delete these files yourself: ").strip() in said["old"]
