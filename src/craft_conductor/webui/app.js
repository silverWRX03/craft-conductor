"use strict";
// The control panel: the router and starting the page (loaded last). One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

// ------------------------------------------------------------------- router
const SERVER_VIEWS = [["dashboard", "Dashboard"], ["friends", "Friends"], ["players", "Players"], ["mods", "Mods"], ["updates", "Updates"],
  ["schedule", "Schedule"], ["backups", "Backups"], ["java", "Java"], ["settings", "Settings"]];
// The sidebar: the pages used every day, then these under Maintenance, folded until opened (kept in this browser), and
// open while one of them is on show.
const MAINTENANCE_VIEWS = ["schedule", "backups", "java", "settings"], MAINTENANCE_KEY = "craft-conductor-nav-maintenance";
function maintenanceOpen() {
  try { return localStorage.getItem(MAINTENANCE_KEY) === "open"; } catch (_) { return false; }  // (private mode: folded)
}
let currentName = null;
// A page that's no use to this server: Mods on a Vanilla server, which can't run mods (#237). It's back once
// the server is switched to a type that runs mods.
function viewUnused(view, sid = server) {
  const me = sid && hubInfo && hubInfo.servers ? hubInfo.servers.find((x) => x.id === sid) : null;
  return view === "mods" && !!me && me.loader === "vanilla";
}

const NAV_ICONS = {"dashboard":"M3 3h18v18H3z M3 9h18 M9 9v12","console":"M3 4h18v16H3z M7 9l3 3-3 3 M13 15h4","players":"M6 20v-2a6 6 0 0 1 12 0v2 M9 4h6v6H9z","mods":"M12 3l9 5v9l-9 5-9-5V8z M3 8l9 5 9-5 M12 13v9","backups":"M4 5h16v15H4z M4 10h16 M4 15h16","settings":"M4 7h16 M4 17h16 M9 4v6 M15 14v6","schedule":"M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18 M12 7v5l3 2","manual":"M12 5C9 3 5 3 3 4v15c3-1 6-1 9 1 M12 5c3-2 7-2 9-1v15c-3-1-6-1-9 1 V5","default":"M4 4h16v16H4z M8 8h8 M8 12h8 M8 16h5","help":"M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M9.5 9.2a2.6 2.6 0 0 1 5 .9c0 1.8-2.5 2.3-2.5 3.9 M12 17.2v.1"};
function navIcon(href) {
  const name = href.split("/").pop().replace("#", "");
  const span = h("span", { class: "cc-nav-icon", "aria-hidden": "true" });
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor"); svg.setAttribute("stroke-width", "1.5");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", NAV_ICONS[name] || NAV_ICONS.default); svg.append(path); span.append(svg);
  return span;
}

