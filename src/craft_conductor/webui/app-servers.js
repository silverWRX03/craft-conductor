"use strict";
// The control panel: deleting a server, the server list. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

// ------------------------------------------------------------ delete a server
// After a server is deleted: its Windows Firewall rule(s), made by Craft Conductor for its port, can go too (Windows
// asks for permission once). Keep leaves them.
async function offerRemoveFirewallRules(what, rules) {
  const listed = rules.map((x) => x.name).join("\n");
  const one = rules.length === 1;
  const question = what  // (written in parts, each translated: a name or port inside isn't, #502)
    ? `${tf(one ? "Remove the Windows Firewall rule for {name}?" : "Remove the Windows Firewall rules for {name}?", { name: what })}\n\n`
      + `${tf(one ? "Craft Conductor made this rule to let friends reach port {port}, and nothing here uses that port any more:" : "Craft Conductor made these rules to let friends reach port {port}, and nothing here uses that port any more:", { port: rules[0].port })}\n${listed}\n\n${t("Windows asks for permission once.")}`
    : `${one ? t("Remove this Windows Firewall rule that Craft Conductor made?") : tf("Remove all {n} Windows Firewall rules that Craft Conductor made?", { n: rules.length })}\n\n${listed}\n\n`
      + t("Servers that are still here will need Check my setup → Let them through Windows Firewall again for friends to reach them. Windows asks for permission once.");
  if (!(await ask(question, { ok: "Remove", cancel: "Keep" }))) return;
  const r = await act(() => api("/api/hub/firewall/remove", { method: "POST", body: { names: rules.map((x) => x.name) } }), "Removing…");
  if (r) toast(r.message);
}

function deleteServer(s, after) {
  if ($("#delete-server")) return;
  let everything = false;
  const box = h("div", { class: "modal compact" });
  const close = () => { const m = $("#delete-server"); if (m) m.remove(); };
  // (Windows: the rules Craft Conductor made for this server's port, looked up while the server is still here. Said
  // before the delete, so the question about them afterwards isn't a surprise, #311.)
  const firewallNote = h("div");
  const lookup = hubInfo && hubInfo.local
    ? api(`/api/hub/firewall-rules?id=${encodeURIComponent(s.id)}`).then((x) => x.rules || []).catch(() => []) : Promise.resolve([]);
  lookup.then((rules) => {
    if (!rules.length) return;
    const one = rules.length === 1;
    fill(firewallNote, h("div", { class: "notice", role: "status" },
      h("strong", {}, one ? "It has a rule in Windows Firewall: " : tf("It has {n} rules in Windows Firewall: ", { n: rules.length })),
      rules.map((x) => x.name).join(", "), ". ",
      one ? t("After it's deleted you'll be asked whether to remove that rule too.") : t("After it's deleted you'll be asked whether to remove them too.")));
  });
  const copiesNote = h("span");  // (copies of its backups in the second folder or the cloud: they stay, #761)
  api(`/api/hub/copies?id=${encodeURIComponent(s.id)}`).then(({ places }) => {
    if (places.length) fill(copiesNote, " ", tf("Copies of its backups stay in {places}.", { places: places.join(", ") }));
  }).catch(() => {});
  const render = (error) => {
    const typed = h("input", { autocomplete: "off", translate: "no", placeholder: s.name });
    const go = async (e) => {
      e.preventDefault();
      if (everything && typed.value.trim() !== s.name) return render(tf("Type the server's name, {name}, to delete everything.", { name: s.name }));
      try {
        const rules = await lookup;
        const r = await api("/api/hub/delete", { method: "POST", body: { id: s.id, delete_files: everything } });
        close();
        toast(`${s.name}: ${t(r.message)}`);
        if (after) after();
        if (rules.length) offerRemoveFirewallRules(s.name, rules);
      } catch (err) { if (!(err instanceof Unauthorized)) render(err.message); }
    };
    const choice = (value, title, desc) => h("button", { type: "button", class: "choice" + (everything === value ? " selected" : "") + (value ? " danger" : ""),
      onclick: () => { everything = value; render(); } }, h("strong", {}, title), h("span", { class: "small muted" }, desc));
    fill(box,
      h("h2", { id: "delete-title" }, tf("Delete {name}?", { name: s.name })),
      s.state === "running" || s.state === "starting" || s.state === "still running" ? h("div", { class: "notice warn" },
        s.state === "still running" ? h("p", {}, LEFT_PLAYERS) : null, "Stop the server first.") : null,
      h("p", {}, "Would you also like to delete its world, mods and everything else that belongs to it?"),
      firewallNote,
      h("div", { class: "choices" },
        choice(false, "Keep the files", s.folder ? tf("Take it off the list; the world and mods stay in {folder}.", { folder: s.folder })
          : t("Take it off the list; the world and mods stay where they are.")),  // (invited people aren't told the folder)
        choice(true, "Delete everything", [t("The world, mods, backups and settings are erased. This can't be undone."), copiesNote])),
      h("form", { class: "mt", onsubmit: go },
        everything ? h("label", {}, tf("Type {name} to confirm", { name: s.name }), typed) : null,
        h("p", { class: "error" }, error || ""),
        h("div", { class: "row" },
          h("button", { class: "btn danger", type: "submit" }, everything ? "Delete everything" : "Remove from the list"),
          h("button", { class: "btn ghost", type: "button", onclick: close }, "Cancel"))));
    if (everything) typed.focus();
  };
  render();
  document.body.append(h("div", { class: "modal-backdrop", id: "delete-server", role: "dialog", "aria-modal": "true", "aria-labelledby": "delete-title" }, box));
}

// Where to enter again each secret an export left out (transfer.LEFT_OUT).
const IMPORT_LEFT_OUT = {
  discord_webhook: "the Discord webhook URL (this server's Settings)",
  curseforge_api_key: "the CurseForge key (Craft Conductor settings → Connections → CurseForge)",
  invite_secret: "friends' invite links (make new ones on the Friends page)",
  panel_password: "the control panel password set in craft-conductor.toml",
  rcon: "server.properties' passwords (RCON got a new one)",
  ip_bans: "the IP bans (ban those players again)",
};

