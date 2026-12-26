"""A server's hours (roadmap 45): it starts when they begin, stops when they end (waiting for players
and making a backup first, if asked), and a start outside them is kept on as long as asked."""

import datetime as dt
from types import SimpleNamespace

import pytest

from craft_conductor import autostart, config as configmod, schedule
from craft_conductor.config import ConfigError, ScheduleConfig

from test_hub import login

MON = dt.datetime(2026, 9, 28, 17, 0)  # a Monday, 17:00
EVENINGS = ["mon 18:00-23:00", "fri 18:00-24:00", "sat 00:00-02:00"]


def test_windows_are_read_one_way_and_checked():
    assert schedule.parse_hours(["MON  18:00-23:30", "sun 0:00-24:00"]) == ["mon 18:00-23:30", "sun 00:00-24:00"]
    for bad in (["mon 18:15-19:00"], ["mon 19:00-18:00"], ["mon 18:00-24:30"], ["someday 1:00-2:00"], "mon 18:00-19:00"):
        with pytest.raises(schedule.HoursError):
            schedule.parse_hours(bad)


def test_on_and_the_next_change_across_midnight():
    assert not schedule.hours_on_at(EVENINGS, MON)
    assert schedule.next_change(EVENINGS, MON) == (MON.replace(hour=18), True)
    assert schedule.hours_on_at(EVENINGS, MON.replace(hour=22, minute=59))
    friday = MON + dt.timedelta(days=4, hours=6, minutes=59)  # Friday 23:59: on into Saturday
    assert schedule.next_change(EVENINGS, friday) == (MON + dt.timedelta(days=5, hours=-15), False)  # Sat 02:00
    assert schedule.next_change([], MON) is None
    assert schedule.next_change([f"{d} 00:00-24:00" for d in schedule.DAY_KEYS], MON) is None  # (on all week)


def test_the_settings_file_keeps_the_hours(tmp_path):
    from craft_conductor.config import _schedule
    sch = _schedule({"hours_on": True, "hours": ["tue 9:00-10:30"], "wait_minutes": 45, "backup_before_stop": False})
    assert (sch.hours_on, sch.hours, sch.wait_minutes, sch.wait_for_players, sch.backup_before_stop) == \
        (True, ["tue 09:00-10:30"], 45, True, False)
    for bad in ({"hours": ["tue 9:10-10:00"]}, {"wait_minutes": 999}, {"wait_minutes": "soon"}):
        with pytest.raises(ConfigError):
            _schedule(bad)


def _daemon(tmp_path, monkeypatch, **hours):
    """A daemon (its loop not running) with these hours, a stand-in server and a clock: the jobs it
    would start are listed in ``jobs``."""
    from craft_conductor.daemon import Daemon
    clock = [MON]
    monkeypatch.setattr(schedule.dt, "datetime", type("FakeNow", (dt.datetime,), {"now": classmethod(lambda cls: clock[0])}))
    sch = ScheduleConfig(hours_on=True, hours=list(EVENINGS), **hours)
    m = SimpleNamespace(config=SimpleNamespace(state_dir=tmp_path, root=tmp_path, schedule=sch))
    d = Daemon(m, autostart=False)
    d.proc = SimpleNamespace(running=False, stopping=False)
    jobs = []
    monkeypatch.setattr(d, "submit", lambda name, fn, *a: jobs.append(name) or True)
    return d, clock, jobs


def look(d, clock, when, idle=True):
    clock[0] = when
    d._run_schedules(idle)


def test_the_hours_start_and_stop_the_server(tmp_path, monkeypatch):
    d, clock, jobs = _daemon(tmp_path, monkeypatch)
    look(d, clock, MON)
    look(d, clock, MON.replace(hour=18))
    assert jobs == ["scheduled start"]
    d.proc.running = True
    look(d, clock, MON.replace(hour=20))
    assert jobs == ["scheduled start"]  # (once)
    look(d, clock, MON.replace(hour=23))
    assert jobs == ["scheduled start", "scheduled stop"]
    look(d, clock, MON.replace(hour=23, minute=1))
    assert jobs == ["scheduled start", "scheduled stop"]


