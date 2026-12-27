"use strict";
// The control panel: helpers, day and night, Classic and Modern, accessibility. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

// ------------------------------------------------------------------ helpers
const $ = (sel) => document.querySelector(sel);

// Build DOM nodes. Text is always inserted as text, never HTML: mod names,
// descriptions, player names and console output all come from outside.
// A link or picture address is a web address, one on this page, or (pictures) a data: image;
// never javascript: or the like, whatever a mod site's details say.
function safeUrl(u, image = false) {
  return /^(https?:|mailto:|[/#?.])/i.test(u.trim()) || (image && /^data:image\//i.test(u.trim()));
}

// Paper and Purpur run server plugins (in plugins/) rather than mods (loaders.PLUGIN_SERVERS).
const runsPlugins = (loader) => loader === "paper" || loader === "purpur";

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  // (translate: "no": a name, shown as it is: a server called "A Minecraft server" isn't translated, #509)
  const keep = !!attrs && attrs.translate === "no";
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if ((k === "href" || k === "src") && !safeUrl(String(v), tag === "img")) continue;  // (links from mod sites: web addresses only)
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") {
      el.className = v;
      if (el.classList.contains("btn")) {
        el.classList.add("cc-btn", el.classList.contains("primary") ? "cc-btn-primary" : el.classList.contains("danger") ? "cc-btn-danger" : "cc-btn-secondary");
      }
      if (el.classList.contains("card")) el.classList.add("cc-panel");
    }
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = !!v;
    else el.setAttribute(k, v === true ? "" : !keep && (k === "placeholder" || k === "title" || k === "aria-label") ? t(String(v)) : v);
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(typeof c === "string" && !keep ? t(c) : String(c)));  // (i18n.js)
  }
  // A button showing only a symbol ("✕", "📂") is named by its tooltip for screen readers.
  if (tag === "button" && el.title && !el.hasAttribute("aria-label") && !/\p{L}/u.test(el.textContent)) el.setAttribute("aria-label", el.title);
  return el;
}

class Unauthorized extends Error {}

// What a server is busy with, in words: the server sends its jobs' own names ("start", "install Java 21"), which the
// page showed as they are, in English in every language ("Iniciando · start…", #537). Every name a job is given is here.
const JOB_NAMES = {
  "start": "Starting", "stop": "Stopping", "restart": "Restarting", "backup": "Backing up", "update": "Updating",
  "update check": "Checking for updates", "pack update": "Updating the modpack", "export": "Exporting",
  "set up server": "Setting up the server", "roll back": "Rolling back", "replace world": "Replacing the world",
  "put back an area": "Putting back an area", "download backup": "Downloading a backup", "check backup": "Checking a backup",
  "beta test copy": "Making a test copy", "install beta": "Installing the beta", "update the shared Java": "Updating the shared Java",
  "craft-conductor update check": "Checking for Craft Conductor updates", "moving its files": "Moving its files", "being copied in": "Being copied in",
  "scheduled backup": "Scheduled backup", "scheduled restart": "Scheduled restart", "scheduled start": "Scheduled start",
  "scheduled stop": "Scheduled stop", "restart after crash": "Restarting after a crash", "another task": "Something else",
};
function jobName(name) {
  const s = String(name || "");
  if (Object.hasOwn(JOB_NAMES, s)) return t(JOB_NAMES[s]);
  let m;
  if ((m = /^install Java (\d+)$/.exec(s))) return tf("Installing Java {major}", { major: m[1] });
  if ((m = /^update Craft Conductor to (\S+)$/.exec(s))) return tf("Updating Craft Conductor to {version}", { version: m[1] });
  return s;
}
// The server's "busy: <job> is running" (409), in words (#537).
function busyText(error) {
  const m = /^busy: (.+) is running$/.exec(error || "");
  return m ? tf("Wait for this first: {job}…", { job: jobName(m[1]) }) : null;
}

