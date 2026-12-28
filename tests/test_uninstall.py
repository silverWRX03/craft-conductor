"""The uninstall inventory, plan and safety rules (roadmap 38).

Everything here runs in a temporary home with a fake runner that only records what it was asked
to do: nothing on this computer (registry, firewall, services, the real Craft Conductor) is touched.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from craft_conductor import uninstall
from craft_conductor.uninstall import Choices


TOML = '[server]\nloader = "vanilla"\nminecraft = "1.21.1"\n'


class FakeRunner:
    """Records every call; deletes nothing. ``fail``: paths whose deletion raises."""

    def __init__(self, fail=()):
        self.calls: list[tuple] = []
        self.fail = {Path(p) for p in fail}

    def run(self, argv, *, elevated=False, detached=False):
        self.calls.append(("run", list(argv), elevated, detached))
        return 0

    def delete_tree(self, path):
        self.calls.append(("delete_tree", Path(path)))
        if Path(path) in self.fail:
            raise PermissionError(13, "The file is in use", str(path))

    def delete_file(self, path):
        self.calls.append(("delete_file", Path(path)))
        if Path(path) in self.fail:
            raise PermissionError(13, "The file is in use", str(path))

    def registry_delete(self, key):
        self.calls.append(("registry_delete", key))

    def deleted(self) -> list[Path]:
        return [c[1] for c in self.calls if c[0] in ("delete_tree", "delete_file")]


def _server(root: Path, extra: str = "") -> Path:
    (root / "server" / "world").mkdir(parents=True)
    (root / "server" / "world" / "level.dat").write_bytes(b"level")
    (root / "craft-conductor.toml").write_text(TOML + extra, encoding="utf-8")
    return root


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A person's home folder with a Craft Conductor home in it: state, two servers (one with
    backups in its own folder), exports."""
    user = tmp_path / "user"
    home = user / "craft-conductor"
    state = home / ".craft-conductor"
    (state / "java" / "21").mkdir(parents=True)
    (state / "tools").mkdir()
    (state / "tools" / "cloudflared.exe").write_bytes(b"cf")
    (state / "hub.json").write_text("{}", encoding="utf-8")
    (state / "backup.key").write_bytes(b"k" * 32)
    alpha = _server(home / "servers" / "alpha")
    (alpha / "backups").mkdir()
    (alpha / "backups" / "alpha-1.tar.gz").write_bytes(b"backup")
    beta = _server(home / "servers" / "beta")
    (home / "exports").mkdir()
    (home / "exports" / "alpha.craft-conductor.zip").write_bytes(b"zip")
    env = {"HOME": str(user), "USERPROFILE": str(user)}
    # (the program part: a pip install, unless a test says otherwise)
    monkeypatch.setattr(uninstall, "_frozen", lambda: False)
    monkeypatch.setattr(uninstall, "_prefix", lambda: str(tmp_path / "venv"))
    return {"user": user, "home": home, "state": state, "alpha": alpha, "beta": beta, "env": env}


def _parts(world, **choices) -> dict[str, uninstall.Part]:
    plan = uninstall.plan(world["home"], Choices(**choices), env=world["env"])
    return {p.key: p for p in plan}


# ------------------------------------------------------------------ the plan
def test_nothing_ticked_removes_the_state_and_keeps_servers_backups_and_exports(world):
    parts = _parts(world)
    assert not parts["state"].kept and parts["state"].present
    assert parts["state"].paths == [world["state"]]
    assert not parts["lockbox"].kept  # (off means the key is deleted)
    for key in ("servers", "backups", "exports"):
        assert parts[key].present and parts[key].kept, key
    assert "Java" in parts["state"].action and "cloudflared" in parts["state"].action


def test_the_plan_is_in_the_fixed_order(world):
    keys = [p.key for p in uninstall.plan(world["home"], Choices(), env=world["env"])]
    once = list(dict.fromkeys(keys))  # (a builder may give several parts: the tunnels do)
    assert once == [k for k in uninstall.ORDER if k in keys]
    assert keys == sorted(keys, key=once.index)  # (each key's parts together)
    assert keys.index("exports") < keys.index("backups") < keys.index("servers") < keys.index("state") < keys.index("program")


@pytest.mark.parametrize("ticked", ["servers", "backups", "exports"])
def test_ticking_one_flips_only_it(world, ticked):
    parts = _parts(world, **{ticked: True})
    for key in ("servers", "backups", "exports"):
        assert parts[key].kept is (key != ticked), key
    assert not parts["state"].kept


def test_kept_backups_inside_a_server_survive_deleting_the_servers(world):
    parts = _parts(world, servers=True)
    paths = parts["servers"].paths
    alpha = world["alpha"]
    assert alpha / "backups" not in paths
    assert not any(p in (alpha, alpha.parent) for p in paths)  # (not the folders that hold the backups)
    assert alpha / "server" in paths and alpha / "craft-conductor.toml" in paths
    assert world["beta"] in paths


def test_servers_and_backups_both_ticked_delete_the_whole_servers_folder(world):
    parts = _parts(world, servers=True, backups=True)
    assert parts["servers"].paths == [world["home"] / "servers"]
    assert parts["backups"].paths == [world["alpha"] / "backups"]


def test_a_servers_folder_with_something_else_in_it_is_not_deleted_whole(world):
    (world["home"] / "servers" / "notes.txt").write_text("mine", encoding="utf-8")
    parts = _parts(world, servers=True, backups=True)
    assert sorted(parts["servers"].paths) == sorted([world["alpha"], world["beta"]])


def test_places_from_hub_json_and_a_backup_copy_folder(world, tmp_path):
    elsewhere = tmp_path / "games" / "servers"
    gamma = _server(elsewhere / "gamma")
    extra = _server(tmp_path / "loose" / "delta")
    chosen_backups = tmp_path / "backups-folder"
    (chosen_backups / "gamma").mkdir(parents=True)
    usb = tmp_path / "usb"
    (usb / "gamma").mkdir(parents=True)
    from craft_conductor import backup
    (usb / "gamma" / backup.COPY_OWNER).write_text(backup.copy_owner(gamma), encoding="utf-8")
    (usb / "someone-else").mkdir()
    (usb / "someone-else" / backup.COPY_OWNER).write_text("0" * 32, encoding="utf-8")
    (gamma / "craft-conductor.toml").write_text(
        TOML + f'[backups]\ndir = {json.dumps(str(chosen_backups / "gamma"))}\ncopy_to = {json.dumps(str(usb))}\n',
        encoding="utf-8")
    exports = tmp_path / "exports-folder"
    exports.mkdir()
    (exports / "gamma.craft-conductor.zip").write_bytes(b"zip")
    (world["state"] / "hub.json").write_text(json.dumps({
        "locations": {"servers": str(elsewhere), "backups": str(chosen_backups), "exports": str(exports), "chosen": True},
        "extra": [str(extra)]}), encoding="utf-8")
    parts = _parts(world, servers=True, backups=True, exports=True)
    # (a server added from elsewhere: only its own files, never its folder whole)
    assert sorted(parts["servers"].paths) == sorted([elsewhere, extra / "server", extra / "craft-conductor.toml"])
    assert parts["servers"].emptied == [extra]
    assert sorted(parts["backups"].paths) == sorted([chosen_backups, usb / "gamma"])  # (not the USB folder, nor another's copies)
    assert parts["exports"].paths == [exports]
    assert world["alpha"] not in parts["servers"].paths  # (the old default folder isn't the servers folder any more)


def test_keeping_the_lockbox_key_keeps_it_out_of_the_state(world):
    parts = _parts(world, keep_lockbox_key=True)
    assert parts["lockbox"].kept
    state_paths = parts["state"].paths
    assert world["state"] not in state_paths and world["state"] / "backup.key" not in state_paths
    assert world["state"] / "hub.json" in state_paths and world["state"] / "java" in state_paths


def test_a_home_with_nothing_in_it_plans_nothing_present(tmp_path, monkeypatch):
    monkeypatch.setattr(uninstall, "_frozen", lambda: False)
    parts = {p.key: p for p in uninstall.plan(tmp_path / "nothing", Choices(), env={"HOME": str(tmp_path)})}
    for key in ("servers", "backups", "exports", "lockbox", "state"):
        assert not parts[key].present, key


# ------------------------------------------------------------------ safety
def test_safe_to_delete_refuses_the_home_folder_and_what_holds_it(world):
    user = world["user"]
    assert not uninstall.safe_to_delete(user, user, [user])
    assert not uninstall.safe_to_delete(user.parent, user, [user.parent])


def test_safe_to_delete_refuses_drive_roots(world):
    root = Path(world["user"].anchor)
    assert not uninstall.safe_to_delete(root, world["user"], [root])
    assert not uninstall.safe_to_delete(Path("/"), world["user"], [Path("/")])


def test_safe_to_delete_refuses_system_folders(world):
    system = Path(os.environ.get("SystemRoot", r"C:\Windows")) if os.name == "nt" else Path("/usr")
    if not system.is_dir():
        pytest.skip("no system folder here")
    assert not uninstall.safe_to_delete(system, world["user"], [system])


