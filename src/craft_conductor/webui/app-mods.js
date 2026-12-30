"use strict";
// The control panel: the Mods page, saved mod lists, exports. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

views.mods = () => {
  const me = hubInfo && hubInfo.servers ? hubInfo.servers.find((x) => x.id === server) : null;
  const plugins = !!me && runsPlugins(me.loader);
  const sees = can("mods.view"), manages = can("mods.manage");  // (without the first: only the config files, files.read)
  const configured = h("div");
  const installed = h("div");
  const sets = modSetsCard(() => load());
  let info = {};
  let friendInfo = null;  // friends' download (one mod list: the mods only players get are listed here too)
  let cfgInfo = null;
  const configsCard = h("div");
  const overview = h("div");

  const serverConfigButton = (key) => {
    const installed = (info.installed || []).find((m) => m.key === key);
    const group = installed && cfgInfo ? (cfgInfo.mods || []).find((g) => g.jar === installed.filename) : null;
    return group ? h("button", { class: "btn small", title: group.files.join("\n"),
      onclick: () => openConfigEditor(tf("{name} config", { name: group.name }), group.files) },
      (group.files.length > 1 ? tf("⚙ Config ({n})", { n: group.files.length }) : t("⚙ Config"))) : null;
  };
  // Will what the next update installs start, here and on players' computers (filecheck.py): after
  // every change. Its problems are on the mods' rows, with the fixes it found.
  let modCheck = null, checkedFor = "";
  const checkMods = async () => {
    if (plugins || !info.loader) return;
    const sig = JSON.stringify([info.configured, info.held, (info.installed || []).map((m) => m.key + "@" + m.version), info.unmanaged]);
    if (sig === checkedFor && modCheck && !modCheck.error) return;  // (nothing changed since the last one)
    checkedFor = sig;
    modCheck = { running: true };
    renderServerOverview(); refreshModManager("server-mods");
    try {
      const result = await runFileCheck(`mods:${server}`, "/api/mods/filecheck", {}, (j) => {
        modCheck.progress = j.total ? tf("{done} of {total}", { done: j.done, total: j.total }) : ""; refreshModManager("server-mods");
      });
      if (result === null) return;  // (a newer check took over)
      modCheck = { result };
    } catch (e) {
      modCheck = { error: e.message };
    }
    renderServerOverview(); refreshModManager("server-mods");
  };
  const held = (key) => (info.held || {})[key] || null;
  const versionsFor = (key, source) => (source === "modrinth" || source === "curseforge") && key && manages ? {
    key, held: held(key) ? held(key).version : null,
    load: () => api(`/api/mods/versions?key=${encodeURIComponent(key)}`),
    apply: async (version, label) => {
      const res = await act(() => api("/api/mods/pin", { method: "POST", body: { key, version } }));
      if (!res) return false;
      toast(version ? tf("Version {label} picked: it's installed with the next update, and updates leave it there.", { label })
        : "It follows the newest build again, from the next update.");
      versionLists.delete(key);
      await load();
      return true;
    } } : null;
  const heldLabel = (key) => held(key) ? held(key).number || t("a picked version") : null;
  // Take one mod off the server. One not installed yet says which mods went in friends' mods with it
  // (the page doesn't know what it needs until it's installed: #142), for friendsToo to ask about.
  const removeOne = async (x) => {
    const r = await api("/api/mods/remove", { method: "POST", body: { source: x.source, id: x.id } }).catch((e) => { toast(e.message, true); return null; });
    if (r && r.players_deps) x.deps = [...(x.deps || []), ...r.players_deps];
  };
  // After mods are taken off the server: the ones also in friends' mods (with the mods only they
  // needed) are asked about in one question; Cancel keeps them for friends.
  const friendsToo = async (specs) => {
    const configured = info.configured || [];
    const gone = new Set(specs.map((s) => s.key));
    const stays = (key) => configured.some((c) => !gone.has(c.key) && (c.key === key || (c.deps || []).some((d) => d.key === key)));
    const entries = new Map();  // entry in friends' mods -> its name
    for (const s of specs) {
      if (s.for_players) entries.set(s.for_players, s.name);
      for (const d of s.deps || []) if (d.for_players && !stays(d.key)) entries.set(d.for_players, d.name);
    }
    if (!entries.size) return;
    const names = listNames([...entries.values()]);
    const one = entries.size === 1;
    if (!(await ask(tf(one ? "{names} is also in your friends' mods. Remove it from their download too?" : "{names} are also in your friends' mods. Remove them from their download too?", { names })
      + "\n\n" + t(one ? "Cancel keeps it for friends." : "Cancel keeps them for friends."),
      { ok: "Remove from friends' mods" }))) return;
    if (await act(() => api("/api/client", { method: "POST", body: { mods: (info.players_mods || []).filter((x) => !entries.has(x)), was: info.players_mods || [] } }),
      tf("{names} removed from your friends' mods", { names }))) await load();  // (its row stayed, as a mod for players, #808)
  };
  const serverModItems = () => {
    const r = info || {};
    const configured = r.configured || [];
    const installed = new Map((r.installed || []).map((m) => [m.key, m]));
    const skipped = new Map((r.skipped || []).map((m) => [m.key, m.reason]));
    const onlyPlayers = new Set(r.players_only || []);
    const clientOnly = new Set((r.skipped || []).filter((m) => m.client_only).map((m) => m.key));
    // One mod list: where each mod goes (Server, Both, Players). Friends' download says which server
    // mods players get (the mod sites' word); without it, a mod is taken to be on both.
    const skip = new Set(r.players_skip || []);
    const pack = friendInfo && friendInfo.pack;
    const inPack = new Map(((pack && pack.mods) || []).concat((pack && pack.manual) || []).map((m) => [m.project, m]));
    const sideOf = (key) => {
      if (onlyPlayers.has(key)) return { value: "players" };
      if (clientOnly.has(key)) return { value: "players", options: ["players"] };  // (only runs on players' computers)
      if (skip.has(key)) return { value: "server" };
      if (plugins) return { value: "server", options: ["server"] };
      if (!pack) return { value: "both" };
      const p = inPack.get(key);
      return p ? { value: "both", guessed: !!p.guessed } : { value: "server" };
    };
    const sideFor = (key) => {
      const side = sideOf(key);
      const options = side.options || SIDES.map(([x]) => x);
      return { ...side, options, set: options.length > 1 && can("mods.manage") ? async (to) => {
        const res = await act(() => api("/api/mods/side", { method: "POST", body: { key, side: to } }));
        if (!res) return false;
        toast(res.message); await load();
      } : null };
    };
    const items = [];
    const seen = new Set();
    const needersOf = (key) => configured.filter((c) => (c.deps || []).some((d) => d.key === key));
    // A mod you picked that another picked mod needs (Fabric API, needed by AppleSkin) is yours: one row,
    // saying who else needs it, and it doesn't go with them.
    const picked = new Set(configured.map((c) => c.key));
    const depsOf = (spec) => (spec.deps || []).filter((d) => !picked.has(d.key));
    const removeSpecs = async (specs, what) => {
      for (const x of specs) await removeOne(x);
      toast(tf(specs.length === 1 ? "Removed {what}. It's uninstalled at the next update, with dependencies nothing else needs."
        : "Removed {what}. They're uninstalled at the next update, with dependencies nothing else needs.", { what }));
      await load();
      return true;
    };
    for (const spec of configured) {
      const inst = installed.get(spec.key);
      const others = needersOf(spec.key).filter((c) => c.key !== spec.key);
      seen.add(spec.key);
      items.push({
        key: spec.key, name: spec.name, source: spec.source, version: (inst || spec).version || "",
        channel: (inst || spec).channel || "release", minecraft: r.minecraft, loader: r.loader,
        origin: "selected by you",
        side: inst && inst.datapack ? null : sideFor(spec.key),
        tags: [spec.required ? null : "optional", inst && inst.datapack ? "datapack" : null,
          others.length ? tf("also needed by {names}", { names: listNames(others.map((c) => c.name)) }) : null,
          inst && spec.source && inst.source !== spec.source ? tf("from {site}", { site: inst.source === "curseforge" ? "CurseForge" : "Modrinth" }) : null].filter(Boolean),
        warning: skipped.get(spec.key) || "",
        versions: inst && inst.datapack ? null : versionsFor(spec.key, (inst || spec).source), held: heldLabel(spec.key),
        problems: problemsFor(modCheck && modCheck.result, spec.key),
        detail: inst ? (inst.datapack ? "In the world's datapacks folder." : "")
          : skipped.has(spec.key) ? "Not installed." : "Added; installed with the next update.",
        controls: () => h("div", { class: "row wrap" },
          !manages ? null : h("label", { class: "row small", title: "Required mods hold back Minecraft upgrades until they support the new version." },
            h("input", { type: "checkbox", checked: spec.required, onchange: async (e) => {
              await act(() => api("/api/mods/required", { method: "POST", body: { source: spec.source, id: spec.id, required: e.target.checked } }));
              await load();
            } }), "required"),
          serverConfigButton(spec.key)),
        remove: !manages ? null : async () => {
          const shared = depsOf(spec).map((d) => [d, needersOf(d.key).filter((c) => c.key !== spec.key)]).filter(([, others]) => others.length);
          const going = depsOf(spec).filter((d) => !shared.some(([x]) => x.key === d.key));
          if (!(await ask(tf("Remove {name}?", { name: spec.name }) +
            (going.length ? " " + tf("The mods it needs ({names}) go too.", { names: going.map((d) => d.name).join(", ") }) : "") +
            (shared.length ? " " + tf(shared.length === 1 ? "{names} stays, because other mods need it." : "{names} stay, because other mods need them.",
              { names: listNames(shared.map(([d]) => d.name)) }) : "") +
            " " + t("It's uninstalled at the next update."), { ok: "Remove", danger: true }))) return false;
          const changed = await removeSpecs([spec], spec.name);
          for (const [d, others] of shared) toast(tf(others.length === 1 ? "{name} wasn't removed: {names} needs it too." : "{name} wasn't removed: {names} need it too.",
            { name: d.name, names: listNames(others.map((c) => c.name)) }));
          await friendsToo([spec]);
          return changed;
        },
      });
    }
    const deps = new Map();
    for (const spec of configured) for (const d of depsOf(spec)) {
      if (!deps.has(d.key)) deps.set(d.key, { ...d, needers: [] });
      deps.get(d.key).needers.push(spec);
    }
    for (const [key, dep] of deps) {
      seen.add(key);
      const inst = installed.get(key);
      items.push({
        key, name: dep.name, source: dep.source || (inst || {}).source || "modrinth",
        version: dep.version || (inst || {}).version || "", channel: dep.channel || (inst || {}).channel || "release",
        minecraft: r.minecraft, loader: r.loader, dependency: true, neededBy: dep.needers.map((x) => x.name).join(", "),
        warning: skipped.get(key) || "", detail: "", side: sideFor(key),
        versions: versionsFor(key, dep.source || (inst || {}).source || "modrinth"), held: heldLabel(key),
        problems: problemsFor(modCheck && modCheck.result, key),
        controls: () => serverConfigButton(key),
        remove: !manages ? null : async () => {
          const needers = needersOf(key);
          if (!(await ask(tf(needers.length === 1 ? "{name} is needed by {names}, so removing it removes that mod too. Continue?"
            : "{name} is needed by {names}, so removing it removes those mods too. Continue?", { name: dep.name, names: needers.map((c) => c.name).join(", ") }),
            { ok: "Remove", danger: true }))) return false;
          const changed = await removeSpecs(needers, needers.map((c) => c.name).join(", "));
          await friendsToo(needers);
          return changed;
        },
      });
    }
    for (const m of r.installed || []) if (!seen.has(m.key)) items.push({
      key: m.key, name: m.name, source: m.source, version: m.version, channel: m.channel || "release",
      minecraft: r.minecraft, loader: r.loader, dependency: !!m.dependency_of,
      neededBy: m.dependency_of ? ((r.installed || []).find((x) => x.key === m.dependency_of) || {}).name : "",
      origin: m.dependency_of ? "" : "installed", tags: [m.manual ? "manual download" : null].filter(Boolean), detail: "",
      side: m.datapack ? null : sideFor(m.key),
      versions: m.datapack ? null : versionsFor(m.key, m.source), held: heldLabel(m.key),
      problems: problemsFor(modCheck && modCheck.result, m.key),
    });
    // Craft Conductor's own ping helper: one row, with no Change version or Remove (the switch on the
    // Dashboard's Connected Players card puts it in and takes it out), and not counted as one of your mods.
    if (r.helper) items.push({
      key: `helper:${r.helper.filename}`, name: r.helper.name, excludedFromCount: true,
      tags: ["Craft Conductor's own: shows players' ping"], detail: r.helper.filename,
    });
    for (const [name, on] of [...(r.unmanaged || []).map((x) => [x, true]), ...(r.disabled || []).map((x) => [x, false])]) {
      items.push({
        key: `local:${name}`, name, source: "local", origin: "your own file", tags: on ? ["unmanaged"] : ["unmanaged", "off"],
        // (your own files on the server aren't in friends' download: Players moves one there)
        side: on && !plugins ? { value: "server", options: friendInfo ? ["server", "players"] : ["server"], set: friendInfo && can("mods.manage") ? async () => {
          const res = await act(() => api("/api/mods/jar/to-players", { method: "POST", body: { name } }));
          if (!res) return false;
          toast(res.message); await load();
        } : null } : null,
        detail: "Not updated by Craft Conductor.", problems: on ? problemsFor(modCheck && modCheck.result, `local:${name}`, "server") : [],
        controls: !manages ? null : () => h("button", { class: "btn small", onclick: async () => {
          const res = await act(() => api("/api/mods/jar", { method: "POST", body: { name, off: !on, action: on ? "disable" : "enable" } }));
          if (res) { toast(res.message); await load(); }
        } }, on ? "Switch off" : "Switch on"),
        remove: !manages ? null : async () => {
          if (!(await ask(tf("Remove {name}? The file is deleted.", { name }), { ok: "Remove", danger: true }))) return false;
          const res = await act(() => api("/api/mods/jar", { method: "POST", body: { name, off: !on, action: "remove" } }));
          if (!res) return false;
          toast(res.message); await load(); return true;
        },
      });
    }
    // (a mod that only a players' mod needs is among what they get: one row, not another one for "left out" (#859))
    const theirs = playerItems(seen);
    for (const x of theirs) if (x.dependency && skipped.has(x.key)) Object.assign(x, { warning: skipped.get(x.key) || "", side: sideFor(x.key) });
    for (const x of r.skipped || []) if (!seen.has(x.key)) items.push({
      key: x.key, name: x.name || x.key, source: x.key.split(":")[0] || "unknown", warning: x.reason, origin: "not installed",
      side: sideFor(x.key),
    });
    return items.concat(theirs);
  };
  // The mods only players get that aren't the server's (a minimap, shaders, your own files for them):
  // friends' download (the Friends page used to list them on their own).
  const playerItems = (seen) => {
    const f = friendInfo;
    if (!f || plugins) return [];
    const pack = f.pack;
    const out = [];
    const manage = can("mods.manage");
    const listed = new Set(f.mods || []);
    const details = new Map((f.mod_details || []).map((x) => [x.source === "curseforge" ? x.slug : `modrinth:${x.id || x.slug}`, x]));
    const saveExtras = (mods) => api("/api/client", { method: "POST", body: { mods, was: f.mods || [] } });
    // On the server too (Both: friends keep it meanwhile, #627), or only there (Server: out of friends' extras).
    const toServer = (slug, name) => async (to) => {
      const [source, id] = slug.startsWith("curseforge:") ? ["curseforge", slug.slice(11)] : ["modrinth", slug];
      const res = await act(() => addServerMod({ source, id }));
      if (!res) return false;
      if (to === "server") await saveExtras((f.mods || []).filter((x) => x !== slug)).catch((e) => toast(e.message, true));
      if (res.key) await api("/api/mods/side", { method: "POST", body: { key: res.key, side: to } }).catch((e) => toast(e.message, true));
      toast(`${name}: ${t(sideName(to))}. ${t("It's installed with the next update.")}`);
      await load();
    };
    const removeExtra = (slug, name) => async () => {
      if (!(await ask(tf("Remove {name} from friends' download?", { name }), { ok: "Remove", danger: true }))) return false;
      const res = await act(() => saveExtras((f.mods || []).filter((x) => x !== slug)), tf("{name} removed", { name }));
      if (!res) return false;
      await load(); return true;
    };
    const extra = (key, d, m = {}) => {
      seen.add(key);
      out.push({ key, name: m.name || d.name, source: d.source || "modrinth", version: m.version || "",
        channel: m.channel || "release", origin: "selected by you",
        versions: versionsFor(key, d.source || "modrinth"), held: held(key) ? m.version || heldLabel(key) : null,  // (players' copy: the pack's build)
        side: { value: "players", options: SIDES.map(([x]) => x), set: manage ? toServer(d.slug, m.name || d.name) : null },
        problems: problemsFor(modCheck && modCheck.result, key, "client"),
        remove: manage ? removeExtra(d.slug, m.name || d.name) : null });
    };
    for (const m of pack ? [...(pack.mods || []), ...(pack.manual || [])] : []) {
      if (!m.project || seen.has(m.project) || m.side === "both" || m.local) continue;
      const d = details.get(m.project);
      if (d && listed.has(d.slug)) { extra(m.project, d, m); continue; }
      seen.add(m.project);
      out.push({ key: m.project, name: m.name, source: m.source || "modrinth", version: m.version || "", channel: m.channel || "release",
        dependency: !!m.needed_by, neededBy: m.needed_by || "", origin: m.needed_by ? "" : "from server",
        versions: versionsFor(m.project, m.source || "modrinth"), held: held(m.project) ? m.version || heldLabel(m.project) : null,
        side: { value: "players", options: ["players"] }, problems: problemsFor(modCheck && modCheck.result, m.project, "client") });
    }
    for (const [key, d] of details) if (!seen.has(key)) extra(key, d);  // (not in the download yet)
    for (const name of f.local_mods || []) {
      out.push({ key: `players-file:${name}`, name, source: "local", origin: "your own file", tags: ["local file"],
        side: { value: "players", options: ["players", "server"], set: manage ? async () => {
          const res = await act(() => api("/api/client/local/to-server", { method: "POST", body: { name } }));
          if (!res) return false;
          toast(res.message); await load();
        } : null },
        remove: manage ? async () => {
          if (!(await ask(tf("Remove {name} from friends' download?", { name }), { ok: "Remove", danger: true }))) return false;
          const res = await act(() => api("/api/client/local/remove", { method: "POST", body: { name } }), tf("{name} removed", { name }));
          if (!res) return false;
          await load(); return true;
        } : null });
    }
    return out;
  };
  const openServerMods = () => openModManager({
    title: plugins ? "Manage Plugins" : "Manage Mods",
    description: "Selected files, automatically added dependencies, versions, sources and compatibility details.",
    owner: "server-mods",
    getItems: serverModItems,
    getHeader: () => [fileCheckNotice(modCheck, "server", "The server wouldn't start with these mods:"),
      modCheck && modCheck.result && fileCheckBad(modCheck, "client") ? fileCheckNotice(modCheck, "client", "Players' Minecraft wouldn't start with these mods:") : null,
      (info.known_conflicts || []).length ? h("div", { class: "notice warn mb" },
      h("strong", {}, "Known compatibility reports"),
      (info.known_conflicts || []).map((x) => h("div", { class: "small" },
        (x.with.length ? `${x.mod} + ${x.with.join(" + ")}` : tf("{mod} (on its own)", { mod: x.mod })) +
        " · " + tf("reported by {n} people", { n: x.reports }))),
      h("div", { class: "small muted" }, "From Craft Conductor's shared list of mod conflicts. If the server starts fine, you can ignore this.")) : null],
    onChange: () => renderServerOverview(),
  });
  const renderServerOverview = () => {
    const items = serverModItems();
    fill(overview,
      modSummary(items, { noun: plugins ? "plugins" : "mods", manage: plugins ? "Manage Plugins" : "Manage Mods", open: openServerMods,
        alert: fileCheckBad(modCheck, "server") ? "The server wouldn't start with these mods: open Manage Mods to fix it"
          : fileCheckBad(modCheck, "client") ? "Players' Minecraft wouldn't start with these mods: open Manage Mods to fix it" : "" }),
      h("div", { class: "row mt-s wrap" },
        testButton({
          check: ["/api/mods/check", {}],
          trial: { server },
          keepWorking: async (res) => {
            for (const o of res.outliers) await api("/api/mods/remove", { method: "POST", body: { source: o.source, id: o.id } }).catch((e) => toast(e.message, true));
            toast(tf("Removed {x}. They're uninstalled at the next update.", { x: res.outliers.map((o) => o.id).join(", ") }));
            load();
          },
        }),
        PACK_LOADERS.includes(info.loader) && info.minecraft && can("mods.view")
          ? h("button", { class: "btn", onclick: makeModpack }, "Make a modpack…") : null,
        hubInfo && hubInfo.local ? folderBtn("mods", plugins ? "Plugins folder" : "Mods folder") : null,
        hubInfo && hubInfo.local ? folderBtn("config", "Config folder") : null));
  };
  let asked = 0, shown = 0;
  const load = async () => {
    const nth = ++asked;
    const [r, cfg, fr] = await Promise.all([sees ? api("/api/mods").catch(() => null) : null, can("files.read") ? api("/api/configs").catch(() => null) : null,
      !plugins && hubInfo && !hubInfo.single && can("friends.share") ? api("/api/client").catch(() => null) : null]);
    if (nth < shown || (!r && sees)) return;  // (a later look is on the page already: this one may not have the last change, #746)
    shown = nth;
    info = r || {};
    friendInfo = fr && fr.available ? fr : null;
    cfgInfo = cfg;
    // Config files, matched to mods by the ids inside their jars.
    const groupByJar = new Map(((cfg && cfg.mods) || []).map((g) => [g.jar, g]));
    const groupFor = (key) => { const x = r.installed.find((m) => m.key === key); return x ? groupByJar.get(x.filename) : null; };
    const cfgBtn = (g) => g ? h("button", { class: "btn small", title: g.files.join("\n"), onclick: () => openConfigEditor(tf("{name} config", { name: g.name }), g.files) },
      (g.files.length > 1 ? tf("⚙ Config ({n})", { n: g.files.length }) : t("⚙ Config"))) : null;
    fill(configsCard, cfg && (cfg.mods.length || cfg.other.length) ? card(["Mod config files",
      infoTip("Change how mods behave. Most changes apply when the server restarts; the previous version of a file is kept each time you save.")],
      h("ul", { class: "list" }, cfg.mods.map((g) => h("li", {},
        h("div", { class: "grow" }, h("strong", { translate: "no" }, g.name), h("div", { class: "small muted" }, g.files.join(", "))), cfgBtn(g))),
        cfg.other.length ? h("li", {}, h("div", { class: "grow" }, h("strong", {}, "Other config files"),
          h("div", { class: "small muted" }, tf("{n} file(s) not matched to an installed mod", { n: cfg.other.length }))),
          h("button", { class: "btn small", onclick: () => openConfigEditor("Other config files", cfg.other) }, "⚙ Open")) : null))
      : sees ? null : h("p", { class: "empty" }, "No mod has config files here yet."));
    if (!r) return;
    // Each mod you added, with the mods installed because it needs them: they go together.
    const removeMods = async (specs, what) => {
      for (const x of specs) await removeOne(x);
      toast(tf(specs.length === 1 ? "Removed {what}. It's uninstalled at the next update, with dependencies nothing else needs."
        : "Removed {what}. They're uninstalled at the next update, with dependencies nothing else needs.", { what }));
      await load();
      await friendsToo(specs);
    };
    const needersOf = (depKey) => r.configured.filter((c) => c.deps.some((d) => d.key === depKey));
    fill(configured, r.configured.length ? h("ul", { class: "list" }, r.configured.flatMap((s) => [h("li", {},
      h("div", { class: "grow" }, h("strong", { translate: "no" }, s.name), h("span", { class: "tag" }, s.source), channelTag(s.channel)),
      h("label", { class: "row", title: "Every mod holds back Minecraft upgrades until it supports the new version." },
        h("input", { type: "checkbox", checked: s.required, onchange: (e) => act(() => api("/api/mods/required", { method: "POST", body: { source: s.source, id: s.id, required: e.target.checked } })) }),
        "required"),
      cfgBtn(groupFor(s.key)),
      h("button", { class: "btn danger small", onclick: async () => {
        // Dependencies another mod also needs stay; say so before and after.
        const shared = s.deps.map((d) => [d, needersOf(d.key).filter((c) => c.key !== s.key)]).filter(([, others]) => others.length);
        const going = s.deps.filter((d) => !shared.some(([x]) => x.key === d.key));
        if (!(await ask(tf("Remove {name}?", { name: s.name }) +
          (going.length ? " " + tf("The mods it needs ({names}) go too.", { names: going.map((d) => d.name).join(", ") }) : "") +
          (shared.length ? " " + tf(shared.length === 1 ? "{names} stays, because other mods need it." : "{names} stay, because other mods need them.",
            { names: listNames(shared.map(([d]) => d.name)) }) : "") +
          " " + t("It's uninstalled at the next update."), { ok: "Remove", danger: true }))) return;
        removeMods([s], s.name);
        for (const [d, others] of shared) toast(tf(others.length === 1 ? "{name} wasn't removed: {names} needs it too." : "{name} wasn't removed: {names} need it too.",
            { name: d.name, names: listNames(others.map((c) => c.name)) }));
      } }, "Remove")),
      ...s.deps.map((d) => h("li", { class: "dep" },
        h("div", { class: "grow" }, "↳ ", h("strong", { translate: "no" }, d.name), h("span", { class: "tag" }, tf("needed by {names}", { names: needersOf(d.key).map((c) => c.name).join(", ") }))),
        h("button", { class: "btn ghost small", onclick: async () => {
          const needers = needersOf(d.key);
          if (await ask(tf(needers.length === 1 ? "{name} is needed by {names}, so removing it removes that mod too. Continue?"
            : "{name} is needed by {names}, so removing it removes those mods too. Continue?", { name: d.name, names: needers.map((c) => c.name).join(", ") }), { ok: "Remove", danger: true }))
            removeMods(needers, needers.map((c) => c.name).join(", "));
        } }, "Remove")))])) : h("p", { class: "empty" }, "No mods configured."));

    const neededBy = (key) => {
      const by = (r.installed.find((x) => x.key === key) || {}).name;
      return by ? tf("needed by {names}", { names: by }) : t("needed by another mod");
    };
    fill(installed, 
      r.installed.length ? h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Mod"), h("th", {}, "Version"), h("th", {}, "File"))),
        h("tbody", {}, r.installed.map((m) => h("tr", {},
          h("td", { translate: "no" }, m.name, m.dependency_of ? h("span", { class: "tag" }, neededBy(m.dependency_of)) : null, m.manual ? h("span", { class: "tag warn" }, "manual") : null),
          h("td", {}, m.version), h("td", {}, h("code", {}, m.filename)))))) : h("p", { class: "empty" }, "Nothing installed yet."),
      (r.known_conflicts || []).length ? h("div", { class: "notice warn mt-s" }, h("strong", {}, "Other people found these don't work together: "),
        r.known_conflicts.map((x) => h("div", { class: "small" }, (x.with.length ? `${x.mod} + ${x.with.join(" + ")}` : tf("{mod} (on its own)", { mod: x.mod }))
          + " · " + tf("reported by {n} people", { n: x.reports }))),
        h("div", { class: "small muted" }, "From Craft Conductor's shared list of mod conflicts. If the server starts fine, you can ignore this.")) : null,
      r.skipped.length ? h("div", { class: "notice warn mt-s" }, h("strong", {}, "Not installed: "),
        r.skipped.map((x) => h("div", { class: "small" }, `${x.key}: ${t(x.reason)}`))) : null,
      r.unmanaged.length || (r.disabled || []).length ? h("div", { class: "mt-s" },
        h("h4", {}, runsPlugins(r.loader) ? "Plugins you added yourself" : "Jars you added yourself"),
        h("p", { class: "muted small" }, "Not updated by Craft Conductor. Switching one off keeps the file (as .jar.disabled) so you can switch it back on; changes apply at the next restart."),
        h("ul", { class: "list" },
          [...r.unmanaged.map((x) => [x, true]), ...(r.disabled || []).map((x) => [x, false])].map(([x, on]) => h("li", {},
            h("code", { class: "grow" }, x), on ? null : h("span", { class: "tag" }, "off"),
            h("button", { class: "btn small", onclick: () => act(() => api("/api/mods/jar", { method: "POST", body: { name: x, off: !on, action: on ? "disable" : "enable" } })).then((res) => { if (res) { toast(res.message); load(); } }) }, on ? "Switch off" : "Switch on"),
            h("button", { class: "btn small ghost", onclick: async () => (await ask(tf("Remove {x}? The file is deleted.", { x }), { ok: "Remove", danger: true })) &&
              act(() => api("/api/mods/jar", { method: "POST", body: { name: x, off: !on, action: "remove" } })).then((res) => { if (res) { toast(res.message); load(); } }) }, "Remove"))))) : null,
    );
    renderServerOverview();
    refreshModManager("server-mods");
    checkMods();
  };

  const picker = h("input", { type: "file", multiple: true, accept: ".jar", class: "hidden" });
  picker.addEventListener("change", async () => {
    for (const f of [...picker.files]) {
      const r = await api(`/api/mods/local?filename=${encodeURIComponent(f.name)}`, { method: "POST", raw: f })
        .catch((e) => { toast(`${f.name}: ${t(e.message)}`, true); return null; });
      if (r) toast(r.already ? tf("{name} is on this server already", { name: r.name }) : r.managed ? tf("{name}: found on Modrinth, so Craft Conductor will keep it up to date", { name: r.name }) : tf("{name} added as your own file (Craft Conductor won't update it)", { name: r.name }));
    }
    picker.value = "";
    load();
  });
  const sources = h("div", { class: "source-buttons" },
    h("button", { type: "button", class: "btn", onclick: () => picker.click() }, ccText("📁 Local files", "folder", { head: true }),
      h("span", { class: "small muted" }, ".jar files on this computer")),
    h("button", { type: "button", class: "btn", onclick: () => openBrowser({ type: "mod", target: server, loader: info.loader || "", version: info.minecraft || "" }) },
      ccText(plugins ? "🔎 Download plugins" : "🔎 Download mods", "search", { head: true }), h("span", { class: "small muted" }, plugins ? "Browse Modrinth and Hangar" : "Browse Modrinth and CurseForge")),
    (hubInfo && hubInfo.single) || !isOwner() ? null : h("button", { type: "button", class: "btn", onclick: () => openBrowser({ type: "modpack", target: "setup" }) },
      ccText("📦 Modpacks", "box", { head: true }), h("span", { class: "small muted" }, "Start a new server from a pack")),
    picker);

  fill($("#main"), 
    h("h1", { class: "view-title" }, plugins ? "Plugins" : "Mods"),
    !manages ? null : card(plugins ? "Add plugins" : "Add mods", sources,
      plugins ? h("p", { class: "muted small mt-s" }, "Paper and Purpur run Paper, Spigot and Bukkit plugins from their plugins folder. Players don't need them.") : null),
    h("div", { class: "mt" }, configsCard),
    !sees ? null : h("div", { class: "mt" }, card(plugins ? "Plugins on this server" : "Mods on this server", overview)),
    !sees ? null : h("div", { class: "mt" }, sets.el),
  );
  const loadSets = () => { if (sees) sets.load(); };
  load();
  loadSets();
  return { onJobDone: () => { load(); loadSets(); }, refresh: load };
};

