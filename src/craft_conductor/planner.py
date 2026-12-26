"""Deciding what the server should be running.

For a candidate Minecraft version the planner checks the loader and resolves every
configured mod plus its required dependencies. A plan is *complete* when the loader
and every required mod are available. Optional mods that are not ready are dropped
from the plan and picked up again by a later update, except that moving an installed
server to a newer Minecraft waits for every mod (``updates.wait_for_all_mods``):
nothing is removed without the admin saying so.

Which Minecraft versions are candidates depends on the policy:

- ``CREATE`` (nothing installed yet): the version chosen for the new server is fixed, and so
  are the loader and its build. Mods are resolved around them; when they can't be, the plan
  says why, and other versions are only ever *suggested* (:meth:`Planner.alternatives`).
  "latest" means the newest release its loader runs at the time the server is made.
- ``UPGRADE`` (an installed server): newer versions are weighed against the mods, as
  ``updates.strategy`` says.

A required dependency is looked for on the site that names it first, then on the other mod
site (CurseForge and Modrinth), for the same Minecraft version and loader; a mod found on both
is installed once.
"""

from __future__ import annotations

import hashlib
import logging
from collections import deque
from collections.abc import Callable, Collection
from dataclasses import dataclass, field, replace

from .config import Config, ModSpec
from .loaders import Loader
from .lock import Lock
from .minecraft import Mojang
from .mods import ModError, ModFile, ModProvider, Unavailable
from .mods.base import CHANNEL_RANK, MOD_SOURCES, SOURCE_NAMES, ClientOnly, Project, not_checked, same_project

log = logging.getLogger(__name__)

# How far back to look for other versions to suggest when a new server's mods don't work on its own.
FIRST_INSTALL_LOOKBACK = 25
SUGGESTIONS = 3

CREATE = "create"    # a new server: its Minecraft version and loader are fixed
UPGRADE = "upgrade"  # an installed server: newer Minecraft versions are considered (updates.strategy)


FAILED_BEFORE = "craft-conductor:failed"  # (a blocker's key: the update itself failed before)


@dataclass
class Blocker:
    key: str
    name: str
    reason: str
    required: bool
    dependency_of: str | None = None
    client_only: bool = False
    config: str | None = None    # "source:id" as listed in craft-conductor.toml, for mods listed there
    waiting: bool = False        # optional, but upgrades wait for every mod (wait_for_all_mods)
    #: the mod names from this one down to the one that has no build: ["A", "B", "C"] for A needs B needs C
    chain: list[str] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)    # the sites looked on for the one that has no build
    unchecked: list[str] = field(default_factory=list)  # sites that couldn't be asked, and why
    cause: str = ""  # why the last mod in the chain can't be used (``reason`` says it for this one)

    def explain(self, minecraft: str, loader: str) -> str:
        """In words, for people: what needs what, and where Craft Conductor looked. Whole sentences, each with its
        values in it: the page translates them one by one (#550)."""
        chain = self.chain or [self.name]
        cause = self.cause or self.reason
        if self.key == FAILED_BEFORE:
            text = f"This update was tried before: {cause}."
        elif len(chain) == 1:
            text = f"Can't use {chain[0]}: {cause}."
        else:
            needs = ", which requires ".join(chain[1:])
            why = "" if " has no " in cause else f" ({cause})"
            text = (f"{chain[0]} requires {needs}, but no compatible {chain[-1]} release was found "
                    f"for Minecraft {minecraft} using {LOADER_NAMES.get(loader, loader)}{why}.")
        if self.checked:
            unasked = f" ({'; '.join(self.unchecked)})" if self.unchecked else ""
            text += f" Craft Conductor checked {' and '.join(self.checked)}{unasked}."
        return text