// ------------------------------------------------------------------ day / night
// Remembered per browser; the first time, it follows the computer's own light/dark setting.
const THEME_KEY = "craft-conductor-theme";
function currentTheme() {
  try { const t = localStorage.getItem(THEME_KEY); if (t === "day" || t === "night") return t; } catch (_) { /* private mode */ }
  return window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches ? "day" : "night";
}
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  themeBar();
  for (const b of document.querySelectorAll("[data-theme-toggle]")) {
    if (b.getAttribute("role") === "switch") b.setAttribute("aria-checked", String(theme === "night"));
    else b.setAttribute("aria-pressed", String(theme === "day"));
    b.title = t(theme === "day" ? "Switch to night" : "Switch to day");
  }
}
applyTheme(currentTheme());
// Until day or night is picked with the button, follow the computer's (or phone's) own setting,
// also when it changes while Craft Conductor is open (a phone switching to dark at sunset).
if (window.matchMedia) window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => applyTheme(currentTheme()));
document.addEventListener("click", (e) => {
  const b = e.target.closest && e.target.closest("[data-theme-toggle]");
  if (!b) return;
  const next = document.documentElement.dataset.theme === "day" ? "night" : "day";
  try { localStorage.setItem(THEME_KEY, next); } catch (_) { /* private mode */ }
  document.documentElement.classList.add("theme-switching");
  applyTheme(next);
  setTimeout(() => document.documentElement.classList.remove("theme-switching"), 700);
});

// The phone's status bar and the app's title bar: the page's own background.
function themeBar() {
  const bar = document.querySelector('meta[name="theme-color"]');
  const modern = document.documentElement.dataset.style !== "classic";
  if (bar) bar.setAttribute("content", document.documentElement.dataset.theme === "day"
    ? (modern ? "#EDF2F5" : "#F4F4F4") : (modern ? "#0B0E11" : "#0A0A0A"));
}

// ------------------------------------------------------------------ Classic / Modern
// How the page looks, apart from day or night: each person's own choice, kept in this browser by who they are
// ("owner" or "user:<id>", access.Subject.key, as the bell's), Modern until they pick one. Before anyone has signed
// in it's the one last used here (STYLE_KEY: appearance.js puts it on before the page is drawn). Switching only
// changes data-style on the page: nothing is drawn again, so what's typed, the console and the page stay.
const STYLE_KEY = "craft-conductor-style", STYLES = ["classic", "modern"];
let styleWho = null;
const personKey = (hb) => hb.role === "user" ? (hb.user && hb.user.id ? `user:${hb.user.id}` : null) : "owner";
function savedStyle(key) {
  try { const v = localStorage.getItem(key); return STYLES.includes(v) ? v : null; } catch (_) { return null; }  // (private mode)
}
function applyStyle(style) {
  document.documentElement.dataset.style = style;
  for (const r of document.querySelectorAll("input[data-style-choice]")) r.checked = r.value === style;
  themeBar();
}
applyStyle(savedStyle(STYLE_KEY) || "modern");
// With each look at /api/hub: a different person (another account signed in, here or in another tab) gets theirs.
function styleSignedIn(hb) {
  const who = personKey(hb);
  if (!who || who === styleWho) return;
  styleWho = who;
  const style = savedStyle(`${STYLE_KEY}:${who}`) || "modern";
  try { localStorage.setItem(STYLE_KEY, style); } catch (_) { /* private mode */ }
  applyStyle(style);
}
function styleSignedOut() { styleWho = null; }
document.addEventListener("change", (e) => {
  const r = e.target.closest && e.target.closest("input[data-style-choice]");
  if (!r || !r.checked || !STYLES.includes(r.value)) return;
  try {
    if (styleWho) localStorage.setItem(`${STYLE_KEY}:${styleWho}`, r.value);
    localStorage.setItem(STYLE_KEY, r.value);
  } catch (_) { /* private mode: kept for this page */ }
  applyStyle(r.value);
});
// (chosen in another tab by the same person)
window.addEventListener("storage", (e) => { if (styleWho && e.key === `${STYLE_KEY}:${styleWho}`) applyStyle(savedStyle(e.key) || "modern"); });