// Saved mod lists: keep the mods under a name, switch lists, and go back ("Before …" is saved
// by itself on every switch). Power users can download a list and load it on another server.
function modSetsCard(after) {
  const manages = can("mods.manage");  // (else: the lists, and each as a file)
  const list = h("div");
  const name = h("input", { placeholder: "e.g. Survival with tech mods", maxlength: 60, "aria-label": t("Name of the saved mod list") });
  const file = h("input", { type: "file", accept: ".json,application/json", class: "hidden" });
  const load = async () => {
    const r = await api("/api/modsets").catch(() => null);
    if (!r) return;
    fill(list, r.sets.length ? h("ul", { class: "list" }, r.sets.map((x) => h("li", {},
      h("div", { class: "grow" }, h("strong", { translate: "no" }, x.name),
        h("div", { class: "muted small" }, tf(x.mods.length === 1 ? "{n} mod" : "{n} mods", { n: x.mods.length }) + (x.minecraft ? ` · Minecraft ${x.minecraft}` : "") +
          (x.saved ? " · " + tf("saved {when}", { when: ago(x.saved) }) : ""), x.mods.length ? h("span", { title: x.mods.join(", ") }, " ⓘ") : null)),
      !manages ? null : h("button", { class: "btn small", onclick: async () => {
        if (!(await ask(tf("Switch to \"{name}\"?", { name: x.name }) + "\n\n" + tf("The mods you have now are saved first as \"Before {name}\", so you can switch back. The new list is installed with the next update.", { name: x.name }), { ok: "Switch" }))) return;
        const res = await act(() => api("/api/modsets/restore", { method: "POST", body: { name: x.name } }));
        if (!res) return;
        toast(res.message);
        const mc = status && status.minecraft;
        if (mc && can("updates.apply") && await ask(tf("Install the mods from \"{name}\" now?", { name: x.name }) + "\n\n" + tf("The server updates its mods for Minecraft {minecraft} and restarts (players get the countdown first).", { minecraft: mc }), { ok: "Install now" }))
          await act(() => api("/api/updates/apply", { method: "POST", body: { target: mc } }), "Installing…");
        load(); after();
      } }, "Switch to it"),
      h("a", { class: "btn small ghost", href: scoped(`/api/modsets/export?name=${encodeURIComponent(x.name)}`), download: "", title: "Download as a file" }, "⬇"),
      !manages ? null : h("button", { class: "btn small ghost", title: "Delete", onclick: async () => (await ask(tf("Delete the saved list \"{name}\"? The server's mods don't change.", { name: x.name }), { ok: "Delete", danger: true })) &&
        act(() => api("/api/modsets/delete", { method: "POST", body: { name: x.name } }), "Deleted").then(load) }, "✕"))))
      : h("p", { class: "muted small" }, "No saved lists yet."));
  };
  file.addEventListener("change", async () => {
    const f = file.files[0];
    file.value = "";
    if (!f) return;
    let set;
    try { set = JSON.parse(await f.text()); } catch (_) { toast("That file isn't a mod list saved from Craft Conductor.", true); return; }
    const r = await act(() => api("/api/modsets/import", { method: "POST", body: { set } }));
    if (r) { toast(r.message); load(); }
  });
  const el = card(["Saved mod lists",
    infoTip("Save the mods you have now under a name, switch to another list, and switch back. Switching saves the current mods first.")],
    !manages ? null : h("div", { class: "row" }, name, h("button", { class: "btn", onclick: async () => {
      if (!name.value.trim()) { toast("Give the list a name.", true); return; }
      const r = await act(() => api("/api/modsets/save", { method: "POST", body: { name: name.value.trim() } }));
      if (r) { toast(r.message); name.value = ""; load(); }
    } }, "Save the current mods")),
    list,
    !manages ? null : h("div", { class: "row mt-s small" }, h("button", { class: "btn small ghost", onclick: () => file.click() }, "Load a list from a file…"), file));
  return { el, load };
}

