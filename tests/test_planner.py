from craft_conductor.config import ModSpec
from craft_conductor.lock import Lock
from craft_conductor.mods import providers_for
from craft_conductor.planner import Planner

from conftest import FakeLoader, FakeMojang

RELEASES = ["1.21.1", "1.21.2", "1.21.3", "1.21.4"]


def test_explicit_upgrade_also_waits_for_optional_mods(make_config, http, modrinth):
    modrinth.project("OLD", "oldmod")
    modrinth.version("OLD", "1.0", ["1.21.1"])
    p = planner(make_config([ModSpec("modrinth", "oldmod", required=False)]), http)
    decision = p.decide("1.21.2")
    assert decision.plan is None
    assert decision.blocked[0].blockers[0].waiting


def test_local_files_block_minecraft_changes_but_not_current_mod_updates(make_config, http):
    p = planner(make_config([]), http)
    p.unmanaged = ["my-worldgen.jar"]
    decision = p.decide("1.21.2")
    assert decision.plan is None
    assert decision.blocked[0].blockers[0].name == "my-worldgen.jar"
    assert p.decide("1.21.1").plan is not None


def planner(config, http, lock=None, supported=None):
    mojang = FakeMojang(http, RELEASES)
    loader = FakeLoader(http, mojang, supported)
    return Planner(config, lock or Lock(minecraft="1.21.1", launch=["x"]), mojang, loader,
                   providers_for(config, http))


def test_picks_newest_version_all_required_mods_support(make_config, http, modrinth):
    modrinth.project("AAA", "lithium")
    modrinth.version("AAA", "1.0", RELEASES)
    modrinth.project("BBB", "create")
    modrinth.version("BBB", "2.0", ["1.21.1", "1.21.2", "1.21.3"])
    cfg = make_config([ModSpec("modrinth", "lithium"), ModSpec("modrinth", "create")])

    decision = planner(cfg, http).decide()

    assert decision.plan.minecraft == "1.21.3"
    assert decision.latest == "1.21.4"
    assert [p.minecraft for p in decision.blocked] == ["1.21.4"]
    assert [b.name for b in decision.blocked[0].blockers] == ["BBB"]


def test_upgrades_wait_for_every_mod(make_config, http, modrinth):
    modrinth.project("AAA", "lithium")
    modrinth.version("AAA", "1.0", RELEASES)
    modrinth.project("BBB", "create")
    modrinth.version("BBB", "2.0", ["1.21.1"])
    modrinth.project("MAP", "minimap", client_side="required", server_side="unsupported")
    modrinth.version("MAP", "1.0", ["1.21.1"])
    specs = [ModSpec("modrinth", "lithium"), ModSpec("modrinth", "create", required=False), ModSpec("modrinth", "minimap")]

    # Optional or not, a mod that isn't ready holds back moving to a newer Minecraft.
    decision = planner(make_config(specs), http).decide()
    assert decision.plan.minecraft == "1.21.1"
    waiting = decision.blocked[0].blockers
    assert decision.blocked[0].minecraft == "1.21.4"
    assert [(b.name, b.waiting, b.config) for b in waiting] == [("BBB", True, "modrinth:create")]
    assert [b.name for b in decision.plan.dropped] == ["MAP"]  # client-only never counts

    # With wait_for_all_mods off, optional mods are left out instead.
    plan = planner(make_config(specs, wait_for_all_mods=False), http).decide().plan
    assert plan.minecraft == "1.21.4"
    assert [m.name for m in plan.mods] == ["AAA"]
    assert {b.name for b in plan.dropped} == {"BBB", "MAP"}

    # A first install still picks the newest version the required mods support.
    plan = planner(make_config(specs, minecraft="latest"), http, lock=Lock()).decide().plan
    assert plan.minecraft == "1.21.4" and [b.name for b in plan.dropped if not b.client_only] == ["BBB"]


def test_latest_strategy_waits_for_newest_release(make_config, http, modrinth):
    modrinth.project("AAA")
    modrinth.version("AAA", "1.0", ["1.21.1", "1.21.2", "1.21.3"])
    modrinth.version("AAA", "1.1", ["1.21.1"])
    cfg = make_config([ModSpec("modrinth", "AAA")], strategy="latest")

    decision = planner(cfg, http).decide()

    # Doesn't jump to 1.21.3; stays on 1.21.1 and just updates mods.
    assert decision.plan.minecraft == "1.21.1"
    assert decision.plan.mods[0].version_number == "1.1"
    assert [p.minecraft for p in decision.blocked] == ["1.21.4"]


def test_mods_only_never_changes_minecraft(make_config, http, modrinth):
    modrinth.project("AAA")
    modrinth.version("AAA", "1.0", RELEASES)
    cfg = make_config([ModSpec("modrinth", "AAA")], strategy="mods-only")
    assert planner(cfg, http).decide().plan.minecraft == "1.21.1"


def test_loader_support_blocks_versions(make_config, http, modrinth):
    modrinth.project("AAA")
    modrinth.version("AAA", "1.0", RELEASES)
    cfg = make_config([ModSpec("modrinth", "AAA")])
    decision = planner(cfg, http, supported={"1.21.1", "1.21.2"}).decide()
    assert decision.plan.minecraft == "1.21.2"
    assert all(p.loader_version is None for p in decision.blocked)