def test_safe_to_delete_refuses_what_is_outside_the_known_places(world, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    assert not uninstall.safe_to_delete(other, world["user"], [world["home"] / "servers"])
    assert uninstall.safe_to_delete(world["alpha"], world["user"], [world["home"] / "servers"])
    assert not uninstall.safe_to_delete(Path("relative/path"), world["user"], [Path("relative")])


def test_safe_to_delete_refuses_a_link(world, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    link = world["home"] / "servers" / "linked"
    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this computer doesn't let the tests make links")
    assert not uninstall.safe_to_delete(link, world["user"], [world["home"] / "servers"])


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions")
def test_safe_to_delete_refuses_a_junction(world, tmp_path):
    import _winapi
    target = tmp_path / "target"
    target.mkdir()
    junction = world["home"] / "servers" / "junction"
    _winapi.CreateJunction(str(target), str(junction))
    assert not uninstall.safe_to_delete(junction, world["user"], [world["home"] / "servers"])


# ------------------------------------------------------------------ doing it
def test_run_deletes_only_the_planned_paths(world):
    runner = FakeRunner()
    parts = uninstall.plan(world["home"], Choices(), env=world["env"])
    report = uninstall.run(parts, runner=runner)
    assert runner.deleted() == [world["state"] / "backup.key", world["state"]]
    assert ("delete_file", world["state"] / "backup.key") in runner.calls
    assert ("delete_tree", world["state"]) in runner.calls
    assert not report.failed
    assert any("backup.key" in line for line in report.removed)
    assert any("Servers" in line for line in report.kept)


def test_kept_parts_never_reach_the_runner(world):
    runner = FakeRunner()
    parts = uninstall.plan(world["home"], Choices(keep_lockbox_key=True), env=world["env"])
    uninstall.run(parts, runner=runner)
    for path in runner.deleted():
        assert not str(path).startswith(str(world["home"] / "servers")), path
        assert path != world["state"] / "backup.key" and path != world["home"] / "exports"


def test_a_failing_part_doesnt_stop_the_rest(world):
    runner = FakeRunner(fail=[world["home"] / "exports"])
    parts = uninstall.plan(world["home"], Choices(exports=True, servers=True, backups=True), env=world["env"])
    report = uninstall.run(parts, runner=runner)
    assert world["home"] / "exports" in runner.deleted()
    assert world["state"] in runner.deleted() and world["home"] / "servers" in runner.deleted()
    assert len(report.failed) == 1 and "exports" in report.failed[0] and "in use" in report.failed[0]


def test_run_checks_every_path_again_right_before_deleting(world, tmp_path):
    parts = {p.key: p for p in uninstall.plan(world["home"], Choices(), env=world["env"])}
    parts["state"].paths.append(tmp_path / "not-ours")  # (as if something changed the plan)
    (tmp_path / "not-ours").mkdir()
    runner = FakeRunner()
    report = uninstall.run(list(parts.values()), runner=runner)
    assert tmp_path / "not-ours" not in runner.deleted()
    assert any("not-ours" in line for line in report.failed)


def test_run_stops_the_servers_first(world):
    runner = FakeRunner()
    seen = []
    parts = uninstall.plan(world["home"], Choices(), env=world["env"])
    uninstall.run(parts, runner=runner, stop_servers=lambda: seen.append(len(runner.calls)))
    assert seen == [0]


def test_a_failure_stopping_the_servers_is_reported_and_the_rest_goes_on(world):
    runner = FakeRunner()

    def stop():
        raise RuntimeError("alpha didn't stop")
    report = uninstall.run(uninstall.plan(world["home"], Choices(), env=world["env"]), runner=runner, stop_servers=stop)
    assert any("alpha didn't stop" in line for line in report.failed)
    assert world["state"] / "hub.json" in runner.deleted()


def test_progress_is_told_about_each_part(world):
    seen = []
    uninstall.run(uninstall.plan(world["home"], Choices(), env=world["env"]), runner=FakeRunner(),
                  progress=lambda key, label, status: seen.append((key, status)))
    assert ("state", "done") in seen and ("servers", "kept") in seen


def test_the_report_as_text(world):
    report = uninstall.Report(removed=["Settings and state: deleted X"], failed=["Exports: Y (in use)"],
                              manual=["Run: pipx uninstall craft-conductor"], kept=["Servers and worlds: kept"])
    text = report.as_text()
    for line in ("deleted X", "Y (in use)", "pipx uninstall", "Servers and worlds: kept"):
        assert line in text
    assert text.index("deleted X") < text.index("Y (in use)") < text.index("pipx uninstall")


# ------------------------------------------------------------------ the program itself
def test_the_windows_program_is_deleted_after_it_exits(world, tmp_path, monkeypatch):
    exe = tmp_path / "Downloads" / "craft-conductor-windows-x64.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(uninstall, "_frozen", lambda: True)
    monkeypatch.setattr(uninstall, "_system", lambda: "windows")
    monkeypatch.setattr(uninstall, "_executable", lambda: str(exe))
    env = {**world["env"], "SystemRoot": r"C:\Windows"}
    parts = {p.key: p for p in uninstall.plan(world["home"], Choices(), env=env)}
    program = parts["program"]
    assert program.present and not program.kept and program.paths == [exe] and program.manual is None
    runner = FakeRunner()
    report = uninstall.run([program], runner=runner)
    assert not report.failed
    [call] = runner.calls
    kind, argv, elevated, detached = call
    assert kind == "run" and detached and not elevated
    assert argv[0].lower() == r"c:\windows\system32\cmd.exe"
    script = argv[-1]
    assert f'del /f /q "{exe}"' in script
    # (final review, Important 4) It tries again until the file is gone, whichever process holds it (a
    # one-file build's is the bootloader, not this one), for about ten minutes (the hub's exit may take
    # minutes), and stops as soon as it's gone; no tasklist or find to flash windows.
    assert f'if exist "{exe}"' in script and "(1,1,300)" in script and "PING.EXE -n 3 " in script
    assert "tasklist" not in script.lower() and str(os.getpid()) not in script
    # ...and the report always says what to do if it's still there
    assert any(str(exe) in line and "still there" in line for line in report.manual)
    assert not any("a few seconds" in line for line in report.removed)


@pytest.mark.skipif(os.name != "nt", reason="Windows' process flags")
def test_the_windows_delete_later_command_starts_without_a_window(monkeypatch):
    import subprocess
    started = []

    class Popen:
        def __init__(self, command, **kw):
            started.append((command, kw))
    monkeypatch.setattr(subprocess, "Popen", Popen)  # (no real process)
    assert uninstall.SystemRunner().run([r"C:\Windows\System32\cmd.exe", "/d", "/s", "/c", '"echo"'], detached=True) == 0
    [(command, kw)] = started
    flags = kw["creationflags"]
    assert flags & subprocess.CREATE_NO_WINDOW and flags & subprocess.CREATE_NEW_PROCESS_GROUP
    assert not flags & subprocess.DETACHED_PROCESS  # (a console-less cmd gives every command it runs a new window)


def test_a_windows_program_path_cmd_would_change_is_left_for_the_person(world, tmp_path, monkeypatch):
    exe = tmp_path / "100%done" / "craft-conductor.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(uninstall, "_frozen", lambda: True)
    monkeypatch.setattr(uninstall, "_system", lambda: "windows")
    monkeypatch.setattr(uninstall, "_executable", lambda: str(exe))
    program = {p.key: p for p in uninstall.plan(world["home"], Choices(), env=world["env"])}["program"]
    runner = FakeRunner()
    report = uninstall.run([program], runner=runner)
    assert runner.calls == []
    assert any(str(exe) in line for line in report.manual)


@pytest.mark.parametrize("system", ["linux", "darwin"])
def test_the_linux_and_mac_program_is_deleted_directly(world, tmp_path, monkeypatch, system):
    exe = tmp_path / "bin" / "craft-conductor"
    exe.parent.mkdir()
    exe.write_bytes(b"\x7fELF")
    monkeypatch.setattr(uninstall, "_frozen", lambda: True)
    monkeypatch.setattr(uninstall, "_system", lambda: system)
    monkeypatch.setattr(uninstall, "_executable", lambda: str(exe))
    program = {p.key: p for p in uninstall.plan(world["home"], Choices(), env=world["env"])}["program"]
    runner = FakeRunner()
    uninstall.run([program], runner=runner)
    assert runner.calls == [("delete_file", exe)]


@pytest.mark.parametrize("prefix, command", [
    ("{tmp}/.local/share/pipx/venvs/craft-conductor", "pipx uninstall craft-conductor"),
    ("{tmp}/venv", "pip uninstall craft-conductor"),
])
def test_pip_and_pipx_installs_are_listed_for_the_person(world, tmp_path, monkeypatch, prefix, command):
    monkeypatch.setattr(uninstall, "_prefix", lambda: prefix.format(tmp=tmp_path))
    program = {p.key: p for p in uninstall.plan(world["home"], Choices(), env=world["env"])}["program"]
    assert program.paths == [] and command in program.manual
    runner = FakeRunner()
    report = uninstall.run([program], runner=runner)
    assert runner.calls == [] and any(command in line for line in report.manual)


def test_docker_is_listed_for_the_person(world):
    env = {**world["env"], "CRAFT_CONDUCTOR_CONTAINER": "1"}
    program = {p.key: p for p in uninstall.plan(world["home"], Choices(), env=env)}["program"]
    assert program.paths == [] and "docker rm" in program.manual and "docker rmi" in program.manual


# ------------------------------------------------------------------ fix round 1 (review findings, rulings R10, R12, R13)
def _link(link: Path, target: Path, kind: str) -> None:
    """A junction (Windows) or a symlink, as ``kind`` says; skips when this computer can't make one."""
    target.mkdir(parents=True, exist_ok=True)
    try:
        if kind == "junction":
            if os.name != "nt":
                pytest.skip("Windows junctions")
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else:
            link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this computer doesn't let the tests make links")


def _any_link_kind() -> str:
    return "junction" if os.name == "nt" else "symlink"


def _hub(world, **places) -> None:
    (world["state"] / "hub.json").write_text(json.dumps({"locations": {k: str(v) for k, v in places.items()}}),
                                             encoding="utf-8")


def _held(runner: FakeRunner, path: Path) -> bool:
    """The runner was told to delete ``path``, something inside it, or something holding it."""
    p = os.path.normcase(str(path))
    for d in runner.deleted():
        d = os.path.normcase(str(d))
        if d == p or d.startswith(p + os.sep) or p.startswith(d.rstrip(os.sep) + os.sep):
            return True
    return False


def test_a_chosen_exports_folder_keeps_the_persons_own_files(world):
    documents = world["user"] / "Documents"
    (documents / "alpha").mkdir(parents=True)
    (documents / "alpha" / "alpha-1.craft-conductor.zip").write_bytes(b"zip")
    (documents / "beta.craft-conductor.zip").write_bytes(b"zip")
    (documents / "taxes.pdf").write_bytes(b"%PDF")
    _hub(world, exports=documents)
    parts = _parts(world, exports=True)
    assert sorted(parts["exports"].paths) == sorted([documents / "alpha", documents / "beta.craft-conductor.zip"])
    runner = FakeRunner()
    uninstall.run(list(parts.values()), runner=runner)
    assert documents not in runner.deleted() and documents / "taxes.pdf" not in runner.deleted()
    assert documents / "alpha" in runner.deleted()


def test_a_folder_of_the_persons_own_with_an_export_in_it_keeps_their_files(world):
    """An export put in a folder of one's own, in a chosen exports folder: only the export goes, not the folder."""
    documents = world["user"] / "Documents"
    mine = documents / "Minecraft things"
    mine.mkdir(parents=True)
    (mine / "notes.txt").write_text("mine", encoding="utf-8")
    (mine / "alpha 2026-12-01 1200.craft-conductor.zip").write_bytes(b"zip")
    _hub(world, exports=documents)
    parts = _parts(world, exports=True)
    assert parts["exports"].paths == [mine / "alpha 2026-12-01 1200.craft-conductor.zip"]
    runner = FakeRunner()
    uninstall.run(list(parts.values()), runner=runner)
    assert not _held(runner, mine / "notes.txt")
    assert mine / "alpha 2026-12-01 1200.craft-conductor.zip" in runner.deleted()


def test_an_empty_chosen_exports_folder_isnt_deleted(world):
    documents = world["user"] / "Documents"
    documents.mkdir()
    _hub(world, exports=documents)
    assert documents not in _parts(world, exports=True)["exports"].paths


@pytest.mark.parametrize("kind", ["junction", "symlink"])
def test_nothing_is_deleted_through_a_linked_backups_place(world, tmp_path, kind):
    link = tmp_path / "backups-link"
    _link(link, tmp_path / "real-backups", kind)
    (tmp_path / "real-backups" / "alpha").mkdir()
    (tmp_path / "real-backups" / "alpha" / "alpha-1.tar.gz").write_bytes(b"backup")
    (world["alpha"] / "craft-conductor.toml").write_text(
        TOML + f'[backups]\ndir = {json.dumps(str(link / "alpha"))}\n', encoding="utf-8")
    _hub(world, backups=link)
    part = _parts(world, backups=True)["backups"]
    assert not any(str(p).startswith(str(link)) for p in part.paths)
    assert part.manual and str(link) in part.manual
    runner = FakeRunner()
    report = uninstall.run([part], runner=runner)
    assert not _held(runner, link) and not _held(runner, tmp_path / "real-backups")
    assert any(str(link) in line for line in report.manual)


@pytest.mark.parametrize("kind", ["junction", "symlink"])
def test_the_run_check_refuses_a_path_reached_through_a_link(world, tmp_path, kind):
    link = world["home"] / "servers" / "linked"
    _link(link, tmp_path / "elsewhere", kind)
    (tmp_path / "elsewhere" / "world").mkdir()
    assert not uninstall.safe_to_delete(link / "world", world["user"], [world["home"] / "servers"])
    assert not uninstall.safe_to_delete(link / "world", world["user"], [link])


def test_nothing_is_deleted_through_a_linked_copy_folder(world, tmp_path):
    from craft_conductor import backup
    link = tmp_path / "usb-link"
    _link(link, tmp_path / "usb", _any_link_kind())
    (tmp_path / "usb" / "alpha").mkdir()
    (tmp_path / "usb" / "alpha" / backup.COPY_OWNER).write_text(backup.copy_owner(world["alpha"]), encoding="utf-8")
    (world["alpha"] / "craft-conductor.toml").write_text(
        TOML + f'[backups]\ncopy_to = {json.dumps(str(link))}\n', encoding="utf-8")
    part = _parts(world, backups=True)["backups"]
    runner = FakeRunner()
    uninstall.run([part], runner=runner)
    assert not _held(runner, link) and not _held(runner, tmp_path / "usb")
    assert part.manual and str(link) in part.manual


def _moved_behind_a_link(folder: Path, to: Path, kind: str) -> Path:
    """``folder`` is kept elsewhere, with a link where it was."""
    to.parent.mkdir(parents=True, exist_ok=True)
    folder.rename(to)
    _link(folder, to, kind)
    return to


@pytest.mark.parametrize("servers", [False, True])
@pytest.mark.parametrize("what", ["the servers folder", "one server's folder", "an added server's folder", "the folder above an added server's"])
@pytest.mark.parametrize("named", ["as usual", "by its real path"])
@pytest.mark.parametrize("kind", ["junction", "symlink"])
def test_backups_behind_a_linked_servers_folder_arent_deleted(world, tmp_path, kind, what, servers, named):
    """They were, and the report said nothing was deleted through the link (#643)."""
    folder = {"the servers folder": world["home"] / "servers", "one server's folder": world["alpha"]}.get(what, tmp_path / "mine" / "gamma")
    server = world["alpha"]
    if "added" in what:
        server = _server(folder)
        (server / "backups").mkdir()
        (server / "backups" / "gamma-1.tar.gz").write_bytes(b"backup")
        (world["state"] / "hub.json").write_text(json.dumps({"extra": [str(folder)]}), encoding="utf-8")
    if what == "the folder above an added server's":
        folder = folder.parent
    real = _moved_behind_a_link(folder, tmp_path / "other-drive" / "moved", kind)
    if named == "by its real path":
        (server / "craft-conductor.toml").write_text(TOML + f'[backups]\ndir = {json.dumps(str((server / "backups").resolve()))}\n', encoding="utf-8")
    (world["beta"] / "backups").mkdir()
    (world["beta"] / "backups" / "beta-1.tar.gz").write_bytes(b"backup")
    parts = _parts(world, backups=True, servers=servers)
    n = {"the servers folder": 0, "one server's folder": 1}.get(what, 2)
    assert uninstall.what_goes(world["home"], world["env"]) == ({0: [], 1: ["beta"], 2: ["alpha", "beta"]}[n], n)
    # (made a link after the list was shown: checked again right before deleting)
    for key, path in {"backups": server / "backups", "servers": server / "server"}.items():
        plain = dataclasses.replace(parts[key], paths=[path], kept=False)
        assert uninstall.run([plain], runner=(late := FakeRunner())).failed and not late.deleted()
    before = sorted(real.rglob("*"))
    report = uninstall.run([parts["backups"], parts["servers"]], runner=uninstall.SystemRunner())
    assert sorted(real.rglob("*")) == before and any(x.name.endswith("-1.tar.gz") for x in before) and not report.failed
    line = [x for x in report.manual if str(server / "backups") in x]
    assert len(line) == 1 and str(folder) in line[0] and "not what's behind a link" in parts["backups"].action
    if servers:  # (said before anything is pressed, once, and not counted as deleted)
        assert parts["servers"].manual.count(str(folder if what != "the folder above an added server's" else server)) == 1
        assert parts["servers"].manual in report.manual and "see what's left for you to do" in parts["servers"].action
        assert parts["servers"].action.startswith(f"deleted: {n} server{'' if n == 1 else 's'} and their worlds")
    # Another server's, that isn't behind it, go as before
    assert (world["beta"] / "backups" / "beta-1.tar.gz").exists() is (what == "the servers folder")


def test_a_backups_folder_the_person_chose_elsewhere_still_goes(world, tmp_path):
    """Behind a link above it, as before: only the places of Craft Conductor's own, and what's in them, may not be links."""
    _link(tmp_path / "usb", tmp_path / "drive", _any_link_kind())
    chosen = tmp_path / "usb" / "alpha"
    chosen.mkdir()
    (chosen / "alpha-1.tar.gz").write_bytes(b"backup")
    (world["alpha"] / "craft-conductor.toml").write_text(TOML + f'[backups]\ndir = {json.dumps(str(chosen))}\n', encoding="utf-8")
    part = _parts(world, backups=True)["backups"]
    assert part.paths == [chosen] and part.manual is None


@pytest.mark.parametrize("kind", ["junction", "symlink"])
def test_what_links_in_a_deleted_folder_lead_to_stays_and_is_listed(world, tmp_path, kind):
    """A world, the shared Java or a server's exports kept on another drive: only the link goes, and nobody said where
    the rest still is."""
    links = {"servers": world["alpha"] / "server" / "world", "state": world["state"] / "java", "exports": world["home"] / "exports" / "beta"}
    links["exports"].mkdir()
    (links["exports"] / "beta-1.craft-conductor.zip").write_bytes(b"zip")
    real = {key: _moved_behind_a_link(folder, tmp_path / "other-drive" / key, kind) for key, folder in links.items()}
    # (a link to something that goes with it isn't worth a word; one to nothing may lead to a drive that isn't plugged in)
    _link(world["alpha"] / "server" / "same-world", world["alpha"] / "server" / "logs", kind)
    _link(world["alpha"] / "server" / "usb", tmp_path / "usb" / "world", kind)
    (tmp_path / "usb").rename(tmp_path / "in-a-drawer")
    before = {key: sorted(p.name for p in folder.rglob("*")) for key, folder in real.items()}
    parts = _parts(world, servers=True, backups=True, exports=True)
    report = uninstall.run([parts[k] for k in ("exports", "backups", "servers", "state")], runner=uninstall.SystemRunner())
    assert not world["alpha"].exists() and not world["state"].exists() and not report.failed
    assert {key: sorted(p.name for p in folder.rglob("*")) for key, folder in real.items()} == before and all(before.values())
    for key in ("servers", "state"):
        assert [x for x in report.manual if str(real[key]) in x and str(links[key]) in x], key
    assert [x for x in report.manual if str(links["exports"]) in x]
    assert [x for x in report.manual if str(tmp_path / "usb" / "world") in x and str(world["alpha"] / "server" / "usb") in x]
    # (all of it said before anything is pressed too, each once)
    assert sorted(report.manual) == sorted(parts[k].manual for k in ("exports", "servers", "state"))
    assert " ".join(report.manual).count("is a link or junction, so nothing") == 1 and " ".join(report.manual).count(" leads to ") == 3


def test_a_link_that_cant_be_followed_hides_no_other(world, tmp_path, monkeypatch):
    """A drive that isn't plugged in can make Windows refuse to follow, or even read, a junction: the rest of the folder's
    links went without a word then (#643)."""
    server = world["alpha"] / "server"
    for name in ("a-dead", "b-read", "c-usual"):
        _link(server / name, tmp_path / "elsewhere" / name, _any_link_kind())

    def refusing(real, *names):
        def ask(path, **more):
            if os.path.basename(str(path)) in names:
                raise OSError(1167, "The device is not connected")
            return real(path, **more)
        return ask
    monkeypatch.setattr(uninstall.os.path, "realpath", refusing(os.path.realpath, "a-dead", "b-read"))
    monkeypatch.setattr(uninstall.os, "readlink", refusing(os.readlink, "a-dead"))
    assert [(link.name, target.name) for link, target in uninstall._leads_elsewhere(server)] == [("b-read", "b-read"), ("c-usual", "c-usual")]


@pytest.mark.parametrize("running", [False, True])
@pytest.mark.parametrize("backups", [False, True])
def test_a_link_into_a_folder_that_goes_too_isnt_said_to_be_left(world, backups, running):
    """Alpha's world is a link into Beta's folder: "nothing was deleted there", and it was gone with Beta (#643)."""
    alphas, shared, kept = world["alpha"] / "server" / "world", world["beta"] / "server" / "shared", world["beta"] / "backups"
    _moved_behind_a_link(alphas, shared, _any_link_kind())
    kept.mkdir()
    (kept / "beta-1.tar.gz").write_bytes(b"backup")
    _link(world["alpha"] / "server" / "old", kept, _any_link_kind())
    parts = _parts(world, servers=True, backups=backups)
    report = uninstall.run([parts["backups"], parts["servers"]], runner=uninstall.SystemRunner(),
                           stop_servers=lambda: [world["beta"]] if running else [])
    assert not alphas.exists() and shared.exists() is running and kept.exists() is (running or not backups)
    for folder in (shared, kept):
        assert bool([x for x in report.manual if str(folder) in x]) is folder.exists()


@pytest.mark.parametrize("backups, running", [(False, False), (False, True), (True, False), (True, True)])
@pytest.mark.parametrize("kind", ["junction", "symlink"])
def test_a_linked_server_stays_and_isnt_counted_as_deleted(world, tmp_path, kind, backups, running):
    """With its backups kept it was counted all the same and never mentioned, and "kept" while it still ran, its link went (#643)."""
    real = _moved_behind_a_link(world["alpha"], tmp_path / "other-drive" / "alpha", kind)
    before = sorted(real.rglob("*"))
    parts = _parts(world, servers=True, backups=backups)
    assert parts["servers"].action.startswith("deleted: 1 server ") and str(world["alpha"]) in parts["servers"].manual
    report = uninstall.run([parts["backups"], parts["servers"]], runner=uninstall.SystemRunner(), stop_servers=lambda: [world["alpha"]] if running else [])
    assert not world["beta"].exists() and world["alpha"].exists() and sorted(real.rglob("*")) == before
    assert not [x for x in report.removed if str(world["alpha"]) in x] and parts["servers"].manual in report.manual
    assert bool([x for x in report.kept if x.startswith("Servers and worlds")]) is running


def test_a_backups_folder_that_is_a_link_stays_with_the_backups(world, tmp_path):
    """Only Servers ticked: the backups were "kept in" a folder whose link had gone with the server's (#643)."""
    _moved_behind_a_link(world["alpha"] / "backups", tmp_path / "other-drive" / "backups", _any_link_kind())
    parts = _parts(world, servers=True)
    report = uninstall.run([parts["backups"], parts["servers"]], runner=uninstall.SystemRunner())
    assert (world["alpha"] / "backups" / "alpha-1.tar.gz").exists() and not report.failed
    assert [p.name for p in world["alpha"].iterdir()] == ["backups"] and not world["beta"].exists()


@pytest.mark.parametrize("what", ["the Craft Conductor folder", "the servers folder", "one server's folder"])
def test_copies_of_backups_from_before_the_link_are_named(world, tmp_path, what):
    """The copy folder's mark is by where the server really was: they were left there without a word (#643)."""
    from craft_conductor import backup
    copies = tmp_path / "copies"

    def copied(name, server):
        (copies / name).mkdir(parents=True)
        (copies / name / backup.COPY_OWNER).write_text(backup.copy_owner(server), encoding="utf-8")
    for name, server in {"alpha": world["alpha"], "beta": world["beta"], "someone-else": tmp_path / "x"}.items():
        copied(name, server)
    (world["alpha"] / "craft-conductor.toml").write_text(TOML + f'[backups]\ncopy_to = {json.dumps(str(copies))}\n', encoding="utf-8")
    assert _parts(world, backups=True)["backups"].manual is None
    folder = {"one server's folder": world["alpha"], "the servers folder": world["home"] / "servers"}.get(what, world["home"])
    _moved_behind_a_link(folder, tmp_path / "other-drive" / "moved", _any_link_kind())
    copied("alpha-2", world["alpha"])   # (made since)
    assert str(copies / "alpha") + "," in _parts(world)["backups"].action + ","
    report = uninstall.run([_parts(world, backups=True)["backups"]], runner=uninstall.SystemRunner())
    assert sorted(p.name for p in copies.iterdir()) == ["alpha", "beta", "someone-else"] and not report.failed
    assert [x for x in report.manual if str(copies / "alpha") in x and str(world["alpha"]) in x]
    assert not [x for x in report.manual if "someone-else" in x or str(copies / "beta") in x]
    for left in (world["alpha"] / "backups" / "alpha-1.tar.gz", world["alpha"] / "backups"):
        if left.exists():
            left.unlink() if left.is_file() else left.rmdir()
    part = _parts(world, backups=True)["backups"]   # (also when they're all there is)
    assert part.present and not part.paths and str(copies / "alpha") in part.manual and "see what's left for you to do" in part.action


def test_an_added_server_in_the_persons_home_folder_on_another_drive_still_goes(world, tmp_path):
    """The home folder, or one above it, may be a link: that's one folder to its owner. A link further down isn't (#643)."""
    gamma = _server(world["user"] / "Documents" / "gamma")
    (world["state"] / "hub.json").write_text(json.dumps({"extra": [str(gamma)]}), encoding="utf-8")
    _moved_behind_a_link(world["user"], tmp_path / "other-drive" / "user", _any_link_kind())
    part = _parts(world, servers=True)["servers"]
    assert gamma / "server" in part.paths and part.manual is None and part.action.startswith("deleted: 3 servers")
    _moved_behind_a_link(gamma.parent, tmp_path / "other-drive" / "Documents", _any_link_kind())
    part = _parts(world, servers=True)["servers"]
    assert gamma / "server" not in part.paths and str(gamma) in part.manual and part.action.startswith("deleted: 2 servers")


@pytest.mark.parametrize("known", ["both", "a list that's damaged", "no list: made with 0.31.4", "all are its own"])
@pytest.mark.parametrize("how", ["the copy folder on another drive", "the copy folder in the server's own"])
def test_copies_another_computer_made_stay_and_are_named(world, tmp_path, known, how):
    """The server has its copies in the folder where the one of the computer before it had them (#781)."""
    from craft_conductor import backup
    copies = tmp_path / "usb" if "drive" in how else world["alpha"] / "copies"
    _dirs(world["alpha"], copy_to=copies)
    _backup(copies / "alpha", world["alpha"])   # (x-1.tar.gz)
    for name in ("x-1.tar.gz.json", "y-1.tar.gz", "y-1.tar.gz.json", "notes.txt"):
        (copies / "alpha" / name).write_text("{}", encoding="utf-8")
    everything = sorted(p.name for p in (copies / "alpha").iterdir())
    made = world["alpha"] / ".craft-conductor" / backup.COPIES_MADE
    made.parent.mkdir(exist_ok=True)
    if "no list" not in known:
        its = ["w-1.tar.gz", "x-1.tar.gz"] + ["y-1.tar.gz"] * ("all" in known)
        made.write_text("[" if "damaged" in known else json.dumps({"folder": its, "cloud": []}), encoding="utf-8")
    parts, report = _uninstalled(world, backups=True, servers=True)
    said = [x for x in report.manual if f"{copies / 'alpha'} also has copies of backups that aren't known to be this server's own" in x]
    assert not report.failed and not (world["alpha"] / "craft-conductor.toml").exists()
    if known.startswith(("no", "all")):
        assert not (copies / "alpha").exists() and not said
    else:
        stays = everything if "damaged" in known else [backup.COPY_OWNER, "notes.txt", "y-1.tar.gz", "y-1.tar.gz.json"]
        assert sorted(p.name for p in (copies / "alpha").iterdir()) == stays and len(said) == 1
        assert "also has copies" in parts["backups"].manual   # (it's in the list before anything goes, too)


def test_a_backups_folder_elsewhere_that_is_a_link_is_named(world, tmp_path):
    """Nothing in it goes, and the list said there were no backups (#643)."""
    link = tmp_path / "usb"
    _link(link, tmp_path / "drive", _any_link_kind())
    (link / "alpha-1.tar.gz").write_bytes(b"backup")
    (world["alpha"] / "craft-conductor.toml").write_text(TOML + f'[backups]\ndir = {json.dumps(str(link))}\n', encoding="utf-8")
    part = _parts(world, backups=True)["backups"]
    assert not part.paths and part.present and f"{link} is a link or junction" in part.manual


def test_a_world_that_stays_isnt_counted(world, tmp_path):
    """The question before the servers go says how many worlds: not one behind a link, or outside the server's folder (#643)."""
    assert uninstall.what_goes(world["home"], world["env"]) == (["alpha", "beta"], 2)
    _moved_behind_a_link(world["alpha"] / "server" / "world", tmp_path / "other-drive" / "world", _any_link_kind())
    assert uninstall.what_goes(world["home"], world["env"]) == (["alpha", "beta"], 1)
    (world["beta"] / "server").rename(tmp_path / "games")
    (world["beta"] / "craft-conductor.toml").write_text(TOML.replace("[server]", f'[server]\ndir = {json.dumps(str(tmp_path / "games"))}'), encoding="utf-8")
    assert uninstall.what_goes(world["home"], world["env"]) == (["alpha", "beta"], 0)


# ------------------------------------------------------------------ what stays, one rule (#643, #652)
def _dirs(server: Path, more: str = "", **dirs) -> None:
    """The server's craft-conductor.toml, with ``[backups] dir`` and ``copy_to`` as given."""
    (server / "craft-conductor.toml").write_text(
        TOML + more + "[backups]\n" + "".join(f"{k} = {json.dumps(str(v))}\n" for k, v in dirs.items()), encoding="utf-8")


def _backup(folder: Path, of: Path | None = None) -> Path:
    """A backup in ``folder``; with ``of``, a copy with the mark of the server in ``of``."""
    from craft_conductor import backup
    folder.mkdir(parents=True, exist_ok=True)
    if of is not None:
        (folder / backup.COPY_OWNER).write_text(backup.copy_owner(of), encoding="utf-8")
    (folder / "x-1.tar.gz").write_bytes(b"backup")
    return folder / "x-1.tar.gz"


def _uninstalled(world, stop=None, keys=("exports", "backups", "servers"), **choices) -> tuple[dict, uninstall.Report]:
    """The plan and the report of a real one, of these parts only."""
    parts = _parts(world, **choices)
    return parts, uninstall.run([parts[k] for k in keys], runner=uninstall.SystemRunner(), stop_servers=stop)


def _spelled(path: Path, how: str) -> str:
    if how != "as usual" and os.name != "nt":
        pytest.skip("Windows' own names")
    path = str(path.resolve())
    other = {"as usual": path, "long": "\\\\?\\" + path, "share": f"\\\\localhost\\{path[0]}${path[2:]}"}[how]
    return other if os.path.isdir(other) else pytest.skip("this computer doesn't share its drives with itself")


@pytest.mark.parametrize("twice", ["the servers folder is a link", "the server's folder is a link", "a link beside it, named later"])
@pytest.mark.parametrize("backups", [False, True])
def test_one_server_listed_twice_stays_and_counts_once(world, tmp_path, twice, backups):
    """By way of a link, which "stays", and by its real path, by which it went (#643)."""
    alpha = world["alpha"]
    if "beside" in twice:
        real = alpha
        _link(alpha.parent / "zeta", alpha, _any_link_kind())
    else:
        folder = alpha.parent if "servers folder" in twice else alpha
        real = _moved_behind_a_link(folder, tmp_path / "other-drive" / "moved", _any_link_kind()) / ("alpha" if folder != alpha else "")
        (world["state"] / "hub.json").write_text(json.dumps({"extra": [str(real)]}), encoding="utf-8")
    gone = [] if "servers folder" in twice else ["beta"]
    before = sorted(real.rglob("*"))
    assert uninstall.what_goes(world["home"], world["env"]) == (gone, len(gone))
    parts, report = _uninstalled(world, servers=True, backups=backups)
    assert sorted(real.rglob("*")) == before and world["beta"].exists() is (not gone) and not report.failed
    assert parts["servers"].action.startswith(f"deleted: {len(gone)} server") and parts["servers"].manual.count("so nothing was deleted through it") == 1


@pytest.mark.parametrize("how", ["as usual", "long", "share"])
@pytest.mark.parametrize("what", ["its own backups folder", "one folder for all", "the copies"])
def test_a_folder_named_by_its_real_path_behind_a_link_stays(world, tmp_path, what, how):
    """The servers folder is a link; the settings name a folder in it by where that really is, also in Windows' other ways (#643)."""
    alpha, real = world["alpha"], _moved_behind_a_link(world["alpha"].parent, tmp_path / "other-drive" / "MC", _any_link_kind())
    folder = {"its own backups folder": alpha / "backups", "one folder for all": alpha.parent / "all"}.get(what, alpha / "copies" / "alpha")
    file = _backup(folder, alpha if what == "the copies" else None)
    (folder / "mine.txt").write_text("mine", encoding="utf-8")
    named = _spelled(folder if what != "the copies" else folder.parent, how)
    _dirs(alpha, **{"copy_to" if what == "the copies" else "dir": named})
    parts, report = _uninstalled(world, backups=True)
    assert file.exists() and (real / "alpha").is_dir() and not report.failed
    assert f"{folder} is reached through a link or junction ({alpha.parent})" in parts["backups"].manual
    assert report.manual == [parts["backups"].manual]


@pytest.mark.parametrize("added", [False, True])
@pytest.mark.parametrize("what", ["servers", "backups", "copies", "the Craft Conductor folder"])
def test_a_chosen_place_under_a_link_goes_whatever_else_is_there(world, tmp_path, what, added):
    """It's one folder to its owner. Any server added from elsewhere kept it from going (#643)."""
    link, alpha = tmp_path / "link", world["alpha"]
    if added:
        gamma = _server(tmp_path / "mine" / "gamma")
    places, folder = {}, link / what
    if what == "the Craft Conductor folder":
        folder, link = alpha, world["home"]
    elif what == "servers":
        link.mkdir()
        alpha.parent.rename(folder)
        alpha, places = folder / "alpha", {"servers": str(folder)}
    else:
        _backup(folder / "alpha", alpha if what == "copies" else None)
        _dirs(alpha, **{"copy_to": folder} if what == "copies" else {"dir": folder / "alpha"})
        places = {"backups": str(folder)} if what == "backups" else {}
    (world["state"] / "hub.json").write_text(json.dumps({"locations": places, "extra": [str(gamma)] if added else []}), encoding="utf-8")
    _moved_behind_a_link(link, tmp_path / "other-drive" / "moved", _any_link_kind())
    parts, report = _uninstalled(world, servers=True, backups=True)
    assert parts["servers"].action.startswith(f"deleted: {2 + added} servers") and parts["servers"].manual is parts["backups"].manual is None
    assert not alpha.exists() and not (folder / "alpha").exists() and not report.failed and not report.manual
    assert not added or not gamma.exists()


@pytest.mark.parametrize("what, linked", [("backups", False), ("backups", True), ("world", True), ("mods", True)])
def test_what_a_running_server_has_in_another_servers_folder_stays(world, what, linked):
    """"Kept with its own backups", and they went with the other server (#643)."""
    alpha, there = world["alpha"], world["beta"] / f"alpha's {what}"
    file = _backup(there) if what == "backups" else there / "file"
    if what != "backups":
        there.mkdir()
        file.write_bytes(b"x")
    here = alpha / "backups" if what == "backups" else alpha / "server" / what
    if linked:
        for x in here.iterdir() if here.exists() else []:
            x.unlink()
        here.rmdir() if here.exists() else None
        _link(here, there, _any_link_kind())
    else:
        _dirs(alpha, dir=there)
    parts, report = _uninstalled(world, lambda: [alpha], servers=True, backups=True)
    assert file.exists() and (alpha / "server").is_dir() and [p.name for p in world["beta"].iterdir()] == [there.name]
    assert [x for x in report.kept if str(there if what != "backups" or not linked else here) in x and "may still be running" in x]
    assert not [x for x in report.failed if "is still running" not in x]


@pytest.mark.parametrize("what", ["world", "mods"])
@pytest.mark.parametrize("stays", ["running", "behind a link"])
def test_what_a_server_that_stays_has_behind_two_links_stays(world, tmp_path, stays, what):
    """Its server folder is on another drive, and in there a link leads into the folder of a server that goes (#643)."""
    alpha, there = world["alpha"], world["beta"] / f"alpha's {what}"
    (alpha / "server" / what).mkdir(exist_ok=True)
    (alpha / "server" / what / "file").write_bytes(b"x")
    _moved_behind_a_link(alpha / "server" / what, there, _any_link_kind())
    _moved_behind_a_link(alpha / "server" if stays == "running" else alpha, tmp_path / "other-drive" / "alpha", _any_link_kind())
    _, report = _uninstalled(world, lambda: [alpha] if stays == "running" else [], servers=True, backups=True)
    assert (there / "file").exists() and [p.name for p in world["beta"].iterdir()] == [there.name]
    assert (alpha / "server" / what / "file").exists() and not [x for x in report.failed if "is still running" not in x]


@pytest.mark.parametrize("linked", [False, True])
def test_copies_stay_in_another_servers_folder_when_backups_do(world, tmp_path, linked):
    """Those from before their server's folder was reached through a link were "kept", and went with the other server (#643)."""
    gamma = _server(tmp_path / "mine" / "gamma")
    copy = _backup(world["alpha"] / "copies" / "gamma", gamma)
    _dirs(gamma, copy_to=world["alpha"] / "copies")
    (world["state"] / "hub.json").write_text(json.dumps({"extra": [str(gamma)]}), encoding="utf-8")
    if linked:
        _moved_behind_a_link(gamma.parent, tmp_path / "other-drive" / "mine", _any_link_kind())
    parts, report = _uninstalled(world, servers=True)
    assert copy.exists() and str(copy.parent) in parts["backups"].action and not report.failed
    assert sorted(p.name for p in world["alpha"].iterdir()) == ["backups", "copies"] and gamma.exists() is linked


@pytest.mark.parametrize("ticked", [False, True])
def test_older_backups_stay_when_backups_do(world, tmp_path, ticked):
    """[backups] dir was changed by hand: those in the server's own backups folder went with the server (#652)."""
    alpha, new = world["alpha"], tmp_path / "other-drive" / "alpha's"
    newer = _backup(new)
    _dirs(alpha, dir=new)
    parts, report = _uninstalled(world, servers=True, backups=ticked)
    assert (alpha / "backups" / "alpha-1.tar.gz").exists() is newer.exists() is (not ticked) and not (alpha / "server").exists()
    assert ticked or f"{new}, {alpha / 'backups'}" in parts["backups"].action
    assert not report.failed and not report.manual


def _as_planned(world, stop=None, **choices) -> tuple[dict, uninstall.Report]:
    """A real uninstall: what's gone after it is exactly what the plan listed."""
    def there():   # (os.walk goes through junctions)
        out, todo = set(), [str(world["user"].parent)]
        while todo:
            inside = [e.path for e in os.scandir(todo.pop())]
            out.update(inside)
            todo += [x for x in inside if uninstall._plain_dir(Path(x))]
        return out
    parts = _parts(world, **choices)
    before = there()
    report = uninstall.run([parts[k] for k in ("exports", "backups", "servers", "state")], runner=uninstall.SystemRunner(), stop_servers=stop)
    listed = [str(p) for k in ("exports", "backups", "servers", "state") if not parts[k].kept for p in parts[k].paths]
    empty = {str(p) for p in parts["servers"].emptied}   # (an added server's folder, once nothing is left in it)
    assert not report.failed and before - there() - empty == {x for x in before if any(x == p or x.startswith(p + os.sep) for p in listed)}
    return parts, report


def test_an_empty_backups_folder_doesnt_keep_the_server(world):
    """An install leaves one behind; it was "kept", and the server's folder with it (#816)."""
    alpha, beta = world["alpha"], world["beta"]
    (alpha / "backups" / "alpha-1.tar.gz").unlink()
    (beta / "backups").mkdir()
    parts, report = _as_planned(world, servers=True)
    assert not (world["home"] / "servers").exists() and not parts["backups"].present and [x.split(":")[0] for x in report.kept] == ["Exports"]


def test_a_backup_made_while_the_servers_stop_stays(world):
    """Its folder was empty when the list was made (#816)."""
    beta = world["beta"]
    (beta / "backups").mkdir()
    _as_planned(world, stop=lambda: (beta / "backups" / "beta-1.tar.gz").write_bytes(b"made just now") and [], servers=True)
    assert [x.name for x in (beta / "backups").iterdir()] == ["beta-1.tar.gz"] and [x.name for x in beta.iterdir()] == ["backups"]


def test_a_running_servers_empty_backups_folder_stays(world):
    beta = world["beta"]
    (beta / "backups").mkdir()
    parts = _parts(world, servers=True)
    uninstall.run([parts["backups"], parts["servers"]], runner=uninstall.SystemRunner(), stop_servers=lambda: [beta])
    assert (beta / "backups").is_dir() and (beta / "server" / "world" / "level.dat").exists() and not (world["alpha"] / "server").exists()


@pytest.mark.parametrize("settings", ["name another folder", "name one that isn't there", "can't be read"])
@pytest.mark.parametrize("where", ["saves", "server/world/old/saves", "../beta/alpha's", "../../.craft-conductor/alpha's"])
def test_older_backups_under_another_name_stay_when_backups_do(world, tmp_path, settings, where):
    """The folder was renamed or changed by hand, or craft-conductor.toml is damaged: they went with the server, unsaid (#656)."""
    alpha, new = world["alpha"], tmp_path / "other-drive" / "alpha's"
    shutil.rmtree(alpha / "backups")
    file = _backup(Path(os.path.abspath(alpha / where)))
    (file.parent / "mine.txt").write_text("mine", encoding="utf-8")
    if settings == "can't be read":
        (alpha / "craft-conductor.toml").write_bytes(b"[backups\ndir = \xff\xfe")
    else:
        _dirs(alpha, dir=new)
        settings == "name another folder" and _backup(new)
    parts, _ = _as_planned(world, servers=True)
    assert file.exists() and not (file.parent / "mine.txt").exists() and not (alpha / "craft-conductor.toml").exists()
    assert parts["backups"].kept and str(file.parent) in parts["backups"].action and (str(new) in parts["backups"].action) is new.exists()
    # (with backups ticked they go, as before)
    parts, _ = _as_planned(world, servers=True, backups=True)
    assert "servers" not in where or not file.exists()


def test_a_cut_off_download_of_java_isnt_a_backup(world):
    java = world["state"] / "java" / ".download-0123456789ab"
    java.mkdir()
    (java / "OpenJDK21U-jre_x64_linux.tar.gz").write_bytes(b"java")
    parts = _parts(world)
    assert parts["state"].paths == [world["state"]] and parts["backups"].action == f"kept in {world['alpha'] / 'backups'}"


@pytest.mark.parametrize("kind", ["junction", "symlink"])
@pytest.mark.parametrize("now", ["elsewhere", "can't be read"])
def test_an_older_backups_folder_that_is_a_link_stays(world, tmp_path, kind, now):
    """It leads into the folder of a server that goes (#656)."""
    alpha, there = world["alpha"], world["beta"] / "alpha's"
    _moved_behind_a_link(alpha / "backups", there, kind)
    if now == "elsewhere":
        _backup(tmp_path / "other-drive")
        _dirs(alpha, dir=tmp_path / "other-drive")
    else:
        (alpha / "craft-conductor.toml").write_text("[backups", encoding="utf-8")
    parts, _ = _as_planned(world, servers=True)
    assert (there / "alpha-1.tar.gz").exists() and [p.name for p in world["beta"].iterdir()] == ["alpha's"]
    assert (alpha / "backups" / "alpha-1.tar.gz").exists() and str(alpha / "backups") in parts["backups"].action


@pytest.mark.parametrize("kind", ["junction", "symlink"])
@pytest.mark.parametrize("backups", ["the server's own", "older ones", "elsewhere"])
@pytest.mark.parametrize("leads_to", ["a folder", "a server", "an added server", "the servers folder", "a folder with a link in it"])
def test_what_a_link_in_a_kept_backups_folder_leads_to_stays(world, tmp_path, kind, backups, leads_to):
    """It went with the server it's in (#656)."""
    alpha, beta, gamma = world["alpha"], world["beta"], _server(tmp_path / "mine" / "gamma")
    (world["state"] / "hub.json").write_text(json.dumps({"extra": [str(gamma)]}), encoding="utf-8")
    folder = tmp_path / "other-drive" if backups == "elsewhere" else alpha / "backups"
    if backups != "the server's own":
        _backup(tmp_path / "other-drive")
        _dirs(alpha, dir=tmp_path / "other-drive")
    if backups == "older ones":   # (the folder doesn't stay whole then: its backups and links do)
        (folder / "mine.txt").write_text("mine", encoding="utf-8")
    target = {"a folder": beta / "server" / "world", "a server": beta, "an added server": gamma, "the servers folder": beta.parent}.get(leads_to, beta / "old")
    link = folder / "linked"
    _link(link, target, kind)
    if "with a link in it" in leads_to:   # (and what that one leads to, in turn)
        _link(target / "again", target := gamma / "server" / "world", kind)
        link = beta / "old" / "again"
    held = sorted(target.rglob("*"))
    assert uninstall.what_goes(world["home"], world["env"])[1] == (1 if target == beta.parent else 2)   # (of the three worlds)
    parts, report = _as_planned(world, servers=True)
    assert sorted(target.rglob("*")) == held and held and link.exists() and (folder / "linked").exists()
    line = f"{target} wasn't deleted, because {link} is kept and leads to it"
    assert parts["servers"].manual.count(line) == 1 and "see what's left for you to do" in parts["servers"].action
    assert parts["servers"].manual in report.manual
    assert gamma.exists() is (target in (gamma, gamma / "server" / "world")) and ((beta / "craft-conductor.toml").exists() is (target in (beta, beta.parent)))


@pytest.mark.parametrize("kind", ["junction", "symlink"])
@pytest.mark.parametrize("what", ["mods", "world_nether"])
@pytest.mark.parametrize("where", ["its own backups folder", "its folder in the backups folder", "another's", "a copy", "a backups folder itself"])
def test_a_kept_servers_folder_that_is_a_link_into_a_backups_folder_stays(world, tmp_path, kind, what, where):
    """Only backups ticked: that folder of the server was deleted with them (#656)."""
    alpha, beta, chosen = world["alpha"], world["beta"], tmp_path / "other-drive"
    if where == "its folder in the backups folder":
        _hub(world, backups=chosen)
        _dirs(alpha, dir=chosen / "alpha")
    folder = {"its own backups folder": alpha / "backups", "its folder in the backups folder": chosen / "alpha", "a copy": chosen / "beta"}.get(where, beta / "backups")
    file = _backup(folder, beta if where == "a copy" else None)
    if where == "a copy":
        _dirs(beta, copy_to=chosen)
    there = folder if where == "a backups folder itself" else folder / f"alpha's {what}"
    there.mkdir(exist_ok=True)
    (there / "file").write_bytes(b"x")
    link = alpha / "server" / what
    _link(link, there, kind)
    parts, report = _as_planned(world, backups=True)
    assert (link / "file").exists() and file.exists() is (there == folder) and (alpha / "server" / "world" / "level.dat").exists()
    assert f"{there} wasn't deleted, because {link} is kept and leads to it" in parts["backups"].manual and parts["backups"].manual in report.manual
    assert "see what's left for you to do" in parts["backups"].action and parts["servers"].kept


def test_a_kept_link_to_what_holds_everything_keeps_nothing_more(world, tmp_path):
    """To the person's home folder, or the Craft Conductor folder: that says nothing about what's in there."""
    for name, target in {"home": world["user"], "cc": world["home"], "up": tmp_path}.items():
        _link(world["alpha"] / "backups" / name, target, _any_link_kind())
        _link(world["alpha"] / "server" / name, target, _any_link_kind())
    parts, _ = _as_planned(world, servers=True)
    assert world["beta"] in parts["servers"].paths and parts["servers"].manual is None and parts["state"].paths == [world["state"]]


def test_a_link_in_something_that_goes_keeps_nothing(world):
    """Alpha's backups go: a link in them into Beta's isn't a reason to keep those. Nor is one to nothing."""
    for sid in ("alpha", "beta"):
        _backup(world[sid] / "backups")
    _link(world["alpha"] / "backups" / "linked", world["beta"] / "backups", _any_link_kind())
    _link(world["alpha"] / "server" / "gone", world["beta"] / "backups" / "x", _any_link_kind())
    (world["beta"] / "backups" / "x").rmdir()
    parts, _ = _as_planned(world, backups=True)
    assert not (world["alpha"] / "backups").exists() and not (world["beta"] / "backups").exists() and parts["backups"].manual is None


@pytest.mark.parametrize("where", ["the server folder", "an added server's own folder"])
def test_what_a_kept_servers_link_leads_to_in_the_settings_folder_stays(world, tmp_path, where):
    """Nothing ticked: its Java, linked to the shared one, went with the settings (#656)."""
    java, gamma = world["state"] / "java" / "21", _server(tmp_path / "mine" / "gamma")
    (world["state"] / "hub.json").write_text(json.dumps({"extra": [str(gamma)]}), encoding="utf-8")
    (java / "java.exe").write_bytes(b"java")
    _link(world["alpha"] / "server" / "java" if where == "the server folder" else gamma / "java", java, _any_link_kind())
    parts, _ = _as_planned(world)
    assert (java / "java.exe").exists() and not (world["state"] / "hub.json").exists() and str(java) in parts["state"].manual


@pytest.mark.parametrize("leads_to", ["a world", "a server"])
def test_the_question_doesnt_count_what_a_link_among_older_backups_keeps(world, tmp_path, leads_to):
    """It said 2 servers and 2 worlds, and one of them stayed, as the plan says (#656)."""
    alpha, beta = world["alpha"], world["beta"]
    _dirs(alpha, dir=tmp_path / "other-drive")
    _link(_backup(alpha / "saves").parent / "linked", beta if leads_to == "a server" else beta / "server" / "world", _any_link_kind())
    ids, worlds = uninstall.what_goes(world["home"], world["env"])
    _as_planned(world, servers=True)
    assert worlds == sum(not (r / "server" / "world" / "level.dat").exists() for r in (alpha, beta)) == 1
    assert ids == [r.name for r in (alpha, beta) if not (r / "craft-conductor.toml").exists()]


def test_folders_are_only_listed_once_each(world, monkeypatch):
    """Looking for links and backups doesn't open files, and a world with many folders is looked through once for a plan,
    and at most once for the question."""
    for n in range(20):
        (world["alpha"] / "server" / "world" / "maps" / str(n)).mkdir(parents=True)
    seen, real = [], uninstall._look_in
    monkeypatch.setattr(uninstall, "_look_in", lambda folder, *rest: seen.append(str(folder)) or real(folder, *rest))
    for choices in ({}, {"servers": True}, {"backups": True}, {"servers": True, "backups": True}):
        seen.clear()
        _parts(world, **choices)
        maps = [x for x in seen if "maps" in x]
        assert len(maps) == len(set(maps)) == 21
        seen.clear()
        uninstall.what_goes(world["home"], world["env"], Choices(**choices))
        maps = [x for x in seen if "maps" in x]
        assert len(maps) == len(set(maps))


@pytest.mark.parametrize("kind", ["junction", "symlink"])
@pytest.mark.parametrize("why", ["nothing stays", "the key stays", "older backups stay"])
def test_a_link_right_in_the_settings_folder_goes_and_what_it_leads_to_stays(world, tmp_path, kind, why):
    """The plan said that it goes, and the report called it a failure, when something in the settings folder was kept (#674)."""
    link, there = world["state"] / "java", tmp_path / "other-drive" / "java"
    (link / "21" / "java.exe").write_bytes(b"java")
    _moved_behind_a_link(link, there, kind)
    if why == "older backups stay":
        _backup(world["state"] / "saves")
    parts, report = _as_planned(world, keep_lockbox_key=why == "the key stays")
    assert not os.path.lexists(link) and (there / "21" / "java.exe").exists() and not (world["state"] / "hub.json").exists()
    assert (world["state"] / "backup.key").exists() is (why == "the key stays") and (world["state"] / "saves").exists() is ("older" in why)
    said = f"{link} leads to {there} (a link or junction), and nothing was deleted there"
    assert parts["state"].manual.count(said) == 1 and " ".join(report.manual).count(said) == 1


def test_a_link_to_a_file_in_the_settings_folder_goes_too(world, tmp_path):
    there = tmp_path / "dotfiles" / "hub.json"
    there.parent.mkdir()
    there.write_text("{}", encoding="utf-8")
    (world["state"] / "hub.json").unlink()
    try:
        (world["state"] / "hub.json").symlink_to(there)
    except OSError:
        pytest.skip("symbolic links can't be made here")
    _as_planned(world, keep_lockbox_key=True)
    assert there.read_text(encoding="utf-8") == "{}" and [p.name for p in world["state"].iterdir()] == ["backup.key"]


ALL = ("exports", "backups", "servers", "lockbox", "state")


@pytest.mark.parametrize("key", [True, False], ids=["the key stays", "the key goes"])
def test_the_settings_folder_itself_as_a_link_isnt_deleted_and_thats_said(world, tmp_path, key):
    """Only the link would go, with all of the settings still where it leads, and the key not where the report says (#674)."""
    there = _moved_behind_a_link(world["state"], tmp_path / "other-drive" / "settings", _any_link_kind())
    _link(world["alpha"] / "server" / "linked", there.parent, _any_link_kind())
    parts, report = _uninstalled(world, keys=ALL, servers=True, keep_lockbox_key=key)
    assert f"leads to {there.parent} (a link or junction), and nothing {'' if key else 'else '}was deleted there" in parts["servers"].manual   # (the key)
    assert not parts["state"].links and (there / "hub.json").exists() and (world["state"] / "backup.key").exists() is key
    assert any(f"{world['state']} wasn't deleted (it's a link or junction" in x for x in report.failed)
    assert not any("Craft Conductor's settings" in x or str(world["state"]) in x for x in report.removed if "backup.key" not in x)


@pytest.mark.parametrize("at", ["settings, opened up", "settings", "a server"])
def test_a_link_to_a_folder_where_something_else_goes_is_still_said(world, tmp_path, at):
    """Beta's backups are there too, and go by way of their own: nothing said that the rest stays there (#674)."""
    there = tmp_path / "other-drive"
    _dirs(world["beta"], dir=there / "saves")
    _backup(there / "saves")
    (there / "21").mkdir()
    link = world["alpha"] / "server" / "linked" if at == "a server" else world["state"] / "linked"
    _link(link, there, _any_link_kind())
    parts, report = _uninstalled(world, keys=ALL, servers=True, backups=True, keep_lockbox_key="opened" in at)
    assert not report.failed and not os.path.lexists(link) and [p.name for p in there.rglob("*")] in (["21"], ["21", "saves"], ["saves", "21"])
    said = f"{link} leads to {there} (a link or junction), and nothing else was deleted there"
    assert parts["servers" if at == "a server" else "state"].manual.count(said) == 1 and " ".join(report.manual).count(said) == 1


def test_a_link_to_what_goes_too_isnt_said(world):
    link = world["state"] / "linked"
    _link(link, world["beta"] / "server", _any_link_kind())
    parts, report = _uninstalled(world, keys=ALL, servers=True, keep_lockbox_key=True)
    assert not report.failed and not world["beta"].exists() and not os.path.lexists(link)
    assert not any(str(link) in str(x) for x in (parts["state"].manual, *report.manual))


def test_a_link_in_the_settings_to_a_server_that_stays_after_all_is_said(world):
    """Beta should have gone as well, and didn't stop."""
    link = world["state"] / "linked"
    _link(link, world["beta"] / "server", _any_link_kind())
    parts = _parts(world, servers=True, keep_lockbox_key=True)
    report = uninstall.run([parts[k] for k in ("servers", "state")], runner=uninstall.SystemRunner(), stop_servers=lambda: [world["beta"]])
    assert (world["beta"] / "server").exists() and not os.path.lexists(link)
    assert " ".join(report.manual).count(f"{link} leads to {world['beta'] / 'server'} (a link or junction), and nothing was deleted there") == 1


@pytest.mark.parametrize("name, words", [("java", "the shared Java"), ("tools", "cloudflared")])
def test_what_stays_behind_a_link_isnt_among_what_is_deleted(world, tmp_path, name, words):
    assert words in _parts(world)["state"].action
    _moved_behind_a_link(world["state"] / name, tmp_path / "other-drive" / name, _any_link_kind())
    parts, report = _uninstalled(world, keys=ALL)
    assert words not in parts["state"].action and str(tmp_path / "other-drive" / name) in " ".join(report.manual)


def test_a_settings_file_that_is_a_link_is_said_with_the_whole_folder_too(world, tmp_path):
    """Its passwords and the like are still there: only the link went."""
    there = tmp_path / "dotfiles" / "hub.json"
    there.parent.mkdir()
    there.write_text("{}", encoding="utf-8")
    (world["state"] / "hub.json").unlink()
    try:
        (world["state"] / "hub.json").symlink_to(there)
    except OSError:
        pytest.skip("symbolic links can't be made here")
    parts, report = _uninstalled(world, keys=ALL)
    said = f"{world['state'] / 'hub.json'} leads to {there} (a link or junction), and nothing was deleted there"
    assert there.exists() and not world["state"].exists()
    assert parts["state"].manual.count(said) == 1 and " ".join(report.manual).count(said) == 1


def test_a_folder_that_became_a_link_after_the_plan_is_refused(world, tmp_path):
    parts = _parts(world, keep_lockbox_key=True)
    there = _moved_behind_a_link(world["state"] / "java", tmp_path / "other-drive" / "java", _any_link_kind())
    report = uninstall.run([parts["state"]], runner=uninstall.SystemRunner())
    assert there.is_dir() and (world["state"] / "java").exists() and "it's a link or junction" in " ".join(report.failed)


def test_the_java_behind_a_link_stays_with_a_server_that_didnt_stop(world, tmp_path):
    """It may be running on it by way of that link: only the link would go, but that's enough to break it."""
    link = world["state"] / "java"
    _moved_behind_a_link(link, tmp_path / "other-drive" / "java", _any_link_kind())
    report = uninstall.run([_parts(world)["state"]], runner=uninstall.SystemRunner(), stop_servers=lambda: [world["alpha"]])
    assert os.path.lexists(link) and not (world["state"] / "hub.json").exists() and not report.failed[1:]
    assert any(str(link) in x and "may still be running" in x for x in report.kept)


@pytest.mark.parametrize("ticks", [{"servers": True}, {"backups": True}, {"servers": True, "backups": True}], ids=["servers", "backups", "both"])
@pytest.mark.parametrize("to", ["beta", "beta/server", "beta/backups"])
def test_what_a_server_that_didnt_stop_links_to_in_another_server_stays(world, ticks, to):
    """A link to the whole of Beta's folder: it was deleted while Alpha still ran with it (#674)."""
    _backup(world["beta"] / "backups")
    there = world["home"] / "servers" / to
    _link(world["alpha"] / "server" / "linked", there, _any_link_kind())
    held = {p: sorted(p.rglob("*")) for p in (world["alpha"], there)}
    parts = _parts(world, **ticks)
    report = uninstall.run([parts[k] for k in ("backups", "servers", "state")], runner=uninstall.SystemRunner(), stop_servers=lambda: [world["alpha"]])
    assert {p: sorted(p.rglob("*")) for p in held} == held and not (world["state"] / "hub.json").exists()
    if "servers" in ticks:
        assert any(str(there) in x and "may still be running" in x for x in report.kept) or to == "beta/backups" and "backups" not in ticks
        assert to == "beta" or not (world["beta"] / "craft-conductor.toml").exists()


def test_a_server_that_didnt_stop_with_a_link_to_what_holds_everything_keeps_only_its_own(world, tmp_path):
    for name, target in {"home": world["user"], "cc": world["home"], "up": tmp_path}.items():
        _link(world["alpha"] / "server" / name, target, _any_link_kind())
    parts = _parts(world, servers=True)
    uninstall.run([parts[k] for k in ("backups", "servers", "state")], runner=uninstall.SystemRunner(), stop_servers=lambda: [world["alpha"]])
    assert (world["alpha"] / "craft-conductor.toml").exists() and not world["beta"].exists() and not (world["state"] / "hub.json").exists()


def test_what_a_link_in_the_craft_conductor_folder_leads_to_stays_with_a_running_server_that_links_there(world):
    """Alpha's link is to the whole folder, which keeps nothing by itself; one in there leads on to Beta's world (#674)."""
    _link(world["alpha"] / "server" / "linked", world["home"], _any_link_kind())
    there = world["beta"] / "server" / "world"
    _link(world["home"] / "shared", there, _any_link_kind())
    parts = _parts(world, servers=True)
    uninstall.run([parts[k] for k in ("backups", "servers", "state")], runner=uninstall.SystemRunner(), stop_servers=lambda: [world["alpha"]])
    assert (there / "level.dat").exists() and not (world["beta"] / "craft-conductor.toml").exists() and not (world["state"] / "hub.json").exists()


@pytest.mark.parametrize("backups", [False, True])
def test_backups_behind_a_link_stay_in_another_servers_folder(world, backups):
    """"Nothing was deleted through it", and they went with the server they're in (#643)."""
    there = world["beta"] / "alpha's"
    _moved_behind_a_link(world["alpha"] / "backups", there, _any_link_kind())
    parts, report = _uninstalled(world, servers=True, backups=backups)
    assert [p.name for p in there.iterdir()] == ["alpha-1.tar.gz"] and [p.name for p in world["beta"].iterdir()] == ["alpha's"]
    assert not backups or str(there) in parts["servers"].manual and parts["servers"].manual in report.manual


def test_the_persons_files_beside_kept_copies_behind_a_link_stay(world, tmp_path):
    there = world["beta"] / "copies"
    _backup(there / "alpha", world["alpha"])
    (there / "photo.jpg").write_bytes(b"mine")
    _link(tmp_path / "copies", there, _any_link_kind())
    _dirs(world["alpha"], copy_to=tmp_path / "copies")
    _uninstalled(world, servers=True)
    assert sorted(p.name for p in there.iterdir()) == ["alpha", "photo.jpg"]


@pytest.mark.parametrize("what", ["the servers folder", "one server's folder", "an added server's folder", "the exports folder", "the copy folder", "one server's copies"])
def test_a_link_to_a_drive_that_isnt_there_is_named(world, tmp_path, what):
    """Nothing said that there's still a server, its exports or its copies on it (#643)."""
    copies, gamma = tmp_path / "copies", _server(tmp_path / "gamma")
    _backup(copies / "beta", world["beta"])
    _dirs(world["beta"], copy_to=copies)
    (world["state"] / "hub.json").write_text(json.dumps({"extra": [str(gamma)]}), encoding="utf-8")
    link = {"the servers folder": world["home"] / "servers", "one server's folder": world["alpha"], "an added server's folder": gamma,
            "the exports folder": world["home"] / "exports", "the copy folder": copies}.get(what, copies / "beta")
    real = _moved_behind_a_link(link, tmp_path / "usb" / "moved", _any_link_kind())
    (tmp_path / "usb").rename(tmp_path / "in-a-drawer")
    key = "exports" if "exports" in what else "backups" if "cop" in what else "servers"
    ticks = {"servers": "copy" not in what, "backups": True, "exports": True}   # (Beta says where its copies are)
    parts, report = _uninstalled(world, **ticks)
    assert parts[key].present and f"{link} leads to {real} (a link or junction), and nothing was deleted there" in parts[key].manual
    assert "see what's left for you to do" in parts[key].action or parts[key].paths
    assert parts[key].manual in report.manual and not report.failed and os.path.lexists(link)
    assert _parts(world)[key].kept or not _parts(world)[key].present


def test_the_count_is_of_the_worlds_that_go(world, tmp_path):
    """A world that's a link into another server's folder goes with that; one in a server folder that stays doesn't (#643)."""
    shared = world["beta"] / "server" / "shared"
    _moved_behind_a_link(world["alpha"] / "server" / "world", shared, _any_link_kind())
    assert uninstall.what_goes(world["home"], world["env"]) == (["alpha", "beta"], 2)
    (world["beta"] / "server" / "server.properties").write_text("level-name=shared\n", encoding="utf-8")   # (one world, two servers)
    assert uninstall.what_goes(world["home"], world["env"]) == (["alpha", "beta"], 1)
    gamma = tmp_path / "gamma"
    (gamma / "world").mkdir(parents=True)
    (gamma / "world" / "level.dat").write_bytes(b"level")
    (gamma / "craft-conductor.toml").write_text(TOML + 'dir = "."\n', encoding="utf-8")
    (world["state"] / "hub.json").write_text(json.dumps({"extra": [str(gamma)]}), encoding="utf-8")
    assert uninstall.what_goes(world["home"], world["env"]) == (["alpha", "beta", "gamma"], 1)
    _uninstalled(world, servers=True)
    assert (gamma / "world").exists() and not (gamma / "craft-conductor.toml").exists() and not shared.exists()

def test_a_home_that_is_the_persons_own_home_folder_loses_only_craft_conductors_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(uninstall, "_frozen", lambda: False)
    user = tmp_path / "user"
    (user / ".craft-conductor").mkdir(parents=True)
    (user / ".craft-conductor" / "hub.json").write_text("{}", encoding="utf-8")
    alpha = _server(user / "servers" / "alpha")
    (alpha / "backups").mkdir()
    (user / "exports").mkdir()
    (user / "exports" / "alpha.craft-conductor.zip").write_bytes(b"zip")
    (user / "Documents").mkdir()
    (user / "Documents" / "taxes.pdf").write_bytes(b"%PDF")
    (user / "notes.txt").write_text("mine", encoding="utf-8")
    env = {"HOME": str(user), "USERPROFILE": str(user)}
    parts = uninstall.plan(user, Choices(servers=True, backups=True, exports=True, games=True), env=env)
    runner = FakeRunner()
    report = uninstall.run(parts, runner=runner)
    assert not report.failed
    ours = [user / ".craft-conductor", user / "servers", user / "exports"]
    assert runner.deleted()
    for path in runner.deleted():
        assert any(path == p or p in path.parents for p in ours), path
    assert not _held(runner, user / "Documents") and not _held(runner, user / "notes.txt")
    assert user not in runner.deleted()


def test_a_server_folder_at_a_drive_root_is_never_deleted_and_the_rest_goes_on(world):
    root = Path(world["user"].anchor) if os.name == "nt" else Path("/")
    (world["alpha"] / "craft-conductor.toml").write_text(
        TOML.replace("[server]\n", f"[server]\ndir = {json.dumps(str(root))}\n"), encoding="utf-8")
    parts = uninstall.plan(world["home"], Choices(servers=True), env=world["env"])
    runner = FakeRunner()
    report = uninstall.run(parts, runner=runner)
    assert root not in runner.deleted()
    for path in runner.deleted():  # (nothing on the drive but Craft Conductor's own)
        assert world["home"] in path.parents or path == world["home"], path
    assert any(str(root) in line for line in report.manual)  # (outside the server's folder: listed for the person)
    assert world["beta"] in runner.deleted() and world["state"] in runner.deleted()


@pytest.mark.parametrize("servers_ticked", [True, False])
def test_a_server_inside_the_backups_folder(world, tmp_path, servers_ticked):
    chosen = tmp_path / "backups-folder"
    (chosen / "alpha").mkdir(parents=True)
    (chosen / "alpha" / "alpha-1.tar.gz").write_bytes(b"backup")
    inside = _server(chosen / "inside")
    (world["alpha"] / "craft-conductor.toml").write_text(
        TOML + f'[backups]\ndir = {json.dumps(str(chosen / "alpha"))}\n', encoding="utf-8")
    (world["state"] / "hub.json").write_text(
        json.dumps({"locations": {"backups": str(chosen)}, "extra": [str(inside)]}), encoding="utf-8")
    runner = FakeRunner()
    uninstall.run(uninstall.plan(world["home"], Choices(servers=servers_ticked, backups=True), env=world["env"]),
                  runner=runner)
    deleted = [os.path.normcase(str(p)) for p in runner.deleted()]
    assert len(deleted) == len(set(deleted))  # (nothing deleted twice)
    assert chosen not in runner.deleted()  # (it holds a server, not only backups)
    assert chosen / "alpha" in runner.deleted()
    # (a server added from elsewhere: never deleted whole, only Craft Conductor's own files in it)
    assert inside not in runner.deleted()
    assert ((inside / "server") in runner.deleted()) is servers_ticked
    assert ((inside / "craft-conductor.toml") in runner.deleted()) is servers_ticked
    if not servers_ticked:
        assert not _held(runner, inside)


def test_a_server_that_didnt_stop_is_kept_with_its_backups(world):
    runner = FakeRunner()
    parts = uninstall.plan(world["home"], Choices(servers=True, backups=True), env=world["env"])
    report = uninstall.run(parts, runner=runner, stop_servers=lambda: [world["alpha"]])
    assert not _held(runner, world["alpha"])  # (its folder and its own backups in it)
    assert world["home"] / "servers" not in runner.deleted()
    assert world["beta"] in runner.deleted() and world["state"] / "hub.json" in runner.deleted()
    assert any(str(world["alpha"]) in line and "running" in line for line in report.failed + report.kept)


def test_a_server_that_didnt_stop_keeps_the_shared_java(world):
    """#403: the settings go, but not the shared Java a server still running may be running on."""
    runner = FakeRunner()
    report = uninstall.run(uninstall.plan(world["home"], Choices(), env=world["env"]), runner=runner,
                           stop_servers=lambda: [world["alpha"]])
    assert not _held(runner, world["state"] / "java")
    assert world["state"] / "hub.json" in runner.deleted() and world["state"] / "tools" in runner.deleted()
    assert any("java" in line and "may still be running" in line for line in report.kept)


def test_the_shared_java_goes_when_every_server_stopped(world):
    runner = FakeRunner()
    uninstall.run(uninstall.plan(world["home"], Choices(), env=world["env"]), runner=runner, stop_servers=lambda: [])
    assert world["state"] in runner.deleted()


def test_a_server_that_didnt_stop_keeps_its_backups_kept_elsewhere(world, tmp_path):
    chosen = tmp_path / "backups-folder"
    for sid in ("alpha", "beta"):
        (chosen / sid).mkdir(parents=True)
        (world[sid] / "craft-conductor.toml").write_text(
            TOML + f'[backups]\ndir = {json.dumps(str(chosen / sid))}\n', encoding="utf-8")
    _hub(world, backups=chosen)
    runner = FakeRunner()
    uninstall.run(uninstall.plan(world["home"], Choices(servers=True, backups=True), env=world["env"]), runner=runner,
                  stop_servers=lambda: [world["alpha"]])
    assert not _held(runner, chosen / "alpha") and not _held(runner, world["alpha"])
    assert chosen / "beta" in runner.deleted() and world["beta"] in runner.deleted()


def test_when_stopping_the_servers_fails_outright_every_server_is_kept(world):
    runner = FakeRunner()

    def stop():
        raise RuntimeError("couldn't reach the servers")
    parts = uninstall.plan(world["home"], Choices(servers=True, backups=True, exports=True), env=world["env"])
    report = uninstall.run(parts, runner=runner, stop_servers=stop)
    assert not _held(runner, world["home"] / "servers")
    assert world["home"] / "exports" in runner.deleted() and world["state"] / "hub.json" in runner.deleted()
    assert any("couldn't reach the servers" in line for line in report.failed)


# ------------------------------------------------------------------ final review: only what Craft Conductor made (Critical 1)
class DeletingRunner(FakeRunner):
    """Really deletes, but only inside ``root`` (the test's temporary folder): for what's left after."""

    def __init__(self, root: Path, **kw):
        super().__init__(**kw)
        self.root = Path(root)

    def _mine(self, path) -> Path:
        assert _under(path, self.root), path
        return Path(path)

    def delete_tree(self, path):
        import shutil
        super().delete_tree(path)
        shutil.rmtree(self._mine(path))

    def delete_file(self, path):
        super().delete_file(path)
        os.unlink(self._mine(path))

    def remove_empty_folder(self, path):
        self.calls.append(("remove_empty_folder", Path(path)))
        os.rmdir(self._mine(path))


def test_a_server_dir_outside_its_server_folder_is_listed_never_deleted(world):
    documents = world["user"] / "Documents"
    (documents / "world").mkdir(parents=True)
    (documents / "taxes.pdf").write_bytes(b"%PDF")
    (world["alpha"] / "craft-conductor.toml").write_text(
        TOML.replace("[server]\n", f"[server]\ndir = {json.dumps(str(documents))}\n"), encoding="utf-8")
    parts = _parts(world, servers=True, backups=True)
    assert not any(_under(p, documents) or _under(documents, p) for p in parts["servers"].paths)
    assert str(documents) in (parts["servers"].manual or "")
    runner = FakeRunner()
    report = uninstall.run(list(parts.values()), runner=runner)
    assert not _held(runner, documents)
    assert any(str(documents) in line for line in report.manual)
    assert world["beta"] in runner.deleted() or world["home"] / "servers" in runner.deleted()


def test_a_shared_backups_folder_loses_only_the_backup_files(world, tmp_path):
    shared = tmp_path / "D_Backups"
    (shared / "holidays").mkdir(parents=True)
    (shared / "holiday.mov").write_bytes(b"mov")
    ours = [shared / "20260101-000000-alpha.tar.gz", shared / "20260101-000000-alpha.tar.gz.json",
            shared / "20260102-000000-alpha.tar.gz.part", shared / ".checks.json"]
    for p in ours:
        p.write_bytes(b"x")
    (world["alpha"] / "craft-conductor.toml").write_text(
        TOML + f'[backups]\ndir = {json.dumps(str(shared))}\n', encoding="utf-8")
    parts = _parts(world, backups=True)
    runner = FakeRunner()
    uninstall.run(list(parts.values()), runner=runner)
    assert shared not in runner.deleted()
    assert not _held(runner, shared / "holiday.mov") and not _held(runner, shared / "holidays")
    assert {p for p in runner.deleted() if _under(p, shared)} == set(ours)


def test_a_backups_folder_holding_only_backups_still_goes_whole(world, tmp_path):
    chosen = tmp_path / "backups-folder"
    (chosen / "alpha").mkdir(parents=True)
    (chosen / "alpha" / "alpha-1.tar.gz").write_bytes(b"backup")
    (chosen / "alpha" / "my-notes.txt").write_text("mine", encoding="utf-8")  # (its own folder there: whole)
    (world["alpha"] / "craft-conductor.toml").write_text(
        TOML + f'[backups]\ndir = {json.dumps(str(chosen / "alpha"))}\n', encoding="utf-8")
    _hub(world, backups=chosen)
    assert _parts(world, backups=True)["backups"].paths == [chosen]


def _added_server(world, folder: Path, photos: bool) -> Path:
    root = _server(folder)
    (root / "craft-conductor.lock.json").write_text("{}", encoding="utf-8")
    (root / "manual-downloads").mkdir()
    (root / ".craft-conductor").mkdir()
    (root / ".craft-conductor" / "daemon.log").write_text("log", encoding="utf-8")
    if photos:
        (root / "family-photos").mkdir()
        (root / "family-photos" / "beach.jpg").write_bytes(b"jpg")
    (world["state"] / "hub.json").write_text(json.dumps({"extra": [str(root)]}), encoding="utf-8")
    return root


def test_a_server_added_from_elsewhere_loses_only_its_own_files(world):
    added = _added_server(world, world["user"] / "Downloads" / "myserver", photos=True)
    parts = _parts(world, servers=True)
    runner = DeletingRunner(world["user"])
    uninstall.run(list(parts.values()), runner=runner)
    assert added not in runner.deleted()
    assert {p for p in runner.deleted() if _under(p, added)} == {
        added / "server", added / "craft-conductor.toml", added / "craft-conductor.lock.json",
        added / "manual-downloads", added / ".craft-conductor"}
    assert (added / "family-photos" / "beach.jpg").read_bytes() == b"jpg"
    assert sorted(p.name for p in added.iterdir()) == ["family-photos"]


def test_a_server_added_from_elsewhere_with_nothing_else_in_it_goes(world):
    added = _added_server(world, world["user"] / "Downloads" / "myserver", photos=False)
    runner = DeletingRunner(world["user"])
    report = uninstall.run(list(_parts(world, servers=True).values()), runner=runner)
    assert not added.exists() and (world["user"] / "Downloads").is_dir()
    assert ("remove_empty_folder", added) in runner.calls
    assert not report.failed


def test_a_server_added_from_elsewhere_is_kept_whole_unless_ticked(world):
    added = _added_server(world, world["user"] / "Downloads" / "myserver", photos=True)
    runner = FakeRunner()
    uninstall.run(list(_parts(world, backups=True, exports=True).values()), runner=runner)
    assert not _held(runner, added)


# ------------------------------------------------------------------ Task 2: the system parts
# Nothing here reaches the real router, Windows Firewall, registry, Tailscale or systemd: the fake
# runner answers every question about the computer, and the modules' own lookups are monkeypatched.
import base64
import dataclasses

from craft_conductor import service, tailscale, tunnels, upnp, urlhandler


class SystemFake(FakeRunner):
    """A fake runner that also answers what only the computer can tell (firewall rules, the registry,
    the router, a running cloudflared). ``codes``: exit code by program name (or "elevated")."""

    def __init__(self, *, rules=None, registry=(), router=(), processes=(), codes=None, raise_on=None, serving=None,
                 windows_rules=()):
        super().__init__()
        self.serving = serving  # (Tailscale Serve on? None: Tailscale can't say)
        self.windows_rules = list(windows_rules) if windows_rules is not None else None
        self.rules, self.registry, self.processes = rules, set(registry), set(processes)
        self.router = router  # None: no router answers; else the ports the router refuses to remove
        self.codes = codes or {}
        self.raise_on = raise_on

    def run(self, argv, *, elevated=False, detached=False):
        super().run(argv, elevated=elevated, detached=detached)
        name = argv[0].replace("\\", "/").rsplit("/", 1)[-1].lower()  # (a Windows path, on Linux too)
        if self.raise_on and self.raise_on in (name, "elevated" if elevated else None):
            raise OSError("the program couldn't be started")
        return self.codes.get("elevated" if elevated else name, 0)

    def firewall_rules(self):
        self.calls.append(("firewall_rules",))
        return self.rules

    def program_rules(self, programs):
        self.calls.append(("program_rules", list(programs)))
        return self.windows_rules

    def registry_has(self, key):
        self.calls.append(("registry_has", key))
        return key in self.registry

    def router_remove(self, ports):
        self.calls.append(("router_remove", list(ports)))
        if self.router is None:
            raise upnp.UpnpError("no router answered")
        return [(port, proto, "the router said no") for port, proto in ports if (port, proto) in self.router]

    def tailscale_serving(self, exe):
        self.calls.append(("tailscale_serving", exe))
        return self.serving() if callable(self.serving) else self.serving

    def stop_process(self, pid, exe):
        self.calls.append(("stop_process", pid, exe))
        return pid in self.processes

    def ran(self) -> list[list[str]]:
        return [c[1] for c in self.calls if c[0] == "run"]


def _hub_data(world, data: dict) -> None:
    (world["state"] / "hub.json").write_text(json.dumps(data), encoding="utf-8")


def _system_parts(world, runner, system="windows", monkeypatch=None, env=None) -> dict[str, list[uninstall.Part]]:
    if monkeypatch is not None:
        monkeypatch.setattr(uninstall, "_system", lambda: system)
    out: dict[str, list[uninstall.Part]] = {}
    for p in uninstall.plan(world["home"], Choices(), env=env or world["env"], runner=runner):
        out.setdefault(p.key, []).append(p)
    return out


def _one(parts, key, label_has="") -> uninstall.Part:
    [part] = [p for p in parts[key] if label_has.lower() in p.label.lower()]
    return part


def test_the_system_parts_come_first_in_the_fixed_order(world, monkeypatch):
    keys = [p.key for p in uninstall.plan(world["home"], Choices(), env=world["env"], runner=SystemFake())]
    for key in ("tunnels", "router", "firewall", "service", "invite"):
        assert key in keys, key
    first = [k for k in keys if k in ("tunnels", "router", "firewall", "service", "invite")]
    assert keys[:len(first)] == first
    assert keys.index("invite") < keys.index("exports")


# --- the router
def test_router_mappings_recorded_in_hub_json_are_removed_through_the_router(world, monkeypatch):
    _hub_data(world, {"upnp": {"enabled": True, "mapped": [[25565, "TCP"], [19132, "UDP"]]}})
    runner = SystemFake()
    router = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "router")
    assert router.present and "25565" in router.action and "19132" in router.action
    report = uninstall.run([router], runner=runner)
    assert ("router_remove", [(25565, "TCP"), (19132, "UDP")]) in runner.calls
    assert not report.failed and not report.manual
    assert any("25565" in line for line in report.removed)


def test_no_router_found_lists_the_ports_for_the_person(world, monkeypatch):
    _hub_data(world, {"upnp": {"enabled": False, "mapped": [[25565, "TCP"], [8767, "TCP"]]}})
    runner = SystemFake(router=None)
    report = uninstall.run([_one(_system_parts(world, runner, monkeypatch=monkeypatch), "router")], runner=runner)
    [line] = report.manual
    assert "TCP 25565" in line and "TCP 8767" in line and "router" in line.lower()


def test_ports_the_router_refused_are_listed_and_the_others_removed(world, monkeypatch):
    _hub_data(world, {"upnp": {"mapped": [[25565, "TCP"], [8767, "TCP"]]}})
    runner = SystemFake(router={(8767, "TCP")})
    report = uninstall.run([_one(_system_parts(world, runner, monkeypatch=monkeypatch), "router")], runner=runner)
    assert any("TCP 25565" in line for line in report.removed)
    [line] = report.manual
    assert "TCP 8767" in line and "25565" not in line


def test_a_runner_that_cant_reach_the_router_lists_the_ports(world, monkeypatch):
    _hub_data(world, {"upnp": {"mapped": [[25565, "TCP"]]}})
    runner = FakeRunner()  # (no router_remove: the router is never asked)
    report = uninstall.run([_one(_system_parts(world, runner, monkeypatch=monkeypatch), "router")], runner=runner)
    assert any("TCP 25565" in line for line in report.manual)


@pytest.mark.parametrize("hub", [{}, {"upnp": {"enabled": True, "mapped": []}}, {"upnp": {"mapped": "junk"}},
                                 {"upnp": {"mapped": [[0, "TCP"], [25565, "SCTP"], ["x", "TCP"]]}}])
def test_no_recorded_mappings_means_no_router_part(world, monkeypatch, hub):
    _hub_data(world, hub)
    runner = SystemFake()
    router = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "router")
    assert not router.present
    runner.calls.clear()  # (what planning asked)
    uninstall.run([router], runner=runner)
    assert runner.calls == []