def test_craft_conductor_opened_during_the_hours_starts_it_and_a_busy_job_only_delays_it(tmp_path, monkeypatch):
    d, clock, jobs = _daemon(tmp_path, monkeypatch)
    look(d, clock, MON.replace(hour=19), idle=False)  # (opened at 19:00 while an update check runs)
    assert jobs == []
    look(d, clock, MON.replace(hour=19, minute=2))
    assert jobs == ["scheduled start"]


def test_stopped_by_hand_during_the_hours_it_stays_stopped(tmp_path, monkeypatch):
    d, clock, jobs = _daemon(tmp_path, monkeypatch)
    look(d, clock, MON.replace(hour=18))
    assert jobs == ["scheduled start"]
    look(d, clock, MON.replace(hour=19))  # (still stopped: someone pressed Stop)
    assert jobs == ["scheduled start"]


def test_players_online_are_waited_for_up_to_the_minutes_asked(tmp_path, monkeypatch):
    d, clock, jobs = _daemon(tmp_path, monkeypatch, wait_minutes=30)
    d.proc.running = True
    look(d, clock, MON.replace(hour=22))
    d.players = {"Steve"}
    look(d, clock, MON.replace(hour=23))
    look(d, clock, MON.replace(hour=23, minute=20))
    assert jobs == []  # (waiting)
    d.players = set()
    look(d, clock, MON.replace(hour=23, minute=21))
    assert jobs == ["scheduled stop"]  # (they left)
    # Not waited for: stopped at once; and waited for, but only so long.
    d2, clock2, jobs2 = _daemon(tmp_path, monkeypatch, wait_for_players=False)
    d2.proc.running, d2.players = True, {"Alex"}
    look(d2, clock2, MON.replace(hour=22))
    look(d2, clock2, MON.replace(hour=23))
    assert jobs2 == ["scheduled stop"]
    d3, clock3, jobs3 = _daemon(tmp_path, monkeypatch, wait_minutes=30)
    d3.proc.running, d3.players = True, {"Alex"}
    look(d3, clock3, MON.replace(hour=22))
    look(d3, clock3, MON.replace(hour=23))
    look(d3, clock3, MON.replace(hour=23, minute=30))
    assert jobs3 == ["scheduled stop"]


def test_a_start_outside_the_hours_is_kept_on_as_asked(tmp_path, monkeypatch):
    d, clock, jobs = _daemon(tmp_path, monkeypatch)
    monkeypatch.setattr(d, "start_server", lambda: "started")
    monkeypatch.setattr("craft_conductor.daemon.time.time", lambda: clock[0].timestamp())
    look(d, clock, MON.replace(hour=10))
    d.start_kept_on("1h")
    d.proc.running = True
    look(d, clock, MON.replace(hour=10, minute=30))
    assert jobs == []
    look(d, clock, MON.replace(hour=11, minute=1))  # (the hour asked for is over)
    assert jobs == ["scheduled stop"]
    # Until I stop it: even past the end of the hours.
    d.start_kept_on("stop")
    look(d, clock, MON.replace(hour=12))
    look(d, clock, MON.replace(hour=18))
    look(d, clock, MON.replace(hour=23))
    assert jobs == ["scheduled stop"] and d.keep_on == "stop"  # (not stopped at the end of the hours either)
    d.keep_on = None  # (Stop pressed: stop_server clears it)
    look(d, clock, MON.replace(hour=23, minute=30))
    assert jobs == ["scheduled stop"]


def test_the_stop_makes_a_backup_and_counts_down_first(tmp_path, monkeypatch):
    d, clock, jobs = _daemon(tmp_path, monkeypatch)
    did = []
    d.proc = SimpleNamespace(running=True, stopping=False)
    d.players = {"Steve"}
    monkeypatch.setattr(d, "backup_now", lambda label: did.append(("backup", label)))
    d.m.countdown = lambda proc, reason, stopping=False: did.append(("countdown", stopping))
    monkeypatch.setattr(d, "stop_server", lambda: did.append(("stop",)) or "stopped")
    d._stop_for_hours()
    assert did == [("backup", "before-scheduled-stop"), ("countdown", True), ("stop",)]