def test_dependencies_are_resolved_and_can_block(make_config, http, modrinth):
    modrinth.project("AAA", "mymod")
    modrinth.version("AAA", "1.0", RELEASES, deps=["LIB"])
    modrinth.project("LIB", "somelib")
    modrinth.version("LIB", "0.5", ["1.21.1", "1.21.2"])
    cfg = make_config([ModSpec("modrinth", "mymod")])

    decision = planner(cfg, http).decide()

    assert decision.plan.minecraft == "1.21.2"
    names = {m.name: m for m in decision.plan.mods}
    assert names["LIB"].dependency_of == "modrinth:AAA"
    blocker = decision.blocked[0].blockers
    assert {b.name for b in blocker} == {"LIB", "AAA"}


def test_client_only_dependency_is_skipped(make_config, http, modrinth):
    modrinth.project("AAA")
    modrinth.version("AAA", "1.0", RELEASES, deps=["CLI"])
    modrinth.project("CLI", server_side="unsupported")
    cfg = make_config([ModSpec("modrinth", "AAA")])
    plan = planner(cfg, http).decide().plan
    assert plan.minecraft == "1.21.4"
    assert [m.name for m in plan.mods] == ["AAA"]


def test_prerelease_mods_respect_channel(make_config, http, modrinth):
    modrinth.project("AAA")
    modrinth.version("AAA", "1.0", ["1.21.1"])
    modrinth.version("AAA", "2.0-beta", RELEASES, version_type="beta")

    assert planner(make_config([ModSpec("modrinth", "AAA")]), http).decide().plan.minecraft == "1.21.1"
    beta = make_config([ModSpec("modrinth", "AAA")], mod_channel="beta")
    assert planner(beta, http).decide().plan.minecraft == "1.21.4"


def test_failed_plan_is_not_retried(make_config, http, modrinth):
    modrinth.project("AAA")
    modrinth.version("AAA", "1.0", RELEASES)
    cfg = make_config([ModSpec("modrinth", "AAA")])
    p = planner(cfg, http)
    first = p.decide().plan
    p.lock.failed_plans[first.fingerprint] = "crashed"
    decision = p.decide()
    assert decision.plan.minecraft == "1.21.3"
    assert "update manually" in decision.blocked[0].blockers[0].reason
    # Asking for it (a manual update) tries it again.
    assert p.decide(retry_failed=True).plan.minecraft == first.minecraft
    # With nothing installed yet, a failure never blocks the first install.
    p.lock = Lock()
    fresh = p.decide().plan
    p.lock.failed_plans[fresh.fingerprint] = "crashed"
    assert p.decide().plan.fingerprint == fresh.fingerprint


def test_changes_diff(make_config, http, modrinth):
    modrinth.project("AAA")
    modrinth.version("AAA", "1.0", RELEASES)
    cfg = make_config([ModSpec("modrinth", "AAA")], strategy="mods-only")
    p = planner(cfg, http)
    plan = p.decide().plan
    lock = Lock(minecraft="1.21.1", loader="fabric", loader_version="loader-1.21.1", launch=["x"],
                mods=[plan.mods[0]])
    assert plan.changes(lock).empty
    modrinth.version("AAA", "1.1", RELEASES)
    http_plan = planner(cfg, http, lock).decide().plan
    changes = http_plan.changes(lock)
    assert not changes.runtime
    assert [(o.version_number, n.version_number) for o, n in changes.updated] == [("1.0", "1.1")]


def test_what_only_another_loader_needs_doesnt_stop_a_mod(make_config, http, modrinth):
    """#664: a file for several loaders lists what it needs on each of them. What has no build for this server's loader at
    all isn't needed here; what has one, only not for this Minecraft, still is."""
    from craft_conductor.mods.modrinth import ModrinthProvider
    from craft_conductor.web import mod_requirements
    modrinth.project("BAG", "backpacks", "Backpacks!")
    modrinth.version("BAG", "1.3", ["1.21.1"], deps=["OTH", "QLT", "LIB"], loaders=("fabric", "neoforge"))
    modrinth.project("QLT", "quilted", "Quilted API", loaders=("quilt",))  # (listed though the file doesn't name Quilt)
    modrinth.version("QLT", "1.0", ["1.21.1"], loaders=("quilt",))
    modrinth.project("OTH", "other", "Other API", loaders=("neoforge",))
    modrinth.version("OTH", "1.0", ["1.21.1"], loaders=("neoforge",))
    modrinth.project("LIB", "lib", "Lib", loaders=("fabric", "neoforge"))
    modrinth.version("LIB", "1.0", ["1.21.1"])
    config = make_config([ModSpec("modrinth", "backpacks")])

    plan = planner(config, http).plan_for("1.21.1")
    assert plan.blockers == [] and [m.name for m in plan.mods] == ["Backpacks!", "Lib"]
    assert mod_requirements(ModrinthProvider(http), "backpacks", ("fabric",), "1.21.1")["compatible"]

    # (a pack brings what its mods need, so that isn't looked up, one request for each)
    asked, get = [], http.get_json
    http.get_json = lambda url, params=None, headers=None, **kw: asked.append(url) or get(url, params, headers)
    planner(make_config([ModSpec("modrinth", "backpacks", pack=True)]), http).plan_for("1.21.1")
    assert any(u.endswith("/project/backpacks") for u in asked) and not any(u.endswith(("/OTH", "/QLT", "/LIB")) for u in asked)

    http.json["https://api.modrinth.com/v2/project/OTH"]["loaders"] = ["fabric", "neoforge"]
    plan = planner(config, http).plan_for("1.21.1")
    assert {b.name for b in plan.blockers} == {"Backpacks!", "Other API"}
    http.json["https://api.modrinth.com/v2/project/OTH"]["loaders"] = ["datapack"]  # (no other loader's: still asked for)
    assert {b.name for b in planner(config, http).plan_for("1.21.1").blockers} == {"Backpacks!", "Other API"}
