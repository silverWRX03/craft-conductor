"""The port for friends' downloads that the Docker files, the guides and the Help picture name is the one
Craft Conductor uses: they said 8798, so Docker published the wrong port and invites didn't download."""
import re
from pathlib import Path

from craft_conductor import share

ROOT = Path(__file__).resolve().parents[1]
NAMED = ["Dockerfile", "docker-compose.yml", "docs/docker.md", "docs/headless.md",
         "src/craft_conductor/webui/help-router.svg"]


def test_friends_downloads_port_is_the_same_everywhere():
    port = str(share.DEFAULT_PORT)
    for name in NAMED:
        text = (ROOT / name).read_text(encoding="utf-8")
        assert port in text, f"{name} doesn't name port {port}"
        assert not re.search(r"(?<!\d)87\d\d(?!\d)", text.replace(port, "").replace("8765", "")), \
            f"{name} names another port near {port}"
    app = (ROOT / "src/craft_conductor/webui/app.js").read_text(encoding="utf-8")
    assert f"hubInfo.share.port) || {port})" in app