// The home page: every server, each started and stopped by hand.
let lastImportProblem = null;  // why the last Import a server… was refused, until dismissed
views.servers = () => {
  const list = h("div", { class: "server-list" });
  const busy = new Set();
  const named = (b) => hubInfo && hubInfo.servers ? hubInfo.servers.find((x) => x.id === b.dataset.sid) : null;
  delegate(list, { start: (b) => { const s = named(b); if (s) control(s, "start"); }, stop: (b) => { const s = named(b); if (s) control(s, "stop"); },
    delete: (b) => { const s = named(b); if (s) deleteServer(s, refreshStatus); } });
  const control = async (s, action) => {
    if (action === "stop" && !(await confirmStop(s.players, s.name, s.state === "still running"))) return;
    if (action === "start" && !(await memoryOkToStart(s.id, s.name))) return;
    const keep = action === "start" ? await startChoice(s.id) : {};  // (outside the Schedule's hours: how long to keep it on)
    if (!keep) return;
    busy.add(s.id);
    jobsAsked.add(s.id);
    const asked = await act(() => api(`/api/servers/${s.id}/server/${action}`, { method: "POST", body: keep }),
      action === "start" ? tf("Starting {name}…", { name: s.name }) : tf("Stopping {name}…", { name: s.name }));
    if (!asked) jobsAsked.delete(s.id);
    busy.delete(s.id);
  };
  const memLine = h("p", { class: "muted small" });
  let memAt = 0;
  const render = (hb) => {
    if (!hb) return;
    if (isOwner() && Date.now() - memAt > 15000) {  // (the memory given to the running servers; every 15 s is plenty)
      memAt = Date.now();
      api("/api/hub/memory").then((m) => { memLine.textContent = m.total_gb ? t("RAM allocated: {used} / {total} GB")
        .replace("{used}", m.running_gb).replace("{total}", m.total_gb) : ""; }).catch(() => null);
    }
    const deleteBtn = (s) => h("button", { class: "btn ghost", "data-act": "delete", "data-sid": s.id, "data-fkey": `${s.id}:delete`, "aria-label": tf("Delete {name}", { name: s.name }) }, "Delete");
    const label = (s) => s.state === "unavailable" ? "unavailable" : s.setup_pending ? "not set up" : s.state;
    // (rebuilt only when something shown here changed, or the language's words came late: see refill)
    refill(list, JSON.stringify([!!hb.single, !!hb.local, !!I18N.Open, [...busy], hb.servers.map((s) => [s.id, s.name, s.state, s.setup_pending, s.problem,
      s.minecraft, s.loader, s.players, s.max_players, s.port, !!s.update, s.job && s.job.name, s.folder, s.join_requests || 0, s.icon || null, !!s.partly_deleted])]),
      hb.servers.map((s) => h("div", { class: "card server-card" },
        h("div", { class: "row" },
          s.icon ? h("img", { class: "server-icon small", src: `/api/servers/${encodeURIComponent(s.id)}/server-icon?v=${s.icon}`, alt: "", width: 32, height: 32 }) : null,
          h("span", { class: "pill " + (s.setup_pending ? "pending" : s.state) }, label(s)),
          h("strong", { class: "grow server-name", translate: "no" }, s.name),
          s.join_requests ? h("a", { href: `#s/${s.id}/players`, class: "row", "aria-label": tf("{name}: see who asks to be let in", { name: s.name }) }, joinDot(s.join_requests)) : null),
        s.problem && s.state !== "unavailable"  // (a mistake typed into its craft-conductor.toml: it still runs on its earlier settings, #283)
          ? h("div", { class: "notice warn small", role: "status" }, s.problem) : null,
        h("div", { class: "muted" }, (s.state === "unavailable" && s.problem) || (s.minecraft ? `Minecraft ${s.minecraft} · ${s.loader}` : `${s.loader} · ${t("not installed yet")}`)),
        s.state === "unavailable" || s.setup_pending ? null
          : h("div", { class: "muted small" }, [s.players === null ? "" : tf("{players} / {max_players} players", { players: s.players, max_players: s.max_players }),  // (null: left running, not known, #609)
            s.port ? tf("port {port}", { port: s.port }) : ""].filter(Boolean).join(" · "), s.update ? " · update ready" : ""),
        s.job ? h("div", { class: "row small" }, h("span", { class: "spinner" }), jobName(s.job.name) + "…") : null,
        s.partly_deleted ? (can("server.delete", s.id) ? h("div", { class: "row mt-s" }, deleteBtn(s)) : null)  // (its deletion stopped halfway, #756)
          : s.state === "unavailable" ? (isOwner() ? h("div", { class: "row mt-s" },
          ((b) => { if (b) { b.setAttribute("data-fkey", `${s.id}:folder`); b.setAttribute("aria-label", tf("{name}'s folder", { name: s.name })); if (s.folder) b.title = s.folder; } return b; })(folderBtn("server", "Folder", s.id))) : null)
          : h("div", { class: "row mt-s wrap" },
          s.setup_pending ? (can("runtime.configure", s.id) ? h("a", { class: "btn primary", href: `#s/${s.id}/setup`, "data-fkey": `${s.id}:power` }, s.job ? "See progress" : "Finish setup")
            : s.job && can("mods.manage", s.id) ? h("a", { class: "btn primary", href: `#s/${s.id}/setup`, "data-fkey": `${s.id}:power` }, "See progress") : null)
            : !can("server.power", s.id) ? null
            : s.state === "stopped"
              // (each button names its server for a screen reader: "Start Alpha", not "Start" again and again, #217)
              ? h("button", { class: "btn primary", disabled: !!s.job || busy.has(s.id), "data-act": "start", "data-sid": s.id, "data-fkey": `${s.id}:power`, "aria-label": tf("Start {name}", { name: s.name }) }, "Start")
              : h("button", { class: "btn danger", disabled: busy.has(s.id), "data-act": "stop", "data-sid": s.id, "data-fkey": `${s.id}:power`, "aria-label": tf("Stop {name}", { name: s.name }) }, "Stop"),
          s.setup_pending ? null : h("a", { class: "btn", href: `#s/${s.id}/dashboard`, "data-fkey": `${s.id}:open`, "aria-label": tf("Open {name}", { name: s.name }) }, "Open"),
          isOwner() ? ((b) => { if (b) { b.setAttribute("data-fkey", `${s.id}:folder`); b.setAttribute("aria-label", tf("{name}'s folder", { name: s.name })); if (s.folder) b.title = s.folder; } return b; })(folderBtn("server", "Folder", s.id)) : null,
          !hb.single && !s.job && can("server.delete", s.id) ? deleteBtn(s) : null))),
      hb.single || !isOwner() ? null : h("a", { class: "card server-card new", href: "#new", "data-fkey": "new" },
        h("strong", {}, "+ New server"), h("span", { class: "muted small" }, "Quick start, custom, or SSH")));
  };
  // Import a server exported on another computer (Settings → Export). An export leaves the
  // secrets out (IMPORT_LEFT_OUT says where to enter each again).
  const picker = h("input", { type: "file", accept: ".zip", class: "hidden" });
  const importNote = h("span", { class: "muted small" });
  // Why the last import was refused stays here, beside Import a server…, until it's dismissed or another import starts
  // (a toast alone is easy to miss: the reason "not enough free disk space" was never seen).
  const importProblem = h("div");
  const showImportProblem = () => fill(importProblem, lastImportProblem ? h("div", { class: "notice bad row", role: "alert" },
    h("span", { class: "grow" }, h("strong", {}, t("The import didn't happen: ")), lastImportProblem.file ? `${lastImportProblem.file}: ` : "", lastImportProblem.message),
    h("button", { class: "btn ghost small", onclick: () => { lastImportProblem = null; showImportProblem(); } }, "Dismiss")) : null);
  showImportProblem();
  // Import a server… lists the exports in the exports folder (nothing to upload: Import on one);
  // Another file… picks one from elsewhere (it's uploaded first).
  const importBtn = h("button", { class: "btn", onclick: () => openExportsList({ pick: () => picker.click(), take: (x) => doImport(x.name, async () => ({ export: x.path })) }) },
    "Import a server…");
  picker.addEventListener("change", () => {
    const f = picker.files[0];
    picker.value = "";
    if (!f) return;
    doImport(f.name, async () => {
      const staged = await upload(`/api/hub/stage?filename=${encodeURIComponent(f.name.replace(/[^A-Za-z0-9 ()\[\]+_.,'-]/g, "_"))}`, f,
        (done) => { importNote.textContent = tf("Uploading {name}: {pct}%", { name: f.name, pct: Math.round(done * 100) }); });
      return { id: staged.id };
    });
  });
  // `which()`: what to import ({id} of an upload, or {export} in the exports folder), asked for once.
  const doImport = async (label, which) => {
    importBtn.disabled = true;
    lastImportProblem = null;
    showImportProblem();
    try {
      const body = await which();
      importNote.textContent = t("Unpacking…");
      let r = await api("/api/hub/import", { method: "POST", body });
      while (r.needs_password) {
        const answer = await askImportPassword(r.locked);
        if (!answer) { toast("Not imported"); return; }
        try {
          r = await api("/api/hub/import", { method: "POST", body: answer.skip ? { ...body, skip_locked: true } : { ...body, password: answer.password } });
        } catch (e) {
          if (e instanceof Unauthorized) throw e;
          toast(e.message, true);  // (a wrong password: ask again)
        }
      }
      toast("Imported. Press Start when you're ready.");
      const missing = (r.left_out || []).map((k) => IMPORT_LEFT_OUT[k]).filter(Boolean);
      if (missing.length) toast(tf("Exports leave secrets out. Enter them again: {x}.", { x: missing.join("; ") }), false, 15000);
      await refreshStatus();
      location.hash = `#s/${r.id}/dashboard`;
    } catch (e) {
      if (!(e instanceof Unauthorized)) {
        toast(e.message, true);
        lastImportProblem = { file: label, message: e.message };
        showImportProblem();
      }
    } finally {
      importBtn.disabled = false;
      importNote.textContent = "";
    }
  };
  const sp = hubInfo && !hubInfo.single && isOwner() ? singleplayerCard() : null;
  fill($("#main"),
    closingTip(),
    h("div", { class: "row mb wrap" },
      h("p", { class: "muted grow" }, "Servers only run once you start them, and stop when you press Stop or quit Craft Conductor."),
      hubInfo && hubInfo.guide ? h("button", { class: "btn ghost", title: "New server one step at a time, then how friends join.", onclick: startGuide }, ccText("🧭 Guided setup", "compass")) : null,
      hubInfo && hubInfo.single || !isOwner() ? null : h("div", { class: "row" }, importNote, importBtn, picker)),
    importProblem,
    memLine,
    list,
    sp ? sp.el : null);
  render(hubInfo);
  return { onHub: render };
};