// ------------------------------------------------------------------ accessibility
// Contrast and motion (Craft Conductor settings → Appearance → Display), kept per browser; Automatic follows the
// computer's own settings (see style.css).
const CONTRAST_KEY = "craft-conductor-contrast", MOTION_KEY = "craft-conductor-motion";
const DISPLAY = [[CONTRAST_KEY, "contrast", "high", "(prefers-contrast: more)"], [MOTION_KEY, "motion", "less", "(prefers-reduced-motion: reduce)"]];
function applyDisplay() {
  for (const [key, attr, on, query] of DISPLAY) {
    let v = "";
    try { v = localStorage.getItem(key) || ""; } catch (_) { /* private mode */ }
    if (v === on || (!v && window.matchMedia && window.matchMedia(query).matches)) document.documentElement.dataset[attr] = on;
    else if (v === "normal") document.documentElement.dataset[attr] = "normal";
    else delete document.documentElement.dataset[attr];
  }
}
applyDisplay();
if (window.matchMedia) for (const [, , , query] of DISPLAY) window.matchMedia(query).addEventListener("change", applyDisplay);

// Keyboard and screen readers: a window that opens (a dialog) takes the focus, keeps Tab inside
// it, closes with Escape (its Close or Cancel button), and gives the focus back when it closes.
const FOCUSABLE = "a[href], button:not([disabled]), input:not([disabled]):not([type=hidden]), select:not([disabled]), " +
  "textarea:not([disabled]), summary, [tabindex]:not([tabindex='-1'])";
const topDialog = () => { const all = document.querySelectorAll("body > .modal-backdrop"); return all.length ? all[all.length - 1] : null; };
const focusables = (root) => [...root.querySelectorAll(FOCUSABLE)].filter((el) => el.getClientRects().length);
let focusBeforeDialog = null;
document.addEventListener("focusin", (e) => { if (!e.target.closest(".modal-backdrop")) focusBeforeDialog = e.target; });
new MutationObserver((changes) => {
  let opened = null, closed = false;
  for (const c of changes) {
    for (const n of c.addedNodes) if (n.classList && n.classList.contains("modal-backdrop")) opened = n;
    for (const n of c.removedNodes) if (n.classList && n.classList.contains("modal-backdrop")) closed = true;
  }
  const top = topDialog();
  if (opened && opened === top && !opened.contains(document.activeElement)) {
    const first = opened.querySelector("[autofocus]") || focusables(opened)[0];
    if (first) first.focus();
  } else if (closed && !top && focusBeforeDialog && focusBeforeDialog.isConnected) focusBeforeDialog.focus();
  else if (closed && top && !top.contains(document.activeElement)) { const f = focusables(top)[0]; if (f) f.focus(); }
}).observe(document.body, { childList: true });
document.addEventListener("keydown", (e) => {
  const dialog = topDialog();
  // (the code editor's Tab and Escape are its own, except the Tab that leaves it after Escape: the window keeps that one, #149)
  if (!dialog || (e.target.dataset && e.target.dataset.keys === "own" && (e.key === "Escape" || (!e.shiftKey && !("leaving" in e.target.dataset))))) return;
  if (e.key === "Escape") {
    const names = [t("Close"), t("Cancel"), t("Not now")];
    const close = [...dialog.querySelectorAll("button")].find((b) => names.includes(b.textContent.trim()));
    if (close) { e.preventDefault(); e.stopImmediatePropagation(); close.click(); }
  } else if (e.key === "Tab") {
    const f = focusables(dialog);
    if (!f.length) return;
    const first = f[0], last = f[f.length - 1];
    if (!dialog.contains(document.activeElement)) { e.preventDefault(); first.focus(); }
    else if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }
}, true);
// "Skip to main content" (the first thing Tab reaches) and, after moving to another page, the
// focus goes to the page itself so a screen reader reads it from the top.
document.getElementById("skip-link").addEventListener("click", () => document.getElementById("main").focus());

