"use strict";
// The control panel: making a server: the setup page. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

views.setup = () => {
  const main = h("div", { class: "setup" });
  let opts = null;
  const st = setupState;
  const isNew = !server;  // #new: a brand-new server; #s/<id>/setup: finish one that exists
  if (setupState.target !== (isNew ? "new" : server)) {  // another form than last time: start fresh
    resetSetup();
    setupState.target = isNew ? "new" : server;
  }
  // Choices made but not created yet (once it's creating, it carries on without this page).
  guardLeave(main, () => !st.submitted && !!(st.mods.size || st.modpack || st.localMods.length || st.world || st.clientMods.size));
  let propDefaults = {};

  const field = (label, input, hint) => h("label", {}, label, input, hint ? h("span", { class: "muted small" }, hint) : null);

  // The test start blamed a mod that may be one only players run: what the Dashboard says (explain.py, #620) and
  // offers, here, where the choices can still change (the modpack's mod is left off the server).
  const playersOnlyFix = (error) => {
    const c = setupPlayersOnlyMod(error), done = st.playersOnlyDone;
    if (!c && done && !st.mods.has(done.key)) return h("div", { class: "small mt-s ok-text" }, tf(done.toPlayers ? "✓ {name} goes in players' mods instead of on the server. Press Create my server to try again."
      : "✓ {name} is left out. Press Create my server to try again.", done));  // (while it's off the server)
    if (!c) return null;
    const apply = async (toPlayers) => {
      const { channel } = st.mods.get(c.key) || c.pack || {};
      await setupRemoveMod(c.key);  // (picked, maybe besides being in the pack, #682: as when it's taken off by hand)
      if (st.mods.has(c.key)) return;  // (another one needs it, and stays)
      if (c.pack) {
        const removed = st.modpack.removed instanceof Set ? st.modpack.removed : new Set();
        removed.add(c.pack.path);
        st.modpack.removed = removed;
      }
      if (toPlayers) {
        st.clientMods.set(c.key, c.name);
        if (channel && channel !== "release") st.clientMeta.set(c.key, { ...st.clientMeta.get(c.key), channel });  // (its early builds: #585)
        st.friends = true;
      } else {  // (one that runs on both sides was put in the friends' mods too)
        st.clientMods.delete(c.key);
        st.clientMeta.delete(c.key);
      }
      st.playersOnlyDone = { name: c.name, key: c.key, toPlayers };
      setupChanged();
      renderForm(error);
    };
    const why = c.says ? [tf("{mod} says that it's only for players' computers.", { mod: c.name })]
      : [tf("It looks like {mod} tried to use a part of Minecraft that only players' computers have, such as its menus: a server has no screen.", { mod: c.name }),
        t("It may be a mod that only players need, or one with a fault: Craft Conductor can't tell which.")];
    const choice = (label, toPlayers, note) => h("div", { class: "row mt-s" }, h("button", { type: "button", class: "btn small primary",
      onclick: () => apply(toPlayers) }, tf(label, { name: c.name })), h("span", { class: "small grow" }, note));
    return h("div", { class: "mt-s players-only" },
      h("p", { class: "small" }, [...why, t("Nothing has been changed, so you decide.")].join(" ")),
      choice("Move {name} to players' mods", true, "Not on the server, but in your friends' download."),
      choice("Leave {name} out", false, "Not on the server, and not in your friends' download."),
      st.world ? h("p", { class: "small" }, "Either way, blocks and items it added to the world you're importing go too. The world you picked stays as it is.") : null,
      h("p", { class: "small" }, "Then press Create my server to try again."));
  };

  // What a field with a label around it is called: the first words in there (a hint after them can change).
  const fieldName = (el) => {
    const label = el.closest("label"), words = label && document.createTreeWalker(label, NodeFilter.SHOW_TEXT);
    while (words && words.nextNode()) if (words.currentNode.data.trim()) return words.currentNode.data.trim();
    return "";
  };
  // A choice redraws the form, and so does an answer that comes late (a modpack's list), maybe while someone is typing:
  // keyboard focus stays where it was (the same field, at the same place in its text, #845; or the server type that was
  // picked, as after a Quick start card), not back at the top of the page.
  let failed;  // (why the last try didn't finish: said until the next one, whatever redraws the form, #683)
  const renderForm = (error = failed) => {
    failed = error;
    if (!opts || st.submitted) return;  // (drawn once the page's choices are loaded, #396; never over the progress, e.g. by a list that comes in late, #690)
    const was = document.activeElement;
    const inside = !!was && was !== main && main.contains(was);
    const name = inside ? fieldName(was) : "";
    const called = () => [...main.querySelectorAll(was.tagName)].filter((e) => e.type === was.type && fieldName(e) === name);
    const which = name ? called().indexOf(was) : -1, at = inside ? [was.selectionStart, was.selectionEnd] : [];
    drawForm(error);
    // The setup tabs' panel: everything after the tab list, named by the tab that's on (#397).
    const list = main.querySelector(":scope > .setup-tabs");
    if (list) {
      const on = list.querySelector('[aria-selected="true"]');
      const panel = h("div", { id: "setup-panel", role: "tabpanel", "aria-labelledby": on ? on.id : "" });
      while (list.nextSibling) panel.append(list.nextSibling);
      list.after(panel);
    }
    if (!inside || was.isConnected) return;
    const label = was.getAttribute("aria-label");
    const again = (was.id && document.getElementById(was.id))
      || (label && [...main.querySelectorAll("[aria-label]")].find((e) => e.getAttribute("aria-label") === label))
      || (which >= 0 && called()[which])
      || main.querySelector(".choice.selected");
    if (!again) return;
    again.focus();
    if (typeof at[0] === "number" && typeof again.selectionStart === "number") again.setSelectionRange(...at);  // (a number field has none)
  };
  const drawForm = (error) => {
    // The first-time guide (roadmap 43), on a new server until it's made: Show all options turns it off.
    const guided = isNew && !opts.network_option && guideOn() && !hubInfo.guide.made;
    if (guided && !st.guideAt) st.guideAt = "quick";
    const guideGo = (id) => {
      st.guideAt = id;
      renderForm();
      requestAnimationFrame(() => { const el = main.querySelector(".guide-open, .guide-quick"); if (el) el.scrollIntoView({ block: "nearest", behavior: lessMotion() ? "auto" : "smooth" }); });
    };
    const guideBar = (n, total) => h("div", { class: "guide-bar", role: "group", "aria-label": "First-time guide" },
      ccSvg("compass", "cc-inline-icon"),
      h("strong", {}, n ? t("Step {n} of {m}").replace("{n}", n).replace("{m}", total) : t("First-time guide")),
      infoTip("One step at a time. Show all options shows the whole form, as everyone else sees it."),
      h("span", { class: "guide-track", "aria-hidden": "true" }, Array.from({ length: total }, (_, i) => h("span", { class: i + 1 < n ? "done" : i + 1 === n ? "now" : "" }))),
      h("button", { type: "button", class: "link-btn", onclick: async () => { await guideAct("stop"); renderForm(); } }, "Show all options"));
    const guideLine = (title, value, id) => h("div", { class: "guide-done" }, h("span", { class: "guide-check", "aria-hidden": "true" }, "✓"),
      h("span", {}, t(title)), h("span", { class: "muted", "aria-hidden": "true" }, "·"), h("strong", { class: "grow" }, value),
      h("button", { type: "button", class: "link-btn", "aria-label": `${t("Edit")}: ${t(title)}`, onclick: () => guideGo(id) }, "Edit"));
    const guideLater = (title) => h("div", { class: "guide-later" }, t(title));
    const guideNav = (back, next) => h("div", { class: "row guide-nav" },
      h("button", { type: "button", class: "btn ghost", onclick: () => guideGo(back) }, "Back"), h("span", { class: "grow" }),
      next ? h("button", { type: "button", class: "btn primary", onclick: () => guideGo(next) }, "Next →") : null);
    const guideQuick = () => h("div", { class: "guide-quick" }, presetCards,
      h("div", { class: "row mt-s" }, h("button", { type: "button", class: "btn", onclick: () => { st.presetName = null; st.setupTab = "custom"; guideGo("type"); } }, "Custom setup →")));
    // Quick start, Custom setup, and Headless install tabs (for a new server; existing-server retries open straight in Custom setup).
    const tabs = [["quick", "Quick start"], ["custom", "Custom setup"]];
    if (!opts.network_option) tabs.push(["headless", "Headless install"]);
    const tab = isNew ? (tabs.some(([tid]) => tid === st.setupTab) ? st.setupTab : "quick") : "custom";
    const setTab = (next, focus = false) => {
      st.setupTab = next;
      renderForm(error);
      if (focus) { const b = main.querySelector(`.setup-tab[data-tab="${next}"]`); if (b) b.focus(); }
    };
    const setupTabs = isNew ? h("div", { class: "setup-tabs", role: "tablist", "aria-label": "Setup mode" },
      tabs.map(([id, label], idx) =>
        h("button", { type: "button", class: "setup-tab", role: "tab", "data-tab": id, id: `setup-tab-${id}`,
          "aria-controls": "setup-panel", "aria-selected": String(tab === id), tabindex: tab === id ? "0" : "-1",
          onclick: () => setTab(id, true),  // (focus stays on the tab pressed, not the form's first choice: #397)
          onkeydown: (e) => {
            if (e.key === "ArrowRight") { e.preventDefault(); setTab(tabs[(idx + 1) % tabs.length][0], true); }
            else if (e.key === "ArrowLeft") { e.preventDefault(); setTab(tabs[(idx - 1 + tabs.length) % tabs.length][0], true); }
            else if (e.key === "Home") { e.preventDefault(); setTab(tabs[0][0], true); }
            else if (e.key === "End") { e.preventDefault(); setTab(tabs[tabs.length - 1][0], true); }
          } }, label))) : null;
    const loaderCards = h("div", { class: "choices" }, opts.loaders.map((l) => h("button", {
      type: "button", class: "choice" + (st.loader === l.name ? " selected" : ""),
      "aria-pressed": String(st.loader === l.name), "aria-label": `${t(l.label)}: ${t(l.description)}`,
      disabled: !!st.modpack && st.loader !== l.name,
      onclick: () => { st.loader = l.name; st.presetName = null; st.setupTab = "custom"; if (!l.mods) { st.mods.clear(); st.localMods = []; } else setupRecheckMods(true); renderForm(); },
    }, h("strong", {}, l.label), h("span", { class: "small muted" }, t(l.description)))));
    const fix = h("div");
    const renderFix = () => fill(fix, playersOnlyFix(error) || h("div", { class: "small mt-s" }, "Change your choices below and try again."));
    if (error) renderFix();
    const intro = [
      h("h1", { class: "view-title" }, isNew ? "Create a new server" : "Set up your server"),
      setupTabs,
      error !== undefined ? h("div", { class: "notice bad" }, h("strong", {}, "Setup didn't finish: "),
        failureText(error, server) || "Change your choices below and try again.", fix) : null,
    ];
    if (tab === "headless" && !opts.network_option) {
      fill(main, intro, sshInstallCard());
      return;
    }
    // Quick start: a ready-made starting point (everything stays changeable in Custom setup).
    const presetCards = isNew ? card("Quick start",
      h("p", { class: "muted small" }, "Pick a starting point, or use Custom setup for full control."),
      h("div", { class: "choices presets" }, SETUP_PRESETS.map((p) => h("button", { type: "button",
        class: "choice" + (st.presetName === p.name ? " selected" : ""),
        "aria-pressed": String(st.presetName === p.name),
        onclick: () => { if (guided && !p.modpack) st.guideAt = "world"; return applyPreset(p, opts); } },
        h("strong", {}, ccLabel(p.icon, p.svg, p.name)), h("span", { class: "small muted" }, p.desc))))) : null;
    if (!st.loader && guided) {
      const later = ["1. Server type", "2. Minecraft version", "3. Mods", "4. World", "5. Settings"];
      const typing = st.guideAt === "type";
      fill(main, h("h1", { class: "view-title" }, "Create a new server"), intro.slice(2), guideBar(typing ? 1 : 0, later.length),
        typing ? [guideLine("Quick start", t("Custom setup"), "quick"), h("div", { class: "guide-open" }, card("1. Server type", loaderCards), guideNav("quick", null))]
          : guideQuick(),
        later.slice(typing ? 1 : 0).map(guideLater));
      return;
    }
    // One step at a time: Quick start shows presets (what's picked under Custom setup stays there until one is pressed, #788);
    // Custom setup starts at Server type.
    if (!st.loader || (!guided && tab === "quick" && !st.presetName)) {
      if (tab === "quick" && presetCards) {
        fill(main, intro, presetCards);
        return;
      }
      fill(main, intro, card("1. Server type", loaderCards,
        h("p", { class: "muted small mt-s" }, "Fabric, NeoForge, Forge and Quilt run mods; Paper runs plugins; Vanilla is plain Minecraft.")));
      return;
    }

    if (st.newestFor !== st.loader) setupFindNewest(st.loader, renderForm);
    const betas = opts.betas || [];
    const version = h("select", { id: "setup-version", onchange: (e) => { st.minecraft = e.target.value; setupRecheckMods(); renderForm(); } },
      h("option", { value: "latest" }, "Newest release (recommended)"),
      st.showBetas && betas.length ? h("optgroup", { label: "Beta versions (for testing)" }, betas.map((v) => h("option", { value: v }, tf("Minecraft {v} (beta)", { v })))) : null,
      h("optgroup", { label: "Releases" }, opts.versions.map((v) => h("option", { value: v }, `Minecraft ${v}`))));
    const isBeta = betas.includes(st.minecraft);
    const betaToggle = betas.length ? h("label", { class: "row mt-s" },
      h("input", { type: "checkbox", checked: !!st.showBetas || isBeta, onchange: (e) => {
        st.showBetas = e.target.checked;
        if (!st.showBetas && betas.includes(st.minecraft)) st.minecraft = "latest";
        renderForm();
      } }),
      h("span", {}, "Show beta versions (snapshots and pre-releases of the next Minecraft)")) : null;
    const betaNote = isBeta ? h("div", { class: "notice warn mt-s" }, h("strong", {}, tf("Minecraft {minecraft} is a beta. ", { minecraft: st.minecraft })),
      "It's for trying what's coming: things may break, a world opened in it can't go back to a release, and most mods " +
      "(and the NeoForge and Forge loaders) don't support betas yet. The server stays on this version until you change it in Settings. " +
      "To try a beta with an existing world, use \"Test a beta version\" on that server's Updates page instead: it works on a copy.") : null;
    if (st.modpack && ![...version.options].some((o) => o.value === st.minecraft)) version.append(h("option", { value: st.minecraft }, `Minecraft ${st.minecraft}`));
    version.value = st.minecraft;
    version.disabled = !!st.modpack;

    // Mods
    const selected = h("div");
    st.onChange = () => { renderSelected(); renderPackSummary(); refreshModManager("setup-server-mods"); };
    st.rerender = () => renderForm();
    if (st.modpack && !st.modpack.loading && !Array.isArray(st.modpack.mods)) loadSetupModpack(st.modpack);

    // At the top of Manage Mods: the mods to download from CurseForge by hand, a link to each
    // file's page, and "Load downloaded mods" (files can also be dropped on it).
    const handSection = () => {
      if (st.hand === null) return h("div", { class: "notice mb" }, "Checking whether any of these mods must be downloaded from CurseForge by hand…");
      if (!st.hand.length) return st.handError ? h("div", { class: "notice warn mb" },
        tf("Couldn't check which mods must be downloaded by hand ({handError}). If some must, setup asks for them while it creates the server.", { handError: st.handError })) : null;
      const left = setupHandMissing().length;
      const noDownloads = st.handPlaces && !st.handPlaces.downloads;
      const here = handOnThisComputer();
      const section = h("section", { class: "notice mb hand-downloads " + (left ? "bad" : "ok"), "aria-label": "Mods to download by hand" },
        h("strong", {}, left ? "The owners of these mods require you to download them directly from CurseForge."
          : "All the mods to download by hand are loaded."),
        here ? h("p", { class: "small" }, "CurseForge doesn't let Craft Conductor download these files for you. Open each link and download the file on CurseForge's page: " +
          "Craft Conductor finds it in your Downloads folder by itself. You can also press Load downloaded mods and pick the files, or drag them here.")
          : h("p", { class: "small" }, "CurseForge doesn't let Craft Conductor download these files for you: open each link to download the file."),
        left ? handOtherDevice() : null,
        left && here && (st.handAsk || noDownloads) ? h("div", { class: "notice warn row mt-s", role: "status" },
          h("span", { class: "grow" }, noDownloads ? "Where did you save the mods?" : "Not found in your Downloads folder. Where did you save it?"),
          h("button", { type: "button", class: "btn small primary", onclick: setupChooseHandFolder }, "Choose the folder…")) : null,
        h("div", { class: "mod-manager-list mt-s" }, st.hand.map((m) => {
          const got = st.handGot.has(m.filename);
          const wrong = !got && st.handWrong.has(m.filename);
          return h("div", { class: "mod-manager-row" },
            h("div", { class: "grow" },
              h("div", { class: "mod-manager-name" }, h("strong", { translate: "no" }, m.name),
                h("span", { class: "tag" + (got ? "" : wrong ? " bad" : " warn") }, got ? "✓ loaded" : wrong ? "wrong file" : "not downloaded yet")),
              h("div", { class: "muted small" }, [m.version, m.filename].filter(Boolean).join(" · ")),
              wrong ? h("div", { class: "small bad-text" }, tf("The file in {place} is another one (another version, or a download that went wrong): download it again from its link.",
                { place: handWhere(st.handWrong.get(m.filename)) })) : null),
            got ? null : h("a", { class: "btn small primary", href: m.url, target: "_blank", rel: "noopener noreferrer",
              onclick: () => st.handClicked.add(m.filename) }, "Download from CurseForge ↗"));
        })),
        left && here && isOwner() ? handPlaces(st.handPlaces, (places) => { st.handPlaces = places; st.onHand(); }) : null,
        h("div", { class: "row mt-s" }, h("button", { type: "button", class: "btn" + (left ? " primary" : ""), onclick: () => setupLoadHand() }, "Load downloaded mods"),
          left && here && isOwner() ? h("button", { type: "button", class: "btn", onclick: setupChooseHandFolder }, "Choose the folder…") : null,
          h("span", { class: "muted small" }, left ? tf("{left} still to load.", { left }) : "")));
      section.addEventListener("dragover", (e) => { e.preventDefault(); section.classList.add("over"); });
      section.addEventListener("dragleave", () => section.classList.remove("over"));
      section.addEventListener("drop", (e) => { e.preventDefault(); section.classList.remove("over"); setupLoadHand([...e.dataTransfer.files]); });
      return section;
    };
    const openSetupMods = () => {
      openModManager({
        title: runsPlugins(st.loader) ? "Manage Plugins" : "Manage Mods",
        description: st.modpack
          ? tf("Everything this setup will add, including {name}. Dependencies are marked separately.", { name: st.modpack.name })
          : "Everything this setup will add. Dependencies are marked separately.",
        owner: "setup-server-mods",
        getItems: setupAllModItems,
        getHeader: () => [
          (st.modChanges || []).length ? h("details", { class: "notice mb", "aria-label": "What changed" },
            h("summary", {}, h("strong", {}, tf("What changed for {loader} {version}", { loader: setupLoaderLabel(), version: setupModVersion() }).trim() + ` (${st.modChanges.length})`)),
            h("ul", { class: "small mt-s" }, st.modChanges.map((x) => h("li", {}, x)))) : null,
          st.modpack && st.modpack.error ? h("div", { class: "notice warn mb" }, tf("Couldn't read the modpack's mod list: {error}", { error: t(st.modpack.error) })) : null,
          fileCheckNotice(st.fileCheck, "server", "The server wouldn't start with these mods:"),
          st.fileCheck && st.fileCheck.result && fileCheckBad(st.fileCheck, "client") ? fileCheckNotice(st.fileCheck, "client", "Players' Minecraft wouldn't start with these mods:") : null,
          handSection()],
        // (a removed or restored pack mod: check again, #471; and the mod that stopped the last try may be that one)
        onChange: () => { renderSelected(); renderPackSummary(); if (error) renderFix(); setupScheduleCheck(); },
      });
      // A file dropped beside the list mustn't make the browser open it instead of this page.
      const backdrop = modManagerOpen && modManagerOpen.backdrop;
      if (backdrop) for (const type of ["dragover", "drop"]) backdrop.addEventListener(type, (e) => e.preventDefault());
    };
    const renderSelected = () => {
      setupHandCheck();
      if (isOwner() && !polling(setupHandLook)) every(5000, setupHandLook);  // (nothing to do until some are missing)
      const items = setupAllModItems();
      fill(selected, items.length || st.modpack
        ? modSummary(items, { noun: runsPlugins(st.loader) ? "plugins" : "mods",
            manage: runsPlugins(st.loader) ? "Manage Plugins" : "Manage Mods", open: openSetupMods, alert: setupServerAttention(), id: "setup-manage-mods" })
        : !isOwner() ? h("p", { class: "empty" }, "No mods selected.")
        : h("p", { class: "empty" }, "Nothing yet. Download mods or add files from this computer above, or leave it empty for an unmodded server."));
    };
    st.onHand = () => { renderSelected(); renderPackSummary(); refreshModManager("setup-server-mods"); };
    const loaderLabel = (opts.loaders.find((l) => l.name === st.loader) || {}).label || st.loader;
    const plugins = runsPlugins(st.loader);
    // Three ways to add mods: files on this computer, the mod browser window, or a whole modpack.
    const picker = h("input", { type: "file", multiple: true, accept: ".jar", class: "hidden" });
    picker.addEventListener("change", async () => {
      for (const f of [...picker.files]) {
        const r = await api(`/api/hub/stage?filename=${encodeURIComponent(f.name)}`, { method: "POST", raw: f })
          .catch((e) => { toast(`${f.name}: ${t(e.message)}`, true); return null; });
        if (r) st.localMods.push({ id: r.id, name: f.name });
      }
      picker.value = "";
      renderSelected();
      refreshModManager("setup-server-mods");
    });
    const sources = h("div", { class: "source-buttons" },
      h("button", { type: "button", class: "btn", ...ownersPick(), onclick: () => picker.click() }, ccText("📁 Local files", "folder", { head: true }),
        h("span", { class: "small muted" }, ".jar files on this computer")),
      h("button", { type: "button", class: "btn", ...ownersInSetup(), onclick: () => openBrowser({ type: "mod", target: "setup", loader: st.loader, version: setupModVersion() }) },
        ccText(plugins ? "🔎 Download plugins" : "🔎 Download mods", "search", { head: true }), h("span", { class: "small muted" }, plugins ? "Browse Modrinth and Hangar" : "Browse Modrinth and CurseForge")),
      plugins ? null : h("button", { type: "button", class: "btn", ...ownersInSetup(), onclick: () => openBrowser({ type: "modpack", target: "setup", loader: st.modpack ? "" : st.loader }) },
        ccText("📦 Modpacks", "box", { head: true }), h("span", { class: "small muted" }, "A ready-made pack of mods")),
      picker);
    const packSummary = h("div");
    const renderPackSummary = () => {
      if (!st.modpack) { fill(packSummary); return; }
      const removed = st.modpack.removed instanceof Set ? st.modpack.removed.size : 0;
      const active = Array.isArray(st.modpack.mods) ? Math.max(0, (st.modpack.pack_count || 0) - removed) : null;
      fill(packSummary,
        h("div", { class: "grow" }, h("strong", { translate: "no" }, st.modpack.name), " ", h("span", { class: "tag" }, st.modpack.version || ""),
          h("div", { class: "small muted" },
            st.modpack.loading ? "Reading the modpack's included mods…"
              : st.modpack.error ? "The modpack is selected, but its included mod list could not be read yet."
                : active === null ? `Minecraft ${st.minecraft}, ${loaderLabel}`
                  : [tf("Adds {n} mods", { n: active }), removed ? tf("{n} manually removed", { n: removed }) : null, `Minecraft ${st.minecraft}`, loaderLabel].filter(Boolean).join(" · ")),
          h("div", { class: "small muted" }, "The pack stays selected when individual mods are removed; its configs and other setup files are kept.")),
        manageButton("Manage Mods", openSetupMods, { alert: setupServerAttention(), small: true }),
        h("button", { type: "button", class: "btn small danger", onclick: () => { setupChoosePack(null); st.minecraft = "latest"; renderForm(); } }, "Remove modpack"));
    };
    const packCard = st.modpack ? h("div", { class: "notice mt-s pack" },
      st.modpack.icon ? h("img", { src: st.modpack.icon, alt: "", referrerpolicy: "no-referrer" }) : null, packSummary) : null;
    renderPackSummary();
    renderSelected();
    const modsCard = st.loader && opts.loaders.find((l) => l.name === st.loader).mods ? card(plugins ? "3. Plugins" : "3. Mods",
      sources, packCard, h("h3", { class: "mt" }, plugins ? "Your plugins" : "Your mods"), selected,
      !isOwner() ? null : h("div", { class: "row mt-s" }, testButton({
        check: ["/api/hub/mods/check", { loader: st.loader, minecraft: setupModVersion(),
          mods: [...st.mods].filter(([k, m]) => m.explicit && !m.datapack && !k.startsWith("curseforge:")).map(([k]) => k), channels: earlyChannels() }],
        trial: { loader: st.loader, minecraft: st.minecraft, mods: [...st.mods].filter(([, m]) => m.explicit && !m.datapack).map(([k]) => k), channels: earlyChannels() },
        keepWorking: async (res) => { for (const o of res.outliers) await setupRemoveMod(o.source === "curseforge" ? `curseforge:${o.id}` : o.id); },
      }), h("span", { class: "muted small" }, st.modpack
        ? "Checks extra mods selected outside the modpack here; the complete final set is checked again when the server is created."
        : "Check that these mods work together before creating the server.")),
      st.loader === "fabric" || st.loader === "quilt" ? h("p", { class: "muted small" }, "Fabric API is added automatically, since almost every Fabric mod needs it.") : null,
      plugins ? h("p", { class: "muted small" }, "Paper and Purpur run plugins (Paper, Spigot and Bukkit ones) from the plugins folder. Players join with plain Minecraft.") : null) : null;

    // Settings
    const inp = (key, attrs = {}) => h("input", { value: st[key], ...attrs, oninput: (e) => { st[key] = attrs.type === "number" ? Number(e.target.value) : e.target.value; } });
    const sel = (key, choices) => { const el = h("select", { onchange: (e) => { st[key] = e.target.value; } }, choices.map((c) => h("option", { value: c }, c[0].toUpperCase() + c.slice(1)))); el.value = st[key]; return el; };
    const ram = opts.total_ram_gb || 0;
    const mem = h("select", { onchange: (e) => {
      st.memory_gb = Number(e.target.value);
      if (st.memory_gb > AIKAR_ABOVE_GB && !st.aikar) offerAikar(st.memory_gb, () => { st.aikar = true; renderForm(); }, () => { st.aikar = false; });
      renderForm();
    } },
      Array.from({ length: 32 }, (_, i) => i + 1).map((g) => h("option", { value: String(g) },
        [`${g} GB`, g === opts.memory_gb ? t("(suggested)") : null, ram && g > ram ? t("(more than this computer has)") : null].filter(Boolean).join(" "))));
    mem.value = String(st.memory_gb);

    // The Minecraft port, checked as you type: other servers here, Craft Conductor itself, other programs.
    const portField = () => {
      const note = h("span", { class: "muted small" }, "25565 is Minecraft's usual port. Friends type the address as host:port when it's not 25565.");
      const input = h("input", { type: "number", min: 1024, max: 65535, value: st.port });
      let timer;
      const check = async () => {
        const port = Number(input.value);
        if (!Number.isInteger(port) || port < 1024 || port > 65535) { note.className = "small bad-text"; note.textContent = t("Pick a number between 1024 and 65535."); return; }
        if (!isOwner()) return;  // (what else uses it is the owner's to see; Create my server is refused when another server has it)
        if (opts.network_option) return;  // `craft-conductor run`: a single server, nothing to compare with
        const r = await api(`/api/hub/port?port=${port}${isNew ? "" : "&exclude=" + encodeURIComponent(server)}`).catch(() => null);
        if (!r || Number(input.value) !== port) return;
        if (r.used_by) { note.className = "small bad-text"; note.textContent = tf("Already used by {name}. Try {port}.", { name: r.used_by, port: r.suggestion }); }
        else if (r["craft-conductor"]) { note.className = "small bad-text"; note.textContent = tf("craft-conductor itself uses this port. Try {port}.", { port: r.suggestion }); }
        else if (r.busy) { note.className = "small warn-text"; note.textContent = tf("Another program on this computer is using port {port}; the server won't start until it's free. Try {other}.", { port, other: r.suggestion }); }
        else { note.className = "small ok-text"; note.textContent = tf("Port {port} is free.", { port }) + (port === 25565 ? "" : " " + tf("Friends connect with your address followed by :{port}.", { port })); }
      };
      input.addEventListener("input", () => { st.port = Number(input.value); st.portChosen = st.portTyped = true; clearTimeout(timer); timer = setTimeout(check, 300); });
      check();
      return field("Port (players connect to this)", input, note);
    };

    // World: a new one (seed, type, structures, hardcore) or one you already have.
    const P = st.properties;
    const worldTypes = WORLD_TYPES;
    const seed = h("input", { value: P["level-seed"] || "", maxlength: 64, placeholder: "Random",
      oninput: (e) => { P["level-seed"] = e.target.value; } });
    const flag = (key, text) => h("label", { class: "row" }, h("input", { type: "checkbox", checked: P[key] === "true",
      onchange: (e) => { P[key] = String(e.target.checked); } }), h("span", {}, text));
    const hasMods = !!(st.loader && opts.loaders.find((l) => l.name === st.loader).mods);
    const pickOther = (label) => isOwner() ? h("button", { type: "button", class: "btn small", onclick: () => pickWorld((w) => { st.world = w; renderForm(); }) }, label) : null;
    const worldCard = card(hasMods ? "4. World" : "3. World",
      h("div", { class: "choices two" },
        h("button", { type: "button", class: "choice" + (st.world ? "" : " selected"), onclick: () => { st.world = null; renderForm(); } },
          h("strong", {}, "New world"), h("span", { class: "small muted" }, "Minecraft makes a fresh world the first time the server starts.")),
        h("button", { type: "button", class: "choice" + (st.world ? " selected" : ""), ...ownersPick(), onclick: () => pickWorld((w) => { st.world = w; renderForm(); }) },
          h("strong", {}, "Import a world"), h("span", { class: "small muted" }, "Bring a singleplayer world or a world .zip, from any version of Minecraft Java."))),
      st.world ? h("div", { class: "notice mt-s" }, h("strong", { translate: "no" }, st.world.name),
        st.world.version ? h("span", { class: "muted" }, tf(" · last played on Minecraft {version}", { version: st.world.version })) : null,
        h("div", { class: "small muted" }, "Minecraft upgrades an older world when the server first starts; a world can't go back to an older version, " +
          "and blocks from mods the server doesn't have are lost."),
        (() => {  // (a newer world than the server: asked before it's brought in, #233)
          const newer = setupWorldNewer();
          if (!newer) return null;
          const canUse = (opts.versions || []).includes(newer);
          return h("div", { class: "notice warn mt-s", role: "note" },
            h("strong", {}, tf("This world was last played on Minecraft {newer}, newer than this server's {version}. ", { newer, version: setupModVersion() })),
            tf("Opening it in an older version can lose what {newer} added (blocks, items, whole chunks).", { newer }),
            st.world.olderOk ? h("div", { class: "small mt-s" }, "✓ You chose to import it anyway.") :
              h("div", { class: "row mt-s wrap" },
                canUse ? h("button", { type: "button", class: "btn small", onclick: () => { st.minecraft = newer; setupRecheckMods(); renderForm(); } }, tf("Use Minecraft {v}", { v: newer })) : null,
                pickOther("Choose another world"),
                h("button", { type: "button", class: "btn small danger", onclick: () => { st.world.olderOk = true; renderForm(); } }, "Import anyway")));
        })(),
        (() => {  // (played with mods this server won't have: their blocks and items are lost, #234)
          const gone = setupWorldModsMissing(hasMods);
          if (!gone.length) return null;
          return h("div", { class: "notice warn mt-s", role: "note" },
            h("strong", {}, gone.length > 12 ? tf("This world was played with mods: {names} and {n} more. ", { names: gone.slice(0, 12).join(", "), n: gone.length - 12 })
              : tf("This world was played with mods: {names}. ", { names: gone.join(", ") })),
            "Their blocks and items are lost on a server without them. Add them on the Mods card (where they're for this server type and version), or choose another world.",
            st.world.modsOk ? h("div", { class: "small mt-s" }, "✓ You chose to use it anyway.") :
              h("div", { class: "row mt-s wrap" },
                pickOther("Choose another world"),
                h("button", { type: "button", class: "btn small", onclick: () => { st.world.modsOk = true; renderForm(); } }, "Use it anyway")));
        })(),
        h("div", { class: "row mt-s" }, pickOther("Choose another"),
          h("button", { type: "button", class: "btn small ghost", onclick: () => { st.world = null; renderForm(); } }, "Use a new world instead")))
      : h("div", { class: "mt-s" },
        h("div", { class: "grid" }, field("Seed", seed, "A number or any text. The same seed makes the same world.")),
        h("h3", { class: "mt-s" }, "World type"),
        h("div", { class: "choices world-types" }, worldTypes.map(([v, label, desc]) => h("button", { type: "button",
          class: "choice" + ((P["level-type"] || "minecraft:normal") === v ? " selected" : ""),
          "aria-pressed": String((P["level-type"] || "minecraft:normal") === v),
          onclick: () => { P["level-type"] = v; renderForm(); } }, h("strong", {}, label), h("span", { class: "small muted" }, desc)))),
        h("div", { class: "grid mt-s" }, flag("generate-structures", "Villages, temples and other structures"),
          flag("hardcore", "Hardcore: one life, locked to hard")),
        st.modpack ? null : h("div", { class: "source-buttons mt-s" },
          h("button", { type: "button", class: "btn", ...ownersInSetup(), onclick: () => openWorldPanel() }, ccText("🗺️ World generation & map preview", "map", { head: true }),
            h("span", { class: "small muted" }, "Mods that change how the world is made, and a map of your seed before you create the server"))),
        st.previews && st.previews.length && st.previews.some((m) => m.seed === (P["level-seed"] || "")) ?
          h("p", { class: "muted small" }, "✓ You've seen this seed's map.") : null));

    const eula = h("input", { type: "checkbox", checked: st.accept_eula, onchange: (e) => { st.accept_eula = e.target.checked; } });
    const lan = h("input", { type: "checkbox", checked: st.network_access, onchange: (e) => { st.network_access = e.target.checked; } });

    // Create my server waits until the mods are checked, and won't while they wouldn't start.
    const createBox = h("div", { class: "create-box" });
    st.renderCreate = () => {
      const c = st.fileCheck;
      const bad = fileCheckBad(c);
      fill(createBox,
        c && c.running ? h("p", { class: "small row", role: "status" }, h("span", { class: "spinner" }), t("Checking that the mods start together…")) : null,
        c && c.result && c.result.pack_only ? h("p", { class: "small muted" }, t("The modpack's own mods aren't checked: its maker did that.")) : null,
        bad ? h("p", { class: "small bad-text", role: "alert" }, "These mods wouldn't start together. Fix them in ",
          "Manage Mods", " (it glows), then create the server.") : null,
        h("button", { type: "submit", class: "btn primary big cta", disabled: !!(c && c.running) || bad || !!st.creating }, "Create my server"));
    };
    // Once: a double-click (or Enter pressed twice) while the server is being made sends nothing more.
    const submit = async (e) => {
      e.preventDefault();
      if (st.creating) return;
      st.creating = true;
      st.renderCreate();
      try {
        await create();
      } finally {
        st.creating = false;
        if (typeof st.renderCreate === "function") st.renderCreate();  // (gone once a new server's setup was reset)
      }
    };
    // Friends can reach the server: the whitelist off is asked about at every try (#633).
    const whitelistOff = async () => {
      if (await ask(t("Make the server with the whitelist off?") + "\n\n" + (REACH_TEXT.whitelist), { ok: "Make it with the whitelist off", cancel: "Keep it on", danger: true, safe: true })) return true;
      st.properties["white-list"] = "true";
      renderForm();
      return false;
    };
    const create = async () => {
      if (!st.accept_eula) { toast("Please read and accept the Minecraft EULA first.", true); return; }
      if (st.fileCheck && st.fileCheck.running) { toast("Checking that the mods start together; a moment…"); return; }
      if (fileCheckBad(st.fileCheck)) { toast("These mods wouldn't start together: fix them in the mod manager that glows first.", true); setupAttention({ changed: true }); return; }
      // Mods whose authors require downloading them from CurseForge by hand come first.
      if (st.hand === null && st.handCheck) await st.handCheck;
      if (setupHandMissing().length) {
        toast(st.modpack && setupHandMissing().some((m) => (st.modpack.mods || []).some((x) => x.project_id === m.project_id))
          ? "The required mods for the modpack are not downloaded. Either download the mods in Manage Mods or remove the modpack before creating this server."
          : "Some mods must be downloaded from CurseForge first. Either download them in Manage Mods or remove those mods before creating this server.", true);
        return;
      }
      // Only the mods you picked: their dependencies are installed with them (and go with them).
      const bad = [...st.mods.values()].filter((m) => m.bad);
      if (bad.length && !(await ask(bad.map((m) => `${m.name}: ${t(m.bad)}`).join("\n") + "\n\n"
        + t(bad.length === 1 ? "Craft Conductor won't change your Minecraft version to make it work: a required mod that can't be used stops the server from being made (you're told why), and an optional one is left out."
          : "Craft Conductor won't change your Minecraft version to make them work: a required mod that can't be used stops the server from being made (you're told why), and an optional one is left out.")
        + "\n\n" + t("Create the server anyway?"), { ok: "Create anyway" }))) return;
      if (setupWorldNewer() && !st.world.olderOk) {
        toast(tf("The world is from Minecraft {setupWorldNewer}, newer than this server: choose what to do on the World card first.", { setupWorldNewer: setupWorldNewer() }), true);
        return;
      }
      const mods = [...st.mods].filter(([, m]) => m.explicit && m.required).map(([slug]) => slug);
      const optional = [...st.mods].filter(([, m]) => m.explicit && !m.required).map(([slug]) => slug);
      const sent = st.sent || { ids: new Set(), local: [], client: [], world: "" };  // (what a first try put in the server)
      const body = { loader: st.loader, minecraft: st.minecraft, follow_newest: !!st.followNewest && st.followNewest === st.minecraft, mods, optional_mods: optional, memory_gb: st.memory_gb,
        aikar_flags: !!st.aikar && st.memory_gb > AIKAR_ABOVE_GB,
        motd: st.motd, max_players: st.max_players, difficulty: st.difficulty, gamemode: st.gamemode, port: st.port,
        network_access: st.network_access, accept_eula: true,
        // (what a first try sent is in the server's settings: put back to the usual value, that's sent too)
        properties: Object.fromEntries(Object.entries(st.properties).filter(([k, v]) => (v !== propDefaults[k] || k in (st.propsSent || {})) && !(k in goneSettings(st.minecraft)))),
        // (trying again after a failed first start: the files sent then are in the server already. Only what was
        // added since is sent, and what was taken off the form since is taken out of the server: #235)
        friends: !!st.friends, local_mods: st.localMods.filter((m) => !sent.ids.has(m.id)).map((m) => m.id),
        world: st.world ? st.world.world : "",
        world_older_ok: !!(st.world && st.world.olderOk),
        ...(isNew ? { reach: st.reach, ...(st.reach !== "home" && st.ownerName ? { owner_name: st.ownerName } : {}) } : {}),
        client_mods: st.friends ? [...st.clientMods.keys()] : [],
        client_local: st.friends ? st.clientLocal.filter((m) => !sent.ids.has(m.id)).map((m) => m.id) : [],
        manual_files: (st.hand || []).filter((m) => st.handGot.has(m.filename)).map((m) => st.handGot.get(m.filename)).filter((id) => !sent.ids.has(id)),
        mod_channels: setupModChannels(), datapacks: setupDatapacks(),
        pins: setupPins() };
      if (isNew && st.reach !== "home") {  // (reachable from the internet: the whitelist is sent either way, and off only when still wanted)
        if (st.ownerName && !NAME_OK.test(st.ownerName)) { toast("Your Minecraft name is 1 to 16 letters, numbers or _.", true); return; }
        body.properties["white-list"] = st.properties["white-list"];
        if (st.properties["white-list"] === "false") {
          if (!(await whitelistOff())) return;
          body.whitelist_off_ok = true;
        }
      }
      if (st.modpack) {
        body.modpack_version = st.modpack.version_id;
        body.modpack_name = st.modpack.name;
        body.modpack_exclude = [...(st.modpack.removed instanceof Set ? st.modpack.removed : [])];
      }
      if (st.filesSent) {
        const localNow = new Set(st.localMods.map((m) => m.name)), clientNow = new Set(st.friends ? st.clientLocal.map((m) => m.name) : []);
        body.remove_local = sent.local.filter((n) => !localNow.has(n));
        body.remove_client_local = sent.client.filter((n) => !clientNow.has(n));
        body.replace_world = !!sent.world && (!st.world || st.world.world !== sent.world);
      }
      // What's in the server after this try: a retry takes off what's no longer on the form.
      const nowSent = { ids: new Set([...sent.ids, ...body.local_mods, ...body.client_local, ...body.manual_files]),
        local: st.localMods.map((m) => m.name), client: st.friends ? st.clientLocal.map((m) => m.name) : [],
        world: st.world ? st.world.world : "" };
      const propsSent = { ...st.propsSent, ...body.properties };
      if (isNew) {
        const r = await act(() => api("/api/hub/create", { method: "POST", body }));
        if (r) {
          if (guideOn() && !hubInfo.guide.made) guideAct("made");  // (the guide goes on with the Friends page's hints)
          setupState.friendsFor = body.friends || body.client_mods.length || body.client_local.length ? r.id : null;
          saveSetupFollowup({ id: r.id, friends: !!setupState.friendsFor, remote: !!st.remoteAfterCreate, phase: "creating" });
          packsSettingsNote(r.id, st.modpack ? "due" : null);
          // The choices stay with the new server's setup page: if its first start fails, the form still
          // has the modpack, name, port and the rest for trying again (it was rebuilt from
          // craft-conductor.toml, which doesn't have them). The files sent are in the server already.
          Object.assign(st, { target: r.id, prefilled: true, submitted: true, filesSent: true, sent: nowSent, propsSent, playersOnlyDone: null });
          location.hash = `#s/${r.id}/setup`;
        }
        return;
      }
      await act(async () => {
        const r = await api("/api/setup", { method: "POST", body }).catch(async (e) => {
          if (e.confirm !== "whitelist-off") throw e;  // (the server knows whether friends can reach it)
          return (await whitelistOff()) ? api("/api/setup", { method: "POST", body: { ...body, whitelist_off_ok: true } }) : null;
        });
        if (!r) return;
        saveSetupFollowup({ id: server, friends: !!body.friends, remote: !!st.remoteAfterCreate, phase: "creating" });
        packsSettingsNote(server, st.modpack ? "due" : null);
        st.submitted = true;
        st.sent = nowSent;
        st.propsSent = propsSent;
        st.filesSent = true;  // (a retry takes out what's been taken off the form since, as for a new server)
        renderProgress();  // (before act looks at the server: a try that has failed by then is said, #690)
      });
    };

    // How friends outside your home join is chosen on the server's Friends page, once it's made
    // (reach.py): playit.gg is pre-selected, and a server they can reach starts with its whitelist on
    // (shown ticked in Advanced settings too).
    if (isNew && st.reach !== "home" && st.properties && !st.reachApplied) {  // (the pre-selected way, once)
      st.reachApplied = true;
      st.properties["white-list"] = "true";
      st.properties["enforce-whitelist"] = "true";
    }

    const advanced = h("details", { class: "card advanced", open: st.advancedOpen },
      h("summary", {}, "Advanced settings (optional)"),
      h("p", { class: "muted small" }, "PvP, spawn protection, view distance, and other server.properties options."),
      // The World card above covers the seed, type, structures and hardcore.
      propsEditor(opts.properties_schema.filter((p) => !WORLD_CARD_PROPS.includes(p.key)), st.properties, goneSettings(st.minecraft)));
    advanced.addEventListener("toggle", () => { st.advancedOpen = advanced.open; });

    const almostDone = h("div", { class: "mt" }, card("Almost done",
      // You, on the whitelist: a first server starts with it on, and without this its owner can't join it.
      isNew && st.reach !== "home" ? h("label", { class: "mb" }, "Your Minecraft name (added to the whitelist, so you can join)",
        h("input", { value: st.ownerName || "", maxlength: 16, autocomplete: "off", placeholder: "optional", "aria-describedby": "owner-name-note",
          oninput: (e) => { st.ownerName = e.target.value.trim(); } }),
        h("span", { class: "muted small", id: "owner-name-note" }, "1 to 16 letters, numbers or _. Leave it empty to add yourself later on the Players page.")) : null,
      h("label", { class: "row" }, eula, h("span", {}, "I accept the ",
        h("a", { href: "https://aka.ms/MinecraftEULA", target: "_blank", rel: "noopener noreferrer" }, "Minecraft EULA ↗"),
        ", which every Minecraft server must follow.")),
      h("p", { class: "muted small" }, tf("Your server will be created in {server_dir}", { server_dir: opts.server_dir })),
      createBox));

    const versionCard = card(["2. Minecraft version", infoTip("\"Newest release\" moves up once every mod supports the next version. A version you pick stays (mods still update). Mods never change it.")], field("Version", version,
          st.minecraft === "latest" && st.newest ? tf("Newest release: Minecraft {version}. Upgrades when all mods support the next version.", { version: st.newest })
            : st.followNewest && st.followNewest === st.minecraft ? t("The newest Minecraft all of these mods support. It moves up once they support the next version.") : null),
          betaToggle, betaNote);
    const settingsCard = card(modsCard ? "5. Settings" : "4. Settings",
          h("div", { class: "grid" },
            field("Server name (shown in the server list)", inp("motd", { maxlength: 59 })),
            field("Max players", inp("max_players", { type: "number", min: 1, max: 1000 })),
            field("Difficulty", sel("difficulty", opts.difficulties)),
            field("Game mode", sel("gamemode", opts.gamemodes)),
            field("Memory", mem, [ram ? (st.memory_gb > ram - 2 ? tf("This computer has {ram} GB. Leave some for Windows and other programs, or the server may crash.", { ram })
              : tf("This computer has {ram} GB.", { ram })) : "",
              st.aikar && st.memory_gb > AIKAR_ABOVE_GB ? " " + t("Aikar's flags: on (smoother garbage collection).") : ""].join("") || null),
            portField()),
          opts.network_option ? h("label", { class: "row mt" }, lan, h("span", {}, "Let other devices on my network (like my phone) open this control panel")) : null,
          opts.network_option || !isOwner() ? null : h("div", { class: "row mt" },
            h("button", { type: "button", class: "btn", onclick: openRemoteAccess }, ccText("🔒 Remote access…", "lock")),
            h("span", { class: "muted small" }, "Manage your servers from your phone or another computer (needs a strong password).")));

    // The first-time guide (roadmap 43): the same sections, one at a time (Quick start first; a
    // ready-made setup goes straight to World). Done ones fold to a line with Edit.
    if (guided) {
      if (st.modpack && st.guideAt === "quick" && st.guidePack !== st.modpack.name) { st.guidePack = st.modpack.name; st.guideAt = "world"; }
      const P = st.properties || {};
      const world = (WORLD_TYPES.find(([v]) => v === (P["level-type"] || "minecraft:normal")) || WORLD_TYPES[0])[1];
      const count = setupAllModItems().filter((m) => !m.dependency && !m.excludedFromCount).length;
      const sections = [
        { id: "type", title: "1. Server type", value: t(loaderLabel), body: card("1. Server type", loaderCards) },
        { id: "version", title: "2. Minecraft version", value: st.minecraft === "latest" ? `${t("Newest release")}${st.newest ? ` (${st.newest})` : ""}` : `Minecraft ${st.minecraft}`, body: versionCard },
        modsCard ? { id: "mods", title: plugins ? "3. Plugins" : "3. Mods", value: `${count} ${t(plugins ? "plugins" : "mods")}`, body: modsCard } : null,
        { id: "world", title: modsCard ? "4. World" : "3. World", value: `${t(world)} · ${P["level-seed"] ? P["level-seed"] : t("Random seed")}`, body: worldCard },
        { id: "settings", title: modsCard ? "5. Settings" : "4. Settings", body: [settingsCard, h("div", { class: "mt" }, advanced), almostDone] },
      ].filter(Boolean);
      const at = sections.findIndex((x) => x.id === st.guideAt);
      fill(main, h("h1", { class: "view-title" }, "Create a new server"), intro.slice(2),
        h("form", { onsubmit: submit },
          guideBar(at + 1, sections.length),
          at < 0 ? guideQuick() : guideLine("Quick start", st.presetName ? t(st.presetName) : t("Custom setup"), "quick"),
          sections.map((x, i) => i < at ? guideLine(x.title, x.value, x.id)
            : i > at ? guideLater(x.title)
            : h("div", { class: "guide-open" }, x.body, guideNav(i > 0 ? sections[i - 1].id : "quick", i < sections.length - 1 ? sections[i + 1].id : null)))));
      st.renderCreate();
      setupScheduleCheck();
      return;
    }

    if (tab === "quick" && presetCards) {
      fill(main, intro,
        h("form", { onsubmit: submit },
          presetCards,
          h("div", { class: "mt" }, card("Finish setup",
            h("div", { class: "grid" }, field("Server name (shown in the server list)", inp("motd", { maxlength: 59 }))),
            h("div", { class: "row mt" },
              h("button", { type: "button", class: "btn small", onclick: () => setTab("custom") }, "Customize version, mods or world →")))),
          almostDone));
      st.renderCreate();
      setupScheduleCheck();
      return;
    }

    fill(main, intro,
      h("form", { onsubmit: submit },
        card("1. Server type", loaderCards),
        h("div", { class: "mt" }, versionCard),
        modsCard ? h("div", { class: "mt" }, modsCard) : null,
        h("div", { class: "mt" }, worldCard),
        h("div", { class: "mt" }, settingsCard),
        h("div", { class: "mt" }, advanced),
        almostDone));
    st.renderCreate();
    setupScheduleCheck();
  };

  let first = {};  // (how the server was when the page opened)
  let before;  // (when the last job before this try ended: an answer that comes in late can still have that one, #690)
  let since;   // (when its progress was drawn: how the server is, asked for after that, tells whether this try is over)
  const settingUp = (s) => !!(s && s.job && s.job.name === "set up server");
  const renderProgress = () => {
    failed = undefined;  // (a new try)
    before = ((status || first).last_job || {}).finished;
    since = performance.now();
    const way = (opts && opts.reach) || (st.filesSent ? st.reach : "");
    const events = h("div", { class: "events" });
    let seq = 0;
    // Setup waits for mods whose authors don't let other apps download them: the panel slides
    // open by itself the first time, and this notice opens it again.
    const manualBox = h("div");
    const stepsBox = h("div", { class: "setup-progress mt-s" });
    let manualKey = null;
    const stopSetup = async () => {
      if (!(await ask("Stop setting up this server? The mods you've downloaded stay, so you can try again.", { ok: "Stop setting up", danger: true }))) return;
      closeModManager();
      await act(() => api("/api/manual/stop", { method: "POST", body: {} }));
    };
    const showManual = (wait) => {
      const key = wait && wait.length ? wait.map((m) => m.filename).join("|") : "";
      if (key === manualKey) return;
      const first = manualKey === null || manualKey === "";
      manualKey = key;
      if (!key) {
        fill(manualBox);
        if (modManagerOpen && modManagerOpen.owner === "manual-downloads") closeModManager();
        return;
      }
      const open = () => openManualDownloads({ items: wait, onStop: stopSetup,
        intro: "Setup is waiting for these mods: their authors don't let other apps download them. Download each file from CurseForge, then drag it onto the box at the bottom. Setup carries on by itself once they're all in." });
      fill(manualBox, h("div", { class: "notice warn mt-s" }, h("div", { class: "row" },
        h("span", { class: "grow" }, tf("Waiting for {n} mod(s) to be downloaded by hand.", { n: wait.length })),
        h("button", { type: "button", class: "btn primary", onclick: open }, "Download them"))));
      if (first) open();
    };
    const panel = h("div", { class: "progress-panel" },
      h("h1", { class: "view-title says" }, "Creating your server…"),
      // (the steps below say what it's doing: the notice only says how long, and that the page can be closed)
      h("div", { class: "notice" }, h("div", { class: "row" }, h("span", { class: "spinner" }),
        h("span", { class: "grow" }, "This usually takes a few minutes.",
          infoTip("You can close this page: Craft Conductor keeps going. Open Craft Conductor again and choose See progress on the server.")))),
      stepsBox,
      manualBox,
      card("What's happening", events),
      // While it installs: what friends outside your home will need (the lower part of the screen), for the
      // way chosen: the router's port forwarding, playit.gg's steps on the Friends page, or nothing (#196).
      // The server's own choice when it has one: this page may have been opened afresh, with the form's
      // default rather than what was chosen (#285).
      way === "forward" ? h("details", { class: "card mt router-help", open: true }, h("summary", {}, h("strong", {}, "While you wait: letting friends outside your home join")),
        routerHelp({ port: (status && status.port) || st.port }))
        : way === "playit" ? h("div", { class: "card mt" }, h("strong", {}, "While you wait: letting friends outside your home join"),
          h("p", { class: "small" }, "You chose playit.gg: once the server is made, its Friends page walks you through it (get playit.gg's program, connect it, add a tunnel). No router settings needed."))
        : null);
    fill(main, panel);
    let startedAt = null;  // only this setup's events, not an earlier attempt's
    every(1500, async () => {
      if (!events.isConnected && seq) return;  // slid away (or shown again in a newer panel)
      showManual(status && status.manual_wait);
      drawSetupSteps(stepsBox, status && status.job && status.job.progress);
      if (startedAt === null) {
        const s = await api("/api/status").catch(() => null);
        if (!s) return;
        startedAt = s.job && s.job.started ? s.job.started - 1 : Date.now() / 1000 - 5;
      }
      const r = await api(`/api/events?since=${seq}`).catch(() => null);
      if (!r) return;
      seq = r.last;
      for (const e of r.events.filter((x) => x.time >= startedAt)) {
        events.prepend(h("div", { class: "ev " + e.level }, h("time", {}, fmtClock(e.time)), h("span", {}, e.message)));
      }
    });
  };

  // Someone invited with Manage mods but not the server's settings: setup's progress and its hand-download
  // box, never the form (#334).
  const formless = !isNew && !can("runtime.configure");
  const waitForOwner = (message) => fill(main, h("h1", { class: "view-title says" }, "This server isn't set up yet"),
    message ? h("div", { class: "notice bad" }, h("strong", {}, "Setup didn't finish: "), failureText(message, server)) : null,
    h("p", { class: "muted" }, "The server's owner chooses how it's set up. When setup waits for mods to be downloaded by hand, they're on this page for you to download."));
  (async () => {
    if (formless) {
      const s = status || await api("/api/status").catch(() => ({}));
      if (main.childElementCount) return;  // (drawn meanwhile: this answer is an older one)
      first = s;
      if (settingUp(s)) { st.submitted = true; renderProgress(); } else { st.submitted = false; waitForOwner(); }
      return;
    }
    opts = await api(isNew ? "/api/hub/setup" : "/api/setup").catch((e) => { toast(e.message, true); return null; });
    if (!opts) return;
    if (!st.prefilled && opts.current) {  // an existing craft-conductor.toml: start from its choices
      st.prefilled = true;
      const c = opts.current;
      if (opts.loaders.some((l) => l.name === c.loader)) st.loader = c.loader;
      st.minecraft = c.minecraft;
      for (const m of c.mods) st.mods.set(m.slug, { name: m.slug, required: m.required, explicit: true, by: new Set(), bad: "", channel: m.channel || null, datapack: !!m.datapack });
      if (c.memory_gb) st.memory_gb = c.memory_gb;
      // A failed setup opened again (#359): its name, its pack, and your own files already in the server
      // (as a retry in the same visit has them: removing one from the form takes it out of the server).
      if (c.motd) st.motd = c.motd;
      const here = (name) => ({ id: `here:${name}`, name });
      st.localMods = (c.local || []).map(here);
      st.clientLocal = (c.client_local || []).map(here);
      if (c.tried) {  // (and all the rest of the form as it was sent: #613)
        for (const k of ["port", "max_players", "difficulty", "gamemode"]) if (c[k]) st[k] = c[k];
        Object.assign(st, { propsSent: c.properties, accept_eula: c.accept_eula, friends: c.friends, aikar: c.aikar_flags,
          followNewest: c.follow_newest ? c.minecraft : null, reach: opts.reach || "home",
          world: c.world && { ...c.world, olderOk: c.world.older_ok } });
        for (const m of c.client_mods) { st.clientMods.set(m.slug, m.slug); st.clientMeta.set(m.slug, { channel: m.channel, unnamed: true }); }
        for (const [k, p] of Object.entries(c.pins)) st.pins.set(k, { ...p, number: "" });
        for (const name of c.manual) st.handGot.set(name, `here:${name}`);
      }
      if (st.localMods.length || st.clientLocal.length || c.tried) {
        st.sent = { ids: new Set([...[...st.localMods, ...st.clientLocal].map((m) => m.id), ...st.handGot.values()]), local: st.localMods.map((m) => m.name),
          client: st.clientLocal.map((m) => m.name), world: st.world ? st.world.world : "" };
        st.filesSent = true;
      }
      if (c.modpack) {
        const { removed: removedKeys, removed_paths: paths, ...rest } = c.modpack;
        const pack = { ...rest, removedKeys: removedKeys || [], removed: new Set(paths || []), again: !!c.tried, version: "", icon: null, minecraft: c.minecraft, loader: c.loader };
        setupChoosePack(pack);
        loadSetupModpack(pack);
      }
    }
    st.newest = opts.versions[0] || "";  // (until the newest for the server type picked is known)
    st.newestFor = null;
    if (st.mods.size || st.clientMods.size) setupRecheckMods(false, false);  // names, dependencies and compatibility (the page isn't scrolled)
    propDefaults = Object.fromEntries(opts.properties_schema.map((p) => [p.key, p.default]));
    if (!st.properties) st.properties = { ...propDefaults, ...st.propsSent };
    if (st.memory_gb === null) st.memory_gb = opts.memory_gb;
    if (isNew && opts.port && !st.portChosen) st.port = opts.port;  // a port no other server here uses (one typed in stays, #195)
    if (st.network_access === null) st.network_access = opts.network_access;
    if (opts.versions_error) toast(opts.versions_error, true);
    const s = status || (server ? await api("/api/status").catch(() => ({})) : {});
    if (main.childElementCount) return;  // (as above)
    first = s;
    if (settingUp(s)) { st.submitted = true; renderProgress(); } else { st.submitted = false; renderForm(); }
  })();

  // It failed: the form again, with why ("": that isn't known, e.g. Craft Conductor was closed meanwhile).
  const ended = (message) => {
    st.submitted = false;
    if (modManagerOpen && modManagerOpen.owner === "manual-downloads") closeModManager(true);
    clearTimers();
    every(2000, refreshStatus);
    if (formless) { waitForOwner(message); return; }
    st.playersOnlyDone = null;
    renderForm(message);
  };

  $("#main").replaceChildren(main);
  return {
    refresh: () => { if (opts && !st.submitted) renderForm(); },
    // (setup was started in another window while this page was open: show its progress; what's chosen here stays in the form)
    onStatus: (s, asked) => {
      if (!(formless || opts)) return;
      if (!st.submitted) { if (!st.creating && settingUp(s)) { st.submitted = true; renderProgress(); } return; }
      // This try is over, and onJobDone didn't say so: its end was known before the progress was drawn, another job ended
      // after it, or Craft Conductor was closed meanwhile. (Setup is one job from the press to the end, waits included.)
      if (s.setup_pending && !settingUp(s) && asked > since) ended(s.last_job && s.last_job.name === "set up server" ? s.last_job.message : "");
    },
    onJobDone: () => {
      const last = status && status.last_job;
      if (!last || last.name !== "set up server") return;
      if (settingUp(status) || (st.submitted && last.finished === before)) return;  // (an earlier try's end, not this one's: #690)
      if (!last.ok) { ended(last.message); return; }
      if (modManagerOpen && modManagerOpen.owner === "manual-downloads") closeModManager(true);
      setupFinished();
    },
  };
};