// Modded single-player games: Craft Conductor sets one up in the launcher you use (it isn't a launcher) and
// keeps it up to date. The worlds stay in that installation when the mods are updated.
const SP_LOADERS = [["fabric", "Fabric"], ["neoforge", "NeoForge"], ["forge", "Forge"], ["quilt", "Quilt"]];
function singleplayerCard() {
  const list = h("div", { class: "sp-list" });
  const el = h("section", { class: "mt-l" },
    h("div", { class: "row" }, h("h2", { class: "grow" }, "Modded single-player games",
        infoTip("Pick a mod loader and mods. Craft Conductor puts the game in your launcher (Minecraft Launcher, Prism, Modrinth App or CurseForge) and keeps it updated. Your worlds are kept.")),
      h("button", { class: "btn", onclick: () => openSpEditor(null, load) }, "+ New single-player game")),
    h("p", { class: "muted small" }, "Installs and updates modded Minecraft directly in your launcher."),
    list);
  const LAUNCHER = { minecraft: "Minecraft Launcher", prism: "Prism", modrinth: "Modrinth App", curseforge: "CurseForge" };
  const gameCard = (g) => {
    const out = h("div", { class: "sp-check" });
    const inst = g.installed;
    const check = async () => {
      fill(out, h("div", { class: "row small" }, h("span", { class: "spinner" }), t("Checking Modrinth…")));
      const r = await api("/api/hub/singleplayer/check", { method: "POST", body: { id: g.id } }).catch((e) => { fill(out, h("div", { class: "notice bad small" }, e.message)); return null; });
      if (!r) return;
      if ((r.problems || []).length) {
        fill(out, h("div", { class: "notice bad small", role: "alert" },
          h("strong", {}, "Minecraft wouldn't start with these mods:"),
          h("ul", { class: "list" }, r.problems.map((p) => h("li", {}, p.text))),
          h("div", {}, "Press Edit and fix them in Manage Mods (a version that works is offered there), then try again.")));
        return;
      }
      fill(out, r.changes.length ? h("div", { class: inst ? "notice warn small" : "notice small" },
        h("strong", {}, inst ? "An update is ready:" : "It will install:"),
        h("ul", { class: "list" }, r.changes.map((c) => h("li", { class: c.startsWith("+") ? "change-add" : c.startsWith("−") ? "change-rm" : "" }, c))),
        r.skipped.length ? h("div", { class: "muted" }, t("Left out (no build for this Minecraft yet):") + " " + r.skipped.map((x) => x.name).join(", ")) : null,
        h("button", { class: "btn primary small mt-s", onclick: () => install() }, inst ? "Update it in my launcher" : "Put it in my launcher"))
        : h("div", { class: "notice ok small" }, tf("Up to date: Minecraft {minecraft} and every mod are the newest that work together.", { minecraft: r.minecraft })));
    };
    const install = async () => {
      const r = await api("/api/hub/singleplayer/install", { method: "POST", body: { id: g.id } }).catch((e) => { toast(e.message, true); return null; });
      if (r) toast("A new tab opens: pick your launcher there. (No tab? Allow pop-ups, or use the address it shows.)");
    };
    return h("div", { class: "card server-card" },
      h("div", { class: "row" }, h("span", { class: "pill " + (inst ? "running" : "pending") }, inst ? "installed" : "not installed"),
        h("strong", { class: "grow server-name", translate: "no" }, g.name)),
      h("div", { class: "muted" }, [(SP_LOADERS.find(([v]) => v === g.loader) || [, g.loader])[1], `Minecraft ${inst ? inst.minecraft : g.minecraft === "latest" ? t("newest the mods support") : g.minecraft}`,
        tf("{n} mod(s)", { n: g.mods.length })].join(" · ")),
      inst ? h("div", { class: "muted small" }, t("In:") + " " + (g.launchers || []).map((x) => LAUNCHER[x] || x).join(", ") + ` · ${ago(inst.at)}`) : null,
      h("div", { class: "row mt-s" },
        h("button", { class: "btn primary", onclick: check }, inst ? "Check for updates" : "Install…"),
        h("button", { class: "btn", onclick: () => openSpEditor(g, load) }, "Edit"),
        h("button", { class: "btn ghost", onclick: async () => {
          if (!(await ask(tf("Forget \"{name}\"? Craft Conductor stops keeping it up to date. The game and its worlds stay in your launcher; delete them there if you want them gone.", { name: g.name }), { ok: "Forget it", danger: true }))) return;
          await act(() => api("/api/hub/singleplayer/delete", { method: "POST", body: { id: g.id } }), "Forgotten");
          load();
        } }, "Delete")),
      out);
  };
  async function load() {
    const r = await api("/api/hub/singleplayer").catch(() => null);
    if (!r) return;
    fill(list, r.games.length ? h("div", { class: "server-list" }, r.games.map(gameCard))
      : h("p", { class: "empty" }, "No single-player games yet."));
  }
  load();
  return { el };
}