function renderNav() {
  const hb = hubInfo || {};
  const a = (href, label, active, extra) => h("a", { href, class: active ? "active" : null, "aria-current": active ? "page" : null, "data-fkey": href }, navIcon(href), h("span", {}, label), extra || null);
  const me = server && hb.servers ? hb.servers.find((x) => x.id === server) : null;
  const pending = me ? me.setup_pending : false;
  const asking = me ? me.join_requests || 0 : 0;  // (only for whoever may answer them: the owner, and moderators)
  const page = ([v, label]) => a(link(v), label, currentName === v,
    v === "updates" ? h("span", { id: "nav-update-dot", class: "dot" + (me && me.update ? "" : " hidden"), role: "img", "aria-label": "An update is ready" })
    : v === "players" && asking ? joinDot(asking) : null);
  const shown = SERVER_VIEWS.filter(([v]) => canView(v) && !viewUnused(v));
  const daily = shown.filter(([v]) => !MAINTENANCE_VIEWS.includes(v)), upkeep = shown.filter(([v]) => MAINTENANCE_VIEWS.includes(v));
  const upkeepOpen = maintenanceOpen() || MAINTENANCE_VIEWS.includes(currentName);
  const maintenance = () => {
    const items = h("div", { id: "nav-maintenance", class: "nav-group-items", hidden: !upkeepOpen }, upkeep.map(page));
    const head = h("button", { type: "button", class: "nav-group", "aria-expanded": String(upkeepOpen), "aria-controls": "nav-maintenance", "data-fkey": "maintenance",
      onclick: () => {
        const open = head.getAttribute("aria-expanded") !== "true";
        head.setAttribute("aria-expanded", String(open));
        items.hidden = !open;
        try { localStorage.setItem(MAINTENANCE_KEY, open ? "open" : "folded"); } catch (_) { /* private mode */ }
      } }, h("span", { class: "nav-chevron", "aria-hidden": "true" }, "›"), h("span", {}, "Maintenance"));
    return [head, items];
  };
  refill($("#nav"), JSON.stringify([server, me && me.name, pending, !!(me && me.update), currentName, !!hb.single, hb.device || null, !!hb.self_update,
    hb.role || null, hb.access || null, me && me.loader, asking]),
    server ? [
      hb.single ? null : a("#servers", "← All servers", false),
      h("div", { class: "nav-server", translate: "no" }, me ? me.name : server),  // (its name, as it is: #553)
      pending ? a(link("setup"), "Setup", currentName === "setup")
        : [daily.map(page), upkeep.length ? maintenance() : null],
    ] : [
      a("#servers", "Servers", currentName === "servers"),
      hb.single || !isOwner() ? null : a("#new", "New server", currentName === "new"),
    ],
    h("div", { class: "nav-sep" }),
    a("#help", "Help", currentName === "help"),
    a("#manual", "User manual", currentName === "manual"),
    !isOwner() ? [h("div", { class: "nav-server small", title: t("Signed in as someone the owner invited") },
        `${hb.device ? "📱" : "👤"} ${hb.user ? hb.user.name : ""}${hb.device ? ` (${hb.device})` : ""}`),
      a("#craft-conductor", "Craft Conductor settings", currentName === "craft-conductor")]
      : a("#craft-conductor", "Craft Conductor settings", currentName === "craft-conductor", updateDot()));
  const inServer = !!server;
  $(".server-id").classList.toggle("hidden", !inServer);
  $(".actions").classList.toggle("hidden", !inServer);
  // (no Start, Stop or Restart without power over it, from the moment its page opens: not only at the hub's next refresh, #514)
  document.body.classList.toggle("viewer", inServer && !can("server.power"));
  $("#page-title").classList.toggle("hidden", inServer);
  setText($("#page-title"), t({ servers: "Your servers", new: "New server", "craft-conductor": "Craft Conductor settings", help: "Help", manual: "User manual" }[currentName] || ""));
  // Your servers has no title of its own in the page; elsewhere the page's own <h1> is the main heading, so a
  // screen reader doesn't hear the title twice (the top bar looks the same either way).
  if (currentName === "servers") $("#page-title").removeAttribute("role");
  else $("#page-title").setAttribute("role", "none");
  // The browser tab (and what a screen reader says on arriving): the page, the server, Craft Conductor.
  const viewName = (SERVER_VIEWS.find(([v]) => v === currentName) || [])[1] || (currentName === "setup" ? "Setup" : "");
  const title = [inServer ? t(viewName) : $("#page-title").textContent, inServer ? (me ? me.name : server) : "", "Craft Conductor"].filter(Boolean).join(" · ");
  if (document.title !== title) document.title = title;
  if (!inServer) $("#job").classList.add("hidden");
}

function route() {
  closeHelp(true);
  closeAppNavigation();
  closeModManager(true);
  closeBrowser(true);
  shownHash = location.hash;
  const hash = (location.hash || "#servers").slice(1);
  document.body.classList.remove("browse-mode");
  if (hash.startsWith("browse")) {  // the mod browser window: no navigation around it
    clearTimers();
    currentName = "browse";
    current = views.browse(new URLSearchParams(hash.split("?")[1] || ""));
    return;
  }
  const m = hash.match(/^s\/([a-z0-9][a-z0-9-]*)(?:\/(\w+))?$/);
  const before = server;
  let view;
  if (m) {
    server = m[1];
    view = m[2] === "setup" || SERVER_VIEWS.some(([v]) => v === m[2]) ? m[2] : "dashboard";
    consoleWanted = m[2] === "console";
    if (!canView(view) || viewUnused(view)) view = "dashboard";
  } else {
    server = null;
    view = ["servers", "new", "craft-conductor", "help", "manual"].includes(hash) ? hash : "servers";
    if (view === "new" && !isOwner()) view = "servers";
  }
  if (server !== before) { status = null; lastJobSeen = null; }
  currentName = view;
  clearTimers();
  document.body.classList.remove("setup-mode");
  renderNav();
  every(2000, refreshStatus);
  current = views[view === "new" ? "setup" : view]();
  helpDrawerFollow();
  if (routed && !topDialog() && !(helpDrawer && helpDrawer.el.contains(document.activeElement))) $("#main").focus({ preventScroll: true });  // (not on the first page: the browser starts at the top)
  routed = true;
}
let routed = false;
// The page on show (the address bar can be ahead of it while unsaved changes are settled).
let shownHash = location.hash;
window.addEventListener("hashchange", async () => {
  // (a pairing link opened in a tab that's on the sign-in page: only the address changes, no new page, #356)
  if ($("#app").classList.contains("hidden")) { if (!$("#pairing")) openLinkPage(); return; }
  if (unsavedGuard()) {  // Back, Forward or a typed address: stay on the page until it's settled
    const target = location.hash;
    history.replaceState(null, "", shownHash || "#servers");
    if (!(await mayLeaveFor(target))) return;
    history.replaceState(null, "", target);
  }
  route();
});

