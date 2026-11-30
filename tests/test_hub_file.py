"""hub.json (the control panel's settings) is read and saved by several threads at once."""

import json
import os
import threading

import pytest

from craft_conductor import hub as hubmod, private


@pytest.mark.skipif(os.name != "nt", reason="Windows only: elsewhere a file can be replaced while it's open")
def test_hub_json_read_while_its_being_saved_on_windows(tmp_path):
    # On Windows, opening hub.json while another thread puts a new one in place said "Access is
    # denied": it was read as empty (Tailscale's door moved, test_tunnels), and a save at the same
    # moment failed. Both wait a moment now.
    path = tmp_path / hubmod.HUB_FILE
    settings = {"tunnels": {"tailscale": {"port": 23456}}, "padding": "x" * 4000}
    private.write_text(path, json.dumps(settings))
    stop, failed = threading.Event(), []

    def save():
        while not stop.is_set():
            try:
                private.write_text(path, json.dumps(settings))
            except OSError as e:
                failed.append(e)
    saver = threading.Thread(target=save)
    saver.start()
    try:
        empty = sum(1 for _ in range(3000) if hubmod.read_hub_file(tmp_path) != settings)
    finally:
        stop.set()
        saver.join()
    assert empty == 0 and failed == []


def test_a_hub_json_that_cant_be_opened_isnt_saved_over(hub_env, monkeypatch):
    hub, _ = hub_env
    hub._update_hub_file(lambda data: data.update(remembered="yes"))
    before = (hub.state_dir / hubmod.HUB_FILE).read_text(encoding="utf-8")

    def busy(path):
        raise PermissionError(13, "Access is denied")
    monkeypatch.setattr(private, "read_text", busy)
    assert hubmod.read_hub_file(hub.state_dir) == {}  # (reading only: as if there were no settings)
    with pytest.raises(OSError):
        hub._update_hub_file(lambda data: data.update(another="setting"))
    assert (hub.state_dir / hubmod.HUB_FILE).read_text(encoding="utf-8") == before