function openSpEditor(game, done) {
  const g = game || { name: "", loader: "fabric", minecraft: "latest", mods: [], memory_gb: 6 };
  const chosen = new Map(g.mods.map((slug) => [slug, { name: slug, channel: "release" }]));
  const name = h("input", { value: g.name, maxlength: 60, placeholder: "e.g. Cozy modded survival" });
  const loader = h("select", { disabled: !!(game && game.installed) }, SP_LOADERS.map(([v, l]) => h("option", { value: v }, l)));
  loader.value = g.loader;
  const mc = h("select", {}, h("option", { value: "latest" }, "The newest one all the mods support"));
  const memory = h("select", {}, [2, 3, 4, 6, 8, 10, 12, 16].map((n) => h("option", { value: n }, `${n} GB`)));
  memory.value = String(g.memory_gb || 6);
  const q = h("input", { type: "search", placeholder: "Search Modrinth for mods…", "aria-label": "Search" });
  const results = h("div", { class: "browse-results sp-results" });
  const picked = h("div", { class: "sp-picked" });
  let resolved = null, previewError = "", previewSeq = 0, previewTimer = null;
  // Held versions (Change version): the mod's own key -> {version, minecraft}; and the file check.
  const pins = new Map(Object.entries(g.pins || {}));
  let spCheck = null;
  const spPins = () => Object.fromEntries(pins);
  const spVersions = (key) => key && key.startsWith("modrinth:") ? {
    key, held: pins.has(key) ? pins.get(key).version : null,
    cacheKey: `${key}|${loader.value}|${resolved ? resolved.minecraft : ""}`,
    load: () => api(`/api/hub/singleplayer/versions?key=${encodeURIComponent(key)}&loader=${encodeURIComponent(loader.value)}` +
      (resolved && resolved.minecraft ? `&minecraft=${encodeURIComponent(resolved.minecraft)}` : "")),
    apply: async (version, label) => {
      if (version) pins.set(key, { version, minecraft: resolved ? resolved.minecraft : "" });
      else pins.delete(key);
      toast(version ? tf("Version {label} picked: the game gets it (save to keep it), and updates leave it there.", { label }) : "It follows the newest build again (save to keep it).");
      resolved = null; renderPicked(); schedulePreview();
      return true;
    } } : null;
  const spHeld = (m) => pins.has(m.project) ? (pins.get(m.project).version === m.version_id ? m.version : t("a picked version")) : null;
  const checkGame = async (body) => {
    spCheck = { running: true };
    refreshModManager("singleplayer-mods");
    try {
      const result = await runFileCheck("singleplayer", "/api/hub/singleplayer/filecheck", body, (j) => {
        if (spCheck && spCheck.running) { spCheck.progress = j.total ? tf("{done} of {total}", { done: j.done, total: j.total }) : ""; refreshModManager("singleplayer-mods"); }
      });
      if (result === null) return;
      spCheck = { result: { problems: result.problems.map((p) => ({ ...p, side: "client" })) } };
    } catch (e) {
      spCheck = { error: e.message };
    }
    renderPicked();
  };

  const singleItems = () => {
    if (resolved && Array.isArray(resolved.mods)) return resolved.mods.map((m) => ({
      key: m.project || m.requested || m.name, name: m.name, source: m.source || "modrinth",
      version: m.version || "", channel: m.channel || "release", minecraft: resolved.minecraft, loader: resolved.loader,
      dependency: !m.selected, neededBy: m.needed_by || "", origin: m.selected ? "selected by you" : "",
      tags: m.manual ? ["manual download"] : [],
      versions: m.manual ? null : spVersions(m.project), held: spHeld(m),
      problems: problemsFor(spCheck && spCheck.result, m.project),
      remove: m.selected && m.requested ? async () => {
        chosen.delete(m.requested); resolved = null; renderPicked(); schedulePreview(); return true;
      } : null,
    }));
    return [...chosen].map(([slug, m]) => ({
      key: slug, name: m.name || slug, source: "modrinth", channel: m.channel || "release",
      minecraft: mc.value === "latest" ? "newest compatible" : mc.value, loader: loader.value, origin: "selected by you",
      remove: async () => { chosen.delete(slug); resolved = null; renderPicked(); schedulePreview(); return true; },
    }));
  };
  const openSingleMods = () => openModManager({
    title: "Manage Single-Player Mods",
    description: "The resolved game mod set. Libraries Craft Conductor adds automatically are marked as dependencies.",
    owner: "singleplayer-mods",
    getItems: singleItems,
    getHeader: () => [
      previewError ? h("div", { class: "notice warn mb" }, previewError) : null,
      fileCheckNotice(spCheck, null, "Minecraft wouldn't start with these mods:"),
      resolved && (resolved.skipped || []).length ? h("div", { class: "notice warn mb" },
        h("strong", {}, "Left out: "),
        resolved.skipped.map((x) => h("div", { class: "small" }, h("span", { translate: "no" }, x.name), ": ", x.reason))) : null,
    ],
    onChange: () => renderPicked(),
  });
  const renderPicked = () => {
    const items = singleItems();
    fill(picked, modSummary(items, {
      noun: "mods", manage: "Manage Mods", open: openSingleMods,
      alert: fileCheckBad(spCheck) ? "Minecraft wouldn't start with these mods: open Manage Mods to fix it" : "",
      extra: previewError ? h("div", { class: "small warn-text" }, "Compatibility preview needs attention.") :
        resolved && chosen.size ? h("div", { class: "muted small" }, tf("Resolved for Minecraft {minecraft} with {loader} {loader_version}.", { minecraft: resolved.minecraft, loader: resolved.loader, loader_version: resolved.loader_version })) : null,
    }));
    refreshModManager("singleplayer-mods");
  };
  const preview = async () => {
    const mine = ++previewSeq;
    if (!chosen.size) {
      resolved = { mods: [], skipped: [], minecraft: mc.value, loader: loader.value, loader_version: "" };
      previewError = "";
      renderPicked();
      return;
    }
    const body = { name: name.value.trim() || "Preview", loader: loader.value, minecraft: mc.value,
      mods: [...chosen.keys()], memory_gb: Number(memory.value), pins: spPins() };
    const r = await api("/api/hub/singleplayer/preview", { method: "POST", body }).catch((e) => {
      if (mine === previewSeq) { resolved = null; previewError = e.message; renderPicked(); }
      return null;
    });
    if (!r || mine !== previewSeq) return;
    resolved = r; previewError = ""; renderPicked();
    checkGame(body);
  };
  const schedulePreview = () => { clearTimeout(previewTimer); previewTimer = setTimeout(preview, 180); };

  api("/api/hub/setup").then((o) => {
    for (const v of o.versions || []) mc.append(h("option", { value: v }, `Minecraft ${v}`));
    mc.value = g.minecraft;
    schedulePreview();
  }).catch(() => null);

  // The results keep coming as the list scrolls (pager.js), like the mod browser's.
  let timer;
  const pager = searchPager({
    list: results,
    url: "/api/hub/browse/search",
    row: (m) => h("div", { class: "result" },
      m.icon ? h("img", { src: m.icon, alt: "", loading: "lazy", referrerpolicy: "no-referrer" }) : h("div", { class: "noicon" }),
      h("div", { class: "info grow" }, h("div", { class: "name", translate: "no" }, m.name, " ", channelTag(m.channel)), h("div", { class: "desc", translate: "no" }, m.summary)),
      h("button", { type: "button", class: "btn small", disabled: chosen.has(m.slug || m.id), onclick: (e) => {
        const key = m.slug || m.id;
        chosen.set(key, { name: m.name, channel: m.channel || "release" });
        e.target.disabled = true; resolved = null; renderPicked(); schedulePreview();
      } }, chosen.has(m.slug || m.id) ? "Added" : "Add")),
    empty: () => h("p", { class: "empty" }, "Nothing found for this Minecraft version. Try other words."),
    failed: (e) => !(e instanceof Unauthorized),
  });
  const search = () => pager.search({ type: "mod", q: q.value.trim(), source: "modrinth", sort: q.value.trim() ? "relevance" : "downloads",
    loader: loader.value, version: mc.value === "latest" ? "" : mc.value, side: "client" });
  q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(search, 350); });
  loader.addEventListener("change", () => { resolved = null; search(); renderPicked(); schedulePreview(); });
  mc.addEventListener("change", () => { resolved = null; search(); renderPicked(); schedulePreview(); });
  memory.addEventListener("change", schedulePreview);
  const error = h("p", { class: "error" });
  const save = async (e) => {
    e.preventDefault();
    const body = { name: name.value.trim(), loader: loader.value, minecraft: mc.value, mods: [...chosen.keys()], memory_gb: Number(memory.value),
      pins: spPins() };
    try {
      await api(game ? "/api/hub/singleplayer/edit" : "/api/hub/singleplayer", { method: "POST", body: game ? { id: game.id, ...body } : body });
      closeBrowser();
      toast(game ? "Saved. Check for updates to put the changes into your launcher." : "Made. Press Install… to put it into your launcher.");
      done();
    } catch (err) { if (!(err instanceof Unauthorized)) error.textContent = t(err.message); }
  };
  openSidePane(h("form", { class: "browse sp-editor", onsubmit: save },
    h("div", { class: "browse-left" },
      h("div", { class: "browse-filters" },
        h("div", { class: "row" }, h("strong", { class: "grow" }, game ? tf("Edit {name}", { name: game.name }) : "New single-player game"),
          h("button", { type: "button", class: "btn ghost small", onclick: () => closeBrowser() }, "Close")),
        h("label", {}, "Name", name),
        h("div", { class: "grid" }, h("label", {}, "Mod loader", loader), h("label", {}, "Memory for the game", memory)),
        h("label", {}, "Minecraft", mc),
        h("h3", { class: "mt-s" }, "Mods"), picked, q),
      results,
      h("div", { class: "browse-footer" }, error, h("button", { class: "btn primary", type: "submit" }, game ? "Save" : "Make the game"))),
    h("div", { class: "browse-right" }, h("div", { class: "empty-map" },
      h("h2", {}, "Your own modded Minecraft"),
      h("p", {}, "Craft Conductor finds a build of every mod (and the mods they need) for the same Minecraft version, then sets the game up in your launcher. When the mods update, Check for updates brings them in; with “the newest one all the mods support”, Minecraft moves up too once every mod is ready."),
      h("p", { class: "muted small" }, "Only mods that run on players' computers are listed. Shaders and resource packs can be added on the launcher page when you install.")))),
    game ? "Edit single-player game" : "New single-player game", () => pager.stop());
  renderPicked();
  search();
  schedulePreview();
}