@dataclass
class Changes:
    minecraft: tuple[str | None, str] | None = None
    loader: tuple[str | None, str] | None = None
    added: list[ModFile] = field(default_factory=list)
    updated: list[tuple[ModFile, ModFile]] = field(default_factory=list)
    removed: list[ModFile] = field(default_factory=list)

    @property
    def runtime(self) -> bool:
        return self.minecraft is not None or self.loader is not None

    @property
    def empty(self) -> bool:
        return not (self.runtime or self.added or self.updated or self.removed)

    @property
    def only_off(self) -> bool:
        return bool(self.removed) and not (self.runtime or self.added or self.updated)

    def summary(self, minecraft: bool = True) -> list[str]:
        """The changes, a line each. Without ``minecraft``: not Minecraft's version, for a message whose title says it
        (#555). A vanilla server's "loader" is Minecraft itself: its line would only say the same again."""
        lines = []
        if self.minecraft and minecraft:  # (each blank one word: the page translates these lines, #500)
            old, new = self.minecraft
            lines.append(f"Minecraft {old} -> {new}" if old else f"Minecraft (none) -> {new}")
        if self.loader and self.loader != self.minecraft:
            old, new = self.loader
            lines.append(f"loader {old} -> {new}" if old else f"loader (none) -> {new}")
        lines += [f"+ {m.name} {m.version_number}" for m in self.added]
        lines += [f"~ {new.name} {old.version_number} -> {new.version_number}" for old, new in self.updated]
        lines += [f"- {m.name} {m.version_number}" for m in self.removed]
        return lines


@dataclass
class Plan:
    minecraft: str
    loader: str
    loader_version: str | None
    mods: list[ModFile] = field(default_factory=list)
    blockers: list[Blocker] = field(default_factory=list)   # required mods that are not ready
    dropped: list[Blocker] = field(default_factory=list)    # optional / client-only mods left out
    loader_reason: str | None = None  # why the loader has no build, when it isn't "not yet"
    #: mods left off the server because only players need them (sides.py): in the friends' download
    players: list[ModFile] = field(default_factory=list)
    #: what each mod in the plan needs, by its mod site (mod key -> the keys, in the plan, it requires)
    needs: dict[str, list[str]] = field(default_factory=dict)
    pack_keys: set[str] = field(default_factory=set)    # mods from a modpack (held at the pack's files)
    projects: dict[str, Project] = field(default_factory=dict)  # mod key -> its project (name, slug, sides)
    unlist: list[str] = field(default_factory=list)  # left out as asked, as "source:id": off the mod list once this is in (#703)

    @property
    def complete(self) -> bool:
        return self.loader_version is not None and not self.blockers

    @property
    def loader_problem(self) -> str:
        """What to tell people when ``loader_version`` is None."""
        return self.loader_reason or f"{self.loader} has no build for Minecraft {self.minecraft} yet"

    @property
    def fingerprint(self) -> str:
        parts = [self.minecraft, self.loader, self.loader_version or ""]
        parts += sorted(f"{m.key}@{m.version_id}" for m in self.mods)
        return hashlib.sha1("\n".join(parts).encode()).hexdigest()[:16]

    def only_new(self, lock: Lock, off: Collection[str] = (), add: bool = True) -> Plan:
        """This plan with what's installed kept as it is: only the listed mods that aren't there yet go in, with what they
        need (not with ``add`` off), and the ones taken off the list or moved to players' mods (``off``: their keys) go,
        with what only they needed (#610)."""
        have, new = {m.key for m in lock.mods}, {m.key: m for m in self.mods}
        # (still listed, by another name, and just not to be had now: it stays)
        held = {x for b in [*self.dropped, *self.blockers] if not b.client_only for x in (b.key, b.config)}
        gone = {key for key in off if key not in new and key not in held}
        kept, left = lock.mods, gone
        while left:
            gone |= left
            kept = [m for m in kept if m.key not in gone]
            needed = {f"{m.source}:{d}": m.key for m in kept for d in m.dependencies}
            left = {m.key for m in kept if m.dependency_of in gone and m.key not in new and m.key not in needed}
        kept = [m if m.dependency_of not in gone else  # (Manage Mods shows it with one that still needs it)
                replace(m, dependency_of=needed[m.key] if m.key in needed else new[m.key].dependency_of) for m in kept]
        # (not what only a newer build of an installed mod needs: that build waits)
        coming: set[str] = set()
        todo = [m.key for m in self.mods if m.dependency_of is None] if add else []
        while todo:
            key = todo.pop()
            if key in new and key not in have and key not in coming:
                coming.add(key)
                todo += self.needs.get(key, [])
        return replace(self, minecraft=lock.minecraft, loader=lock.loader, loader_version=lock.loader_version,
                       mods=[*kept, *(m for m in self.mods if m.key in coming)])

    def changes(self, lock: Lock) -> Changes:
        c = Changes()
        if lock.minecraft != self.minecraft or not lock.installed:
            c.minecraft = (lock.minecraft, self.minecraft)
        if lock.loader_version != self.loader_version or lock.loader != self.loader:
            c.loader = (lock.loader_version, self.loader_version)
        old = {m.key: m for m in lock.mods}
        new = {m.key: m for m in self.mods}
        for key, m in new.items():
            if key not in old:
                c.added.append(m)
            elif old[key].version_id != m.version_id:
                c.updated.append((old[key], m))
        c.removed = [m for key, m in old.items() if key not in new]
        return c