// With several servers, a server's calls go to /api/servers/<id>/...; these are about Craft Conductor itself.
// (and what the sign-in page asks before anyone is signed in: passkeys, pairing a phone, invites, one's account)
const GLOBAL_API = /^\/api\/(login|logout|auth|notice|licenses|self-update|hub|servers|passkey|pair|invite|account)(\/|\?|$)/;
let server = null;            // the server being looked at (null on the server list)
const scoped = (path) => server && path.startsWith("/api/") && !GLOBAL_API.test(path)
  ? `/api/servers/${server}/${path.slice(5)}` : path;
const link = (view) => `#s/${server}/${view}`;

// Uninstall Craft Conductor… under way (see openUninstall): the page asks nothing else any more, so the
// report stays once Craft Conductor has closed (no sign-in page, no error, no reload in its place).
let uninstalling = false;
// Leaving the page (a reload, another address) cuts off what it's still waiting for: that isn't something to say,
// and the browser's own words for it ("Failed to fetch") aren't either (#559).
let leavingPage = false;
window.addEventListener("pagehide", () => { leavingPage = true; });
window.addEventListener("pageshow", () => { leavingPage = false; });
// A request may also get no answer at all: with a VPN on (Tailscale on a phone in airplane mode), the browser still
// sees a network, so the request waits without end instead of failing (#567). After a while, Craft Conductor is asked
// something it answers at once: with an answer it's only slow, and may take as long as it needs; without, it's out of reach.
const ANSWER_WAIT = 7000;
let asking = null;
function answers() {
  if (!asking) {
    const stop = new AbortController(), timer = setTimeout(() => stop.abort(), ANSWER_WAIT);
    asking = fetch("/api/auth", { credentials: "same-origin", cache: "no-store", signal: stop.signal })
      .then(() => true, () => false).finally(() => { clearTimeout(timer); asking = null; });
  }
  return asking;
}
// (`stop`: an AbortController of the caller's, to give the request up; `cache`: as fetch() has it)
async function api(path, { method = "GET", body, raw, cache, stop = new AbortController() } = {}) {
  if (uninstalling) return new Promise(() => {});
  const headers = { "X-CRAFT-CONDUCTOR": "1" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (raw !== undefined) uploading++;  // (a file on its way: closing the tab would cut it off)
  let res, data = {}, over = false, timer = null;
  const watch = () => { timer = setTimeout(async () => {
    const there = await answers();
    if (over) return;
    if (there) watch(); else stop.abort();
  }, ANSWER_WAIT); };
  if (raw === undefined) watch();  // (not a file on its way: it can fill a slow connection by itself)
  try {
    res = await fetch(scoped(path), {
      method, headers, credentials: "same-origin", cache, signal: stop.signal,
      body: raw !== undefined ? raw : body !== undefined ? JSON.stringify(body) : undefined,
    });
    try { data = await res.json(); } catch (e) { if (stop.signal.aborted) throw e; /* (else: empty) */ }
  } catch (e) {
    if (leavingPage) return new Promise(() => {});  // (the page is going: nothing to say)
    throw Object.assign(new Error(t("Craft Conductor didn't answer. Check this device's connection, then try again.")), { status: 0, offline: true });
  } finally {
    over = true;
    clearTimeout(timer);
    if (raw !== undefined) uploading--;
  }
  if (res.status === 401 && path !== "/api/login" && path !== "/api/passkey/login") { showLogin(); throw new Unauthorized(); }
  if (res.status === 428) { showNotice(); throw new Unauthorized(); }
  if (!res.ok) throw Object.assign(new Error(busyText(data.error) || data.error || res.statusText), { status: res.status, confirm: data.confirm || "" });
  return data;
}

// Turning the whitelist off on a server that can be reached from the internet: Craft Conductor
// refuses with the warning (409, confirm "whitelist-off"), the person is asked every time, and
// it's sent again with whitelist_off_ok when they still want it off. ``send(extra)`` does the request.
async function whitelistOffAsked(send) {
  try { return await send({}); }
  catch (e) {
    if (e.confirm !== "whitelist-off") throw e;
    if (!(await ask(t("Turn the whitelist off?") + "\n\n" + t(e.message), { ok: "Turn it off anyway", cancel: "Keep it on", danger: true, safe: true }))) return null;
    return send({ whitelist_off_ok: true });
  }
}

// Uploads a big file with progress (fetch can't report upload progress).
function upload(path, file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    uploading++;
    xhr.addEventListener("loadend", () => uploading--);
    xhr.open("POST", scoped(path));
    xhr.setRequestHeader("X-CRAFT-CONDUCTOR", "1");
    xhr.upload.onprogress = (e) => { if (e.lengthComputable && onProgress) onProgress(e.loaded / e.total); };
    xhr.onload = () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch (_) { /* empty */ }
      if (xhr.status === 401) { showLogin(); reject(new Unauthorized()); return; }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data); else reject(new Error(data.error || xhr.statusText));
    };
    xhr.onerror = () => reject(new Error("the upload failed; check the connection and try again"));
    xhr.send(file);
  });
}