// A notice people see every time, once they know it: "Don't show again" (see Craft Conductor settings → Sounds & notifications → Warnings).
function dismissible(id, notice) {
  if (skippedWarnings().includes(id)) return null;
  notice.append(" ", h("button", { class: "link-btn small", onclick: () => { skipWarning(id); notice.remove(); } }, "Don't show again"));
  return notice;
}

// Closing the browser tab doesn't stop Craft Conductor (there's no window of its own to close): say so
// until the person says they've got it.
function closingTip() {
  if (skippedWarnings().includes("closing-tip")) return null;
  const tip = h("div", { class: "notice mb row" },
    h("span", { class: "grow" }, h("strong", {}, "Closing this tab doesn't stop Craft Conductor. "),
      "Your servers keep running and anything Craft Conductor is doing carries on. ",
      hubInfo && hubInfo.local ? "Open Craft Conductor again from its icon to come back here; " : "Open this page again to come back; ",
      "Quit (bottom left) stops everything."),
    h("button", { class: "btn small", onclick: () => { skipWarning("closing-tip"); tip.remove(); } }, "Got it"));
  return tip;
}

// Notifications from this browser while Craft Conductor's tab is in the background (a crash, an update,
// someone joining, a job that failed). Kept per browser; checks every 20 seconds while on.
const NOTIFY_KEY = "craft-conductor-notify";
const NOTIFY_KINDS = [["crash", "A server stops unexpectedly", true], ["update", "An update is ready", true],
  ["request", "A friend asks to be let in", true],
  ["join", "Someone joins a server", false], ["job", "Something Craft Conductor was doing fails", true]];