def now_players(key: str, name: str, config: str | None, dependency_of: str | None = None) -> Blocker:
    return Blocker(key, name, f"{name} is in players' mods only (moved off the server)", False, dependency_of,
                   client_only=True, config=config)


def installed(lock: Lock) -> Plan:
    """What's installed, as a plan (a server that has nothing yet: all "")."""
    return Plan(lock.minecraft or "", lock.loader or "", lock.loader_version, lock.mods)


@dataclass
class Decision:
    plan: Plan | None
    #: newer versions that were considered and why they were not chosen
    blocked: list[Plan] = field(default_factory=list)
    latest: str | None = None
    policy: str = UPGRADE


DATAPACK_LOADERS = ("datapack",)  # Modrinth's builds of a mod as a datapack (ModSpec.datapack)
LOADER_NAMES = {"fabric": "Fabric", "neoforge": "NeoForge", "forge": "Forge", "quilt": "Quilt", "paper": "Paper",
                "purpur": "Purpur", "vanilla": "Vanilla"}


def newest_release(mojang: Mojang, loader: Loader) -> str:
    """What "latest" means for a new server: the newest release its loader has a build for
    (a loader can take days to support a new Minecraft). It depends on the loader chosen, never
    on the mods. When the loader's own site can't say (an outage), the newest release: the plan
    then says what's wrong instead of moving to an older Minecraft."""
    latest = mojang.latest_release()
    for version in mojang.newer_than(None)[:FIRST_INSTALL_LOOKBACK]:
        try:
            if loader.latest_version(version):
                return version
            if loader.missing_reason(version):
                return latest
        except Exception as e:  # (the plan finds out again, and says why)
            log.debug("couldn't ask %s about Minecraft %s: %s", loader.name, version, e)
            return latest
    return latest


def lowest(server: str, mod: str | None) -> str:
    """The more permissive of the server's and a mod's own release channel."""
    return max((server, mod or server), key=lambda c: CHANNEL_RANK.get(c, 0))