// Crisp monochrome inline SVG icons used in Modern (hidden in Classic so Classic keeps its exact look).
const CC_ICONS = {
  cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4M18 9h4m-4 6h4"/>',
  ram: '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M7 10v4m4-4v4m4-4v4"/>',
  disk: '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v6c0 1.66 3.58 3 8 3s8-1.34 8-3V6"/><path d="M4 12v6c0 1.66 3.58 3 8 3s8-1.34 8-3v-6"/>',
  players: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 19v-1a5 5 0 0 1 10 0v1"/><circle cx="17" cy="9" r="2.5"/><path d="M15 15.5a4 4 0 0 1 6.5 3.5"/>',
  performance: '<path d="M22 12h-4l-3 7-6-14-3 7H2"/>',
  folder: '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
  crash: '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
  doctor: '<path d="M9 12l2 2 4-4"/><circle cx="12" cy="12" r="10"/>',
  lag: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  play: '<rect x="2" y="6" width="20" height="12" rx="4"/><path d="M6 12h4M8 10v4m7-2h.01M17 10h.01"/>',
  cmd: '<polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.35-4.35"/>',
  box: '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5M12 22V12"/>',
  flask: '<path d="M10 2v7.31L4.72 19a2 2 0 0 0 1.74 3h11.08a2 2 0 0 0 1.74-3L14 9.31V2"/><path d="M8.5 2h7"/><path d="M7 16h10"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  unlock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.8-1.2"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  home: '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20h14V9.5"/><path d="M9 20v-6h6v6"/>',
  compass: '<circle cx="12" cy="12" r="9"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/>',
  chat: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  map: '<polygon points="3 6 9 3 15 6 21 3 21 18 15 21 9 18 3 21"/><line x1="9" y1="3" x2="9" y2="18"/><line x1="15" y1="6" x2="15" y2="21"/>',
  bolt: '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
  puzzle: '<path d="M19.4 10H18V6a2 2 0 0 0-2-2h-4V2.6a2 2 0 0 0-4 0V4H4v4h1.4a2 2 0 0 1 0 4H4v4h4v1.4a2 2 0 0 0 4 0V16h4a2 2 0 0 0 2-2v-4h1.4a2 2 0 0 0 0-4Z"/>',
  block: '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M4 10h16"/>',
  terminal: '<rect x="3" y="4" width="18" height="16" rx="2"/><polyline points="7 10 10 13 7 16"/><line x1="13" y1="16" x2="17" y2="16"/>',
  print: '<polyline points="6 9 6 2 18 2 18 9"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/>',
  book: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
  bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4l2-2Z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
  pin: '<path d="M12 22s7-5.5 7-12a7 7 0 1 0-14 0c0 6.5 7 12 7 12z"/><circle cx="12" cy="10" r="2.5"/>',
  bulb: '<path d="M9 18h6M10 22h4M12 2a7 7 0 0 0-4 12.7c.6.5 1 1.3 1 2.3h6c0-1 .4-1.8 1-2.3A7 7 0 0 0 12 2z"/>',
  dice: '<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.2" fill="currentColor"/><circle cx="15.5" cy="8.5" r="1.2" fill="currentColor"/><circle cx="12" cy="12" r="1.2" fill="currentColor"/><circle cx="8.5" cy="15.5" r="1.2" fill="currentColor"/><circle cx="15.5" cy="15.5" r="1.2" fill="currentColor"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21v-2a6 6 0 0 1 12 0v2"/>',
  phone: '<rect x="6" y="2" width="12" height="20" rx="2"/><line x1="12" y1="18" x2="12.01" y2="18"/>',
  ban: '<circle cx="12" cy="12" r="9"/><line x1="5.6" y1="5.6" x2="18.4" y2="18.4"/>',
  cloud: '<path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/>',
  cloudCheck: '<path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/><path d="m9.5 14 2 2 4-4"/>',
  cloudUp: '<path d="M17.5 19H15M9 19H6.5a4.5 4.5 0 0 1-.4-8.98A7 7 0 0 1 19.3 11a4 4 0 0 1-1.8 8Z"/><path d="M12 19v-7m0 0-3 3m3-3 3 3"/>',
  drive: '<path d="M8.5 4h7l5.5 9.5-3.5 6.5h-11L3 13.5 8.5 4Z"/><path d="M8.5 4 15.5 16M3 13.5h18"/>',
  dropbox: '<path d="m7 4 5 3.5L7 11 2 7.5 7 4Zm10 0 5 3.5-5 3.5-5-3.5L17 4ZM2 14.5 7 11l5 3.5L7 18l-5-3.5Zm15-3.5 5 3.5-5 3.5-5-3.5 5-3.5Z"/><path d="m7 19.5 5 2.5 5-2.5"/>',
  onedrive: '<path d="M18 19H7a5 5 0 0 1-.8-9.93A6.5 6.5 0 0 1 18.6 10.5 4.25 4.25 0 0 1 18 19Z"/>',
  bucket: '<ellipse cx="12" cy="5.5" rx="7.5" ry="2.5"/><path d="M4.5 5.5v13c0 1.4 3.4 2.5 7.5 2.5s7.5-1.1 7.5-2.5v-13"/><path d="M4.5 12c0 1.4 3.4 2.5 7.5 2.5s7.5-1.1 7.5-2.5"/>',
  ext: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>',
  download: '<path d="M12 3v12m0 0-4-4m4 4 4-4"/><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>',
  warn: '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><circle cx="12" cy="17" r=".6"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11"/><path d="M4.5 6h.01M4.5 12h.01M4.5 18h.01" stroke-width="2.6"/>',
  info: '<circle cx="12" cy="7.2" r="1.85" fill="currentColor" stroke="none"/><path d="M10.4 11.2h1.6v5.8m-1.8 0h3.6" stroke-width="2.35"/>',
};
function ccSvg(name, cls = "cc-btn-icon") {
  const wrap = h("i", { class: cls, "aria-hidden": "true" });
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.9");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.innerHTML = CC_ICONS[name] || "";
  wrap.append(svg);
  return wrap;
}
function ccLabel(emoji, iconName, label) {
  return [h("i", { class: "cc-emoji", "aria-hidden": "true" }, emoji + " "), ccSvg(iconName), label];
}
// Splits a full translatable string starting with an emoji (so i18n keys stay intact in source and translations work)
// into Classic's emoji + Modern's crisp monochrome SVG + translated label.
function ccText(raw, iconName, { inline = false, head = false } = {}) {
  const tr = t(raw);
  const m = tr.match(/^(\S+)\s+([\s\S]+)$/);
  const kids = m ? [h("i", { class: "cc-emoji", "aria-hidden": "true" }, m[1] + " "), ccSvg(iconName, inline ? "cc-inline-icon" : "cc-btn-icon"), m[2]]
    : [ccSvg(iconName, inline ? "cc-inline-icon" : "cc-btn-icon"), tr];
  return head ? h("span", { class: "cc-btn-head" }, kids) : kids;
}

