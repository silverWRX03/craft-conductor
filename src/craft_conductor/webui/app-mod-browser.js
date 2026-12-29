"use strict";
// The control panel: the mod browser, the help drawer. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

// ------------------------------------------------------------------ mod browser
// Opened from setup, the Mods page and Friends: the page slides left into a narrow rail
// (click it or press Escape to go back) and the browser takes the screen, with search,
// filters and sort at the top left, results with checkboxes below, "Add selected" at the
// bottom, and the mod's page on the right.
let browserOpen = null;
function openBrowser(params) {
  const refresh = () => { if (current && current.refresh) current.refresh(); };
  const b = browserPanel(new URLSearchParams(params), {
    close: () => closeBrowser(),
    addMods: (mods) => {
      setupAddFromBrowser(mods);
      toast(tf("{n} mod(s) added", { n: mods.length }));
      closeBrowser();
      refresh();
    },
    pickPack: (pack, info = null) => {
      setupChoosePack(pack);
      Object.assign(setupState, { loader: pack.loader, minecraft: pack.minecraft });
      loadSetupModpack(pack, info);
      toast(t("Modpack loaded: {name}").replace("{name}", () => pack.name));
      closeBrowser();
      if (currentName === "new" || currentName === "setup") refresh(); else location.hash = "#new";
    },
    changed: (stay = false) => { if (!stay) closeBrowser(); refresh(); },
  });
  openSidePane(b.el, "Mod browser", b.stop);
  b.start();
}
// The page slides left into a narrow rail (click it or press Escape to go back) and ``el``
// takes the screen: the mod browser, and the Updates tab's "Show why".
// The "‹ Back to …" bar on the left of the mod picker, the map preview and Manage Mods (their only way back, with Escape).
function backRail(onclick) {
  const back = t({ setup: "setup", new: "setup", mods: "Mods", friends: "Friends", updates: "Updates" }[currentName] || "the page");
  return h("button", { type: "button", class: "browse-rail", title: tf("Back to {back} (Esc)", { back }), "aria-label": tf("Back to {back}", { back }), onclick },
    h("span", { class: "rail-arrow" }, "‹"), h("span", { class: "rail-label" }, tf("Back to {back}", { back })));
}
function openSidePane(el, label, onClose = null) {
  closeBrowser(true);
  const stage = $("#stage");
  const rail = backRail(() => closeBrowser());
  const panel = h("section", { class: "inpage-browser", "aria-label": label }, el);
  const focus = document.activeElement;
  $("#main").inert = true;
  stage.append(rail, panel);
  stage.classList.add("browsing");
  browserOpen = { rail, panel, focus, onClose };
  rail.focus({ preventScroll: true });
}
function closeBrowser(instant = false) {
  if (!browserOpen) return;
  const { rail, panel, focus, onClose } = browserOpen;
  browserOpen = null;
  if (onClose) onClose();  // (e.g. the mod browser stops watching its list)
  const stage = $("#stage");
  stage.classList.remove("browsing");
  $("#main").inert = false;
  if (!instant && focus && focus.isConnected) focus.focus({ preventScroll: true });
  if (instant || lessMotion()) { rail.remove(); panel.remove(); return; }
  panel.classList.add("leaving");
  rail.remove();
  setTimeout(() => panel.remove(), 260);
}
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && modManagerOpen && !document.querySelector(".modal")) closeModManager();
  else if (e.key === "Escape" && helpOpen && !document.querySelector(".modal")) closeHelp();
  else if (e.key === "Escape" && browserOpen && !document.querySelector(".modal")) closeBrowser();
  else if (e.key === "Escape" && helpDrawer && !helpDrawer.collapsed && !document.querySelector(".modal") && !e.defaultPrevented) {
    if (!helpDrawer.menu.hidden) closeHelpMenu(true); else closeHelpDrawer();
  }
});

function lessMotion() {
  const choice = document.documentElement.dataset.motion;
  return choice === "less" || (choice !== "normal" && matchMedia("(prefers-reduced-motion: reduce)").matches);
}