# --- Windows Firewall
FIREWALL_RULE = "Craft Conductor: alpha (TCP 25565)"


def _script(argv: list[str]) -> str:
    return base64.b64decode(argv[argv.index("-EncodedCommand") + 1]).decode("utf-16-le")


def test_the_firewall_rules_are_removed_with_one_administrator_prompt(world, monkeypatch):
    runner = SystemFake(rules=[FIREWALL_RULE])
    fw = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "firewall")
    assert fw.present and "administrator" in fw.action
    report = uninstall.run([fw], runner=runner)
    [call] = [c for c in runner.calls if c[0] == "run"]
    _, argv, elevated, detached = call
    assert elevated and not detached and argv[0].replace("\\", "/").lower().endswith("system32/windowspowershell/v1.0/powershell.exe")
    script = _script(argv)
    assert FIREWALL_RULE in script and "'Craft Conductor'" in script
    assert not report.failed and not report.manual and report.removed


def test_the_firewall_prompt_answered_no_lists_the_command(world, monkeypatch):
    runner = SystemFake(rules=[FIREWALL_RULE], codes={"elevated": uninstall.DECLINED})
    report = uninstall.run([_one(_system_parts(world, runner, monkeypatch=monkeypatch), "firewall")], runner=runner)
    assert not report.removed
    assert any("craft-conductor firewall remove" in line for line in report.manual)