// "Open folder" buttons: shown only in a browser on the server's own computer, where
// Craft Conductor can open the file manager. ``sid`` picks a server other than the current one.
function folderBtn(what, label, sid, cls = "btn ghost small") {
  if (!hubInfo || !hubInfo.local || !isOwner()) return null;
  const path = what === "home" ? "/api/hub/open" : sid ? `/api/servers/${encodeURIComponent(sid)}/open` : "/api/open";
  return h("button", { type: "button", class: cls, title: "Open in your file manager",
    onclick: () => api(path, { method: "POST", body: { what } }).catch((e) => { if (!(e instanceof Unauthorized)) toast(e.message, true); }) },
  ccLabel("📂", what === "crash" ? "crash" : "folder", label));
}

// A toast that stays until the user picks an action.
// Messages that need an answer show in the middle of the screen with the page blurred behind
// them, and stay until one of their buttons is pressed. `blocking: false` keeps one at the top
// of the screen without blocking anything (e.g. progress of a long test you can work alongside).
function stickyToast(id, children, { blocking = true } = {}) {
  if (document.getElementById(id)) return;
  if (!blocking) { $("#toasts").append(h("div", { class: "toast sticky", id, role: "status" }, children)); return; }
  const box = h("div", { class: "modal compact toast-dialog", role: "alertdialog", "aria-modal": "true" }, children);
  document.body.append(h("div", { class: "modal-backdrop blur", id }, box));
  const first = box.querySelector("button.primary, button");
  if (first) first.focus();
}
// "Removed X. Undo": acts at once and offers to take it back for a while, instead of asking first (for removing many things).
function undoToast(message, onUndo, ms = 12000) {
  const id = `undo-${++askCount}`;
  bellNote(message);
  stickyToast(id, [h("span", {}, t(message)),
    h("div", { class: "row mt-s" }, h("button", { class: "btn small primary", onclick: async () => { closeToast(id); await onUndo(); } }, "Undo"),
      h("button", { class: "btn small ghost", onclick: () => closeToast(id) }, "Dismiss"))], { blocking: false });
  setTimeout(() => closeToast(id), ms);
}
function closeToast(id) { const el = document.getElementById(id); if (el) el.remove(); }