// Put back one area of the world from a backup: griefing or a bad explosion undone, everything
// else kept as it is now. The corners are block coordinates (F3 in the game shows them).
function openAreaRestore(b) {
  if ($("#area-restore")) return;
  const num = (v) => h("input", { type: "number", value: v, class: "narrow" });
  const x1 = num(-50), z1 = num(-50), x2 = num(50), z2 = num(50);
  const dim = h("select", { "aria-label": "Dimension" }, [["overworld", "Overworld"], ["nether", "The Nether"], ["end", "The End"]]
    .map(([v, l]) => h("option", { value: v }, l)));
  const note = h("p", { class: "muted small" });
  const update = () => {
    const w = Math.abs(Math.floor(x2.value / 16) - Math.floor(x1.value / 16)) + 1, d = Math.abs(Math.floor(z2.value / 16) - Math.floor(z1.value / 16)) + 1;
    note.textContent = tf("{chunks} chunk(s): {w} × {d} blocks, rounded out to whole chunks.", { chunks: w * d, w: w * 16, d: d * 16 });
  };
  [x1, z1, x2, z2].forEach((el) => el.addEventListener("input", update));
  update();
  const close = () => $("#area-restore").remove();
  const go = async () => {
    const body = { name: b.name, dimension: dim.value, x1: Number(x1.value), z1: Number(z1.value), x2: Number(x2.value), z2: Number(z2.value) };
    if (!(await ask(tf("Put this area back as it was in {name}? Everything else in the world stays as it is now. ", { name: b.name }) +
      t("Craft Conductor backs up the world first, so you can undo it."), { ok: "Put it back", danger: true }))) return;
    const r = await act(() => api("/api/backups/area", { method: "POST", body }), "Putting the area back…");
    if (r) close();
  };
  document.body.append(h("div", { class: "modal-backdrop", id: "area-restore", role: "dialog", "aria-modal": "true" },
    h("div", { class: "modal" },
      h("h2", {}, "Put back an area"),
      h("p", { class: "small" }, "From ", h("code", { translate: "no" }, b.name), ". Type two opposite corners (the x and z numbers F3 shows in the game)."),
      h("div", { class: "row" }, h("span", {}, "From x"), x1, h("span", {}, "z"), z1),
      h("div", { class: "row mt-s" }, h("span", {}, "To x"), x2, h("span", {}, "z"), z2),
      h("label", { class: "mt-s" }, "Dimension", dim),
      note,
      h("p", { class: "muted small" }, "Blocks, chests, animals and villagers in that area go back to how they were. Players' inventories don't change."),
      h("div", { class: "row mt" }, h("button", { class: "btn primary", onclick: go }, "Put it back"), h("button", { class: "btn ghost", onclick: close }, "Cancel")))));
}