def test_the_progress_doesnt_tick_firewall_rules_left_by_a_no(world, monkeypatch):
    """#408: the administrator prompt answered No: the progress list shows it wasn't done, not a tick."""
    runner = SystemFake(rules=[FIREWALL_RULE], codes={"elevated": uninstall.DECLINED})
    seen = []
    uninstall.run([_one(_system_parts(world, runner, monkeypatch=monkeypatch), "firewall")], runner=runner,
                  progress=lambda key, label, status: seen.append((key, status)))
    assert seen == [("firewall", "working"), ("firewall", "left")]


def test_the_firewall_removal_failing_is_reported_with_the_command(world, monkeypatch):
    runner = SystemFake(rules=[FIREWALL_RULE], codes={"elevated": 1})
    report = uninstall.run([_one(_system_parts(world, runner, monkeypatch=monkeypatch), "firewall")], runner=runner)
    assert report.failed and any("craft-conductor firewall remove" in line for line in report.manual)


JAVA_RULE = r"TCP Query User{0A1B2C3D-0000-4000-8000-000000000001}C:\...\java.exe"


def _java_exe(world) -> Path:
    java = world["state"] / "java" / "21" / "jdk-21.0.5+11-jre" / "bin" / "java.exe"
    java.parent.mkdir(parents=True)
    java.write_bytes(b"MZ")
    return java