// Questions ("Stop the server?"): in the middle of the screen like other messages that need an
// answer, and a promise of the answer. The ones people meet again and again have an `id` and a
// "Don't ask me again" box; Craft Conductor settings → Sounds & notifications → Warnings brings them all back.
// `safe`: saying no (`cancel`) is the careful answer, so it's the button picked out and focused.
const SKIP_KEY = "craft-conductor-skip-warnings";
function skippedWarnings() { try { return JSON.parse(localStorage.getItem(SKIP_KEY) || "[]"); } catch (_) { return []; } }
function skipWarning(id) { try { localStorage.setItem(SKIP_KEY, JSON.stringify([...new Set([...skippedWarnings(), id])])); } catch (_) { /* private mode */ } }
function showAllWarnings() { try { localStorage.removeItem(SKIP_KEY); } catch (_) { /* private mode */ } }
let askCount = 0;
function ask(message, { id = null, ok = "OK", cancel = "Cancel", danger = false, safe = false } = {}) {
  if (id && skippedWarnings().includes(id)) return Promise.resolve(true);
  return new Promise((resolve) => {
    const boxId = `ask-${++askCount}`;
    const again = id ? h("input", { type: "checkbox" }) : null;
    const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(false); } };
    const done = (yes) => {
      if (yes && again && again.checked) skipWarning(id);
      document.removeEventListener("keydown", onKey, true);
      closeToast(boxId);
      resolve(yes);
    };
    document.addEventListener("keydown", onKey, true);
    const [title, ...more] = String(message).split("\n\n").map(t);
    const no = h("button", { class: `btn small ${safe ? "primary" : "ghost"}`, onclick: () => done(false) }, cancel);
    stickyToast(boxId, [
      h("strong", { class: "pre-line" }, title),
      more.map((t) => h("p", { class: "small pre-line" }, t)),
      again ? h("label", { class: "row small mt-s dont-ask" }, again, "Don't ask me again") : null,
      h("div", { class: "row mt-s" },
        h("button", { class: `btn small${safe ? "" : danger ? " danger" : " primary"}`, onclick: () => done(true) }, ok), no)]);
    if (safe) no.focus();  // (Enter keeps the careful answer)
  });
}