// What a backup or an export can hold (parts.py), and the secrets an export can carry, locked
// with a password made for it (parts.SENSITIVE).
const PART_LABELS = {
  world: "The world",
  mods: "Mods and plugins (and your own mods for players)",
  configs: "Mod and plugin settings",
  players: "Player lists (operators, whitelist, bans by name)",
  maps: "Web map files (BlueMap, Dynmap: big, and they can be drawn again)",
};
const SENSITIVE_LABELS = {
  discord_webhook: "Discord webhook URL",
  curseforge_api_key: "CurseForge key",
  invite_secret: "Friends' invite secret",
  panel_password: "Control panel password (from craft-conductor.toml)",
  rcon: "RCON password and Minecraft's management secret",
  ip_bans: "IP bans (players' IP addresses)",
};

// Choices in a box like ask()'s: resolves to the ticked keys, or null for Cancel.
function chooseInBox(id, title, groups, okLabel) {
  return new Promise((resolve) => {
    const boxes = [];
    const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(false); } };
    const done = (yes) => {
      document.removeEventListener("keydown", onKey, true);
      closeToast(id);
      resolve(yes ? boxes.filter(([, box]) => box.checked).map(([key]) => key) : null);
    };
    document.addEventListener("keydown", onKey, true);
    stickyToast(id, [
      h("strong", {}, title),
      groups.map(([heading, note, items]) => items.length ? h("div", { class: "mt-s" },
        heading ? h("strong", { class: "small" }, heading) : null, note ? h("p", { class: "small muted" }, note) : null,
        items.map(([key, label, checked]) => {
          const box = h("input", { type: "checkbox", checked: !!checked });
          boxes.push([key, box]);
          return h("label", { class: "row check-row small" }, box, h("span", {}, label));
        })) : null),
      h("div", { class: "row mt-s" },
        h("button", { class: "btn small primary", onclick: () => done(true) }, okLabel),
        h("button", { class: "btn small ghost", onclick: () => done(false) }, "Cancel"))]);
  });
}