def test_the_page_saves_the_hours_and_start_asks_how_long(hub_env, monkeypatch):
    hub, c = hub_env
    login(c)
    # (the hours saved here may be now, Monday evening: the daemon would start the server by itself, and
    # the Start below would find it busy)
    monkeypatch.setattr(hub.get("alpha"), "_run_hours", lambda *a, **k: None)
    body = {"hours_on": True, "hours": ["mon 18:00-23:00", "sat 10:00-24:00"], "hours_wait_for_players": True,
            "hours_wait_minutes": 15, "hours_backup_first": False}
    assert c.post("/api/servers/alpha/settings", body)[0] == 200
    s = c.get("/api/servers/alpha/settings")[1]
    assert (s["hours_on"], s["hours"], s["hours_wait_minutes"], s["hours_backup_first"]) == \
        (True, ["mon 18:00-23:00", "sat 10:00-24:00"], 15, False)
    assert s["hours_now"]["active"] is True and s["hours_now"]["next"]
    assert c.get("/api/servers/alpha/status")[1]["hours"]["active"] is True
    assert c.post("/api/servers/alpha/settings", {"hours": ["mon 18:10-19:00"]})[0] == 400
    cfg = configmod.load(hub.get("alpha").m.config.root)
    assert cfg.schedule.hours == ["mon 18:00-23:00", "sat 10:00-24:00"]
    d = hub.get("alpha")
    asked = []
    monkeypatch.setattr(d, "start_kept_on", lambda keep: asked.append(keep) or "started")
    assert c.post("/api/servers/alpha/server/start", {"keep": "2h"})[0] == 200
    assert c.post("/api/servers/alpha/server/start", {})[0] in (200, 409)
    from test_web import wait_for
    wait_for(lambda: len(asked) >= 1)
    assert asked[0] == "2h"


@pytest.mark.parametrize("why, starts", [("an update tries it", True), ("Stop was pressed", False), ("stop was typed", False),
                                         ("a start is under way", False)])
def test_the_hours_begin_while_a_job_has_it_running(tmp_path, monkeypatch, why, starts):
    """An update that tries a server that's off stops it again after: it's started then, as its hours have begun (#697)."""
    d, clock, jobs = _daemon(tmp_path, monkeypatch)
    look(d, clock, MON)
    d.proc = SimpleNamespace(running=True, stopping=False, typed_stop=SimpleNamespace(by="" if "typed" in why else None))
    if "pressed" in why:
        d._stay_off()
    d.want_running = "start" in why
    look(d, clock, MON.replace(hour=18), idle=False)
    d.proc.stopping = True  # (its world is being saved)
    look(d, clock, MON.replace(hour=18, second=2), idle=False)
    d.proc.running = False
    look(d, clock, MON.replace(hour=18, second=4))
    look(d, clock, MON.replace(hour=18, second=6))
    assert jobs[:1] == (["scheduled start"] if starts else [])


class FakeRegistry:
    """winreg's calls autostart uses, on a dict."""
    HKEY_CURRENT_USER, REG_SZ = "HKCU", 1

    def __init__(self):
        self.values = {}

    class _Key:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def OpenKey(self, root, path):
        return self._Key()

    CreateKey = OpenKey

    def QueryValueEx(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        return self.values[name], 1

    def SetValueEx(self, key, name, _, kind, value):
        self.values[name] = value

    def DeleteValue(self, key, name):
        del self.values[name]


def test_start_with_windows_is_this_accounts_run_entry(hub_env, monkeypatch):
    hub, c = hub_env
    login(c)
    reg = FakeRegistry()
    monkeypatch.setattr(autostart, "_winreg", lambda: reg)
    monkeypatch.setattr(autostart, "supported", lambda: False)
    assert c.get("/api/hub/autostart")[1] == {"supported": False, "on": False}
    assert c.post("/api/hub/autostart", {"on": True})[0] == 400  # (not offered: not the Windows download)
    monkeypatch.setattr(autostart, "supported", lambda: True)
    assert c.post("/api/hub/autostart", {"on": True})[1] == {"supported": True, "on": True}
    assert reg.values == {"Craft Conductor": autostart.command()} and autostart.command().endswith(" start --no-browser")
    assert c.post("/api/hub/autostart", {"on": False})[1]["on"] is False and reg.values == {}