function notifyPrefs() { try { return JSON.parse(localStorage.getItem(NOTIFY_KEY) || "null"); } catch (_) { return null; } }
function saveNotifyPrefs(p) { try { localStorage.setItem(NOTIFY_KEY, JSON.stringify(p)); } catch (_) { /* private mode */ } }
let notifySeen = null;
async function notifyWatch() {
  if (uninstalling) return;
  const prefs = notifyPrefs();
  if (!prefs || !prefs.on || !("Notification" in window) || Notification.permission !== "granted") return;
  // (while the page shows, the status refresh has just fetched this; it pauses when hidden)
  const r = document.hidden || !hubInfo ? await api("/api/hub").catch(() => null) : hubInfo;
  if (!r || !r.servers) return;
  const now = new Map(r.servers.map((s) => [s.id, s]));
  if (notifySeen && document.hidden) {
    const say = (title, body, sid) => {
      try { new Notification(title, { body, icon: "/icon.png", tag: `${title}|${body}` }); } catch (_) { return; /* not allowed */ }
      bellNote(title, { more: body, sid, from: "browser" });
    };
    for (const [id, s] of now) {
      const before = notifySeen.get(id);
      if (!before) continue;
      if (prefs.crash && s.crashed_at && s.crashed_at !== before.crashed_at) say(tf("{name} stopped unexpectedly", { name: s.name }), t("Craft Conductor restarts it if it can. Open Craft Conductor to see why."), id);
      if (prefs.update && s.update && !before.update) say(tf("Update ready for {name}", { name: s.name }), t("Open Craft Conductor's Updates page to see it."), id);
      if (prefs.join && s.players > before.players) say(tf("Someone joined {name}", { name: s.name }), tf("{n} online now.", { n: s.players }), id);
      if (prefs.request && (s.join_requests || 0) > (before.join_requests || 0)) say(tf("A friend asks to join {name}", { name: s.name }), t("Allow them on the Players page."), id);
      const j = s.last_job, bj = before.last_job;
      if (prefs.job && j && j.ok === false && (!bj || bj.finished !== j.finished)) say(tf("{server}: {job} failed", { server: s.name, job: jobName(j.name) }), t(j.message || ""), id);
    }
  }
  notifySeen = now;
}
setInterval(notifyWatch, 20000);

// Notifications, in one place (#332): on a phone or the installed app, this device's push notifications
// (they come even when it's closed); on a computer, the browser's while the tab is in the background, and
// push for when it's closed. (Connections → Phone app installs the app and gives it a secure address.)
const phoneLike = () => standaloneApp() || !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches);
function notificationsCard() {
  const push = hubInfo && !hubInfo.single;  // (push comes from the full Craft Conductor)
  if (push && phoneLike()) return phoneCard({ deviceOnly: true, title: "Notifications" });
  const box = h("div");
  const pushBox = push && window.isSecureContext && "PushManager" in window ? h("div", { class: "mt" }, phoneCard({ deviceOnly: true, title: "Notifications when the tab is closed" })) : null;
  const render = () => {
    const supported = "Notification" in window && window.isSecureContext;
    const prefs = notifyPrefs() || { on: false, ...Object.fromEntries(NOTIFY_KINDS.map(([k, , d]) => [k, d])) };
    const perm = supported ? Notification.permission : "unsupported";
    const on = h("input", { type: "checkbox", checked: !!prefs.on && perm === "granted", disabled: !supported || perm === "denied" });
    on.addEventListener("change", async () => {
      if (on.checked && Notification.permission !== "granted") {
        const answer = await Notification.requestPermission().catch(() => "denied");
        if (answer !== "granted") { toast("The browser didn't allow notifications for this page.", true); render(); return; }
      }
      saveNotifyPrefs({ ...prefs, on: on.checked });
      if (on.checked) { notifySeen = null; notifyWatch(); toast("Notifications on for this browser"); }
      render();
    });
    fill(box, card("Notifications",
      h("p", { class: "muted small" }, "Show browser alerts while this tab is in the background."),
      !supported ? h("p", { class: "small" }, "This browser can't show notifications for this page (they need the address to be localhost, or HTTPS).")
        : perm === "denied" ? h("p", { class: "small bad-text" }, "Notifications are blocked for this page in the browser's site settings.") : null,
      h("label", { class: "row" }, on, h("span", {}, "Notify me in this browser")),
      prefs.on && perm === "granted" ? h("div", { class: "grid mt-s" }, NOTIFY_KINDS.map(([k, label]) => {
        const c = h("input", { type: "checkbox", checked: !!prefs[k] });
        c.addEventListener("change", () => saveNotifyPrefs({ ...(notifyPrefs() || prefs), [k]: c.checked }));
        return h("label", { class: "row" }, c, h("span", {}, label));
      })) : null), pushBox);
  };
  render();
  return box;
}

// Questions answered with "Don't ask me again" (kept in this browser): bring them back here.
// The language of Craft Conductor's pages (this browser): automatic (the browser's) or one picked here.
// Automatic port forwarding (UPnP): Craft Conductor asks the router to forward its own ports to this
// computer, renews them while it runs and takes them back when switched off (or on quit).
// What switching it on means, in plain words (the same as upnp.EXPOSURE_WARNING: a test checks).
const UPNP_WARNING = "This makes your Minecraft server reachable from the whole internet, not just your friends. " +
  "Anyone can try to connect, and a weakness in Minecraft or in a mod could put this computer at risk. " +
  "Only the game ports and the friends' download port are opened; the control panel stays private. " +
  "Keep the whitelist on, and switch this off when you don't need it.";
const confirmUpnp = () => ask(t("Open the ports on your router?") + "\n\n" + (UPNP_WARNING) + "\n\n" + (REACH_TEXT.router), { ok: "Open the ports", danger: true });
function routerBox() {
  const box = h("div", { class: "mt" });
  const render = (st, busy = "") => {
    const on = h("input", { type: "checkbox", checked: !!st.enabled, disabled: !!busy, onchange: async () => {
      if (on.checked && !(await confirmUpnp())) { on.checked = false; return; }
      render({ ...st, enabled: on.checked }, on.checked ? "Asking your router…" : "Taking the ports back…");
      const r = await api("/api/hub/upnp", { method: "POST", body: { enabled: on.checked, accept: on.checked } }).catch((e) => { toast(e.message, true); return null; });
      render(r || st);
    } });
    // Open only once the router said yes to a port: with UPnP off on the router nothing is (#326).
    const opened = !!st.enabled && !st.error && (st.ports || []).some((p) => p.ok);
    const risk = st.exposure || UPNP_WARNING;
    const ports = (st.ports || []).map((p) => h("li", {}, p.ok ? "✓ " : "✗ ", h("strong", {}, `${p.protocol} ${p.port}`),
      h("span", { class: "muted" }, ` · ${p.label}`), p.ok ? null : h("span", { class: "bad-text" }, ` · ${t(p.error)}`)));
    fill(box, h("h3", {}, "Router", infoTip("Asks your router to open the game and download ports, and closes them again when off. No UPnP? Forward them by hand (Help → Router setup) or use playit.gg.")),
      h("label", { class: "row check-row" }, on, h("span", {}, "Automatic port forwarding (UPnP)")),
      busy ? h("p", { class: "small" }, busy) : null,
      !busy && opened ? h("div", { class: "notice warn", role: "status" }, h("strong", {}, "Your server is open to the internet. "), risk) : null,
      !busy && st.enabled && !opened ? h("p", { class: "muted small", role: "status" }, "Nothing is open on your router now. When it works: ", risk) : null,
      !busy && st.enabled && st.error ? h("div", { class: "notice warn" }, h("strong", {}, "It didn't work: "), st.error, ".") : null,
      !busy && st.enabled && !st.error && st.router ? h("p", { class: "small ok-text" },
        st.router + (st.external_ip ? " " + tf("(internet address {ip})", { ip: st.external_ip }) : "")) : null,
      !busy && st.warning ? h("div", { class: "notice warn" }, st.warning[0].toUpperCase() + st.warning.slice(1) + ".") : null,
      !busy && ports.length ? h("ul", { class: "list small" }, ports) : null,
      !busy && st.enabled ? h("button", { class: "btn small", onclick: async () => {
        render(st, "Asking your router…");
        render((await api("/api/hub/upnp", { method: "POST", body: {} }).catch(() => null)) || st);
      } }, "Check again") : null);
  };
  api("/api/hub/upnp").then((st) => render(st)).catch(() => null);
  return box;
}

