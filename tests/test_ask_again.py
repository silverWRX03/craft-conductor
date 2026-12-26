"""The page asks again for what it needs before it's drawn (#678, #686): when the request gets lost, and beside it when it isn't
answered in a while. So a slow answer is waited for, and a request that never gets one doesn't hold the page up."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from webui_sources import WEBUI

LOST, NEVER = ["lost", 0], None
TWICE, ON_AND_ON = (2, 1000), (0, 3000)  # (the page's words, how one signs in; the first question)


def answer(seconds):
    return ["ok", seconds * 1000]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
@pytest.mark.parametrize("how, plan, asked, end", [
    (TWICE, [answer(1)], [0], [1, 1]),
    (TWICE, [LOST, answer(1)], [0, 1], [2, 2]),
    (TWICE, [LOST, LOST], [0, 1], [1, "lost"]),
    (TWICE, [answer(9)], [0, 7], [9, 1]),             # (each takes 9 seconds: the first one's)
    (TWICE, [answer(40)], [0, 7], [40, 1]),
    (TWICE, [NEVER, answer(1)], [0, 7], [8, 2]),
    (TWICE, [answer(12), LOST], [0, 7], [12, 1]),     # (it fails only when both have)
    (TWICE, [["lost", 9000], LOST], [0, 7], [9, "lost"]),
    (ON_AND_ON, [LOST, LOST, LOST, answer(1)], [0, 3, 6, 9], [10, 4]),
    (ON_AND_ON, [answer(9)], [0, 7], [9, 1]),
    (ON_AND_ON, [NEVER, answer(1)], [0, 7], [8, 2]),
    (ON_AND_ON, [NEVER, LOST, LOST, answer(1)], [0, 7, 10, 13], [14, 4]),
    (ON_AND_ON, [NEVER], [0, 7], None),               # (never more than two under way)
])
def test_whichever_answers_first(how, plan, asked, end):
    r = subprocess.run(["node", str(Path(__file__).with_name("ask_again.cjs")), str(WEBUI)], input=json.dumps([[*how, plan]]),
                       capture_output=True, text=True, encoding="utf-8", timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)[0]
    assert [x // 1000 for x in got["asked"]] == asked and got["most"] <= 2
    assert got["end"] == (end and [end[0] * 1000, end[1]])