def test_windows_own_rules_for_the_program_and_its_java_are_removed_too(world, monkeypatch):
    """#407: Windows' "Query User" rules for Craft Conductor's program and its Java go with them."""
    java = _java_exe(world)
    monkeypatch.setattr(uninstall, "_frozen", lambda: True)
    exe = world["user"] / "Downloads" / "craft-conductor-windows-x64.exe"
    monkeypatch.setattr(uninstall, "_executable", lambda: str(exe))
    runner = SystemFake(rules=[FIREWALL_RULE], windows_rules=[JAVA_RULE])
    fw = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "firewall")
    [asked] = [c[1] for c in runner.calls if c[0] == "program_rules"]
    assert str(exe) in asked and str(java) in asked
    assert JAVA_RULE in fw.action
    report = uninstall.run([fw], runner=runner)
    [argv] = runner.ran()
    script = _script(argv)
    assert f"Get-NetFirewallApplicationFilter -Program '{java}'" in script and f"-Program '{exe}'" in script
    assert FIREWALL_RULE in script and report.removed and not report.failed


def test_windows_own_rules_alone_make_a_firewall_part(world, monkeypatch):
    java = _java_exe(world)
    runner = SystemFake(rules=[], windows_rules=[JAVA_RULE])
    fw = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "firewall")
    assert fw.present
    uninstall.run([fw], runner=runner)
    script = _script(runner.ran()[0])
    assert f"-Program '{java}'" in script and "-DisplayName" not in script


def test_windows_rules_that_cant_be_read_are_removed_by_program(world, monkeypatch):
    java = _java_exe(world)
    runner = SystemFake(rules=[], windows_rules=None)
    fw = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "firewall")
    assert fw.present
    uninstall.run([fw], runner=runner)
    assert f"-Program '{java}'" in _script(runner.ran()[0])


def test_no_rules_for_its_java_means_its_java_isnt_touched(world, monkeypatch):
    _java_exe(world)
    runner = SystemFake(rules=[FIREWALL_RULE], windows_rules=[])
    uninstall.run([_one(_system_parts(world, runner, monkeypatch=monkeypatch), "firewall")], runner=runner)
    assert "Get-NetFirewallApplicationFilter" not in _script(runner.ran()[0])


def test_the_windows_rules_for_a_program_are_found_by_its_path():
    from craft_conductor import firewall
    state = {"rules": [
        {"name": "TCP Query User{1}", "group": "", "program": r"C:\Users\Me\Java\BIN\java.exe"},
        {"name": "Theirs", "group": "", "program": r"C:\Other\java.exe"},
        {"name": "Craft Conductor: a (TCP 25565)", "group": "Craft Conductor", "program": "Any"}]}
    assert firewall.program_rules(state, [r"c:\users\me\java\bin\java.exe"]) == ["TCP Query User{1}"]


def test_no_firewall_rules_means_no_prompt(world, monkeypatch):
    runner = SystemFake(rules=[])
    fw = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "firewall")
    assert not fw.present
    uninstall.run([fw], runner=runner)
    assert runner.ran() == []


def test_firewall_rules_that_cant_be_read_are_removed_by_their_group(world, monkeypatch):
    runner = SystemFake(rules=None)  # (Windows couldn't say)
    fw = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "firewall")
    assert fw.present
    uninstall.run([fw], runner=runner)
    [argv] = runner.ran()
    script = _script(argv)
    assert "-Group 'Craft Conductor'" in script and "Remove-NetFirewallRule" in script


@pytest.mark.parametrize("system", ["linux", "darwin"])
def test_there_is_no_firewall_part_off_windows(world, monkeypatch, system):
    runner = SystemFake(rules=[FIREWALL_RULE])
    fw = _one(_system_parts(world, runner, system=system, monkeypatch=monkeypatch), "firewall")
    assert not fw.present and ("firewall_rules",) not in runner.calls


# --- Tailscale and the Cloudflare quick tunnel
TS = r"C:\Program Files\Tailscale\tailscale.exe"


@pytest.mark.parametrize("funnel", [False, True])
def test_tailscale_serve_set_by_craft_conductor_is_switched_off(world, monkeypatch, funnel):
    _hub_data(world, {"tunnels": {"tailscale": {"port": 20001, "name": "pc.example.ts.net", "funnel": funnel}}})
    monkeypatch.setattr(tailscale, "exe", lambda: TS)
    runner = SystemFake()
    part = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "tunnels", "tailscale")
    assert part.present
    report = uninstall.run([part], runner=runner)
    expected = ([[TS, "funnel", "--https=443", "off"]] if funnel else []) + [[TS, "serve", "--https=443", "off"]]
    assert runner.ran() == expected
    assert report.removed and not report.failed


def test_tailscale_not_installed_means_no_tailscale_part(world, monkeypatch):
    _hub_data(world, {"tunnels": {"tailscale": {"port": 20001, "name": "pc.example.ts.net", "funnel": False}}})
    monkeypatch.setattr(tailscale, "exe", lambda: None)
    runner = SystemFake()
    part = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "tunnels", "tailscale")
    assert not part.present
    runner.calls.clear()  # (what planning asked)
    uninstall.run([part], runner=runner)
    assert runner.calls == []


def test_tailscale_never_set_up_means_no_tailscale_part(world, monkeypatch):
    seen = []
    monkeypatch.setattr(tailscale, "exe", lambda: seen.append(1) or TS)
    part = _one(_system_parts(world, SystemFake(), monkeypatch=monkeypatch), "tunnels", "tailscale")
    assert not part.present and not seen


def test_tailscale_failing_to_switch_off_says_what_to_run(world, monkeypatch):
    _hub_data(world, {"tunnels": {"tailscale": {"port": 20001, "name": "pc.example.ts.net", "funnel": False}}})
    monkeypatch.setattr(tailscale, "exe", lambda: TS)
    runner = SystemFake(codes={"tailscale.exe": 1})
    report = uninstall.run([_one(_system_parts(world, runner, monkeypatch=monkeypatch), "tunnels", "tailscale")],
                           runner=runner)
    assert report.failed and any("tailscale serve --https=443 off" in line for line in report.manual)


def test_tailscale_serve_already_off_is_nothing_to_do(world, monkeypatch):
    """#415: Serve switched off by hand (`tailscale serve reset`): nothing here, no failure."""
    _hub_data(world, {"tunnels": {"tailscale": {"port": 20001, "name": "pc.example.ts.net", "funnel": False}}})
    monkeypatch.setattr(tailscale, "exe", lambda: TS)
    runner = SystemFake(serving=False, codes={"tailscale.exe": 1})
    part = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "tunnels", "tailscale")
    assert not part.present and part.action == "nothing here"
    report = uninstall.run([part], runner=runner)
    assert runner.ran() == [] and not report.failed and not report.manual


def test_tailscale_serve_gone_off_by_the_time_its_switched_off_isnt_a_failure(world, monkeypatch):
    _hub_data(world, {"tunnels": {"tailscale": {"port": 20001, "name": "pc.example.ts.net", "funnel": False}}})
    monkeypatch.setattr(tailscale, "exe", lambda: TS)
    answers = iter([True, False])  # (on when planned; off when the switch-off failed)
    runner = SystemFake(serving=lambda: next(answers), codes={"tailscale.exe": 1})
    part = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "tunnels", "tailscale")
    assert part.present
    report = uninstall.run([part], runner=runner)
    assert not report.failed and not report.manual
    assert any("already switched off" in line for line in report.removed)


@pytest.mark.parametrize("stdout, expected", [
    ("", False), ("{}", False), ('{"TCP": {}, "Web": {}}', False),
    ('{"TCP": {"443": {"HTTPS": true}}, "Web": {"pc.example.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:20001"}}}}}', True),
    ("not json", None), ("[]", None)])
def test_tailscale_serve_status_is_read(stdout, expected):
    assert tailscale.serves_https(stdout) is expected


def test_a_running_cloudflare_tunnel_is_stopped(world, monkeypatch):
    exe = str(world["state"] / "tools" / "cloudflared.exe")
    (world["state"] / "tools" / "cloudflared.pid").write_text(json.dumps({"pid": 4242, "exe": exe}))
    runner = SystemFake(processes={4242})
    part = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "tunnels", "cloudflare")
    assert part.present
    report = uninstall.run([part], runner=runner)
    assert ("stop_process", 4242, exe) in runner.calls
    assert report.removed and not report.failed


@pytest.mark.parametrize("pid_file", [None, "not json", json.dumps({"pid": "x"})])
def test_no_recorded_cloudflare_tunnel_means_no_cloudflare_part(world, monkeypatch, pid_file):
    if pid_file is not None:
        (world["state"] / "tools" / "cloudflared.pid").write_text(pid_file)
    part = _one(_system_parts(world, SystemFake(), monkeypatch=monkeypatch), "tunnels", "cloudflare")
    assert not part.present


def test_tunnels_recorded_cloudflared_reads_the_pid_file(tmp_path):
    assert tunnels.recorded_cloudflared(tmp_path) is None
    (tmp_path / "cloudflared.pid").write_text(json.dumps({"pid": 7, "exe": "/x/cloudflared"}))
    assert tunnels.recorded_cloudflared(tmp_path) == (7, "/x/cloudflared")


def test_tailscale_unserve_commands_switch_off_funnel_first():
    assert tailscale.unserve_commands(False) == [["serve", "--https=443", "off"]]
    assert tailscale.unserve_commands(True) == [["funnel", "--https=443", "off"], ["serve", "--https=443", "off"]]


# --- the background service (Linux)
def _units(world, tmp_path, monkeypatch, user="steve"):
    """Linux, with the person's systemd user folder and the lingering folder in the temporary home."""
    config = tmp_path / "config"
    linger = tmp_path / "linger"
    linger.mkdir()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setattr(uninstall, "LINGER", linger)
    monkeypatch.setattr(uninstall, "_euid", lambda: 1000)
    _system_units(monkeypatch, tmp_path / "etc")
    env = {**world["env"], "USER": user}
    return config / "systemd" / "user", linger, env


def _system_units(monkeypatch, where: Path):
    """service.plan with its system folder (/etc/systemd/system) moved into the temporary home."""
    real = service.plan

    def plan(root, system=None, home=None, panel=False):
        p = real(root, system, home, panel)
        return dataclasses.replace(p, path=where / p.name) if p.system else p
    monkeypatch.setattr(service, "plan", plan)


def _install_unit(root: Path, panel=False, system=False) -> Path:
    p = service.plan(root, system, panel=panel)
    p.path.parent.mkdir(parents=True, exist_ok=True)
    p.path.write_text(p.text)
    return p.path


def test_the_panel_and_server_services_are_removed_and_lingering_switched_off(world, tmp_path, monkeypatch):
    folder, linger, env = _units(world, tmp_path, monkeypatch)
    panel = _install_unit(world["home"], panel=True)
    alpha = _install_unit(world["alpha"])
    (linger / "steve").write_text("")
    runner = SystemFake()
    part = _one(_system_parts(world, runner, system="linux", monkeypatch=monkeypatch, env=env), "service")
    assert part.present and "craft_conductor.service" in part.action and alpha.name in part.action
    report = uninstall.run([part], runner=runner)
    ran = runner.ran()
    assert ["systemctl", "--user", "disable", "--now", "craft_conductor.service"] in ran
    assert ["systemctl", "--user", "disable", "--now", alpha.name] in ran
    assert ["loginctl", "disable-linger", "steve"] in ran
    assert not panel.exists() and not alpha.exists()
    assert not report.failed and len(report.removed) >= 2


class InsideUnit(SystemFake):
    """Craft Conductor running as its own service (the panel's unit): what systemd says this process is in."""

    def own_unit(self):
        self.calls.append(("own_unit",))
        return "craft_conductor.service"


def test_the_panels_own_service_is_disabled_without_stopping_the_uninstall(world, tmp_path, monkeypatch):
    """R15: run from the control panel running as the service, `disable --now` would stop the panel
    half-way through: its own unit is disabled and removed without stopping it (it ends when Craft
    Conductor closes, at the end), and lingering, which would end it too, is left for the person."""
    folder, linger, env = _units(world, tmp_path, monkeypatch)
    panel = _install_unit(world["home"], panel=True)
    alpha = _install_unit(world["alpha"])
    (linger / "steve").write_text("")
    runner = InsideUnit()
    part = _one(_system_parts(world, runner, system="linux", monkeypatch=monkeypatch, env=env), "service")
    report = uninstall.run([part], runner=runner)
    ran = runner.ran()
    assert ["systemctl", "--user", "disable", "craft_conductor.service"] in ran
    assert ["systemctl", "--user", "disable", "--now", "craft_conductor.service"] not in ran
    assert ["systemctl", "--user", "disable", "--now", alpha.name] in ran  # (a server's own unit still stops)
    assert ran[-1] == ["systemctl", "--user", "daemon-reload"]  # (nothing after the panel's own unit)
    assert not any(argv[0] == "loginctl" for argv in ran)
    assert not panel.exists() and not alpha.exists()
    assert any("craft_conductor.service" in line and "closes" in line for line in report.removed)
    assert any("loginctl disable-linger steve" in line for line in report.manual)
    assert not report.failed


def test_the_worlds_count_and_the_empty_home_are_the_modules_own(world, tmp_path, monkeypatch):
    """Shared by the command and the page (the second confirmation, and the folder left empty)."""
    assert uninstall.what_goes(world["home"], world["env"]) == (["alpha", "beta"], 2)
    empty = tmp_path / "me" / "craft-conductor"
    empty.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "me"))
    assert "deleted the empty folder" in uninstall.remove_empty_home(empty.resolve())
    assert not empty.exists()
    other = tmp_path / "elsewhere"
    other.mkdir()
    assert uninstall.remove_empty_home(other) is None and other.exists()


