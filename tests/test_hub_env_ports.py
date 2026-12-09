"""The tests' hub never takes Craft Conductor's real ports (conftest.py's hub_env)."""
from craft_conductor.share import DEFAULT_PORT


def test_the_tests_hub_uses_ports_of_its_own(hub_env):
    """Its friends' downloads took 8766: tests failed while Craft Conductor ran on the same computer."""
    hub, _ = hub_env
    assert hub.share_settings()["port"] != DEFAULT_PORT
