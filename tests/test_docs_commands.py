"""Commands and links the guides give work as written: updating the Docker container doesn't kill running
servers, the control panel's service is called by its name, and links to the repository's files exist."""
import re
from pathlib import Path

from craft_conductor import service

ROOT = Path(__file__).resolve().parents[1]
GUIDES = [*ROOT.glob("docs/*.md"), *ROOT.glob("wiki/*.md"), ROOT / "README.md", ROOT / "src/craft_conductor/webui/manual.md"]


def test_updating_the_container_stops_it_gently():
    text = (ROOT / "docs/docker.md").read_text(encoding="utf-8")
    assert "docker rm -f" not in text  # (kills the servers without saving their worlds)
    assert "docker stop -t 120 craft-conductor" in text


def test_the_panel_service_is_called_by_its_name():
    unit = service.PANEL_UNIT.removesuffix(".service")
    text = (ROOT / "docs/headless.md").read_text(encoding="utf-8")
    named = re.findall(r"(?:systemctl --user \w+|journalctl --user -u) ([\w.-]+)", text)
    assert named and all(n.removesuffix(".service") == unit for n in named), named


def test_links_to_the_repositorys_files_exist():
    for guide in GUIDES:
        for path in re.findall(r"github\.com/silverWRX03/craft-conductor/blob/main/([^)\s#]+)", guide.read_text(encoding="utf-8")):
            assert (ROOT / path).exists(), f"{guide.relative_to(ROOT)} links to {path}, which isn't there"