def test_lingering_is_left_on_when_other_units_use_it(world, tmp_path, monkeypatch):
    folder, linger, env = _units(world, tmp_path, monkeypatch)
    _install_unit(world["home"], panel=True)
    (folder / "syncthing.service").write_text("[Service]\n")
    (linger / "steve").write_text("")
    runner = SystemFake()
    uninstall.run([_one(_system_parts(world, runner, system="linux", monkeypatch=monkeypatch, env=env), "service")],
                  runner=runner)
    assert not any(argv[0] == "loginctl" for argv in runner.ran())


def test_a_unit_of_the_same_name_for_another_folder_is_not_touched(world, tmp_path, monkeypatch):
    folder, linger, env = _units(world, tmp_path, monkeypatch)
    other = _install_unit(tmp_path / "elsewhere" / "alpha")  # (same file name: craft-conductor-alpha.service)
    assert other.name == service.unit_name(world["alpha"])
    runner = SystemFake()
    part = _one(_system_parts(world, runner, system="linux", monkeypatch=monkeypatch, env=env), "service")
    assert not part.present
    uninstall.run([part], runner=runner)
    assert other.exists() and runner.calls == []


def test_a_system_service_needs_root_so_it_is_listed_with_the_commands(world, tmp_path, monkeypatch):
    folder, linger, env = _units(world, tmp_path, monkeypatch)
    unit = _install_unit(world["home"], panel=True, system=True)
    runner = SystemFake()
    part = _one(_system_parts(world, runner, system="linux", monkeypatch=monkeypatch, env=env), "service")
    assert part.present
    report = uninstall.run([part], runner=runner)
    assert unit.exists() and runner.ran() == []
    [line] = report.manual
    assert "sudo systemctl disable --now craft_conductor.service" in line and str(unit) in line


def test_a_system_service_is_removed_when_running_as_root(world, tmp_path, monkeypatch):
    folder, linger, env = _units(world, tmp_path, monkeypatch)
    monkeypatch.setattr(uninstall, "_euid", lambda: 0)
    unit = _install_unit(world["home"], panel=True, system=True)
    runner = SystemFake()
    report = uninstall.run([_one(_system_parts(world, runner, system="linux", monkeypatch=monkeypatch, env=env),
                                 "service")], runner=runner)
    assert not unit.exists()
    assert ["systemctl", "disable", "--now", "craft_conductor.service"] in runner.ran()
    assert not report.failed and not report.manual


@pytest.mark.parametrize("system", ["windows", "darwin"])
def test_there_is_no_service_part_off_linux(world, tmp_path, monkeypatch, system):
    folder, linger, env = _units(world, tmp_path, monkeypatch)
    _install_unit(world["home"], panel=True)
    part = _one(_system_parts(world, SystemFake(), system=system, monkeypatch=monkeypatch, env=env), "service")
    assert not part.present


def test_the_service_runner_adapter_is_shaped_like_subprocess_run():
    runner = SystemFake(codes={"systemctl": 5})
    proc = uninstall.subprocess_runner(runner)(["systemctl", "--user", "daemon-reload"], capture_output=True, text=True)
    assert proc.returncode == 5 and proc.stdout == "" and proc.stderr == ""
    assert runner.ran() == [["systemctl", "--user", "daemon-reload"]]


# --- the invite link handler
def test_unregister_removes_exactly_the_windows_key():
    runner = SystemFake()
    urlhandler.unregister(runner, system="windows")
    assert runner.calls == [("registry_delete", "HKCU\\Software\\Classes\\craft-conductor")]


def test_unregister_removes_exactly_the_linux_desktop_file(tmp_path):
    entry = tmp_path / "data" / "applications" / "craft-conductor-invite.desktop"
    entry.parent.mkdir(parents=True)
    entry.write_text("[Desktop Entry]\n")
    (entry.parent / "other.desktop").write_text("[Desktop Entry]\n")
    runner = SystemFake()
    urlhandler.unregister(runner, system="linux", env={"XDG_DATA_HOME": str(tmp_path / "data")})
    assert runner.calls == [("delete_file", entry)]


def test_unregister_does_nothing_on_a_mac():
    runner = SystemFake()
    assert urlhandler.unregister(runner, system="darwin") is None
    assert runner.calls == []


def test_the_invite_handler_part_on_windows(world, monkeypatch):
    key = "HKCU\\Software\\Classes\\craft-conductor"
    runner = SystemFake(registry={key})
    part = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "invite")
    assert part.present
    report = uninstall.run([part], runner=runner)
    assert ("registry_delete", key) in runner.calls and report.removed
    absent = _one(_system_parts(world, SystemFake(), monkeypatch=monkeypatch), "invite")
    assert not absent.present


def test_the_invite_handler_part_on_linux(world, tmp_path, monkeypatch):
    entry = world["user"] / ".local" / "share" / "applications" / "craft-conductor-invite.desktop"
    runner = SystemFake()
    assert not _one(_system_parts(world, runner, system="linux", monkeypatch=monkeypatch), "invite").present
    entry.parent.mkdir(parents=True)
    entry.write_text("[Desktop Entry]\n")
    part = _one(_system_parts(world, runner, system="linux", monkeypatch=monkeypatch), "invite")
    assert part.present
    uninstall.run([part], runner=runner)
    assert ("delete_file", entry) in runner.calls


def test_there_is_no_invite_handler_on_a_mac(world, monkeypatch):
    assert not _one(_system_parts(world, SystemFake(), system="darwin", monkeypatch=monkeypatch), "invite").present


# --- what's listed for the person, and one part failing
def test_what_craft_conductor_cant_reach_is_listed_for_the_person(world, monkeypatch):
    runner = SystemFake()
    listed = _one(_system_parts(world, runner, monkeypatch=monkeypatch), "listed")
    assert listed.present
    report = uninstall.run([listed], runner=runner)
    text = " ".join(report.manual)
    for word in ("Tailscale", "playit.gg", "phone", "browser", "SSH", "Docker"):
        assert word in text, word
    assert [c for c in runner.calls if c[0] not in ("firewall_rules", "registry_has")] == []


def test_a_system_part_failing_doesnt_stop_the_rest(world, monkeypatch):
    _hub_data(world, {"upnp": {"mapped": [[25565, "TCP"]]}})
    runner = SystemFake(rules=[FIREWALL_RULE], raise_on="elevated", registry={"HKCU\\Software\\Classes\\craft-conductor"})
    monkeypatch.setattr(uninstall, "_system", lambda: "windows")
    report = uninstall.run(uninstall.plan(world["home"], Choices(), env=world["env"], runner=runner), runner=runner)
    assert any("Firewall" in line for line in report.failed)
    assert ("router_remove", [(25565, "TCP")]) in runner.calls
    assert ("registry_delete", "HKCU\\Software\\Classes\\craft-conductor") in runner.calls
    assert world["state"] in runner.deleted()


# --- the real runner's own questions, with the modules monkeypatched (no router, no processes)
def test_the_system_runner_removes_router_ports_through_upnp(monkeypatch):
    removed = []
    gw = upnp.Gateway("http://192.168.1.1/ctl", upnp.SERVICES[0], "192.168.1.5")

    def remove(g, port, proto="TCP"):
        if port == 8767:
            raise upnp.UpnpError("the router said no")
        removed.append((g, port, proto))
    monkeypatch.setattr(upnp, "find", lambda timeout=3.0: gw)
    monkeypatch.setattr(upnp, "remove", remove)
    failed = uninstall.SystemRunner().router_remove([(25565, "TCP"), (8767, "TCP")])
    assert removed == [(gw, 25565, "TCP")]
    assert failed == [(8767, "TCP", "the router said no")]


def test_the_system_runner_stops_only_that_cloudflared(monkeypatch):
    killed = []
    monkeypatch.setattr(tunnels.peer, "program_file", lambda pid: r"C:\cc\tools\cloudflared.exe" if pid == 7 else "")
    monkeypatch.setattr(tunnels.os, "kill", lambda pid, sig: killed.append(pid))
    runner = uninstall.SystemRunner()
    assert runner.stop_process(7, r"c:\CC\tools\cloudflared.exe") is True
    assert runner.stop_process(8, r"C:\cc\tools\cloudflared.exe") is False
    assert killed == [7]


def test_the_system_runner_reads_only_craft_conductors_firewall_rules(monkeypatch):
    from craft_conductor import firewall
    state = {"rules": [
        {"name": FIREWALL_RULE, "group": "Craft Conductor", "action": 2, "protocol": "TCP", "ports": ["25565"]},
        {"name": "Someone else's", "group": "Other", "action": 2, "protocol": "TCP", "ports": ["80"]}]}
    monkeypatch.setattr(firewall, "available", lambda: True)
    monkeypatch.setattr(firewall, "read", lambda timeout=30, fresh=False: state)
    assert uninstall.SystemRunner().firewall_rules() == [FIREWALL_RULE]
    monkeypatch.setattr(firewall, "read", lambda timeout=30, fresh=False: None)
    assert uninstall.SystemRunner().firewall_rules() is None


# ------------------------------------------------------------------ games in launchers (Task 3)
from craft_conductor import join as joinmod  # noqa: E402
from craft_conductor import launchers as launchersmod  # noqa: E402

GAME_MARK = joinmod.MANIFEST  # (what join.sync_mods writes in every game folder it makes)


class GameRunner(FakeRunner):
    """Also answers whether a launcher is open, and writes a launcher's file, only inside ``root``
    (the test's temporary folder)."""

    def __init__(self, root: Path, running=(), **kw):
        super().__init__(**kw)
        self.root, self.running = Path(root), set(running)

    def launcher_running(self, key):
        self.calls.append(("launcher_running", key))
        return key in self.running

    def write_text(self, path, text):
        assert str(Path(path).resolve()).lower().startswith(str(self.root.resolve()).lower()), path
        self.calls.append(("write_text", Path(path)))
        Path(path).write_text(text, encoding="utf-8")


def _game_folder(folder: Path, worlds=("World",)) -> Path:
    (folder / "mods").mkdir(parents=True)
    (folder / "mods" / "sodium.jar").write_bytes(b"jar")
    (folder / GAME_MARK).write_text('{"mods": ["sodium.jar"]}', encoding="utf-8")
    for w in worlds:
        (folder / "saves" / w).mkdir(parents=True)
        (folder / "saves" / w / "level.dat").write_bytes(b"level")
    return folder


def _version(versions: Path, vid: str) -> Path:
    (versions / vid).mkdir(parents=True)
    (versions / vid / f"{vid}.json").write_text(json.dumps({"id": vid, "inheritsFrom": "1.21.1"}), encoding="utf-8")
    return versions / vid


@pytest.fixture
def games(world, tmp_path, monkeypatch):
    """The person's launchers, in the temporary folder: the Minecraft Launcher with two installations
    Craft Conductor made (a friend's server, a single-player game), the person's own, one named like
    Craft Conductor's that points elsewhere, and one from before the rename (mcsm-); Prism with
    Craft Conductor's instance, the person's own and an unmarked one; the Modrinth App."""
    roaming = world["user"] / "AppData" / "Roaming"
    mc = roaming / ".minecraft"
    ours = mc / "craft-conductor"
    alpha = _game_folder(ours / "alpha", worlds=("Survival", "Creative"))
    sky = _game_folder(ours / "sky")
    (ours / "servers.json").write_text('{"0123456789abcdef": "alpha"}', encoding="utf-8")
    (ours / "invites.json").write_text("[]", encoding="utf-8")
    (ours / "extras").mkdir()
    (ours / "extras" / "alpha.json").write_text('{"items": []}', encoding="utf-8")
    (ours / ".craft-conductor" / "java" / "21").mkdir(parents=True)
    versions = mc / "versions"
    _version(versions, "craft-conductor-alpha")
    _version(versions, "craft-conductor-sky")
    _version(versions, "craft-conductor-moved")
    _version(versions, "fabric-loader-0.16.9-1.21.1")
    _version(versions, "mcsm-old")
    (mc / "mcsm" / "old").mkdir(parents=True)
    (world["user"] / "mine").mkdir()
    profiles = {
        "profiles": {
            "4f1c0e0a2b": {"name": "My own", "type": "custom", "gameDir": str(world["user"] / "mine"),
                           "lastVersionId": "fabric-loader-0.16.9-1.21.1", "created": "2026-01-01T00:00:00.000Z"},
            "craft-conductor-alpha": {"name": "Alpha", "type": "custom", "gameDir": str(alpha),
                                      "lastVersionId": "craft-conductor-alpha", "javaArgs": "-Xmx4G -XX:+UseG1GC"},
            "craft-conductor-sky": {"name": "Sky", "type": "custom", "gameDir": str(sky),
                                    "lastVersionId": "craft-conductor-sky", "icon": "Grass"},
            "craft-conductor-moved": {"name": "Moved", "type": "custom", "gameDir": str(world["user"] / "elsewhere"),
                                      "lastVersionId": "craft-conductor-moved"},
            "mcsm-old": {"name": "Old one", "type": "custom", "gameDir": str(mc / "mcsm" / "old"),
                         "lastVersionId": "mcsm-old"},
            "latest-release": {"name": "", "type": "latest-release", "lastVersionId": "latest-release"},
        },
        "settings": {"locale": "en-us", "keepLauncherOpen": True, "crashAssistance": False},
        "version": 3,
    }
    (mc / "launcher_profiles.json").write_text(json.dumps(profiles, indent=2), encoding="utf-8")
    (mc / "launcher_profiles.json.craft-conductor-backup").write_text("{}", encoding="utf-8")
    prism = roaming / "PrismLauncher"
    instances = prism / "instances"
    p_alpha = instances / "craft-conductor-alpha"
    _game_folder(p_alpha / ".minecraft")
    (p_alpha / "instance.cfg").write_text("[General]\nname=Alpha\n", encoding="utf-8")
    (instances / "My Pack" / ".minecraft").mkdir(parents=True)
    (instances / "My Pack" / "instance.cfg").write_text("[General]\nname=My Pack\n", encoding="utf-8")
    (instances / "craft-conductor-nomark").mkdir()
    (instances / "craft-conductor-nomark" / "instance.cfg").write_text("[General]\nname=No mark\n", encoding="utf-8")
    modrinth = roaming / "ModrinthApp"
    (modrinth / "profiles" / "Sky").mkdir(parents=True)
    sp = world["state"] / "singleplayer"
    sp.mkdir()
    (sp / "a1b2c3d4e5f6.json").write_text(json.dumps({"id": "a1b2c3d4e5f6", "name": "Sky", "created": 1,
                                                       "launchers": ["minecraft", "modrinth"]}), encoding="utf-8")
    # (the launchers are found here, never in this computer's real folders)
    monkeypatch.setattr(joinmod, "minecraft_dir", lambda *a, **k: mc)
    monkeypatch.setattr(launchersmod, "prism_dirs", lambda *a, **k: [prism])
    monkeypatch.setattr(launchersmod, "modrinth_dirs", lambda *a, **k: [modrinth])
    monkeypatch.setattr(launchersmod, "curseforge_dirs", lambda *a, **k: [world["user"] / "no-curseforge"])
    return {**world, "mc": mc, "ours": ours, "alpha_game": alpha, "sky_game": sky, "versions": versions,
            "prism": prism, "instances": instances, "p_alpha": p_alpha, "modrinth": modrinth,
            "profiles_text": (mc / "launcher_profiles.json").read_text(encoding="utf-8")}


def _games_parts(where, **choices) -> list[uninstall.Part]:
    return [p for p in uninstall.plan(where["home"], Choices(**choices), env=where["env"]) if p.key == "games"]


def _profiles(games, name="launcher_profiles.json") -> dict:
    return json.loads((games["mc"] / name).read_text(encoding="utf-8"))


def _under(path: Path, folder: Path) -> bool:
    """``path`` is ``folder`` or inside it (as written, ignoring case)."""
    p, f = os.path.normcase(os.path.abspath(path)), os.path.normcase(os.path.abspath(folder))
    return p == f or p.startswith(f.rstrip("\\/") + os.sep)


def test_games_are_kept_unless_ticked(games):
    parts = _games_parts(games)
    assert parts and all(p.kept for p in parts if p.present)
    text = " ".join(p.action for p in parts)
    assert "Alpha" in text and "Sky" in text
    runner = GameRunner(games["user"], running=())
    report = uninstall.run(parts, runner=runner)
    assert runner.calls == []
    assert any("Alpha" in line for line in report.kept)
    assert (games["mc"] / "launcher_profiles.json").read_text(encoding="utf-8") == games["profiles_text"]


def test_kept_games_are_never_deleted_with_a_folder_around_them(games):
    inv = uninstall._inventory(games["home"], Choices(), games["env"], None)
    uninstall.BUILDERS["games"](inv)
    assert any(uninstall._same(k, games["alpha_game"]) for k in inv.keep)
    assert any(uninstall._same(k, games["p_alpha"]) for k in inv.keep)


def test_ticked_removes_only_the_recorded_installations(games):
    runner = GameRunner(games["user"], running=())
    report = uninstall.run(_games_parts(games, games=True), runner=runner)
    assert report.failed == []
    profiles = _profiles(games)["profiles"]
    before = json.loads(games["profiles_text"])
    # Craft Conductor's two recorded installations are gone; everything else is exactly as it was
    assert "craft-conductor-alpha" not in profiles and "craft-conductor-sky" not in profiles
    for key in ("4f1c0e0a2b", "craft-conductor-moved", "mcsm-old", "latest-release"):
        assert profiles[key] == before["profiles"][key], key
    assert list(profiles) == [k for k in before["profiles"] if k in profiles]  # (the order kept too)
    after = _profiles(games)
    assert {k: v for k, v in after.items() if k != "profiles"} == {k: v for k, v in before.items() if k != "profiles"}
    deleted = set(runner.deleted())
    mc, versions = games["mc"], games["versions"]
    assert deleted == {
        games["ours"],  # (it holds nothing but Craft Conductor's games and notes)
        versions / "craft-conductor-alpha", versions / "craft-conductor-sky",
        mc / "launcher_profiles.json.craft-conductor-backup",
        games["p_alpha"],
    }
    assert [p.name for p in mc.iterdir() if p.name.endswith(".tmp")] == []
    lines = " ".join(report.removed)
    assert "Alpha" in lines and "Sky" in lines


def test_an_unrecorded_or_older_install_is_listed_never_guessed(games):
    runner = GameRunner(games["user"], running=())
    report = uninstall.run(_games_parts(games, games=True), runner=runner)
    deleted = runner.deleted()
    for kept in (games["versions"] / "craft-conductor-moved", games["versions"] / "mcsm-old", games["mc"] / "mcsm",
                 games["user"] / "elsewhere", games["instances"] / "craft-conductor-nomark",
                 games["instances"] / "My Pack", games["user"] / "mine",
                 games["versions"] / "fabric-loader-0.16.9-1.21.1", games["modrinth"]):
        assert not any(_under(kept, d) or _under(d, kept) for d in deleted), kept
    manual = " ".join(report.manual)
    assert "Moved" in manual  # (named like Craft Conductor's, but its folder isn't the one it made)
    assert "mcsm" in manual and "Old one" in manual  # (from before the rename)
    assert "craft-conductor-nomark" in manual  # (a Prism instance without Craft Conductor's mark)
    assert "Modrinth App" in manual and "Sky" in manual  # (the app made that profile itself: no record)


def _loader_game(games, vid="fabric-loader-0.20.1-26.3", recorded=True) -> Path:
    """Sky's version built on a loader version (``recorded``: one Craft Conductor put there)."""
    loader = _version(games["versions"], vid)
    (games["versions"] / "craft-conductor-sky" / "craft-conductor-sky.json").write_text(
        json.dumps({"id": "craft-conductor-sky", "inheritsFrom": vid}), encoding="utf-8")
    if recorded:
        joinmod._record_loader(games["mc"], vid)
    return loader


def test_a_loader_version_craft_conductor_installed_goes_with_its_games(games):
    """#401: the Fabric version it put in the launcher for a single-player game goes with it."""
    loader = _loader_game(games)
    runner = GameRunner(games["user"], running=())
    report = uninstall.run(_games_parts(games, games=True), runner=runner)
    assert loader in runner.deleted()
    assert any(str(loader) in line for line in report.removed)
    assert games["versions"] / "fabric-loader-0.16.9-1.21.1" not in runner.deleted()  # (not recorded: someone else's)


def test_a_loader_version_something_else_uses_stays(games):
    loader = _loader_game(games)
    mine = _version(games["versions"], "my-own-on-it")
    (mine / "my-own-on-it.json").write_text(json.dumps({"id": "my-own-on-it", "inheritsFrom": loader.name}),
                                            encoding="utf-8")
    runner = GameRunner(games["user"], running=())
    report = uninstall.run(_games_parts(games, games=True), runner=runner)
    assert loader not in runner.deleted()
    assert any(str(loader) in line and "my-own-on-it" in line for line in report.manual)


def test_a_loader_version_without_a_record_is_listed_not_deleted(games):
    loader = _loader_game(games, recorded=False)
    runner = GameRunner(games["user"], running=())
    report = uninstall.run(_games_parts(games, games=True), runner=runner)
    assert loader not in runner.deleted()
    assert any(str(loader) in line and "no record" in line for line in report.manual)


def test_a_loader_version_stays_while_its_game_stays_in_the_launcher(games, monkeypatch):
    loader = _loader_game(games)
    monkeypatch.setattr(uninstall, "_drop_profiles", lambda f, keys, runner: ([], list(keys), ["it's locked"], []))
    runner = GameRunner(games["user"], running=())
    uninstall.run(_games_parts(games, games=True), runner=runner)
    assert loader not in runner.deleted()


def test_the_microsoft_store_launchers_file_is_cleaned_too(games):
    store = games["mc"] / "launcher_profiles_microsoft_store.json"
    store.write_text(json.dumps({"profiles": {
        "craft-conductor-alpha": {"name": "Alpha", "type": "custom", "gameDir": str(games["alpha_game"])},
        "abc": {"name": "Theirs", "type": "custom"}}}, indent=2), encoding="utf-8")
    uninstall.run(_games_parts(games, games=True), runner=GameRunner(games["user"], running=()))
    assert list(_profiles(games, store.name)["profiles"]) == ["abc"]