// Help overlays the navigation and content without routing away or rebuilding forms.
let helpOpen = null;
function closeHelp(instant = false) {
  if (!helpOpen) return;
  const { el, focus, inert } = helpOpen;
  helpOpen = null;
  for (const [node, before] of inert) node.inert = before;
  if (!instant && focus && focus.isConnected) focus.focus({ preventScroll: true });
  if (instant || lessMotion()) el.remove();
  else { el.classList.add("leaving"); setTimeout(() => el.remove(), 260); }
}
function openHelp(name = "help") {
  const previousFocus = helpOpen ? helpOpen.focus : document.activeElement;
  closeHelp(true);
  const content = h("div", { class: "help-content", tabindex: "-1" });
  const contents = h("aside", { class: "help-contents" },
    h("button", { class: "btn", type: "button", onclick: () => closeHelp() }, "← Close Help"),
    h("div", { class: "row mt" },
      h("button", { class: "btn small", onclick: () => openHelp("help") }, "Help"),
      h("button", { class: "btn small", onclick: () => openHelp("manual") }, "User manual")));
  const el = h("section", { class: "help-overlay", role: "dialog", "aria-modal": "true", "aria-label": name === "manual" ? "User manual" : "Help" }, contents, content);
  const inert = [...$("#app").children].map((node) => [node, node.inert]);
  for (const [node] of inert) node.inert = true;
  $("#app").append(el);
  helpOpen = { el, focus: previousFocus, inert };
  views[name](content);
  const toc = content.querySelector(".help-toc");
  if (toc) contents.append(toc);
  contents.querySelector("button").focus({ preventScroll: true });
  el.addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    const nodes = focusables(el);
    const first = nodes[0], last = nodes[nodes.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  });
}
document.addEventListener("click", (e) => {
  const a = e.target.closest("a[href]");
  if (e.defaultPrevented || !a || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  const hash = a.getAttribute("href");
  if (hash === "#help" || hash === "#manual") { e.preventDefault(); openHelp(hash.slice(1)); }
});

// ------------------------------------------------------------- help drawer (roadmap 33)
// Help beside the page: the user manual's section for the page on show (manual.md's "## " headings),
// with the page still there and usable. Help in the top bar or F1 opens and closes it; › folds it to a
// strip at the edge; Contents shows any other section. On a wide screen it sits beside the page, on a
// laptop over its edge, on a phone it's a full sheet. It follows the page you go to.
const HELP_PAGE_SECTIONS = { dashboard: "Dashboard", friends: "Friends: playing with friends", players: "Players", mods: "Mods",
  updates: "Updates", schedule: "Schedule", backups: "Backups", java: "Java", settings: "Settings", setup: "Creating a server",
  servers: "Your servers", new: "Creating a server", "craft-conductor": "Craft Conductor settings" };
// Contents in groups (a section not named here goes in the last one).
const MANUAL_GROUPS = [
  ["Start here", ["What Craft Conductor can and can't do", "Getting started", "Creating a server", "Your servers", "Messages"]],
  ["Server pages", ["Dashboard", "Console", "Players", "Mods", "Updates", "Schedule", "Backups", "Java", "Settings"]],
  ["Friends and phones", ["Friends: playing with friends", "For friends: joining a server", "Remote access and phones", "People and what they may do"]],
  ["Craft Conductor and troubleshooting", []]];
let manualLoad = null;  // the manual's "## " sections, [[title, text]…], loaded once
function manualSections() {
  if (!manualLoad) {
    manualLoad = fetch("/manual.md", { credentials: "same-origin" }).then((r) => r.ok ? r.text() : Promise.reject(new Error(r.statusText)))
      .then((md) => { const parts = md.replace(/\r\n?/g, "\n").split(/^## (.+)$/m); const out = [];
        for (let i = 1; i < parts.length; i += 2) out.push([parts[i].trim(), parts[i + 1]]);
        return out; });
    manualLoad.catch(() => { manualLoad = null; });  // (tried again next time)
  }
  return manualLoad;
}
const helpPageSection = () => HELP_PAGE_SECTIONS[currentName] || "Getting started";
const helpSheet = window.matchMedia("(max-width: 767px)");
let helpDrawer = null;  // {el, rail, title, body, menu, menuBtn, section, collapsed, focus, inert}
function helpButton() { return $("#help-btn"); }
function setHelpLayout() {
  const d = helpDrawer, app = $("#app");
  app.classList.toggle("help-open", !!d && !d.collapsed);
  app.classList.toggle("help-folded", !!d && d.collapsed);
  const btn = helpButton();
  if (btn) btn.setAttribute("aria-expanded", String(!!d && !d.collapsed));
  // A phone's full sheet is a dialog: the page under it is out of reach until it closes.
  const modal = !!d && !d.collapsed && helpSheet.matches;
  if (d) {
    d.el.setAttribute("role", modal ? "dialog" : "complementary");
    if (modal) d.el.setAttribute("aria-modal", "true"); else d.el.removeAttribute("aria-modal");
  }
  if (modal && !(d && d.inert)) {
    d.inert = [...app.children].filter((n) => n !== d.el).map((n) => [n, n.inert]);
    for (const [n] of d.inert) n.inert = true;
  } else if (!modal) {
    const was = d ? d.inert : helpDrawerInert;
    if (was) for (const [n, before] of was) n.inert = before;
    if (d) d.inert = null;
    helpDrawerInert = null;
  }
}
let helpDrawerInert = null;  // (restored after the drawer is gone)
helpSheet.addEventListener("change", setHelpLayout);
async function showHelpSection(title, { focus = false } = {}) {
  const d = helpDrawer;
  if (!d) return;
  d.section = title;
  setText(d.title, t(title));
  d.rail.querySelector(".help-rail-label").textContent = `${t("Help")} · ${t(title)}`;
  fill(d.body, h("p", { class: "empty" }, "Loading the manual…"));
  if (focus) d.title.focus({ preventScroll: true });
  let sections;
  try { sections = await manualSections(); } catch (e) {
    if (helpDrawer === d && d.section === title) fill(d.body, h("div", { class: "notice bad" }, tf("Couldn't load the manual ({message}).", { message: t(e.message) })));
    return;
  }
  if (helpDrawer !== d || d.section !== title) return;  // (another section was asked for meanwhile)
  const found = sections.find(([s]) => s === title) || sections.find(([s]) => s === "Getting started") || sections[0];
  const rich = richText(found ? found[1] : "", "markdown");
  // The pictures (smaller here: a rough look at the screen): the section's after its first paragraph,
  // a sub-section's under its heading.
  const first = rich.querySelector(":scope > p, :scope > ul, :scope > ol");
  const own = MANUAL_PICTURES[found ? found[0] : ""];
  if (own) (first || rich.firstChild || rich).after(...own.map(([name, caption]) => screenshot(name, caption)));
  for (const sub of rich.querySelectorAll("h3")) {
    const pics = MANUAL_PICTURES[sub.textContent.trim()];
    if (pics) sub.after(...pics.map(([name, caption]) => screenshot(name, caption)));
  }
  fill(d.body, rich);
  d.body.scrollTop = 0;
}
function helpContentsMenu() {
  const d = helpDrawer;
  return manualSections().then((sections) => {
    const titles = sections.map(([s]) => s), placed = new Set(MANUAL_GROUPS.flatMap(([, list]) => list));
    const groups = MANUAL_GROUPS.map(([name, list], i) => [name, i === MANUAL_GROUPS.length - 1
      ? titles.filter((s) => !placed.has(s)) : list.filter((s) => titles.includes(s))]);
    const here = helpPageSection();
    fill(d.menu, groups.filter(([, list]) => list.length).map(([name, list]) => h("div", { class: "help-menu-group", role: "group", "aria-label": name },
      h("div", { class: "help-menu-head", "aria-hidden": "true" }, name),
      list.map((s) => h("button", { type: "button", class: "help-menu-item" + (s === d.section ? " current" : ""), "aria-current": s === d.section ? "true" : null,
        onclick: () => { closeHelpMenu(); showHelpSection(s, { focus: true }); } },
        h("span", {}, s), s === here ? h("span", { class: "help-menu-here" }, "This page") : null)))));
  });
}
function closeHelpMenu(refocus = false) {
  const d = helpDrawer;
  if (!d || d.menu.hidden) return;
  d.menu.hidden = true;
  d.menuBtn.setAttribute("aria-expanded", "false");
  if (refocus) d.menuBtn.focus();
}
function toggleHelpMenu() {
  const d = helpDrawer;
  if (!d.menu.hidden) { closeHelpMenu(); return; }
  d.menu.hidden = false;
  d.menuBtn.setAttribute("aria-expanded", "true");
  fill(d.menu, h("p", { class: "empty" }, "Loading…"));
  helpContentsMenu().then(() => {
    const at = d.menu.querySelector(".help-menu-item.current") || d.menu.querySelector(".help-menu-item");
    if (at && !d.menu.hidden) { at.focus(); at.scrollIntoView({ block: "nearest" }); }
  }).catch((e) => fill(d.menu, h("div", { class: "notice bad" }, tf("Couldn't load the manual ({message}).", { message: t(e.message) }))));
}
function openHelpDrawer(section = helpPageSection()) {
  if (helpDrawer) {  // (already there: unfold it, on this section)
    const d = helpDrawer;
    if (d.collapsed) { d.collapsed = false; d.el.hidden = false; d.rail.hidden = true; }
    setHelpLayout();
    if (d.section !== section) showHelpSection(section, { focus: true }); else d.title.focus({ preventScroll: true });
    return;
  }
  const focus = document.activeElement;
  const title = h("h2", { id: "help-drawer-title", class: "help-drawer-title", tabindex: "-1" });
  const body = h("div", { class: "help-drawer-body manual" });
  const menu = h("div", { id: "help-drawer-menu", class: "help-menu", hidden: true });
  const menuBtn = h("button", { type: "button", class: "btn small help-contents-btn", "aria-expanded": "false", "aria-controls": "help-drawer-menu", onclick: toggleHelpMenu },
    ccSvg("list"), h("span", {}, "Contents"), h("span", { class: "help-caret", "aria-hidden": "true" }, "▾"));
  const full = h("a", { href: "#manual", class: "help-full", onclick: (e) => { e.preventDefault(); e.stopPropagation(); manualJump = helpDrawer && helpDrawer.section; openHelp("manual"); } },
    "Open the full manual");
  const el = h("aside", { id: "help-drawer", class: "help-drawer", "aria-labelledby": "help-drawer-title" },
    h("div", { class: "help-drawer-head" },
      h("div", { class: "help-drawer-name" }, h("div", { class: "help-kicker" }, "Manual"), title),
      h("button", { type: "button", class: "btn ghost small icon help-fold", title: "Fold help to the side", onclick: () => foldHelpDrawer() }, h("span", { "aria-hidden": "true" }, "›")),
      h("button", { type: "button", class: "btn ghost small help-close", title: "Close help", "aria-label": "Close help", onclick: () => closeHelpDrawer() },
        h("span", { "aria-hidden": "true" }, "✕"), h("span", { class: "help-close-word" }, "Close"))),
    h("div", { class: "help-drawer-tools" }, menuBtn, full),
    menu, body);
  const rail = h("div", { class: "help-rail", hidden: true },
    h("button", { type: "button", class: "btn ghost small", title: "Open help again", onclick: () => openHelpDrawer(helpDrawer ? helpDrawer.section : section) },
      h("span", { "aria-hidden": "true" }, "‹")),
    h("span", { class: "help-rail-label", "aria-hidden": "true" }));
  el.addEventListener("keydown", (e) => {
    if (e.key === "Tab" && el.getAttribute("aria-modal") === "true") {  // (the phone's sheet keeps focus in it)
      const nodes = focusables(el), first = nodes[0], last = nodes[nodes.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  });
  if (!lessMotion()) el.classList.add("entering");
  el.addEventListener("animationend", () => el.classList.remove("entering"));
  $("#app").append(el, rail);
  helpDrawer = { el, rail, title, body, menu, menuBtn, section: null, collapsed: false, focus, inert: null };
  setHelpLayout();
  showHelpSection(section, { focus: true });
}
function closeHelpDrawer({ refocus = true } = {}) {
  const d = helpDrawer;
  if (!d) return;
  helpDrawer = null;
  helpDrawerInert = d.inert;
  setHelpLayout();
  d.el.remove(); d.rail.remove();
  if (!refocus) return;
  const back = d.focus && d.focus.isConnected && !d.el.contains(d.focus) && d.focus !== document.body ? d.focus : helpButton();
  if (back) back.focus({ preventScroll: true });
}
function foldHelpDrawer() {
  const d = helpDrawer;
  if (!d) return;
  closeHelpMenu();
  d.collapsed = true;
  d.el.hidden = true;
  d.rail.hidden = false;
  setHelpLayout();
  d.rail.querySelector("button").focus({ preventScroll: true });
}
// Help, or F1: open at this page's section; again (on it, unfolded) closes it.
function toggleHelpDrawer() {
  const d = helpDrawer, section = helpPageSection();
  if (d && !d.collapsed && d.section === section) closeHelpDrawer();
  else openHelpDrawer(section);
}
// Another page: the drawer (open or folded) shows its section.
function helpDrawerFollow() {
  const d = helpDrawer;
  if (d && d.section !== helpPageSection()) { closeHelpMenu(); showHelpSection(helpPageSection()); }
}
document.addEventListener("keydown", (e) => {
  if (e.key !== "F1" || e.ctrlKey || e.metaKey || e.altKey) return;
  if ($("#app").classList.contains("hidden") || document.body.classList.contains("browse-mode") || helpOpen || topDialog()) return;
  e.preventDefault();  // (not the browser's own help)
  toggleHelpDrawer();
});
let manualJump = null;  // "Open the full manual": the section to scroll to once it's shown

views.browse = (params) => {  // a direct #browse link: the browser on its own
  document.body.classList.add("browse-mode");
  const b = browserPanel(params, null);
  fill($("#main"), b.el);
  b.start();
  onLeave(b.stop);
  return {};
};