// Size: automatic (bigger on big screens) or chosen, kept in this browser (see style.css).
const SIZE_KEY = "craft-conductor-size";
const SIZES = [["", "Automatic (bigger on big screens)"], ["smaller", "Smaller"], ["normal", "Normal"], ["larger", "Larger"], ["largest", "Largest"]];
function applySize() {
  let v = "";
  try { v = localStorage.getItem(SIZE_KEY) || ""; } catch (_) { /* private mode */ }
  if (SIZES.some(([k]) => k === v) && v) document.documentElement.dataset.size = v;
  else delete document.documentElement.dataset.size;
}
applySize();
// Display: size, contrast and motion, each kept in this browser (see style.css).
// Light or Dark, and Classic or Modern (Craft Conductor settings → Appearance; the sign-in page keeps its own Light / Dark).
// Both switches work wherever they are drawn (the listeners on [data-theme-toggle] and input[data-style-choice] above), so
// switching here changes the whole page at once and keeps what's on it.
function lookCard() {
  const root = document.documentElement;
  const themeSwitch = h("div", { class: "cc-theme-control" }, h("span", {}, "Light"),
    h("button", { type: "button", class: "cc-theme-switch", "data-theme-toggle": true, role: "switch", "aria-label": "Switch between day and night",
      "aria-checked": String(root.dataset.theme !== "day"), title: root.dataset.theme === "day" ? "Switch to night" : "Switch to day" },
      h("span", { class: "cc-thumb", "aria-hidden": "true" })),
    h("span", {}, "Dark"));
  const styleSwitch = h("fieldset", { class: "cc-style-switch", "aria-describedby": "look-style-note" },
    h("legend", { class: "sr-only" }, "Interface style"),
    STYLES.map((v) => h("label", {}, h("input", { type: "radio", name: "cc-style", value: v, "data-style-choice": true, checked: root.dataset.style === v }),
      h("span", {}, v === "classic" ? "Classic" : "Modern"))));
  return card(["Look", infoTip("Light or dark is saved per browser; Classic or Modern is saved per user.")],
    h("div", { class: "look-rows" },
      h("div", { class: "look-row" }, h("span", { class: "look-label" }, "Light or dark"), themeSwitch),
      h("div", { class: "look-row" }, h("span", { class: "look-label" }, "Style"), styleSwitch)),
    h("p", { id: "look-style-note", class: "muted small" }, "Modern: rounded slate & cyan. Classic: square & orange."));
}

function displayCard() {
  const pick = (label, key, options, apply) => {
    const sel = h("select", {}, options.map(([v, l]) => h("option", { value: v }, l)));
    try { sel.value = localStorage.getItem(key) || ""; } catch (_) { /* private mode */ }
    sel.addEventListener("change", () => {
      try { if (sel.value) localStorage.setItem(key, sel.value); else localStorage.removeItem(key); } catch (_) { /* private mode */ }
      apply();
    });
    return h("label", {}, label, sel);
  };
  return card("Display",
    h("div", { class: "grid three" },
      pick("Size", SIZE_KEY, SIZES, applySize),
      pick("Contrast", CONTRAST_KEY, [["", "Automatic (this computer's setting)"], ["high", "High contrast"], ["normal", "Normal"]], applyDisplay),
      pick("Motion", MOTION_KEY, [["", "Automatic (this computer's setting)"], ["less", "Less motion"], ["normal", "Normal"]], applyDisplay)),
    h("p", { class: "muted small" }, "Saved in this browser."));
}

// Mod conflict memory (conflicts.py): share what "Find which mods break it" finds, anonymously.
function conflictsCard() {
  const box = h("div", { class: "mb" });
  const render = (r) => {
    if (!r) { fill(box); return; }
    const on = h("input", { type: "checkbox", checked: r.enabled, disabled: !r.available, onchange: async () => {
      const res = await act(() => api("/api/hub/conflicts", { method: "POST", body: { enabled: on.checked } }), on.checked ? "Thank you: sharing is on" : "Sharing is off");
      if (res) render(res);
    } });
    fill(box, card(["Mod conflicts", infoTip("When \"Find which mods break it\" finds a broken mod, Craft Conductor shares only the server type, Minecraft version and mod IDs, so everyone gets early warnings.")],
      h("label", { class: "rule" }, on, " ", "Share mod conflicts anonymously"),
      h("p", { class: "muted small" }, "Sends only the server type, the Minecraft version and the mod IDs: nothing personal."),
      r.available ? null : h("p", { class: "small" }, "Shared conflict warnings are not available in this version yet.")));
  };
  api("/api/hub/conflicts").then(render).catch(() => render(null));
  return box;
}

// Where mods downloaded by hand are looked for (handdownload.py): Downloads, and the folders chosen
// with "Always look here" when Craft Conductor asked where they were saved, each with Forget.
function handFoldersCard() {
  const box = h("div", { class: "mb" });
  const forget = async (path) => {
    const r = await act(() => api("/api/hub/manual/folders", { method: "POST", body: { remove: path } }), "Craft Conductor won't look there any more");
    if (r) render(r);
  };
  const render = (r) => fill(box, r ? card(["Mods downloaded by hand", infoTip("Craft Conductor watches only for exact filenames it is waiting for and verifies each against CurseForge's checksum.")],
    h("p", { class: "muted small" }, "Folders watched automatically for manual CurseForge downloads."),
    h("div", { class: "row" }, h("strong", {}, "Downloads"), r.downloads ? h("code", {}, r.downloads)
      : h("span", { class: "muted small" }, "No Downloads folder detected.")),
    r.folders.map((p) => h("div", { class: "row mt-s" }, h("code", { class: "grow" }, p),
      h("button", { type: "button", class: "btn ghost small", onclick: () => forget(p) }, "Forget"))),
    r.folders.length ? null : h("p", { class: "muted small mt-s" }, "No other folders yet. When Craft Conductor asks where you saved a mod, Always look here adds that folder.")) : null);
  api("/api/hub/manual/folders").then(render).catch(() => render(null));
  return box;
}

function soundsCard() {
  const p = soundPrefs();
  const save = () => saveSoundPrefs(p);
  const volume = h("select", { onchange: () => { p.volume = volume.value; save(); if (p.volume !== "off") playSound("go", true); } },
    [["off", "Off"], ["quiet", "Quiet"], ["normal", "Normal"]].map(([v, l]) => h("option", { value: v }, l)));
  volume.value = p.volume;
  const box = (key, label) => h("label", { class: "rule small" },
    h("input", { type: "checkbox", checked: !!p[key], onchange: (e) => { p[key] = e.target.checked; save(); if (e.target.checked && key !== "vibrate") playSound(key, true); } }), " ", label);
  return card("Sounds",
    h("div", { class: "row wrap" }, h("label", {}, "Volume", volume)),
    h("fieldset", { class: "mt-s choices" }, h("legend", { class: "small" }, "Play a sound for"), SOUND_KINDS.map(([k, l]) => box(k, l))),
    "vibrate" in navigator ? h("div", { class: "mt-s" }, box("vibrate", "Vibrate on button presses")) : null,
    h("p", { class: "muted small" }, "Saved per device."));
}