// Export server…: pick what goes in; secrets picked go in locked with a password shown once.
async function startExport() {
  const info = await api("/api/export").catch((e) => { toast(e.message, true); return null; });
  if (!info) return;
  const picked = await chooseInBox("export-choices", "What goes in the export?", [
    [null, "Always in it: Craft Conductor's settings for the server, Minecraft and its loader, and server.properties (without passwords). Logs never go. What's locked in backups only opens on this computer.",
      [...info.parts.map((p) => [`part:${p}`, PART_LABELS[p] || p, true]),
        ...(info.has_backups ? [["backups", "Include backups (bigger file)", false]] : [])]],
    ["Passwords, keys and IP addresses", "Only what you tick goes, locked with a password Craft Conductor makes for this export (shown once).",
      info.sensitive.map((s) => [`secret:${s}`, SENSITIVE_LABELS[s] || s, false])],
  ], "Export");
  if (!picked) return;
  const r = await act(() => api("/api/export", { method: "POST", body: {
    parts: picked.filter((k) => k.startsWith("part:")).map((k) => k.slice(5)),
    secrets: picked.filter((k) => k.startsWith("secret:")).map((k) => k.slice(7)),
    backups: picked.includes("backups") } }), "Exporting…");
  if (r && r.password) showExportPassword(r.password);
}