@pytest.mark.parametrize("runner_kind", ["open", "cant-tell"])
def test_an_open_launcher_is_left_alone_and_listed(games, runner_kind):
    if runner_kind == "open":
        runner = GameRunner(games["user"], running={"minecraft", "prism"})
    else:
        runner = FakeRunner()  # (it can't tell whether a launcher is open: the cautious answer)
    report = uninstall.run(_games_parts(games, games=True), runner=runner)
    assert (games["mc"] / "launcher_profiles.json").read_text(encoding="utf-8") == games["profiles_text"]
    assert not any(_under(d, games["mc"]) or _under(d, games["prism"]) for d in runner.deleted())
    manual = " ".join(report.manual)
    assert "Minecraft Launcher is open" in manual and "Alpha" in manual and "Prism Launcher is open" in manual


def test_a_duplicated_installation_keeps_the_folder_it_shares(games):
    data = json.loads(games["profiles_text"])
    data["profiles"]["9d9d9d9d"] = {"name": "Alpha copy", "type": "custom", "gameDir": str(games["alpha_game"]),
                                    "lastVersionId": "craft-conductor-alpha"}
    (games["mc"] / "launcher_profiles.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    runner = GameRunner(games["user"], running=())
    report = uninstall.run(_games_parts(games, games=True), runner=runner)
    profiles = _profiles(games)["profiles"]
    assert "craft-conductor-alpha" not in profiles and "9d9d9d9d" in profiles
    deleted = runner.deleted()
    assert not any(_under(games["alpha_game"], d) or _under(d, games["alpha_game"]) for d in deleted)
    assert games["versions"] / "craft-conductor-alpha" not in deleted
    assert games["sky_game"] in deleted  # (Sky's folder goes; the shared one stays, so the rest goes one by one)
    assert "Alpha copy" in " ".join(report.manual)


def test_a_change_made_after_the_plan_is_kept(games):
    parts = _games_parts(games, games=True)
    data = json.loads(games["profiles_text"])
    data["profiles"]["craft-conductor-sky"]["gameDir"] = str(games["user"] / "my-sky")  # (the person moved it)
    data["profiles"]["new1"] = {"name": "Made just now", "type": "custom"}
    (games["mc"] / "launcher_profiles.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    runner = GameRunner(games["user"], running=())
    report = uninstall.run(parts, runner=runner)
    profiles = _profiles(games)["profiles"]
    assert "craft-conductor-alpha" not in profiles
    assert profiles["craft-conductor-sky"]["gameDir"] == str(games["user"] / "my-sky") and "new1" in profiles
    deleted = runner.deleted()
    assert not any(_under(games["sky_game"], d) or _under(d, games["sky_game"]) for d in deleted)
    assert games["versions"] / "craft-conductor-sky" not in deleted
    assert "Sky" in " ".join(report.manual)
    # (the rest goes, #673: it stayed, with "_carve() missing 2 required positional arguments" in the report)
    ours = games["ours"]
    assert not report.failed and set(deleted) == {
        games["alpha_game"], ours / "servers.json", ours / "invites.json", ours / "extras", ours / ".craft-conductor",
        games["versions"] / "craft-conductor-alpha", games["p_alpha"]}


def test_what_stays_and_goes_when_an_installation_changed_meanwhile(games):
    """The same with the real deleting (#673): Sky's folder and version are whole, Alpha's are gone, and the report names both."""
    parts = _games_parts(games, games=True)
    data = json.loads(games["profiles_text"])
    data["profiles"]["craft-conductor-sky"]["gameDir"] = str(games["user"] / "my-sky")
    (games["mc"] / "launcher_profiles.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    sky = sorted(games["sky_game"].rglob("*"))

    class Closed(uninstall.SystemRunner):
        def launcher_running(self, key):
            return False
    report = uninstall.run(parts, runner=Closed())
    assert sorted(games["sky_game"].rglob("*")) == sky and sky and (games["versions"] / "craft-conductor-sky").is_dir()
    assert [p.name for p in games["ours"].iterdir()] == ["sky"] and not (games["versions"] / "craft-conductor-alpha").exists()
    assert not report.failed and str(games["alpha_game"]) in " ".join(report.removed) and '"Sky" changed' in " ".join(report.manual)


class Closed(uninstall.SystemRunner):
    """The real deleting, with every launcher closed."""

    def launcher_running(self, key):
        return False


def _changed(games, change) -> uninstall.Report:
    """A real uninstall of the games, with the launcher's installations changed by ``change`` after the plan."""
    parts = _games_parts(games, games=True)
    data = _profiles(games)
    change(data["profiles"])
    (games["mc"] / "launcher_profiles.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    return uninstall.run(parts, runner=Closed())


@pytest.mark.parametrize("who", ["Sky, changed", "a new one", "one that was there", "in the other file", "in a folder in it", "by a link"])
def test_a_game_folder_that_another_installation_plays_in_now_stays(games, who):
    """It went with its worlds, as the installation used another folder when the list was made (#679)."""
    alpha, sky = games["alpha_game"], games["sky_game"]
    (alpha / "saves" / "New World").mkdir(parents=True)
    before, folder = sorted(alpha.rglob("*")), str(alpha)
    if who == "in a folder in it":
        folder = str(alpha / "saves")
    elif who == "by a link":
        folder = str(games["user"] / "linked")
        _link(Path(folder), alpha, _any_link_kind())

    def change(profiles):
        if "changed" in who:
            profiles["craft-conductor-sky"]["gameDir"] = folder
        elif "was there" in who:
            profiles["4f1c0e0a2b"]["gameDir"] = folder
        elif "other file" in who:
            (games["mc"] / "launcher_profiles_microsoft_store.json").write_text(json.dumps({"profiles": {"n": {"name": "New", "gameDir": folder}}}), encoding="utf-8")
        else:
            profiles["n"] = {"name": "New", "gameDir": folder}
    report = _changed(games, change)
    assert not report.failed and sorted(alpha.rglob("*")) == before and "craft-conductor-alpha" not in _profiles(games)["profiles"]
    name = "Sky" if "changed" in who else json.loads(games["profiles_text"])["profiles"]["4f1c0e0a2b"]["name"] if "was there" in who else "New"
    assert " ".join(report.manual).count(f'{alpha} is also the game folder of the installation "{name}", so it stays with its worlds') == 1
    assert str(alpha) not in " ".join(report.removed)
    assert sky.exists() is ("changed" in who) and not (games["ours"] / "servers.json").exists()   # (the rest goes)


def test_the_folder_around_the_games_stays_when_an_installation_plays_in_it_now(games):
    ours = games["ours"]

    def change(profiles):
        profiles["craft-conductor-sky"]["gameDir"] = str(ours)
        (ours / "saves" / "New World").mkdir(parents=True)   # (played there since)
        (ours / "saves" / "New World" / "level.dat").write_bytes(b"world")
    report = _changed(games, change)
    assert not report.failed and (ours / "saves" / "New World" / "level.dat").read_bytes() == b"world" and games["sky_game"].is_dir()
    assert f'{ours} is also the game folder of the installation "Sky", so it stays with its worlds' in " ".join(report.manual)


def _files(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


PLAYED = {   # (whose folder has a link in it -> the link, what in Alpha's folder it leads to, how many of the three worlds go)
    "your own": ("user/mine/saves", "saves", 1),
    "your own, one world": ("user/mine/saves/Shared", "saves/Survival", 2),
    "your own, all of it": ("user/mine/old/alpha", ".", 1),
    "your own, only the mods": ("user/mine/mods", "mods", 3),
    "your own, a file": ("user/mine/options.txt", "options.txt", 3),
    "Sky, changed": ("sky_game/saves/Shared", "saves/Survival", 1),
    "in the launcher's own folder": ("mc/saves", "saves", 1),
    "in the launcher's own folder, one world": ("mc/saves/Shared", "saves/Survival", 2),
    "one of Prism's": ("instances/My Pack/.minecraft/saves", "saves", 1),
    "one in a folder of yours in Craft Conductor's": ("ours/half-done/saves", "saves", 1),
    "one in the home folder": ("user/saves/Shared", "saves/Survival", 2),
}


@pytest.mark.parametrize("further", [False, True], ids=["straight", "by way of another link"])
@pytest.mark.parametrize("when", ["there already", "made meanwhile"])
@pytest.mark.parametrize("who", PLAYED)
def test_what_another_game_leads_to_with_a_link_stays(games, tmp_path, who, when, further):
    """The worlds went, though the person's own installation plays them (#684); the list says that they stay."""
    where, inside, worlds = PLAYED[who]
    top, _, rest = where.partition("/")
    link, target = games[top] / rest, games["alpha_game"] / inside
    (games["alpha_game"] / "options.txt").write_text("fov:90", encoding="utf-8")
    if "Sky" in who or "home" in who:
        data = json.loads(games["profiles_text"])
        data["profiles"]["craft-conductor-sky" if "Sky" in who else "4f1c0e0a2b"]["gameDir"] = str(games["user"] / "my-sky" if "Sky" in who else games["user"])
        (games["mc"] / "launcher_profiles.json").write_text(json.dumps(data), encoding="utf-8")
    link.parent.mkdir(parents=True, exist_ok=True)

    def make():
        if "a file" in who:
            if further:
                pytest.skip("the same as a folder")
            try:
                link.symlink_to(target)
            except OSError:
                pytest.skip("this computer doesn't let the tests make links")
        elif further:
            _link(link, tmp_path / "other-drive" / "games", _any_link_kind())
            _link(tmp_path / "other-drive" / "games" / "on", target, _any_link_kind())
        else:
            _link(link, target, _any_link_kind())
    by = tmp_path / "other-drive" / "games" / "on" if further else link
    line = f"{target} wasn't deleted, because {by} is kept and leads to it"
    if when == "there already":
        make()
    parts = _games_parts(games, games=True)
    launcher = next(p for p in parts if "Launcher games" in p.label and "Minecraft" in p.label)
    if when == "there already":
        assert launcher.manual.count(line) == 1 and "see what's left for you to do" in launcher.action, launcher
        assert f"with the {worlds} world" in launcher.action, launcher.action
        assert not any(_under(target, p) or _under(p, target) for p in launcher.paths)
    else:
        make()
    before = _files(target) if target.is_dir() else target.read_bytes()
    report = uninstall.run(parts, runner=Closed())
    assert (_files(target) if target.is_dir() else target.read_bytes()) == before and before and os.path.lexists(link)
    assert not report.failed and " ".join(report.manual).count(line) == 1, report
    # (the rest goes, the installation too)
    assert "craft-conductor-alpha" not in _profiles(games)["profiles"] and not (games["ours"] / "servers.json").exists()
    assert games["sky_game"].exists() is ("Sky" in who) and not games["p_alpha"].exists()
    assert inside in (".", "mods") or not (games["alpha_game"] / "mods").exists()


@pytest.mark.parametrize("when", ["there already", "made meanwhile"])
def test_a_prism_game_that_your_own_installation_leads_to_stays(games, when):
    link, target = games["user"] / "mine" / "saves", games["p_alpha"] / ".minecraft" / "saves"
    line = f"{target} wasn't deleted, because {link} is kept and leads to it"
    if when == "there already":
        _link(link, target, _any_link_kind())
    part = next(p for p in _games_parts(games, games=True) if "Prism" in p.label)
    if when == "there already":
        assert line in part.manual and part.action.startswith('deleted: the instance "Alpha"; your other instances stay')
    else:
        _link(link, target, _any_link_kind())
    report = uninstall.run([part], runner=Closed())
    assert (target / "World" / "level.dat").read_bytes() == b"level" and not (games["p_alpha"] / "instance.cfg").exists()
    assert " ".join(report.manual).count(line) == 1 and not report.failed


def test_an_open_launcher_isnt_told_to_delete_what_stays(games):
    """The report names the folders to delete by hand then: not the one with the worlds that your own installation plays."""
    for link, game in (("saves", games["alpha_game"]), ("mods", games["p_alpha"] / ".minecraft")):
        _link(games["user"] / "mine" / link, game / link, _any_link_kind())
    report = uninstall.run(_games_parts(games, games=True), runner=GameRunner(games["user"], running=("minecraft", "prism")))
    told = [line for line in report.manual if "is open" in line]
    assert len(told) == 2 and str(games["sky_game"]) in told[0] and str(games["p_alpha"] / "instance.cfg") in told[1]
    for line, held in zip(told, (games["alpha_game"] / "saves", games["p_alpha"] / ".minecraft" / "mods")):
        folders = line.split("folders: ")[1].split(", ")
        assert not any(_under(held, f) or _under(f, held) for f in folders), folders


def test_a_link_around_the_games_keeps_nothing(games):
    """One to .minecraft, or to what holds that, isn't one to a game."""
    for name, target in (("launcher", games["mc"]), ("roaming", games["mc"].parent), ("home", games["user"])):
        _link(games["user"] / "mine" / name, target, _any_link_kind())
    parts = _games_parts(games, games=True)
    assert "with the 3 worlds in them" in " ".join(p.action for p in parts) and not any("is kept and leads to it" in (p.manual or "") for p in parts)
    report = uninstall.run(parts, runner=Closed())
    assert not games["ours"].exists() and not games["p_alpha"].exists() and "is kept and leads to it" not in " ".join(report.manual)


def test_a_link_in_a_game_that_goes_keeps_nothing(games):
    """Alpha's to Sky's worlds, when both go: also when your own installation is the folder they're in."""
    _link(games["alpha_game"] / "saves" / "Linked", games["sky_game"] / "saves", _any_link_kind())
    data = json.loads(games["profiles_text"])
    data["profiles"]["4f1c0e0a2b"]["gameDir"] = str(games["ours"])
    (games["mc"] / "launcher_profiles.json").write_text(json.dumps(data), encoding="utf-8")
    parts = _games_parts(games, games=True)
    assert not any("is kept and leads to it" in (p.manual or "") for p in parts)


def test_a_big_minecraft_folder_isnt_looked_through(games, monkeypatch):
    deep = games["mc"] / "saves" / "Old" / "region"
    deep.mkdir(parents=True)
    (games["user"] / "Documents" / "all").mkdir(parents=True)
    data = json.loads(games["profiles_text"])
    data["profiles"]["4f1c0e0a2b"]["gameDir"] = str(games["user"])   # (one that plays in the home folder)
    (games["mc"] / "launcher_profiles.json").write_text(json.dumps(data), encoding="utf-8")
    seen, real = [], uninstall._look_in
    monkeypatch.setattr(uninstall, "_look_in", lambda folder, *rest: seen.append(Path(folder)) or real(folder, *rest))
    _games_parts(games, games=True)
    assert deep.parent in seen and deep not in seen and games["user"] / "Documents" not in seen   # (of a world, what's right in it)
    seen.clear()
    _games_parts(games)   # (nothing goes: nothing to look for)
    assert games["mc"] not in seen


@pytest.mark.parametrize("when", ["there already", "since the list"])
@pytest.mark.parametrize("where", ["mine", "mine/config/deep", "AppData/Roaming/.minecraft/saves"])
def test_the_games_stay_when_a_folder_cant_be_looked_at(games, monkeypatch, where, when):
    """A link in it may lead to them."""
    locked, real = games["user"] / where, os.scandir
    locked.mkdir(parents=True, exist_ok=True)

    def scandir(path="."):
        if os.path.normcase(str(path)) == os.path.normcase(str(locked)):
            raise PermissionError(13, "Access is denied", str(path))
        return real(path)
    before = {name: _files(games[name]) for name in ("ours", "versions", "p_alpha")}
    if when == "there already":
        monkeypatch.setattr(os, "scandir", scandir)
    parts = _games_parts(games, games=True)
    monkeypatch.setattr(os, "scandir", scandir)
    line = f"{locked} couldn't be looked at (Access is denied), and a link in it may lead here, so all of this stays"
    if when == "there already":
        for p in parts[:2]:
            assert p.paths == [] and p.action.startswith("listed for you: the inst") and p.manual is None
        assert "with the 3 worlds in them" in parts[0].action
    report = uninstall.run(parts, runner=Closed())
    monkeypatch.setattr(os, "scandir", real)
    assert {name: _files(games[name]) for name in before} == before and " ".join(report.manual).count(line) == 2 and not report.failed
    assert ("craft-conductor-alpha" in _profiles(games)["profiles"]) is (when == "there already")


PLAYERS = {   # (a game that stays, by its folder)
    "your own installation": "user/mine", "in the launcher's own folder": "mc/saves", "in a world there": "mc/saves/Old",
    "an instance in Prism": "instances/My Pack/.minecraft",
    "a profile in the Modrinth App": "modrinth/profiles/Sky", "a profile in CurseForge": "user/no-curseforge/Instances/Pack",
    "a kept game of Craft Conductor's": "alpha_game/saves",
}
LED_TO = {   # (what a link in it leads to: where, what's ticked, and the servers and worlds that go when the servers are)
    "a server's world": ("alpha/server/world", ("servers",), (["alpha", "beta"], 1)),
    "a server's world, the games ticked too": ("alpha/server/world", ("servers", "games"), (["alpha", "beta"], 1)),
    "a server": ("alpha", ("servers", "backups"), (["beta"], 1)),
    "its backups": ("alpha/backups", ("servers", "backups"), (["alpha", "beta"], 2)),
    "the exports": ("home/exports", ("exports",), (["alpha", "beta"], 2)),
    "one of the games": ("sky_game/saves", ("games",), (["alpha", "beta"], 2)),
}


def _at(games, where: str) -> Path:
    top, _, rest = where.partition("/")
    return games[top] / rest if rest else games[top]


@pytest.mark.parametrize("when", ["there already", "made meanwhile"])
@pytest.mark.parametrize("what", LED_TO)
@pytest.mark.parametrize("who", PLAYERS)
def test_what_a_game_that_stays_leads_to_stays_whatever_it_is(games, who, what, when):
    """A server's world went, though a game that stays plays it through a link (#688)."""
    where, ticks, asked = LED_TO[what]
    if "kept" in who and "games" in ticks:
        pytest.skip("it isn't kept then")
    target, link, choices = _at(games, where), _at(games, PLAYERS[who]) / "Linked", Choices(**dict.fromkeys(ticks, True))
    link.parent.mkdir(parents=True, exist_ok=True)
    line = f"{target} wasn't deleted, because {link} is kept and leads to it"
    before = _files(target)
    if when == "there already":
        _link(link, target, _any_link_kind())
        assert uninstall.what_goes(games["home"], games["env"], choices) == asked
    parts = [p for p in uninstall.plan(games["home"], choices, env=games["env"]) if p.key in ("games", *uninstall.PLACES)]
    listed = [(p.manual or "").count(line) for p in parts]   # (each part says it of what's its own)
    assert max(listed) == (when == "there already"), parts
    if when == "made meanwhile":
        _link(link, target, _any_link_kind())
    report = uninstall.run(parts, runner=Closed())
    assert _files(target) == before and before and os.path.lexists(link)
    assert not report.failed and sum(line in x for x in report.manual) == (2 if "backups" in ticks else 1), report
    # (the rest goes)
    assert games["beta"].exists() is ("servers" not in ticks) and (games["ours"] / "servers.json").exists() is ("games" not in ticks)
    assert (games["alpha"] / "craft-conductor.toml").exists() is ("servers" not in ticks or what == "a server")
    if "backups" in ticks:
        assert (games["alpha"] / "backups" / "alpha-1.tar.gz").exists()   # (in what stays, both times)


def test_nothing_is_deleted_when_a_game_that_stays_cant_be_looked_at(games, monkeypatch):
    """A link in it may lead to anything that's ticked."""
    locked, real = games["modrinth"] / "profiles" / "Sky", os.scandir

    def scandir(path="."):
        if os.path.normcase(str(path)) == os.path.normcase(str(locked)):
            raise PermissionError(13, "Access is denied", str(path))
        return real(path)
    monkeypatch.setattr(os, "scandir", scandir)
    before, choices = _files(games["home"] / "servers"), Choices(servers=True, backups=True, exports=True)
    assert uninstall.what_goes(games["home"], games["env"], choices) == ([], 0)
    parts = [p for p in uninstall.plan(games["home"], choices, env=games["env"]) if p.key in uninstall.PLACES]
    line = f"{locked} couldn't be looked at (Access is denied), and a link in it may lead here, so all of this stays"
    for part in parts:
        assert part.paths == [] and not part.kept and part.action.startswith("listed for you: kept in ") and line in part.manual, part
    report = uninstall.run(parts, runner=Closed())
    assert _files(games["home"] / "servers") == before and (games["home"] / "exports").exists()
    assert not report.removed and not report.failed and len(report.manual) == 3


def test_a_server_that_didnt_stop_keeps_the_game_it_leads_to(games):
    """The report said that it was kept, and its worlds were gone (#688)."""
    for link, game in (("linked", games["sky_game"]), ("prism", games["p_alpha"] / ".minecraft")):
        _link(games["alpha"] / "server" / link, game / "saves", _any_link_kind())
    parts = [p for p in uninstall.plan(games["home"], Choices(servers=True, games=True), env=games["env"]) if p.key in ("games", "servers")]
    assert not any("is kept and leads to it" in (p.manual or "") for p in parts)   # (both go, if it stops)
    before = _files(games["sky_game"] / "saves"), _files(games["p_alpha"] / ".minecraft" / "saves")
    report = uninstall.run(parts, runner=Closed(), stop_servers=lambda: [games["alpha"]])
    assert (_files(games["sky_game"] / "saves"), _files(games["p_alpha"] / ".minecraft" / "saves")) == before and all(before)
    assert not games["alpha_game"].exists() and not (games["p_alpha"] / "instance.cfg").exists() and not games["beta"].exists()
    assert str(games["sky_game"] / "saves") in " ".join(report.kept) and len(report.failed) == 1, report   # (only that it didn't stop)


def test_the_games_are_only_looked_through_when_something_of_theirs_can_go(games, monkeypatch):
    """Every tick asks for the list again, and for the question's count: each folder is looked in once for both, not again
    for the next tick, and not at all when nothing with worlds is ticked (#688). Right before each part is deleted it's
    looked at anew."""
    deep = games["modrinth"] / "profiles" / "Sky" / "saves" / "Big" / "region"
    deep.mkdir(parents=True)
    seen, real, now = [], uninstall._look_in, [1000.0]
    monkeypatch.setattr(uninstall, "_look_in", lambda folder, *rest: seen.append(Path(folder)) or real(folder, *rest))
    monkeypatch.setattr(uninstall.time, "monotonic", lambda: now[0])
    everything = Choices(servers=True, backups=True, exports=True, games=True)
    for choices, times in ((Choices(), 0), (Choices(games=True), 1), (everything, 1)):
        seen.clear()
        uninstall.plan(games["home"], choices, env=games["env"])
        assert seen.count(deep) == times, choices
    seen.clear()
    looked = uninstall.Looked()
    for choices, later, times in ((Choices(), 0, 0), (Choices(servers=True), 0, 1), (everything, 20, 1), (Choices(games=True), 9, 1), (everything, 2, 2)):
        now[0] += later
        parts = uninstall.plan(games["home"], choices, env=games["env"], looked=looked)
        uninstall.what_goes(games["home"], games["env"], choices, looked)
        assert seen.count(deep) == times, (choices, later)
    seen.clear()
    parts = [p for p in parts if p.key in ("games", *uninstall.PLACES)]
    report = uninstall.run(parts, runner=Closed())
    assert seen.count(deep) == sum(bool(p.paths) for p in parts) > 1 and not report.failed
    assert not games["beta"].exists() and not games["ours"].exists()


def test_what_the_list_found_isnt_used_for_the_deleting(games):
    """A link made since: the next list may not have it yet, and what it leads to stays all the same."""
    choices, looked = Choices(servers=True, backups=True, exports=True, games=True), uninstall.Looked()
    uninstall.plan(games["home"], choices, env=games["env"], looked=looked)
    kept = {games["user"] / "mine" / "one": games["alpha"] / "server" / "world",
            games["instances"] / "My Pack" / ".minecraft" / "two": games["sky_game"] / "saves"}
    for link, target in kept.items():
        _link(link, target, _any_link_kind())
    parts = [p for p in uninstall.plan(games["home"], choices, env=games["env"], looked=looked) if p.key in ("games", *uninstall.PLACES)]
    before = [_files(target) for target in kept.values()]
    report = uninstall.run(parts, runner=Closed())
    assert [_files(target) for target in kept.values()] == before and all(before) and not report.failed
    assert not games["alpha_game"].exists() and not games["beta"].exists()
    for link, target in kept.items():
        assert " ".join(report.manual).count(f"{target} wasn't deleted, because {link} is kept and leads to it") == 1, report


@pytest.mark.parametrize("who", ["your own installation", "an instance in Prism", "a profile in the Modrinth App"])
def test_a_link_made_while_another_part_is_deleted_counts(games, who):
    """The games were gone and the servers' turn came: a world went that a game that stays had been linked to meanwhile."""
    target, link = games["alpha"] / "server" / "world", _at(games, PLAYERS[who]) / "Linked"
    before, made = _files(target), []

    class Meanwhile(Closed):
        def delete_tree(self, path):
            super().delete_tree(path)
            if not made:
                made.append(path)
                _link(link, target, _any_link_kind())
    parts = [p for p in uninstall.plan(games["home"], Choices(servers=True, games=True), env=games["env"]) if p.key in ("games", "servers")]
    report = uninstall.run(parts, runner=Meanwhile())
    assert _under(made[0], games["mc"]) and _files(target) == before and before   # (made while the games went)
    assert not report.failed and not games["beta"].exists() and not games["ours"].exists()
    assert " ".join(report.manual).count(f"{target} wasn't deleted, because {link} is kept and leads to it") == 1, report


@pytest.mark.parametrize("opened", [(), ("minecraft", "prism")], ids=["closed", "open"])
def test_a_game_that_stayed_after_all_keeps_what_it_leads_to(games, opened):
    """The games and the servers are ticked, and a game plays a server's world: with its launcher open the game stays, so the
    world does."""
    for game, server in ((games["alpha_game"], games["alpha"]), (games["p_alpha"] / ".minecraft", games["beta"])):
        _link(game / "saves" / "Shared", server / "server" / "world", _any_link_kind())
    parts = [p for p in uninstall.plan(games["home"], Choices(servers=True, games=True), env=games["env"]) if p.key in ("games", "servers")]
    assert not any("is kept and leads to it" in (p.manual or "") for p in parts)

    class Some(uninstall.SystemRunner):
        def launcher_running(self, key):
            return key in opened
    report = uninstall.run(parts, runner=Some())
    for game, server in ((games["alpha_game"], games["alpha"]), (games["p_alpha"], games["beta"])):
        assert game.exists() is (server / "server" / "world" / "level.dat").exists() is bool(opened), report


def test_what_was_found_is_told_for_the_folders_asked_about(tmp_path, monkeypatch):
    """Not in what goes, unless the folder itself is in there; and a folder that couldn't be looked at and is gone now says nothing."""
    top, there = tmp_path / "top", tmp_path / "there"
    for d in (top / "goes" / "in", top / "stays", there):
        d.mkdir(parents=True)
    for link in (top / "goes" / "a", top / "goes" / "in" / "b", top / "stays" / "c"):
        _link(link, there, _any_link_kind())
    for locked in (top / "goes" / "shut", top / "shut"):
        locked.mkdir()
    real = os.scandir

    def scandir(path="."):
        if os.path.basename(path) == "shut":
            raise PermissionError(13, "Access is denied", str(path))
        return real(path)
    monkeypatch.setattr(os, "scandir", scandir)
    looked, goes = uninstall.Looked(), {os.path.normcase(top / "goes")}

    def ask(folder, deep=True, skip=()):
        failed = {}
        return {Path(x).name for x in looked.links(str(folder), deep, skip, failed)}, {str(Path(x).relative_to(top)) for x in failed}
    assert ask(top) == ({"a", "b", "c"}, {os.path.join("goes", "shut"), "shut"})
    assert ask(top, skip=goes) == ({"c"}, {"shut"}) and ask(top, deep=False) == (set(), set())
    assert ask(top / "goes" / "in", skip=goes) == ({"b"}, set())
    (top / "goes" / "shut").rmdir()
    assert ask(top) == ({"a", "b", "c"}, {"shut"})


def test_a_version_that_another_installation_uses_now_stays_with_its_loader(games):
    loader, version = _loader_game(games), games["versions"] / "craft-conductor-sky"
    report = _changed(games, lambda profiles: profiles.update(n={"name": "New", "lastVersionId": version.name}))
    assert not report.failed and loader.is_dir() and version.is_dir() and not games["sky_game"].exists()
    for stays in (loader, version):
        assert " ".join(report.manual).count(f'{stays} is also used by the installation "New", so it stays') == 1


def test_an_installation_in_the_launchers_own_folder_keeps_nothing(games):
    """One without a game folder plays in .minecraft itself, which the games are in: that's no reason to keep them."""
    report = _changed(games, lambda profiles: profiles.update(
        n={"name": "New"}, m={"name": "Named", "gameDir": str(games["mc"])}, o={"name": "Odd", "gameDir": "a\0b", "lastVersionId": "a\0b"}))
    assert not report.failed and not games["ours"].exists() and not (games["versions"] / "craft-conductor-alpha").exists()
    assert not any(x in " ".join(report.manual) for x in ('"New"', '"Named"', '"Odd"'))


@pytest.mark.parametrize("name", ["launcher_profiles.json", "launcher_profiles_microsoft_store.json"])
def test_everything_stays_when_a_launchers_file_cant_be_read_any_more(games, name):
    """What the installations use can't be told then (#679)."""
    parts = _games_parts(games, games=True)
    (games["mc"] / name).write_text("{not json", encoding="utf-8")
    before = {p: p.read_bytes() for p in games["mc"].rglob("*") if p.is_file()}

    class Closed(uninstall.SystemRunner):
        def launcher_running(self, key):
            return False
    report = uninstall.run(parts, runner=Closed())
    assert {p: p.read_bytes() for p in games["mc"].rglob("*") if p.is_file()} == before
    assert name in " ".join(report.failed) and "(their folders were kept)" in " ".join(report.manual)


def test_an_unreadable_launchers_file_is_never_rewritten(games):
    (games["mc"] / "launcher_profiles.json").write_text("{not json", encoding="utf-8")
    runner = GameRunner(games["user"], running=())
    report = uninstall.run(_games_parts(games, games=True), runner=runner)
    assert (games["mc"] / "launcher_profiles.json").read_text(encoding="utf-8") == "{not json"
    deleted = runner.deleted()
    for game in (games["alpha_game"], games["sky_game"]):  # (their installations may still be in that file)
        assert not any(_under(game, d) or _under(d, game) for d in deleted), game
    assert games["p_alpha"] in deleted  # (Prism is apart)
    assert "launcher_profiles.json" in " ".join(report.manual)


def test_an_unknown_folder_in_craft_conductors_minecraft_folder_stays(games):
    (games["ours"] / "half-done" / "mods").mkdir(parents=True)  # (a setup that never finished: no mark)
    runner = GameRunner(games["user"], running=())
    report = uninstall.run(_games_parts(games, games=True), runner=runner)
    deleted = runner.deleted()
    assert games["ours"] not in deleted
    assert {games["alpha_game"], games["sky_game"], games["ours"] / "servers.json", games["ours"] / "extras"} <= set(deleted)
    assert not any(_under(d, games["ours"] / "half-done") for d in deleted)
    assert "half-done" in " ".join(report.manual)


@pytest.mark.parametrize("kind", ["junction", "symlink"])
def test_a_game_folder_reached_through_a_link_isnt_deleted(games, tmp_path, kind):
    import shutil
    elsewhere = tmp_path / "other-drive" / "instances"
    elsewhere.parent.mkdir()
    shutil.move(str(games["instances"]), str(elsewhere))
    _link(games["instances"], elsewhere, kind)
    runner = GameRunner(games["user"], running=())
    report = uninstall.run(_games_parts(games, games=True), runner=runner)
    assert not any(_under(d, games["instances"]) or _under(d, elsewhere) for d in runner.deleted())
    assert any("craft-conductor-alpha" in line for line in report.failed + report.manual)


def test_no_launchers_means_no_games(world):
    parts = _parts(world, games=True)
    assert not parts["games"].present


def test_the_plan_looks_for_launchers_in_the_persons_own_folders(world):
    """Without the tests' stand-ins, the launchers are looked for from the environment and home folder
    given to plan() (here: the temporary home), never this process's own."""
    user = world["user"]
    env = {**world["env"], "APPDATA": str(user / "AppData" / "Roaming")}
    mc = joinmod.minecraft_dir(env, user)
    assert _under(mc, user)
    for found in (launchersmod.prism_dirs(env, user), launchersmod.modrinth_dirs(env, user),
                  launchersmod.curseforge_dirs(env, user)):
        assert found and all(_under(d, user) for d in found)
    game = _game_folder(mc / "craft-conductor" / "alpha")
    (mc / "launcher_profiles.json").write_text(json.dumps({"profiles": {
        "craft-conductor-alpha": {"name": "Alpha", "type": "custom", "gameDir": str(game)}}}), encoding="utf-8")
    parts = [p for p in uninstall.plan(world["home"], Choices(games=True), env=env) if p.key == "games"]
    assert any(p.present and "Alpha" in p.action for p in parts)


def test_the_system_runner_replaces_a_file_whole(tmp_path):
    target = tmp_path / "mc" / "launcher_profiles.json"
    target.parent.mkdir()
    target.write_text("{}", encoding="utf-8")
    uninstall.SystemRunner().write_text(target, '{"profiles": {}}\n')
    assert target.read_text(encoding="utf-8") == '{"profiles": {}}\n'
    assert [p.name for p in target.parent.iterdir()] == ["launcher_profiles.json"]


def test_the_system_runner_tells_whether_a_launcher_is_open(monkeypatch):
    names = ["explorer.exe", "minecraftlauncher.exe", "javaw.exe"]
    monkeypatch.setattr(uninstall, "_process_names", lambda: names)
    runner = uninstall.SystemRunner()
    assert runner.launcher_running("minecraft") is True
    assert runner.launcher_running("prism") is False
    names[:] = ["/applications/prism launcher.app/contents/macos/prismlauncher"]
    assert runner.launcher_running("prism") is True
    monkeypatch.setattr(uninstall, "_process_names", lambda: None)  # (the process list can't be read)
    assert runner.launcher_running("minecraft") is None


@pytest.mark.skipif(os.name != "nt", reason="Windows' list of programs")
def test_on_windows_the_open_programs_are_known_without_starting_one(monkeypatch):
    """Windows' tasklist took so long on a busy computer that an open launcher couldn't be told (#629)."""
    def start(self, args, *a, **k):
        raise AssertionError(f"started {args}")
    monkeypatch.setattr(subprocess.Popen, "__init__", start)
    assert Path(sys.executable).name.lower() in uninstall._process_names()
    monkeypatch.setattr("craft_conductor.desktop.running_programs", lambda: None)
    assert uninstall.SystemRunner().launcher_running("minecraft") is None


# ------------------------------------------------------------------ final review: the Windows shared Java in ProgramData (Important 2)
ME = "S-1-5-21-1000000000-2000000000-3000000000-1001"
SOMEONE = "S-1-5-21-1000000000-2000000000-3000000000-1002"


@pytest.fixture
def program_data(world, tmp_path, monkeypatch):
    """A ProgramData in the temporary folder, this account's Java folder in it and another account's;
    the SID and owner lookups answer from a table (never the real computer's)."""
    from craft_conductor import private
    data = tmp_path / "ProgramData"
    mine, theirs = data / f"craft-conductor-java-{ME}", data / f"craft-conductor-java-{SOMEONE}"
    for folder in (mine, theirs):
        (folder / "21" / "bin").mkdir(parents=True)
        (folder / "21" / "bin" / "java.exe").write_bytes(b"MZ")
    owners = {os.path.normcase(str(mine)): ME, os.path.normcase(str(theirs)): SOMEONE}
    monkeypatch.setattr(private, "account_sid", lambda: ME)
    monkeypatch.setattr(private, "_owner_sid", lambda path: owners[os.path.normcase(str(path))])

    def never(path):
        raise AssertionError("planning must never make or change the Java folder (private.own_folder)")
    monkeypatch.setattr(private, "own_folder", never)
    monkeypatch.setattr(uninstall, "_system", lambda: "windows")
    env = {**world["env"], "ProgramData": str(data)}
    return {"data": data, "mine": mine, "theirs": theirs, "owners": owners, "env": env}


def _java(world, program_data, **choices) -> uninstall.Part:
    [part] = [p for p in uninstall.plan(world["home"], Choices(**choices), env=program_data["env"]) if p.key == "java"]
    return part


def test_this_accounts_shared_java_in_programdata_is_removed(world, program_data):
    part = _java(world, program_data)
    assert part.present and not part.kept and part.paths == [program_data["mine"]]
    assert "the Java Craft Conductor downloaded for this account" in part.action
    keys = [p.key for p in uninstall.plan(world["home"], Choices(), env=program_data["env"])]
    assert keys.index("state") < keys.index("java") < keys.index("program")
    runner = FakeRunner()
    report = uninstall.run([part], runner=runner)
    assert runner.deleted() == [program_data["mine"]] and not report.failed


def test_another_accounts_java_folder_is_never_touched(world, program_data):
    import shutil
    shutil.rmtree(program_data["mine"])
    assert not _java(world, program_data).present
    program_data["mine"].mkdir()
    program_data["owners"][os.path.normcase(str(program_data["mine"]))] = SOMEONE  # (another account made it)
    assert not _java(world, program_data).present
    runner = FakeRunner()
    uninstall.run(uninstall.plan(world["home"], Choices(), env=program_data["env"]), runner=runner)
    assert not _held(runner, program_data["data"])


def test_no_sid_means_no_java_part(world, program_data, monkeypatch):
    from craft_conductor import private

    def fails():
        raise OSError("can't tell")
    monkeypatch.setattr(private, "account_sid", fails)
    assert not _java(world, program_data).present


def test_there_is_no_programdata_java_part_off_windows(world, program_data, monkeypatch):
    monkeypatch.setattr(uninstall, "_system", lambda: "linux")
    assert not _java(world, program_data).present


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions")
def test_a_junction_named_like_the_java_folder_is_refused(world, program_data, tmp_path):
    import shutil
    shutil.rmtree(program_data["mine"])
    _link(program_data["mine"], tmp_path / "elsewhere", "junction")
    assert not _java(world, program_data).present


@pytest.mark.skipif(os.name != "nt", reason="the system-folder rule reads Windows' ProgramData")
def test_the_system_folder_rule_is_relaxed_only_for_that_exact_folder(world, program_data, monkeypatch):
    monkeypatch.setenv("ProgramData", str(program_data["data"]))  # (the system folder, for this test)
    mine, theirs, user = program_data["mine"], program_data["theirs"], world["user"]
    assert "system folder" in (uninstall.refusal(mine, user, [mine]) or "")  # (without the exemption)
    assert uninstall.refusal(mine, user, [mine], system_ok=[mine]) is None
    assert "system folder" in (uninstall.refusal(mine / "21", user, [mine], system_ok=[mine]) or "")
    assert "system folder" in (uninstall.refusal(theirs, user, [theirs], system_ok=[mine]) or "")
    assert uninstall.refusal(program_data["data"], user, [program_data["data"]], system_ok=[program_data["data"]])
    part = _java(world, program_data)
    runner = FakeRunner()
    report = uninstall.run([part], runner=runner)
    assert runner.deleted() == [mine] and not report.failed


# ------------------------------------------------------------------ final review: an unreadable daemon.pid (Important 3)
def _unreadable_pid(root: Path) -> Path:
    state = root / ".craft-conductor"
    (state / "daemon.pid").mkdir(parents=True)  # (reading it fails, not with FileNotFoundError: as a locked file)
    return state


def test_an_unreadable_pid_file_isnt_taken_as_not_running(tmp_path):
    from craft_conductor import daemon
    state = _unreadable_pid(tmp_path / "server")
    with pytest.raises(OSError):
        daemon.running_pid_in(state)  # (the duplicate-daemon guard and "stop the server first" don't read it as stopped)
    assert daemon.running_pid_in(tmp_path / "nothing") is None  # (no pid file: not running)


def test_the_uninstall_takes_an_unreadable_pid_file_as_running(tmp_path):
    root = _server(tmp_path / "server")
    _unreadable_pid(root)
    assert uninstall.run_elsewhere(root, own_pid=os.getpid()) is True
    still = uninstall.stop_others([root], check_ports=False, unanswered=0.05, poll=0.01, own_pid=os.getpid())
    assert still == [root]  # (kept, never deleted as if it had stopped)


# ------------------------------------------------------------------ final review: a running server that matches none (Important 5)
def test_a_running_server_that_matches_no_server_keeps_every_server(world, tmp_path):
    runner = FakeRunner()
    parts = uninstall.plan(world["home"], Choices(servers=True, backups=True, exports=True), env=world["env"])
    report = uninstall.run(parts, runner=runner, stop_servers=lambda: [tmp_path / "somewhere-else"])
    assert not _held(runner, world["home"] / "servers")  # (which server it is can't be told: all kept)
    assert world["home"] / "exports" in runner.deleted() and world["state"] / "hub.json" in runner.deleted()
    assert any(str(world["alpha"]) in line and "running" in line for line in report.kept)
    assert any(str(world["beta"]) in line and "running" in line for line in report.kept)


# ------------------------------------------------------------------ final review: leftover games and versions (Important 6)
def _orphan(games) -> Path:
    """A game folder Craft Conductor made whose installation was already removed from the launcher,
    and its version; plus an unmarked folder, so the folders are deleted one by one."""
    orphan = _game_folder(games["ours"] / "orphan")
    _version(games["versions"], "craft-conductor-orphan")
    (games["ours"] / "half-done" / "mods").mkdir(parents=True)  # (no mark: never deleted)
    return orphan


def test_a_marked_leftover_game_folder_goes_only_when_ticked(games):
    orphan = _orphan(games)
    runner = GameRunner(games["user"], running=())
    uninstall.run(_games_parts(games), runner=runner)
    assert not any(_under(d, orphan) or _under(orphan, d) for d in runner.deleted())
    runner = GameRunner(games["user"], running=())
    uninstall.run(_games_parts(games, games=True), runner=runner)
    deleted = runner.deleted()
    assert orphan in deleted and games["versions"] / "craft-conductor-orphan" in deleted
    assert not any(_under(d, games["ours"] / "half-done") for d in deleted)


def test_an_unreadable_launchers_file_keeps_the_leftover_game_folders(games):
    orphan = _orphan(games)
    (games["mc"] / "launcher_profiles.json").write_text("{not json", encoding="utf-8")
    runner = GameRunner(games["user"], running=())
    uninstall.run(_games_parts(games, games=True), runner=runner)
    deleted = runner.deleted()
    assert not any(_under(d, orphan) or _under(orphan, d) for d in deleted)  # (an installation may still use it)
    assert games["versions"] / "craft-conductor-orphan" not in deleted


def test_a_leftover_version_still_used_by_a_staying_installation_stays(games):
    _orphan(games)
    data = json.loads(games["profiles_text"])
    data["profiles"]["5e5e5e5e"] = {"name": "Mine on it", "type": "custom", "gameDir": str(games["user"] / "mine"),
                                    "lastVersionId": "craft-conductor-orphan"}
    (games["mc"] / "launcher_profiles.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    runner = GameRunner(games["user"], running=())
    uninstall.run(_games_parts(games, games=True), runner=runner)
    assert games["versions"] / "craft-conductor-orphan" not in runner.deleted()


def test_a_leftover_version_not_named_as_craft_conductor_names_them_stays(games):
    odd = _version(games["versions"], "craft-conductor-Not A Slug!")
    runner = GameRunner(games["user"], running=())
    uninstall.run(_games_parts(games, games=True), runner=runner)
    assert odd not in runner.deleted()