// Responsive application navigation. Existing routes and permissions stay in renderNav().
const appNavigation = window.matchMedia("(max-width: 1023px)");
const menuTrigger = $("#cc-app-menu"), appSidebar = $(".sidebar"), menuOverlay = $("#cc-app-overlay");
function closeAppNavigation(returnFocus = false) {
  appSidebar.classList.remove("open"); menuOverlay.classList.remove("open");
  menuTrigger.setAttribute("aria-expanded", "false");
  $(".content").inert = false;
  appSidebar.inert = appNavigation.matches;
  if (returnFocus) menuTrigger.focus();
}
function syncAppNavigation() {
  closeAppNavigation();
}
menuTrigger.addEventListener("click", () => {
  if (appSidebar.classList.contains("open")) { closeAppNavigation(true); return; }
  appSidebar.inert = false; $(".content").inert = true;
  appSidebar.classList.add("open"); menuOverlay.classList.add("open");
  menuTrigger.setAttribute("aria-expanded", "true");
  const first = appSidebar.querySelector("a"); if (first) first.focus();
});
menuOverlay.addEventListener("click", () => closeAppNavigation(true));
$("#nav").addEventListener("click", (e) => { if (e.target.closest("a")) closeAppNavigation(); });
document.addEventListener("keydown", (e) => {
  if (!appSidebar.classList.contains("open")) return;
  if (e.key === "Escape") { e.preventDefault(); closeAppNavigation(true); }
  if (e.key === "Tab") {
    const items = [menuTrigger, ...focusables(appSidebar)];
    const index = items.indexOf(document.activeElement);
    if (e.shiftKey && index <= 0) { e.preventDefault(); items[items.length - 1].focus(); }
    else if (!e.shiftKey && index === items.length - 1) { e.preventDefault(); items[0].focus(); }
  }
});
appNavigation.addEventListener("change", syncAppNavigation);
syncAppNavigation();

// A pairing or invite link's code, from the address: "#pair=ABCD-…" (also as "#/pair=…", or with its "="
// written %3D, as some apps pass links on). null when the address has none.
function linkCode(kind) {
  let hash = location.hash;
  try { hash = decodeURIComponent(hash); } catch (_) { /* as it is */ }
  const m = new RegExp(`^#/?${kind}=([A-Za-z0-9_-]{1,200})$`).exec(hash.trim());
  return m ? m[1] : null;
}
// Opened from a pairing or invite link: that page, whoever is signed in (or not). True when it did (#356).
function openLinkPage() {
  const pair = linkCode("pair"), invite = linkCode("invite");
  if (pair !== null) { showPairing(pair); return true; }
  if (invite !== null) { showInvite(invite); return true; }
  return false;
}
// The page's first question, whose answer opens it. It can get lost (a gap in the Wi-Fi, a phone that just woke up) or never get
// an answer: it's asked again until there's one, two at once at most, and after a while the page says so (#678). True: hubInfo
// has the answer. False: it's not for this start() any more (signed out, a link's page was opened, or a later start() took over).
let starts = 0, stopAsking = () => {};
async function firstAnswer(turn) {
  const asked = [], stop = () => asked.forEach((x) => x.abort());
  stopAsking = stop;
  let waiting = null, why = "Craft Conductor didn't answer. Check this device's connection, then try again.";
  const mine = () => turn === starts && linkCode("pair") === null && linkCode("invite") === null && (!$("#pairing") || $("#pairing") === waiting);
  const late = setTimeout(() => {
    if (!mine()) return;
    pairingScreen(h("p", { role: "status" }, why), h("div", {}, h("span", { class: "pill" }, "reconnecting")));
    waiting = $("#pairing");
    window.addEventListener("hashchange", openLinkPage);  // (the page's own only does it without a card)
  }, ANSWER_WAIT);
  const ask = async (cache) => {
    if (!mine()) return null;
    const one = new AbortController();
    asked.push(one);
    try { return await api("/api/hub", { cache, stop: one }); }
    catch (e) {
      if (e instanceof Unauthorized) return null;
      why = e.message;
      throw e;
    }
  };
  try {
    const hb = await askAgain(ask, { tries: Infinity, pause: 3000 });
    if (!hb || !mine()) return false;
    hubInfo = hb;
    return true;
  } finally {
    clearTimeout(late);
    stop();
    if (waiting) { waiting.remove(); window.removeEventListener("hashchange", openLinkPage); }
  }
}
async function start() {
  const turn = ++starts;
  stopAsking();  // (an earlier start()'s question: maybe asked before signing in)
  await loadLanguage("/");  // (i18n.js: the chosen language's words, before anything is drawn)
  setupBell();
  setupHelpButton();
  if (openLinkPage()) return;
  if ($("#pairing")) $("#pairing").remove();
  if (!(await firstAnswer(turn))) return;
  bellSignedIn(hubInfo);  // (whose bell, before the first page's messages)
  styleSignedIn(hubInfo);  // (and their own Classic or Modern, before the page shows)
  $("#login").classList.add("hidden");
  $("#app").classList.remove("hidden");
  registerWorker();
  route();
  resumeSetupFollowup();
  pushSync(true);
  phoneBanner();
}
start();