function showExportPassword(password) {
  const id = "export-password";
  stickyToast(id, [
    h("strong", {}, "Write down this export's password"),
    h("p", { class: "small" }, "The passwords, keys and IP addresses you picked are locked with it. Import a server… asks for it on the other computer. Craft Conductor doesn't keep it: without it, those stay locked (the rest still imports)."),
    h("p", { class: "mt-s" }, h("code", { class: "export-password" }, password)),
    h("div", { class: "row mt-s" },
      h("button", { class: "btn small primary", onclick: () => closeToast(id) }, "I've saved it"),
      h("button", { class: "btn small", onclick: async () => {
        try { await navigator.clipboard.writeText(password); toast("Copied"); } catch (_) { toast("Select the password and copy it", true); }
      } }, "Copy"))]);
}

// Import a server…: an export with a locked part asks for its password (or goes without it).
function askImportPassword(locked) {
  return new Promise((resolve) => {
    const id = "import-password";
    const input = h("input", { type: "text", autocomplete: "off", spellcheck: "false", placeholder: "XXXX-XXXX-XXXX-XXXX-XXXX-XXXX" });
    const onKey = (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(null); }
      else if (e.key === "Enter" && document.activeElement === input) { e.preventDefault(); done({ password: input.value }); }
    };
    const done = (answer) => { document.removeEventListener("keydown", onKey, true); closeToast(id); resolve(answer); };
    document.addEventListener("keydown", onKey, true);
    stickyToast(id, [
      h("strong", {}, "This export's passwords and keys are locked"),
      h("p", { class: "small" }, "Type the password Craft Conductor showed when it was made, to bring along: ",
        locked.map((k) => (SENSITIVE_LABELS[k] || k).toLowerCase()).join(", "), "."),
      input,
      h("div", { class: "row mt-s" },
        h("button", { class: "btn small primary", onclick: () => done({ password: input.value }) }, "Import"),
        h("button", { class: "btn small", onclick: () => done({ skip: true }) }, "Import without them"),
        h("button", { class: "btn small ghost", onclick: () => done(null) }, "Cancel"))]);
    input.focus();
  });
}

const BACKUP_PARTS = [
  ["world", "World"], ["mods", "Mods and plugins"], ["configs", "Mod and plugin configs"],
  ["players", "Player lists (ops, whitelist, bans)"],
  ["maps", "Web map files (BlueMap, Dynmap)"],
  ["secrets", "Passwords, keys and IP bans (locked to this computer)"],
  ["logs", "Logs and crash reports (locked to this computer)"],
];