function languageCard() {
  const sel = h("select", { "aria-label": "Language" }, h("option", { value: "" }, "Automatic (this browser's language)"),
    Object.entries(LANGS).map(([code, name]) => h("option", { value: code }, name)));
  sel.value = savedLanguage();
  sel.addEventListener("change", () => setLanguage(sel.value));
  return card("Language", h("div", { class: "row" }, sel),
    h("p", { class: "muted small" }, "Translations are machine-made and may have mistakes; the user manual is in English."));
}

function warningsCard() {
  const box = h("div");
  const render = () => {
    const n = skippedWarnings().length;
    fill(box, card("Warnings",
      h("p", { class: "muted small" }, n ? (n === 1 ? t("1 hidden warning in this browser.") : t("{count} hidden warnings in this browser.").replace("{count}", n))
        : "No hidden warnings in this browser."),
      h("button", { class: "btn", disabled: !n, onclick: () => { showAllWarnings(); toast("You'll see every warning again"); render(); } }, "Show all warnings again")));
  };
  render();
  return box;
}

// Whitelist through Discord (discordbot.py): friends type /whitelist <their Minecraft name> in your
// Discord server. Ask me first (the Players page's requests) or Let them in (optionally only
// members with a role).
const DISCORD_STATE = { connected: "✓ Listening for /whitelist", starting: "Connecting to Discord…", retrying: "Reconnecting to Discord…", stopped: "Stopped" };
function discordWhitelistBox(r, after) {
  const w = r.whitelist;
  const mode = h("select", { "aria-label": "When someone asks" },
    h("option", { value: "ask" }, "Ask me first (they appear on the Players page)"),
    h("option", { value: "allow" }, "Let them in straight away"));
  mode.value = w.mode || "ask";
  const guild = h("select", { "aria-label": "Discord server for the role" }, h("option", { value: "" }, "Pick a Discord server…"));
  const role = h("select", { "aria-label": "Role" }, h("option", { value: "" }, "Anyone in the Discord server"));
  const pickedBefore = () => {  // (it stays picked until another one is: else a list that can't be read lets anyone in, #762)
    if (w.role) role.append(h("option", { value: w.role }, "The role you picked before"));
    role.value = w.role || "";
  };
  pickedBefore();
  const roleRow = h("div", { class: "row mt-s" + (mode.value === "allow" ? "" : " hidden") }, h("span", { class: "small" }, "Only members with this role:"), guild, role);
  mode.addEventListener("change", () => roleRow.classList.toggle("hidden", mode.value !== "allow"));
  guild.addEventListener("change", async () => {
    fill(role, h("option", { value: "" }, "Anyone in the Discord server"));
    pickedBefore();
    if (!guild.value) return;
    const x = await api(`/api/hub/discord/roles?guild=${encodeURIComponent(guild.value)}`).catch((e) => { toast(e.message, true); return null; });
    if (x) role.append(...x.roles.filter((y) => y.id !== w.role).map((y) => h("option", { value: y.id, translate: "no" }, `@${y.name}`)));
  });
  api("/api/hub/discord/guilds").then((g) => guild.append(...g.guilds.map((x) => h("option", { value: x.id, translate: "no" }, x.name)))).catch(() => {});
  const save = (enabled) => act(() => api("/api/hub/discord/whitelist", { method: "POST", body: { enabled, mode: mode.value, role: mode.value === "allow" ? role.value : "" } }),
    enabled ? "Whitelist through Discord is on" : "Whitelist through Discord is off").then(after);
  const st = w.status;
  return h("div", { class: "mt" }, h("h4", {}, "Whitelist through Discord"),
    h("p", { class: "muted small" }, "Friends type ", h("code", {}, "/whitelist"), " and their Minecraft name in your Discord server. Only they see the answer. The bot still never reads messages."),
    h("div", { class: "row" }, mode, w.enabled
      ? [h("button", { class: "btn small", onclick: () => save(true) }, "Save"), h("button", { class: "btn small ghost", onclick: () => save(false) }, "Turn off")]
      : h("button", { class: "btn small primary", onclick: () => save(true) }, "Turn on")),
    roleRow,
    w.enabled && st ? h("p", { class: `small ${st.state === "connected" ? "ok-text" : st.state === "stopped" ? "bad-text" : "muted"}` },
      t(DISCORD_STATE[st.state] || st.state), st.state === "connected" ? ` (${st.guilds} ${t("Discord server(s)")})` : "", st.error && st.state !== "connected" ? ` · ${t(st.error)}` : "") : null,
    w.enabled ? h("p", { class: "muted small" }, "Don't see /whitelist in Discord? Add the bot again with “Add it to another Discord server” above, then restart Discord.") : null);
}

// A live status message in a Discord channel: each server's state, players and version, kept up
// to date by editing one message (the bot never reads the channel).
function discordStatusPicker(r, after) {
  const guild = h("select", { "aria-label": "Discord server" }, h("option", { value: "" }, "Pick a Discord server…"));
  const channel = h("select", { "aria-label": "Channel" }, h("option", { value: "" }, "…then a channel"));
  const loadChannels = async () => {
    fill(channel, h("option", { value: "" }, "…then a channel"));
    if (!guild.value) return;
    const c = await api(`/api/hub/discord/channels?guild=${encodeURIComponent(guild.value)}`).catch((e) => { toast(e.message, true); return null; });
    if (c) channel.append(...c.channels.map((x) => h("option", { value: x.id, translate: "no" }, `#${x.name}`)));
  };
  guild.addEventListener("change", loadChannels);
  api("/api/hub/discord/guilds").then((g) => { guild.append(...g.guilds.map((x) => h("option", { value: x.id, translate: "no" }, x.name))); }).catch(() => {});
  const set = (id) => act(() => api("/api/hub/discord/status", { method: "POST", body: { channel: id } }),
    id ? "The status message is posted there and kept up to date" : "Status message stopped").then(after);
  return h("div", { class: "mt" }, h("h4", {}, "Live status message"),
    h("p", { class: "muted small" }, "One message in a channel that always shows whether each server is online, who's playing and its Minecraft version. Craft Conductor edits it as things change, and says when Craft Conductor is closed."),
    r.status_channel ? h("div", { class: "row" }, h("span", { class: "grow small ok-text" }, "✓ On, in a channel you picked."),
      h("button", { class: "btn small ghost", onclick: () => set("") }, "Stop"))
      : h("div", { class: "row" }, guild, channel, h("button", { class: "btn small", onclick: () => channel.value ? set(channel.value) : toast("Pick a channel.", true) }, "Keep a status message there")));
}
