"""Small ones from the check for weak spots before 0.31.4: join requests asked again, and a Java without a version."""

import pytest

from test_hub import login


def test_asking_again_sends_no_second_message(hub_env, monkeypatch):
    hub, _ = hub_env
    said = []
    monkeypatch.setattr(hub.get("alpha").m.notifier, "send", lambda text, *a, **k: said.append(text))
    for i, name in enumerate(["Alex", "Alex", "ALEX", "Steve", "Alex"]):
        assert hub.add_join_request("alpha", name, f"192.0.2.{i}") == "asked"
    assert [x.split(" ")[0] for x in said] == ["Alex", "Steve"]
    assert [r["name"].lower() for r in hub.join_requests["alpha"]] == ["steve", "alex"]
    hub.answer_join_request("alpha", "Alex")  # (answered: asking again is a new request)
    assert hub.add_join_request("alpha", "Alex", "192.0.2.9") == "asked" and len(said) == 3


@pytest.mark.parametrize("body", [{}, {"major": None}, {"major": "new"}, {"major": True}, {"major": [21]}, {"major": 7},
                                  {"major": "²1"}, {"major": 21.5}])
def test_installing_java_without_a_version_is_refused(hub_env, body):
    _, c = hub_env
    login(c)
    status, answer, _ = c.post("/api/servers/alpha/java/install", body)
    assert (status, answer["error"]) == (400, "invalid Java version")
