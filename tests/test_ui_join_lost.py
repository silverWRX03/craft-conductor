"""The friend's page when one of its files gets lost while it opens (#818): it opens itself again, as the control panel's page
does (#811). It stayed at "Loading the server's details…" for good. The browser part is optional, like test_ui_browser.py:

    CRAFT_UI_NODE=node CRAFT_UI_PLAYWRIGHT=<path to the playwright package> pytest tests/test_ui_join_lost.py
"""
import os
import re
import subprocess
from importlib import resources
from pathlib import Path

import pytest

from craft_conductor import join, joinui
from craft_conductor.pagescript import own_script

from test_friends import pack


def test_both_pages_have_the_same_script_and_their_rules_allow_it():
    scripts = []
    for page in ("index.html", "join.html"):
        text = resources.files("craft_conductor").joinpath("webui", page).read_text(encoding="utf-8")
        assert text.count("<script>") == 1 and text.index("<script>") < min(text.index('<link rel="stylesheet"'), text.index("<script src"))
        scripts.append(re.sub(r"(?m)^ *//.*\n", "", text.split("<script>")[1].split("</script>")[0].replace("\r\n", "\n")))
    assert scripts[0] == scripts[1]
    assert f"script-src 'self' {own_script('join.html')};" in joinui.HEADERS["Content-Security-Policy"]


@pytest.mark.skipif(not (os.environ.get("CRAFT_UI_NODE") and os.environ.get("CRAFT_UI_PLAYWRIGHT")), reason="optional browser verification")
def test_the_friends_page_opens_again(tmp_path, http):
    http.json["https://two.example.com:8766/join/" + "H" * 24 + "/pack.json"] = pack(name="Friends", server_id="server-two")
    ui = joinui.JoinUI(join.Invite("two.example.com", 8766, "H" * 24, "F" * 43), mc_dir=tmp_path / ".minecraft", http=http,
                       prism_dir=tmp_path / "prism", out_dir=tmp_path)
    ui.open_browser = lambda link: None
    url = ui.start()
    try:
        result = subprocess.run([os.environ["CRAFT_UI_NODE"], str(Path(__file__).with_name("ui_join_lost.cjs")), url],
                                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        ui.stop()