class Planner:
    def __init__(self, config: Config, lock: Lock, mojang: Mojang, loader: Loader,
                 providers: dict[str, ModProvider], unmanaged: list[str] | None = None,
                 leaving: tuple[str, frozenset[str]] | None = None, trim: Callable[[Plan], None] | None = None):
        self.config = config
        self.lock = lock
        self.mojang = mojang
        self.loader = loader
        self.providers = providers
        self.unmanaged = unmanaged or []
        self.leaving = leaving  # (Manager.leaving)
        self.trim = trim or (lambda plan: None)  # (Manager.trim: what a plan is, and whether it failed before, is known only then, #724)
        self._same: dict[tuple[str, str], Project | None] = {}  # (project key, site) -> the same mod there

    @property
    def policy(self) -> str:
        return UPGRADE if self.lock.minecraft else CREATE

    def _counterpart(self, project: Project, source: str) -> Project | None:
        """The same mod on another site (looked up once per check). Raises ModError when that
        site can't be asked."""
        key = (project.key, source)
        if key not in self._same:
            self._same[key] = self.providers[source].find_same(project)
        return self._same[key]

    def _elsewhere(self, project: Project, spec: ModSpec, minecraft: str, channel: str,
                   blocker: Blocker) -> tuple[Project, ModFile] | None:
        """A required dependency with no build on the site that names it: the same mod on the
        other mod site, for the same Minecraft and loader. ``blocker`` notes where it looked.
        Raises :class:`ClientOnly` when the other site says only players need it."""
        loaders = self.loader.mod_loaders
        for source in MOD_SOURCES:
            provider = self.providers.get(source)
            if source == spec.source or provider is None or not provider.handles(loaders):
                continue
            name = SOURCE_NAMES.get(source, source)
            try:
                other = self._counterpart(project, source)
            except ModError as e:
                blocker.unchecked.append(not_checked(provider, e))
                continue
            blocker.checked.append(name)
            if other is None:
                continue
            try:
                mod = provider.resolve(ModSpec(source, other.id, required=spec.required, dependency_of=spec.dependency_of,
                                               channel=spec.channel), minecraft, loaders, channel)
            except ClientOnly:
                raise  # (only players need it)
            except (Unavailable, ModError):
                continue
            log.info("%s has no build for Minecraft %s on %s; using the one on %s", project.name, minecraft,
                     SOURCE_NAMES.get(spec.source, spec.source), name)
            return other, mod
        return None

    def plan_for(self, minecraft: str) -> Plan:
        # A modpack's loader build is held while the server is on the pack's Minecraft (players on
        # the pack have that build: a newer one on the server can refuse them, #95).
        held = self.config.server.loader_version if minecraft == self.config.server.minecraft else ""
        plan = Plan(minecraft=minecraft, loader=self.loader.name,
                    loader_version=held or self.loader.latest_version(minecraft))
        if plan.loader_version is None:
            plan.loader_reason = self.loader.missing_reason(minecraft)
            if (self.lock.installed and minecraft == self.lock.minecraft and self.lock.loader == self.loader.name
                    and self.lock.loader_version):
                # The build this server runs exists, whatever the loader's list says just now (its
                # site can have an incomplete list for hours), so keep it and carry on with the mods.
                log.warning("%s lists no build for Minecraft %s just now; keeping the installed %s%s",
                            self.loader.name, minecraft, self.lock.loader_version,
                            f" ({plan.loader_reason})" if plan.loader_reason else "")
                plan.loader_version, plan.loader_reason = self.lock.loader_version, None
        if self.lock.installed and minecraft != self.lock.minecraft:
            for name in self.unmanaged:
                plan.blockers.append(Blocker(f"local:{name}", name,
                    "this local file has no verified build for the new Minecraft; identify it on the Mods page, "
                    "or disable it before changing Minecraft versions", True))
        channel = self.config.updates.mod_channel
        resolved: dict[str, ModFile] = {}
        failed: dict[str, Blocker] = {}
        client_only: set[str] = set()
        listed: dict[str, str] = {}  # project key -> "source:id" in craft-conductor.toml
        # A dependency's key on the site that names it -> the key it's known by here, when that's
        # another site's (found there, or the same mod already in the plan from there).
        alias: dict[str, str] = {}
        projects: dict[str, Project] = {}  # key -> project, to spot the same mod coming from another site
        going = self.leaving[1] if self.leaving and self.leaving[0] == minecraft else ()
        plan.unlist = [s.label for s in self.config.mods if s.label in going]
        queue = deque(s for s in self.config.mods if s.label not in going)
        pack_keys: set[str] = set()  # mods from a modpack: the pack lists what else they need
        only = set(self.config.client.only)  # moved to players' mods: never on the server

        def known(project: Project) -> str | None:
            """The key of the same mod already in the plan from another site, if it is."""
            for k, other in projects.items():
                if other.source != project.source and (k in resolved or k in failed or k in client_only) \
                        and same_project(project, other):
                    return k
            return None

        while queue:
            spec: ModSpec = queue.popleft()
            provider = self.providers[spec.source]
            config_id = f"{spec.source}:{spec.id}" if spec.dependency_of is None else None
            try:
                project = provider.project(spec.id)
            except ModError as e:
                failed[spec.label] = Blocker(spec.label, spec.id, str(e), spec.required, spec.dependency_of,
                                             config=config_id, checked=[SOURCE_NAMES.get(spec.source, spec.source)])
                continue
            key = project.key
            if config_id:
                listed.setdefault(key, config_id)
            elif key not in projects and (same := known(project)):
                alias[key] = key = same  # one copy, whichever site it came from first
            if key in only and key not in client_only:
                client_only.add(key)
                plan.dropped.append(now_players(key, project.name, config_id, spec.dependency_of))
                continue
            if key in resolved or key in failed or key in client_only:
                # Something required depends on it, so it is required too.
                if spec.required:
                    if key in resolved:
                        if not resolved[key].required and key not in pack_keys:
                            for dep in resolved[key].dependencies:
                                queue.append(ModSpec(resolved[key].source, dep, required=True, dependency_of=key,
                                                     channel=spec.channel))
                        resolved[key].required = True
                    elif key in failed:
                        failed[key].required = True
                continue
            projects[key] = project
            try:
                mod = provider.resolve(spec, minecraft, DATAPACK_LOADERS if spec.datapack else self.loader.mod_loaders,
                                       lowest(channel, spec.channel))
                if spec.datapack:  # (into the world's datapacks folder; a datapack needs no mods)
                    mod.datapack, mod.dependencies = True, []
            except ClientOnly as e:
                client_only.add(key)
                if spec.dependency_of is None:
                    plan.dropped.append(Blocker(key, project.name, str(e), False, client_only=True, config=config_id))
                continue
            except Unavailable as e:
                blocker = Blocker(key, project.name, str(e), spec.required, spec.dependency_of, config=config_id,
                                  chain=[project.name], checked=[SOURCE_NAMES.get(spec.source, spec.source)])
                # No build on the site that names it (the one it was picked from, or where a mod that
                # needs it says): the same mod on the other site. A datapack comes from Modrinth only.
                try:
                    found = None if spec.datapack else \
                        self._elsewhere(project, spec, minecraft, lowest(channel, spec.channel), blocker)
                except ClientOnly:
                    client_only.add(key)
                    continue
                if found is None:
                    failed[key] = blocker
                    continue
                other, mod = found
                alias[key] = mod.key
                if config_id:
                    mod.listed_as = config_id
                if mod.key in resolved:  # (already here, by another way)
                    if spec.required and not resolved[mod.key].required:
                        for dep in () if mod.key in pack_keys else resolved[mod.key].dependencies:
                            queue.append(ModSpec(mod.source, dep, required=True, dependency_of=mod.key, channel=spec.channel))
                        resolved[mod.key].required = True
                    continue
                projects[mod.key] = other
            if config_id and config_id != mod.key and not mod.listed_as:
                mod.listed_as = config_id  # (listed by its slug: Manage Mods shows it once, #134)
            resolved[mod.key] = mod
            if spec.pack:
                pack_keys.add(mod.key)
                continue
            for dep in mod.dependencies:
                queue.append(ModSpec(mod.source, dep, required=spec.required, dependency_of=mod.key, channel=spec.channel))

        # A mod whose dependency is unavailable is unavailable too.
        changed = True
        while changed:
            changed = False
            for key, mod in list(resolved.items()):
                needs = (alias.get(k, k) for k in (f"{mod.source}:{d}" for d in mod.dependencies))
                missing = [failed[k] for k in needs if k in failed]
                if missing:
                    del resolved[key]
                    failed[key] = Blocker(key, mod.name, f"needs {missing[0].name}: {missing[0].reason}",
                                          mod.required, mod.dependency_of, config=listed.get(key),
                                          chain=[mod.name, *(missing[0].chain or [missing[0].name])],
                                          checked=missing[0].checked, unchecked=missing[0].unchecked,
                                          cause=missing[0].cause or missing[0].reason)
                    changed = True

        plan.mods = sorted(resolved.values(), key=lambda m: m.name.lower())
        for key, mod in resolved.items():
            plan.needs[key] = [k for k in dict.fromkeys(alias.get(k, k) for k in (f"{mod.source}:{d}" for d in mod.dependencies))
                               if k in resolved and k != key]
        plan.pack_keys = pack_keys & set(resolved)
        plan.projects = {k: p for k, p in projects.items() if k in resolved}
        for b in failed.values():
            (plan.blockers if b.required else plan.dropped).append(b)
        if self.config.updates.wait_for_all_mods and self.lock.installed and minecraft != self.lock.minecraft:
            for b in [b for b in plan.dropped if not b.client_only]:
                plan.dropped.remove(b)
                b.waiting = True
                plan.blockers.append(b)
        if self.lock.installed and (minecraft, self.loader.name) == (self.lock.minecraft, self.lock.loader):
            self._keep_needed(plan, set(listed) - only)
        return plan

    def _keep_needed(self, plan: Plan, listed: set[str]) -> None:
        """A mod that was taken off the list and put back, as the server didn't start without it, stays as it is, with what
        it needs: every update would fail over it otherwise (#657). (On another Minecraft its file is of no use.)"""
        have, there = {m.key: m for m in self.lock.mods}, {m.key for m in plan.mods}
        same = {x for m in plan.mods for x in (m.filename, m.name.lower())}  # (the same mod, picked on another site since)
        todo, kept = [k for k in self.lock.needed if k not in listed], set()
        while todo:
            m = have.get(todo.pop())
            if m is None or m.key in there or {m.filename, m.name.lower()} & same:
                continue
            there.add(m.key)
            kept.add(m.key)
            plan.mods.append(m)
            plan.needs[m.key] = [x.key for x in self.lock.mods
                                 if x.dependency_of == m.key or x.key in {f"{m.source}:{d}" for d in m.dependencies}]
            todo += plan.needs[m.key]
        plan.mods.sort(key=lambda m: m.name.lower())
        plan.dropped = [b for b in plan.dropped if b.key not in kept]

    def current_version(self) -> str:
        if self.lock.minecraft:
            return self.lock.minecraft
        wanted = self.config.server.minecraft
        return newest_release(self.mojang, self.loader) if wanted == "latest" else wanted

    def _candidates(self) -> list[str]:
        if self.policy == CREATE:
            # A new server is made on the version chosen for it ("latest": the newest release
            # today), never on another one picked to suit the mods: see alternatives().
            return [self.current_version()]
        strategy = self.config.updates.strategy
        current = self.lock.minecraft
        if strategy == "mods-only" or current not in self.mojang.releases():
            return [current]  # a beta stays a beta until you choose otherwise
        newer = self.mojang.newer_than(current)
        if strategy == "latest":
            return newer[:1] + [current]
        return newer + [current]

    def decide(self, target: str | None = None, retry_failed: bool = False) -> Decision:
        """Pick the plan to apply. ``target`` forces a specific Minecraft version.

        Combinations that failed before are skipped by automatic upgrades, but tried again
        when someone asks (``retry_failed``) or when nothing is installed yet.
        """
        latest = self.mojang.latest_release()
        policy = self.policy
        if target:
            plan = self.plan_for(target)
            if plan.complete:
                self.trim(plan)
            return Decision(plan=plan if plan.complete else None, blocked=[] if plan.complete else [plan],
                            latest=latest, policy=policy)
        blocked = []
        skip_failed = self.lock.installed and not retry_failed
        for version in self._candidates():
            plan = self.plan_for(version)
            if plan.complete:
                self.trim(plan)
            if skip_failed and plan.complete and plan.fingerprint in self.lock.failed_plans:
                log.info("not retrying Minecraft %s automatically: the same update failed before", version)
                plan.blockers.append(Blocker(FAILED_BEFORE, "an earlier attempt",
                                             f"it failed ({self.lock.failed_plans[plan.fingerprint]}); "
                                             "update manually to try again", True))
            if plan.complete:
                return Decision(plan=plan, blocked=blocked, latest=latest, policy=policy)
            blocked.append(plan)
        return Decision(plan=None, blocked=blocked, latest=latest, policy=policy)

    def alternatives(self, chosen: str, limit: int = SUGGESTIONS) -> list[str]:
        """Other releases these mods and this loader would work on, newest first: only to
        offer when a new server's mods don't work on the version chosen for it. Nothing here
        changes that version; the person picks one of these, or doesn't."""
        out = []
        for version in self.mojang.newer_than(None)[:FIRST_INSTALL_LOOKBACK]:
            if version != chosen and self.plan_for(version).complete:
                out.append(version)
                if len(out) >= limit:
                    break
        return out