// A question with a line to type (like ask(), in the middle of the screen, not the browser's own box):
// the text typed, or null when it's cancelled.
function askText(message, { ok = "OK", cancel = "Cancel", maxLength = 256 } = {}) {
  return new Promise((resolve) => {
    const boxId = `ask-${++askCount}`;
    const input = h("input", { type: "text", maxlength: String(maxLength), "aria-label": t(String(message)) });
    const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(null); } };
    const done = (text) => { document.removeEventListener("keydown", onKey, true); closeToast(boxId); resolve(text); };
    document.addEventListener("keydown", onKey, true);
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); done(input.value); } });
    stickyToast(boxId, [h("strong", { class: "pre-line" }, t(String(message))), input,
      h("div", { class: "row mt-s" }, h("button", { class: "btn small primary", onclick: () => done(input.value) }, ok),
        h("button", { class: "btn small ghost", onclick: () => done(null) }, cancel))]);
    input.focus();
  });
}

// Everyday messages ("Saved", errors): at the top of the screen, where they're noticed, without
// getting in the way. Click one to dismiss it; errors stay longer.
// A pop-up stays short: no Java stack trace ("at net.neoforged…" lines), a few lines at most; the whole
// message is kept in the bell (#204).
const TOAST_LINES = 3, TOAST_CHARS = 300;
function toastText(message) {
  const lines = String(message ?? "").split(/\r?\n/).map((l) => l.trimEnd())
    .filter((l) => l.trim() && !/^\s*(at |\.\.\. \d+ more|Caused by: |Suppressed: )/.test(l));
  let text = lines.slice(0, TOAST_LINES).join("\n");
  if (text.length > TOAST_CHARS) text = text.slice(0, TOAST_CHARS - 1).trimEnd() + "…";
  return text || String(message ?? "");
}
function toast(message, bad = false, ms = 0, note = {}) {
  const full = String(message ?? ""), short = toastText(full);
  const el = h("div", { class: "toast" + (bad ? " bad" : ""), role: bad ? "alert" : "status", title: "Click to dismiss",
    onclick: () => el.remove() }, h("span", { class: "toast-icon", "aria-hidden": "true" }, bad ? "⚠" : "✓"), h("span", {}, t(short)));
  $("#toasts").append(el);
  setTimeout(() => el.remove(), ms || (bad ? 12000 : 5000));
  if (bad) playSound("problem");
  bellNote(short, { bad, more: short !== full ? full : "", ...note });
}
// What Craft Conductor put right when it was stopped half-way (a roll back, an update, Replace the world):
// said once, so it's in the bell, not only in the server's Activity (#200).
function noteRecovered(list) {
  for (const r of list || []) {
    const key = `recovered:${r.sid}:${r.time}`;
    if (bell.items.some((x) => x.key === key) || bellPending.some((x) => x.key === key)) continue;
    toast(r.message, true, 0, { key, sid: r.sid });
  }
}
