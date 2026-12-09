"use strict";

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
    else el.setAttribute(k, v === true ? "" : k === "placeholder" || k === "title" || k === "aria-label" ? t(String(v)) : v);
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(typeof c === "string" ? t(c) : String(c)));  // (i18n.js)
  }
  // A button showing only a symbol ("✕", "📂") is named by its tooltip for screen readers.
  if (tag === "button" && el.title && !el.hasAttribute("aria-label") && !/\p{L}/u.test(el.textContent)) el.setAttribute("aria-label", el.title);
  return el;
}

class Unauthorized extends Error {}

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
async function api(path, { method = "GET", body, raw } = {}) {
  if (uninstalling) return new Promise(() => {});
  const headers = { "X-CRAFT-CONDUCTOR": "1" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (raw !== undefined) uploading++;  // (a file on its way: closing the tab would cut it off)
  let res;
  try {
    res = await fetch(scoped(path), {
      method, headers, credentials: "same-origin",
      body: raw !== undefined ? raw : body !== undefined ? JSON.stringify(body) : undefined,
    });
  } finally {
    if (raw !== undefined) uploading--;
  }
  let data = {};
  try { data = await res.json(); } catch (_) { /* empty */ }
  if (res.status === 401 && path !== "/api/login" && path !== "/api/passkey/login") { showLogin(); throw new Unauthorized(); }
  if (res.status === 428) { showNotice(); throw new Unauthorized(); }
  if (!res.ok) throw Object.assign(new Error(data.error || res.statusText), { status: res.status, confirm: data.confirm || "" });
  return data;
}

// Turning the whitelist off on a server that can be reached from the internet: Craft Conductor
// refuses with the warning (409, confirm "whitelist-off"), the person is asked every time, and
// it's sent again with whitelist_off_ok when they still want it off. ``send(extra)`` does the request.
async function whitelistOffAsked(send) {
  try { return await send({}); }
  catch (e) {
    if (e.confirm !== "whitelist-off") throw e;
    if (!(await ask(`Turn the whitelist off?\n\n${e.message}`, { ok: "Turn it off anyway", cancel: "Keep it on", danger: true, safe: true }))) return null;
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

// ------------------------------------------------------------------ the bell
// Every message the page showed (the toasts above, the notices that stay at the top, browser notifications
// that were shown, and phone notifications this device got), to find one that was missed: newest first,
// with its time and server, and a dot for unread ones. Opening the list marks them read.
// Kept in this browser for the person signed in, the last 100: one person's at a time (someone else signing
// in here never sees them), and Sign out clears it. Text only, never HTML: messages carry what players, mods
// and servers wrote. Questions waiting for an answer, and the export password, never go in.
const BELL_KEY = "craft-conductor-bell", BELL_MAX = 100;
// A whole message is kept (#244), up to BELL_MORE characters: a longer one keeps its start and its end
// (where it says where the details file is), so 100 of them still fit in the browser's storage.
const BELL_MORE = 8000;
function bellClip(text) {
  text = String(text || "");
  return text.length <= BELL_MORE ? text : text.slice(0, BELL_MORE - 2000) + "\n…\n" + text.slice(-(2000 - 3));
}
// noticed: the newest of the servers' messages (from /api/hub) taken in, so one cleared away doesn't come back
let bell = { who: null, items: [], seen: 0, access: "", noticed: 0 };  // who: "owner" or "user:<id>" (access.Subject.key)
let bellPending = [];   // (messages shown before it's known who's signed in)
let bellSeenBefore = 0; // (what was read when the list was opened: newer ones are marked New)
function bellSave() {
  try { localStorage.setItem(BELL_KEY, JSON.stringify(bell)); } catch (_) { /* private mode, or full: kept for this page */ }
}
// `from`: "page", "browser" (a browser notification) or "phone"; `key` keeps one notice from going in twice.
function bellNote(text, { bad = false, more = "", sid = server, from = "page", key = "", time = Date.now() / 1000 } = {}) {
  if (!text) return;
  if (!bell.who) sid = null;  // (signed out: the server last open, and hubInfo, were the last person's)
  const known = hubInfo && sid ? (hubInfo.servers || []).find((s) => s.id === sid) : null;
  const item = { time, text: String(text).slice(0, 500), more: bellClip(more), bad: !!bad,
    sid: sid || null, name: known ? String(known.name || sid) : sid || null, from, key: String(key || "") };
  if (!bell.who) {
    if (!item.key || !bellPending.some((x) => x.key === item.key)) bellPending = [item, ...bellPending].slice(0, BELL_MAX);
    return;
  }
  bellAdd([item]);
}
// The same message already here, about the same server and from about the same time (a pop-up on this page,
// or a phone notification on this device, that was also one of the servers' messages).
function bellHas(text, sid, time) {
  text = String(text || "");
  return bell.items.some((x) => (x.sid || null) === (sid || null) && Math.abs(x.time - time) < 120
    && (x.text === text || x.more === text || text.startsWith(x.text.replace(/…$/, ""))));
}
// The servers' messages that went to Discord and phones (#241): in the bell too, each new one once.
function noteNotices(list) {
  if (!bell.who || !Array.isArray(list)) return;
  const fresh = list.filter((n) => n && n.message && +n.time > bell.noticed);
  if (!fresh.length) return;
  bell.noticed = Math.max(bell.noticed, ...fresh.map((n) => +n.time));
  const items = [];
  for (const n of fresh) {
    if (bellHas(n.message, n.sid, +n.time)) continue;
    const message = String(n.message), short = toastText(message);
    const known = hubInfo && n.sid ? (hubInfo.servers || []).find((x) => x.id === n.sid) : null;
    items.push({ time: +n.time, text: short.slice(0, 500), more: short !== message ? bellClip(message) : "", bad: false,
      sid: n.sid || null, name: known ? String(known.name || n.sid) : n.sid || null, from: "server", key: `notice:${n.sid}:${n.time}` });
  }
  if (items.length) bellAdd(items); else bellSave();
}
function bellAdd(items) {
  const fresh = items.filter((i) => !i.key || !bell.items.some((x) => x.key === i.key));
  if (!fresh.length) return;
  bell.items = [...fresh, ...bell.items].sort((a, b) => b.time - a.time).slice(0, BELL_MAX);
  if (bellOpen()) bell.seen = Math.max(bell.seen, ...fresh.map((i) => i.time));
  bellSave();
  renderBell();
}
// Called with each look at /api/hub (the page's usual refresh): who's signed in, and what they may see.
function bellSignedIn(hb) {
  const who = personKey(hb);
  if (!who) return;
  if (bell.who !== who) {
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem(BELL_KEY) || "null"); } catch (_) { /* private mode */ }
    bell = saved && saved.who === who && Array.isArray(saved.items)
      ? { who, items: saved.items.slice(0, BELL_MAX), seen: +saved.seen || 0, access: String(saved.access || ""), noticed: +saved.noticed || 0 }
      : { who, items: [], seen: 0, access: "", noticed: 0 };  // (someone else's, or none: theirs is gone from this browser)
    bellSave();
    const pending = bellPending;
    bellPending = [];
    if (pending.length) bellAdd(pending); else renderBell();
    bellTakePushes();
  }
  // An invited person whose permissions were narrowed: what they were told about those servers goes (and what
  // wasn't about a server, which may have named one). The page shows them only what they may see anyway.
  const access = hb.role === "user" ? JSON.stringify(hb.access || {}) : "";
  if (access !== bell.access) {
    let before = {};
    try { before = JSON.parse(bell.access || "{}"); } catch (_) { /* first look */ }
    const now = hb.access || {};
    const narrowed = new Set(Object.keys(before).filter((sid) => !now[sid] || before[sid].some((c) => !now[sid].includes(c))));
    if (narrowed.size) bell.items = bell.items.filter((i) => i.sid && !narrowed.has(i.sid));
    bell.access = access;
    bellSave();
    if (narrowed.size) renderBell();
  }
}
// The sign-in page shows: nobody's messages are on the page. `forget` (Sign out): this browser forgets them too.
function bellSignedOut(forget = false) {
  closeBell(false);
  if (forget) {
    try { localStorage.removeItem(BELL_KEY); } catch (_) { /* private mode */ }
    bellPushes(true).catch(() => null);
  }
  bell = { who: null, items: [], seen: 0, access: "" };
  bellPending = [];
  renderBell();
}

// Phone notifications this device got (sw.js keeps them for the page, each with whose device it is).
const BELL_DB = "craft-conductor-bell";
function bellPushes(drop = false) {
  return new Promise((resolve, reject) => {
    if (!("indexedDB" in window)) { resolve([]); return; }
    const open = indexedDB.open(BELL_DB, 1);
    open.onupgradeneeded = () => open.result.createObjectStore("pushes", { autoIncrement: true });
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const db = open.result;
      const tx = db.transaction("pushes", "readwrite");
      const store = tx.objectStore("pushes");
      const all = drop ? null : store.getAll();
      store.clear();
      tx.oncomplete = () => { db.close(); resolve(all ? all.result : []); };
      tx.onerror = () => { db.close(); reject(tx.error); };
    };
  });
}
let bellTaking = false;
async function bellTakePushes() {
  if (!bell.who || bellTaking || !navigator.serviceWorker || !navigator.serviceWorker.controller) return;
  bellTaking = true;
  try {
    const who = bell.who;
    const pushes = await bellPushes().catch(() => []);
    if (bell.who !== who) return;  // (signed out meanwhile: these were for nobody here)
    // (another person's device: not theirs to see. A push's title is its server's name, or "Craft Conductor".)
    bellAdd(pushes.filter((p) => p && p.who === who && p.body && !bellHas(p.body, typeof p.sid === "string" ? p.sid : null, +p.time || 0)).map((p) => ({ time: +p.time || Date.now() / 1000,
      text: String(p.body).slice(0, 500), more: "", bad: false, sid: typeof p.sid === "string" ? p.sid : null,
      name: p.title && p.title !== "Craft Conductor" ? String(p.title).slice(0, 80) : null, from: "phone", key: "" })));
  } finally { bellTaking = false; }
}
// Another tab of this page changed it (each tab keeps a copy: without this, one would write over the other's).
window.addEventListener("storage", (e) => {
  if (e.key !== BELL_KEY || !bell.who) return;
  let saved = null;
  try { saved = JSON.parse(e.newValue || "null"); } catch (_) { /* half written */ }
  if (saved && saved.who === bell.who && Array.isArray(saved.items)) bell = { ...bell, items: saved.items.slice(0, BELL_MAX), seen: +saved.seen || 0, noticed: Math.max(bell.noticed, +saved.noticed || 0) };
  else if (!saved) bell = { ...bell, items: [], seen: 0 };  // (signed out in the other tab)
  else return;
  renderBell();
});
if (navigator.serviceWorker) navigator.serviceWorker.addEventListener("message", (e) => { if (e.data && e.data.bell) bellTakePushes(); });
document.addEventListener("visibilitychange", () => { if (!document.hidden) bellTakePushes(); });

// Help for the page on show, in the top bar beside the bell (roadmap 33): it opens the help drawer; so does F1.
function setupHelpButton() {
  if ($("#help-btn")) return;
  $("#bell").before(h("button", { type: "button", id: "help-btn", class: "btn small help-btn", "aria-expanded": "false", "aria-controls": "help-drawer",
    title: "Help for this page (F1)", "aria-keyshortcuts": "F1", onclick: () => toggleHelpDrawer() }, navIcon("#help"), h("span", {}, "Help")));
}
// The button in the top bar, and the list it opens.
function bellOpen() { const p = document.getElementById("bell-list"); return !!p && !p.hidden; }
function bellUnread() { return bell.items.filter((i) => i.time > bell.seen).length; }
function renderBell() {
  const btn = document.getElementById("bell");
  if (!btn) return;
  const unread = bellUnread();
  $("#bell-dot").classList.toggle("hidden", !unread);
  const label = unread ? `${t("Messages")} (${unread} ${t("unread")})` : t("Messages");
  if (btn.getAttribute("aria-label") !== label) { btn.setAttribute("aria-label", label); btn.title = label; }
  if (bellOpen()) fillBell();
}
const BELL_FROM = { browser: "Browser notification", phone: "Phone notification" };
function bellWhen(time) {
  const d = new Date(time * 1000);
  return d.toDateString() === new Date().toDateString() ? fmtClock(time) : fmtTime(time);
}
function fillBell() {
  const list = $("#bell-items");
  const key = JSON.stringify([bell.items.length, bell.items[0] && bell.items[0].time, bellSeenBefore, LANG]);
  if (list._key === key) return;
  list._key = key;
  $("#bell-clear").hidden = !bell.items.length;
  fill(list, bell.items.length ? bell.items.map((i) => {
    const isNew = i.time > bellSeenBefore;
    return h("li", { class: "bell-item" + (i.bad ? " bad" : "") + (isNew ? " unread" : "") },
      h("span", { class: "toast-icon", "aria-hidden": "true" }, i.bad ? "⚠" : i.from === "page" ? "✓" : "🔔"),
      h("div", { class: "bell-body" },
        h("p", { class: "bell-text" }, isNew ? h("span", { class: "tag warn" }, "New") : null, isNew ? " " : null, String(i.text)),
        i.more ? h("p", { class: "small bell-more" }, String(i.more)) : null,
        h("p", { class: "small muted" }, h("time", { datetime: new Date(i.time * 1000).toISOString() }, bellWhen(i.time)),
          " · ", i.name ? String(i.name) : t("Craft Conductor"),
          BELL_FROM[i.from] ? ` · ${t(BELL_FROM[i.from])}` : null)));
  }) : h("li", { class: "muted small bell-empty" }, "No messages yet. Messages that show at the top of the screen are kept here."));
}
function openBell() {
  const panel = $("#bell-list");
  bellSeenBefore = bell.seen;
  bell.seen = Math.max(bell.seen, ...bell.items.map((i) => i.time), 0);
  bellSave();
  panel.hidden = false;
  $("#bell").setAttribute("aria-expanded", "true");
  $("#bell-items")._key = null;
  renderBell();
  panel.focus();
}
function closeBell(refocus = true) {
  const panel = document.getElementById("bell-list");
  if (!panel || panel.hidden) return;
  panel.hidden = true;
  $("#bell").setAttribute("aria-expanded", "false");
  if (refocus) $("#bell").focus();
}
function setupBell() {
  if (document.getElementById("bell-list")) return;  // (start() runs again after signing in)
  const panel = h("div", { id: "bell-list", class: "bell-panel", role: "dialog", "aria-labelledby": "bell-title", tabindex: "-1", hidden: true },
    h("div", { class: "row bell-head" }, h("h2", { id: "bell-title", class: "grow" }, "Messages"),
      h("button", { type: "button", id: "bell-clear", class: "btn small ghost", onclick: () => {
        bell.items = [];
        bellSave();
        renderBell();
        panel.focus();
      } }, "Clear"),
      h("button", { type: "button", class: "btn small ghost", title: "Close", onclick: () => closeBell() }, "✕")),
    h("ul", { id: "bell-items", class: "bell-items", tabindex: "0", "aria-label": "Messages, newest first" }));
  panel.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeBell(); } });
  // (leaving it with Tab, or clicking elsewhere, closes it without taking the focus back)
  panel.addEventListener("focusout", (e) => { if (e.relatedTarget && !panel.contains(e.relatedTarget) && e.relatedTarget !== $("#bell")) closeBell(false); });
  document.addEventListener("pointerdown", (e) => { if (bellOpen() && !panel.contains(e.target) && !$("#bell").contains(e.target)) closeBell(false); });
  document.body.append(panel);
  $("#bell").addEventListener("click", () => (bellOpen() ? closeBell() : openBell()));
  renderBell();
}

// ------------------------------------------------------------------ sounds
// Short cues made here in the browser (no sound files), the same in the web page and the phone
// app. On at a quiet volume; each kind can be turned off, and each device keeps its own choice
// (Craft Conductor settings → Sounds & notifications → Sounds). Never the only sign something happened.
const SOUND_KEY = "craft-conductor-sounds";
const SOUND_KINDS = [["tap", "Button presses"], ["go", "Start, save and install"], ["stop", "Stop and delete"],
  ["problem", "Something went wrong"], ["chime", "Heads-up: a server is up, a friend asks to join"]];
const SOUND_NOTES = {  // [frequency Hz, seconds, wave]: our own sounds, a soft wooden click and note blocks
  tap: [[660, 0.035, "triangle"]],
  go: [[523, 0.07, "sine"], [784, 0.1, "sine"]],
  stop: [[494, 0.07, "sine"], [330, 0.11, "sine"]],
  problem: [[150, 0.18, "sine"]],
  chime: [[784, 0.12, "sine"], [1047, 0.22, "sine"]],
};
function soundPrefs() {
  const base = { volume: "quiet", vibrate: true, ...Object.fromEntries(SOUND_KINDS.map(([k]) => [k, true])) };
  try { return { ...base, ...(JSON.parse(localStorage.getItem(SOUND_KEY) || "null") || {}) }; } catch (_) { return base; }
}
function saveSoundPrefs(p) { try { localStorage.setItem(SOUND_KEY, JSON.stringify(p)); } catch (_) { /* private mode */ } }
let audio = null, lastSound = 0;
function playSound(kind, force = false) {
  const p = soundPrefs();
  if (!force && (p.volume === "off" || !p[kind])) return;
  const now = performance.now();
  if (now - lastSound < 70) return;  // (quick presses don't stack up)
  lastSound = now;
  if (p.vibrate && navigator.vibrate && kind !== "chime") { try { navigator.vibrate(kind === "problem" ? [30, 50, 30] : 12); } catch (_) { /* not allowed */ } }
  if (p.volume === "off") return;
  // (iPhone: "ambient" sounds follow the silent switch, like other apps' interface sounds)
  try { if (navigator.audioSession) navigator.audioSession.type = "ambient"; } catch (_) { /* older Safari */ }
  try { audio = audio || new (window.AudioContext || window.webkitAudioContext)(); } catch (_) { return; }
  if (audio.state === "suspended") audio.resume().catch(() => null);
  const peak = p.volume === "normal" ? 0.2 : 0.07;
  let at = audio.currentTime + 0.01;
  for (const [freq, secs, wave] of SOUND_NOTES[kind] || []) {
    const osc = audio.createOscillator(), gain = audio.createGain();
    osc.type = wave;
    osc.frequency.setValueAtTime(freq, at);
    gain.gain.setValueAtTime(0.0001, at);
    gain.gain.exponentialRampToValueAtTime(peak, at + 0.006);
    gain.gain.exponentialRampToValueAtTime(0.0001, at + secs);
    osc.connect(gain).connect(audio.destination);
    osc.start(at);
    osc.stop(at + secs + 0.02);
    at += secs * 0.75;
  }
}
// Pressing a button (by mouse, touch or Enter/Space; moving with Tab makes no sound).
document.addEventListener("click", (e) => {
  const b = e.target.closest && e.target.closest("button, a.btn");
  if (!b || b.disabled || b.closest("[data-silent]")) return;
  playSound(b.classList.contains("danger") ? "stop" : b.classList.contains("primary") ? "go" : "tap");
}, true);
// Heads-up chimes while the page is open: a server finished starting, a friend asks to join.
let chimeSeen = null;
function chimeFor(servers) {
  const now = new Map((servers || []).map((s) => [s.id, s]));
  if (chimeSeen) {
    let chime = false;
    for (const [id, s] of now) {
      const before = chimeSeen.get(id);
      if (!before) continue;
      const asked = (s.join_requests || 0) > (before.join_requests || 0);
      if ((s.state === "running" && before.state !== "running") || asked) chime = true;
      // A moderator's bell (the owner's already has the server's own message, #241): someone is waiting (#239)
      if (asked && !isOwner()) bellNote(`A friend asks to join ${s.name}: allow them on the Players page.`, { sid: id, from: "server" });
    }
    if (chime) playSound("chime");
  }
  chimeSeen = now;
}
// How many friends are waiting to be let in (Players in the sidebar, the server's card): answered, it goes (#239).
function joinDot(n) {
  const words = `${n} friend${n === 1 ? " asks" : "s ask"} to be let in`;
  return h("span", { class: "count-dot", role: "img", "aria-label": words, title: words }, String(n > 99 ? "99+" : n));
}

async function act(fn, okMessage) {
  try {
    const r = await fn();
    if (okMessage) toast(okMessage);
    await refreshStatus();
    return r;
  } catch (e) {
    if (!(e instanceof Unauthorized)) toast(e.message, true);
  }
}

const fmtBytes = (n) => n > 1e9 ? (n / 1e9).toFixed(1) + " GB" : (n / 1e6).toFixed(1) + " MB";
const fmtTime = (t) => new Date(t * 1000).toLocaleString();
const fmtClock = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
function fmtDuration(s) {
  s = Math.floor(s);
  const d = Math.floor(s / 86400), hr = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return d ? `${d}d ${hr}h` : hr ? `${hr}h ${m}m` : `${m}m ${s % 60}s`;
}
function ago(t) {
  const s = Date.now() / 1000 - t;
  return s < 60 ? "just now" : s < 3600 ? `${Math.floor(s / 60)} min ago` : s < 86400 ? `${Math.floor(s / 3600)} h ago` : fmtTime(t);
}
// Like el.replaceChildren(), but skips null/false (which would otherwise render as "null").
function fill(el, ...children) {
  el.replaceChildren(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
}
// The page is brought up to date every few seconds. Rebuilding a part of it threw away the control that had the
// keyboard focus (focus fell to the page, and the next Tab began again at the top: keyboard and screen-reader use
// was close to impossible). So a part is rebuilt only when what it shows changed (`key`), and when it is, the focus
// goes back to the same control: found by its data-fkey.
function refill(el, key, ...children) {
  if (el._key === key) return false;
  el._key = key;
  const active = document.activeElement;
  const fkey = active && active !== el && el.contains(active) ? active.getAttribute("data-fkey") : null;
  fill(el, ...children);
  if (fkey) {
    const again = [...el.querySelectorAll("[data-fkey]")].find((x) => x.getAttribute("data-fkey") === fkey);
    if (again && again !== document.activeElement) again.focus({ preventScroll: true });
  }
  return true;
}
// A part that refill() rebuilds every few seconds doesn't give each new button its own listener: one click listener
// on the part itself (which stays) finds the button by its data-act and calls what `actions` has for it (the latest
// call's, so they see the latest data). Registered once per part; a button inside a nested part is that part's.
function delegate(el, actions) {
  el._actions = actions;
  if (el._delegated) return el;
  el._delegated = true;
  el.dataset.delegate = "";
  el.addEventListener("click", (e) => {
    const b = e.target.closest("[data-act]");
    if (!b || b.parentElement.closest("[data-delegate]") !== el || b.disabled || b.getAttribute("aria-disabled") === "true") return;
    const fn = el._actions[b.dataset.act];
    if (fn) fn(b, e);
  });
  return el;
}
// (text that is already there isn't set again: a screen reader may say it again)
function setText(el, text) { if (el && el.textContent !== text) el.textContent = text; }
function card(title, ...children) { return h("div", { class: "card" }, title ? h("h3", {}, title) : null, ...children); }
// ⓘ: the longer explanation behind a small button, so a card shows its one line and its controls. Hovering or the
// keyboard's focus shows it; pressing keeps it open (so its links can be used) until Escape, pressing it again, or a
// press elsewhere. Screen readers hear it as the button's description. It stays inside the window (a phone too).
let tipCount = 0;
function infoTip(...content) {
  const id = `info-${++tipCount}`;
  const bubble = h("span", { id, class: "info-bubble", role: "note" }, content);
  const btn = h("button", { type: "button", class: "info-tip", "aria-label": "More about this", "aria-expanded": "false", "aria-controls": id, "aria-describedby": id },
    h("span", { class: "cc-emoji", "aria-hidden": "true" }, "ⓘ"), ccSvg("info", "cc-info-icon"));
  const wrap = h("span", { class: "info-wrap" }, btn, bubble);
  const place = () => requestAnimationFrame(() => {
    bubble.style.transform = "";
    const r = bubble.getBoundingClientRect();
    if (!r.width) return;
    const shift = r.right > innerWidth - 12 ? innerWidth - 12 - r.right : r.left < 12 ? 12 - r.left : 0;
    if (shift) bubble.style.transform = `translateX(${Math.round(shift)}px)`;  // (CSSOM, allowed by the CSP)
  });
  const pin = (open) => { wrap.classList.toggle("pinned", open); wrap.classList.remove("hushed"); btn.setAttribute("aria-expanded", String(open)); if (open) place(); };
  btn.addEventListener("click", (e) => { e.stopPropagation(); pin(!wrap.classList.contains("pinned")); });
  btn.addEventListener("focus", place);
  wrap.addEventListener("mouseenter", place);
  // Escape hides the tip, even while the focus or the mouse is still on the ⓘ (until they leave it: #381).
  wrap.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || getComputedStyle(bubble).display === "none") return;
    e.stopPropagation(); pin(false); wrap.classList.add("hushed"); btn.focus();
  });
  wrap.addEventListener("mouseleave", () => { if (!wrap.contains(document.activeElement)) wrap.classList.remove("hushed"); });
  wrap.addEventListener("focusout", (e) => { if (!wrap.contains(e.relatedTarget)) wrap.classList.remove("hushed"); });
  wrap._unpin = () => pin(false);
  return wrap;
}
document.addEventListener("click", (e) => {
  for (const w of document.querySelectorAll(".info-wrap.pinned")) if (!w.contains(e.target) && w._unpin) w._unpin();
});

// -------------------------------------------------------------------- state
let status = null;            // the current server's status
let hubInfo = null;           // Craft Conductor itself: servers, sign-in, notice, updates
// Who's signed in (access.py): the owner may do everything; someone the owner invited, what they
// were given on each server. The server checks every request anyway: this only leaves out what
// they couldn't use.
function isOwner() { return !hubInfo || hubInfo.role !== "user"; }
function can(cap, sid = server) {
  if (isOwner()) return true;
  const caps = (hubInfo.access || {})[sid];
  return !!caps && caps.includes(cap);
}
function canAny(caps, sid = server) { return caps.some((c) => can(c, sid)); }
// What each page of a server needs (any one of these).
const VIEW_NEEDS = { dashboard: ["status.view"], console: ["logs.view"], players: ["players.moderate"],
  updates: ["updates.check", "updates.apply"], mods: ["mods.view"], friends: ["friends.share"],
  backups: ["backups.make", "server.export"], java: ["runtime.configure"], schedule: ["settings.safe"],
  settings: ["settings.safe", "runtime.configure", "updates.apply", "backups.delete", "server.delete", "server.export"],
  setup: ["runtime.configure", "mods.manage"] };  // (Manage mods: the hand-download box while setup waits, #334)
function canView(view, sid = server) { return isOwner() || canAny(VIEW_NEEDS[view] || [], sid); }
const USERNAME_KEY = "craft-conductor-sign-in-with-username";
let lastJobSeen = null;
let current = null;           // current view
let timers = [];

// Leaving the page (closing the tab, reloading): Craft Conductor and its servers keep running, and jobs
// like creating or updating a server carry on, so only what lives in this page can be lost: an
// upload on its way, unsaved changes, a form being filled in, a mod test's report. Then the
// browser asks first ("Leave site?"). Guards go with an element and end when it's gone.
let uploading = 0;
let leaveGuards = [];  // [element, () => true when leaving now would lose something, {save, discard}?]
// With `actions` ({save: async () => saved?, discard}), going to another page in Craft Conductor
// asks first too: save, discard or stay (unsavedGuard, below). Closing the tab only warns.
function guardLeave(el, check, actions = null) {
  leaveGuards = leaveGuards.filter(([e]) => e.isConnected);
  leaveGuards.push([el, check, actions]);
}
function wouldLoseWork() {
  return uploading > 0 || leaveGuards.some(([el, check]) => el.isConnected && check());
}
window.addEventListener("beforeunload", (e) => { if (wouldLoseWork()) { e.preventDefault(); e.returnValue = ""; } });
function unsavedGuard() {
  const g = leaveGuards.find(([el, check, actions]) => actions && el.isConnected && check());
  return g ? g[2] : null;
}
// Before going to `target` (a #page): settle unsaved changes first. True when it may go now.
let settling = false;
async function mayLeaveFor(target) {
  const guard = unsavedGuard();
  if (!guard) return true;
  if (settling) return false;
  settling = true;
  const choice = await new Promise((resolve) => {
    const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); done(null); } };
    const done = (v) => { document.removeEventListener("keydown", onKey, true); closeToast("unsaved"); resolve(v); };
    document.addEventListener("keydown", onKey, true);
    stickyToast("unsaved", [
      h("strong", {}, t("You have changes that aren't saved")),
      h("p", { class: "small" }, t("Save them, or cancel them, before you leave this page.")),
      h("div", { class: "row mt-s" },
        h("button", { class: "btn small primary", onclick: () => done("save") }, t("Save settings")),
        h("button", { class: "btn small", onclick: () => done("discard") }, t("Cancel changes")),
        h("button", { class: "btn small ghost", onclick: () => done(null) }, t("Stay here")))]);
  });
  settling = false;
  if (choice === "save") return !!(await guard.save());
  if (choice === "discard") { guard.discard(); return true; }
  return false;
}
// Links within Craft Conductor (the menu, the server list…) wait for the answer before they go.
// (Help and the user manual open over the page, which stays: no need to ask.)
document.addEventListener("click", (e) => {
  const a = e.target.closest && e.target.closest('a[href^="#"]');
  if (!a || e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || a.target === "_blank") return;
  const target = a.getAttribute("href");
  if (target === location.hash || target === "#help" || target === "#manual" || !unsavedGuard()) return;
  e.preventDefault();
  mayLeaveFor(target).then((go) => { if (go) location.hash = target; });
});

// Polling pauses while the page can't be seen (another tab, a phone's screen off) and
// catches up at once when it's back: no work for the server, battery or data meanwhile.
// One call at a time: while an answer is slow (a busy server, a phone's slow connection), the next
// turn is skipped instead of asking again for what's on its way, which showed console lines, events
// and a test boot's log twice. After 30 s it asks anyway, in case that answer was lost.
function oneAtATime(fn) {
  let since = 0, turn = 0;
  return async (...args) => {
    if (since && Date.now() - since < 30000) return;
    const mine = ++turn;
    since = Date.now();
    try { return await fn(...args); } finally { if (turn === mine) since = 0; }
  };
}
let polls = [];  // (each with .fn, what was asked for: see polling)
function every(ms, fn) {
  const once = Object.assign(oneAtATime(fn), { fn });
  once(); polls.push(once); timers.push(setInterval(() => { if (!document.hidden) once(); }, ms));
}
const polling = (fn) => polls.some((p) => p.fn === fn);
let leaving = [];  // what a page undoes when another one opens (see onLeave)
function onLeave(fn) { leaving.push(fn); }
function clearTimers() { timers.forEach(clearInterval); timers = []; polls = []; leaving.forEach((fn) => fn()); leaving = []; }
document.addEventListener("visibilitychange", () => { if (!document.hidden) polls.forEach((fn) => fn()); });

// -------------------------------------------------------------------- login
const PROMPT_KEY = "craft-conductor-password-prompt-dismissed";
async function showLogin() {
  // (a request answered "signed out" while a pairing link's page shows: that page stays, #356)
  if ($("#pairing") && linkCode("pair") !== null) return;
  clearTimers();
  server = null; status = null; lastJobSeen = null;  // (signed out: no server is being looked at, its calls aren't the sign-in page's)
  hideGuide();
  bellSignedOut();
  styleSignedOut();
  closeHelpDrawer({ refocus: false });
  $("#app").classList.add("hidden");
  $("#login").classList.remove("hidden");
  let a = null;
  try { a = await (await fetch("/api/auth", { credentials: "same-origin" })).json(); } catch (_) { /* offline */ }
  if (a) noteServer(a.version, a.last_update);
  const input = $("#login-password");
  const pin = a && a.mode === "pin";
  $("#login-label").textContent = t(pin ? "PIN" : "Password");
  input.setAttribute("inputmode", pin ? "numeric" : "text");
  input.setAttribute("autocomplete", pin ? "off" : "current-password");
  const reset = h("button", { type: "button", class: "link-btn", onclick: async () => {
    if (!(await ask("Go back to the default password, PASSWORD? Anyone signed in elsewhere is signed out, and you'll choose a new one after signing in.", { ok: "Reset", danger: true }))) return;
    try {
      // The code is written to a file in Craft Conductor's folder: proof that it's someone at this computer
      // (a tunnel can make a request look like it comes from here; it can't open the file).
      let code = "";
      if (a.reset_code !== false) {
        const made = await api("/api/auth/reset-code", { method: "POST", body: {} });
        code = await askText(t("Open this file on this computer and type the code in it (it works once, for 10 minutes):") + "\n\n" + made.file, { ok: "Reset" });
        if (code === null) return;
      }
      await api("/api/auth/reset-local", { method: "POST", body: { code } });
      toast("The password is PASSWORD again");
      showLogin();
    } catch (err) { $("#login-error").textContent = err.message; }
  } }, "Reset it to PASSWORD");
  $("#login-hint").replaceChildren(...(
    !a ? [] :
    a.managed ? ["The password is set in craft-conductor.toml under ", h("code", {}, "[web] password"), "."] :
    // (a computer without a screen: Craft Conductor made a one-time password and printed it; PASSWORD doesn't work, #291)
    a.temporary ? ["First time? Use the one-time password Craft Conductor printed when it started (it's also in ",
      h("code", {}, "first-password.txt"), " in its ", h("code", {}, ".craft-conductor"), " folder). You'll choose your own next."] :
    a.default ? ["First time? The password is ", h("strong", {}, "PASSWORD"), " (in capitals). You'll choose your own next."] :
    a.local ? ["Forgot it? ", reset, " (this works on the server's own computer)."] :
    ["Forgot it? On the server's own computer, open this page and choose \"Reset it to PASSWORD\", or run ",
      h("code", {}, "craft-conductor web-password --reset"), "."]));
  let box = $("#login-passkey");
  if (!box) { box = h("div", { id: "login-passkey", class: "login-fields" }); $("#login-hint").before(box); }
  // Someone the owner invited signs in with their username; the owner without one.
  let named = false;
  try { named = localStorage.getItem(USERNAME_KEY) === "1"; } catch (_) {}
  const showNamed = (on) => {
    named = on;
    try { if (on) localStorage.setItem(USERNAME_KEY, "1"); else localStorage.removeItem(USERNAME_KEY); } catch (_) {}
    $("#login-user-row").classList.toggle("hidden", !on);
    $("#login-label").textContent = t(on ? "Password" : pin ? "PIN" : "Password");
    toggleName.textContent = t(on ? "I'm the owner (no username)" : "Invited? Sign in with your username");
    (on ? $("#login-username") : input).focus();
  };
  const toggleName = h("button", { type: "button", class: "link-btn" });
  toggleName.addEventListener("click", () => showNamed(!named));
  fill(box, a && a.passkeys && passkeysWork() ? h("button", { type: "button", class: "btn", onclick: signInWithPasskey }, "Sign in with fingerprint or face") : null,
    toggleName,
    a && !a.local ? h("button", { type: "button", class: "btn ghost", onclick: () => showPairing("") }, "Pair with a code") : null);
  showNamed(named);
}

// ------------------------------------------------------ fingerprint and face sign-in (passkeys.py)
function passkeysWork() { return window.isSecureContext && !!window.PublicKeyCredential && !!navigator.credentials; }
function b64uOf(buf) {
  let s = "";
  for (const b of new Uint8Array(buf)) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
async function signInWithPasskey() {
  $("#login-error").textContent = "";
  try {
    const o = await api("/api/passkey/options", { method: "POST", body: {} });
    const cred = await navigator.credentials.get({ publicKey: { challenge: b64uBytes(o.challenge), rpId: o.rpId, timeout: o.timeout,
      userVerification: o.userVerification, allowCredentials: o.allowCredentials.map((c) => ({ type: c.type, id: b64uBytes(c.id) })) } });
    await api("/api/passkey/login", { method: "POST", body: { id: b64uOf(cred.rawId), client_data: b64uOf(cred.response.clientDataJSON),
      auth_data: b64uOf(cred.response.authenticatorData), signature: b64uOf(cred.response.signature) } });
    start();
  } catch (err) {
    $("#login-error").textContent = err.name === "NotAllowedError" ? t("Cancelled, or this device has no passkey for Craft Conductor.") : err.message;
  }
}
function passkeyCard() {
  const box = h("div", { class: "mb" });
  const render = (r) => {
    if (!r) { fill(box); return; }
    const add = async () => {
      try {
        const o = await api("/api/hub/passkeys/options", { method: "POST", body: {} });
        const cred = await navigator.credentials.create({ publicKey: { ...o, challenge: b64uBytes(o.challenge),
          user: { ...o.user, id: b64uBytes(o.user.id) }, excludeCredentials: o.excludeCredentials.map((c) => ({ type: c.type, id: b64uBytes(c.id) })) } });
        const done = await api("/api/hub/passkeys/add", { method: "POST", body: { name: deviceName(),
          client_data: b64uOf(cred.response.clientDataJSON), attestation: b64uOf(cred.response.attestationObject) } });
        toast("Fingerprint or face sign-in added on this device");
        render({ ...r, passkeys: done.passkeys });
      } catch (err) {
        if (err.name === "InvalidStateError") toast("This device already has one for Craft Conductor.", true);
        else if (err.name !== "NotAllowedError") toast(err.message, true);
      }
    };
    fill(box, card(["Fingerprint or face sign-in", infoTip("Works at the address it was added at (use your secure Tailscale address on phones). Changing your password removes passkeys.")],
      h("p", { class: "muted small" }, "Sign in with fingerprint, face, or screen lock instead of your password."),
      r.passkeys.length ? h("ul", { class: "list" }, r.passkeys.map((k) => h("li", {},
        h("span", { class: "grow" }, k.name, h("span", { class: "muted small" }, ` · ${k.rp_id} · ${k.last_used ? `last used ${fmtTime(k.last_used)}` : `added ${fmtTime(k.created)}`}`)),
        h("button", { class: "btn small ghost", onclick: async () => {
          const res = await act(() => api("/api/hub/passkeys/remove", { method: "POST", body: { id: k.id } }), "Removed");
          if (res) render({ ...r, passkeys: res.passkeys });
        } }, "Remove")))) : null,
      !r.allowed ? h("p", { class: "small" }, "Choose your own password first (Sign-in above).")
        : passkeysWork() ? h("button", { class: "btn", onclick: add }, "Add fingerprint or face sign-in on this device")
          : h("div", { class: "notice small" }, "Fingerprint and face sign-in need a secure address. Open Craft Conductor at localhost on this computer, or at its secure address (Craft Conductor settings → Connections → Phone app).")));
  };
  api("/api/hub/passkeys").then(render).catch(() => render(null));
  return box;
}

// A show/hide "eye" for password inputs.
function eyeToggle(input, button) {
  button.addEventListener("click", () => {
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    button.setAttribute("aria-pressed", String(show));
    button.setAttribute("aria-label", show ? "Hide password" : "Show password");
    button.title = t(show ? "Hide password" : "Show password");
    button.querySelector(".eye-open").classList.toggle("hidden", show);
    button.querySelector(".eye-shut").classList.toggle("hidden", !show);
    input.focus();
  });
}
eyeToggle($("#login-password"), $("#login-eye"));
function pwField(input) {
  const svg = (cls, d) => {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("aria-hidden", "true"); s.setAttribute("class", cls);
    for (const part of d) {
      const el = document.createElementNS("http://www.w3.org/2000/svg", part.circle ? "circle" : "path");
      for (const [k, v] of Object.entries(part.circle || { d: part })) el.setAttribute(k, v);
      s.append(el);
    }
    return s;
  };
  const btn = h("button", { type: "button", class: "eye", "aria-label": "Show password", "aria-pressed": "false", title: "Show password" },
    svg("eye-open", ["M1.5 12S5.5 4.5 12 4.5 22.5 12 22.5 12 18.5 19.5 12 19.5 1.5 12 1.5 12Z", { circle: { cx: 12, cy: 12, r: 3.2 } }]),
    svg("eye-shut hidden", ["M3 3l18 18M10.6 5.1A10.8 10.8 0 0 1 12 4.5C18.5 4.5 22.5 12 22.5 12a18 18 0 0 1-3.3 4.3M6.6 6.6C3.4 8.6 1.5 12 1.5 12S5.5 19.5 12 19.5a10 10 0 0 0 5.4-1.6M9.9 9.9a3.2 3.2 0 0 0 4.2 4.2"]));
  eyeToggle(input, btn);
  return h("div", { class: "pw-field" }, input, btn);
}

$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("#login-error").textContent = "";
  try {
    const withName = !$("#login-user-row").classList.contains("hidden");
    await api("/api/login", { method: "POST", body: { password: $("#login-password").value,
      ...(withName ? { username: $("#login-username").value.trim() } : {}) } });
    $("#login-password").value = "";
    try { sessionStorage.removeItem(PROMPT_KEY); } catch (_) {}
    start();
  } catch (err) { $("#login-error").textContent = err.message; }
});

$("#logout").addEventListener("click", async () => {
  await pushForget();
  await api("/api/logout", { method: "POST" }).catch(() => {});
  bellSignedOut(true); showLogin();
});
// There's no command window to close, so Craft Conductor is quit from here.
$("#quit").addEventListener("click", async () => {
  const running = ((hubInfo && hubInfo.servers) || []).filter((s) => s.state === "running" || s.state === "starting");
  if (!(await ask(running.length ? `Quit Craft Conductor? ${running.map((s) => s.name).join(", ")} will be stopped (players get disconnected).`
    : "Quit Craft Conductor? Open it again from its icon when you want it back.", { id: running.length ? "quit-running" : "quit", ok: "Quit" }))) return;
  try { await api("/api/hub/quit", { method: "POST", body: {} }); } catch (e) { if (!(e instanceof Unauthorized)) { toast(e.message, true); return; } }
  clearTimers();
  document.body.replaceChildren(h("div", { class: "login" }, h("div", { class: "login-card" },
    h("div", { class: "brand big" }, h("span", { class: "logo" }), "craft-conductor"),
    h("p", {}, "Craft Conductor is shutting down" + (running.length ? " and stopping your servers" : "") + "."),
    h("p", { class: "muted small" }, "You can close this tab. To use Craft Conductor again, open it from its icon."))));
});

// ------------------------------------------------------------ first-run notice
let noticeOpening = false;
async function showNotice() {
  // Guard synchronously: several status polls can call this before the fetch returns.
  if (noticeOpening || $("#notice")) return;
  noticeOpening = true;
  let n;
  try { n = await (await fetch("/api/notice", { credentials: "same-origin" })).json(); } catch (_) { n = null; }
  noticeOpening = false;
  if (!n || n.accepted || $("#notice")) return;
  clearTimers();
  const accept = !isOwner() ? h("p", { class: "small" }, "Only the owner of this Craft Conductor can accept it: ask them to sign in and do so.")
    : h("button", { class: "btn primary", onclick: async () => {
    try {
      await api("/api/notice/accept", { method: "POST", body: { version: n.version } });
      $("#notice").remove();
      route();
    } catch (e) { if (!(e instanceof Unauthorized)) toast(e.message, true); }
  } }, "I understand and accept");
  const decline = h("button", { class: "btn ghost", onclick: async () => {
    await api("/api/logout", { method: "POST" }).catch(() => {});
    $("#notice").remove();
    showLogin();
  } }, "Decline and sign out");
  document.body.append(h("div", { class: "modal-backdrop", id: "notice", role: "dialog", "aria-modal": "true", "aria-labelledby": "notice-title" },
    h("div", { class: "modal" },
      h("h2", { id: "notice-title" }, n.title),
      h("ul", { class: "notice-points" }, n.points.map((p) => h("li", {}, p))),
      h("p", { class: "muted small" }, "The Minecraft server won't start until this is accepted. You can read it again under Settings → About."),
      h("div", { class: "row" }, accept, decline))));
  (isOwner() ? accept : decline).focus();
}

// ------------------------------------------------------------ sign-in settings
const AUTH_MODES = [
  ["password", "Password", "At least 4 characters."],
  ["pin", "PIN", "4 to 8 digits. Quick to type on a phone."],
];
// What a new password or PIN needs, ticked off as it's typed (webauth.validate and, with remote
// access on, webauth.STRONG_RULES: the server checks the same).
function requirements(pin, strongRequired, secret, again) {
  const rules = pin ? [["4 to 8 digits", (p) => /^\d{4,8}$/.test(p)]]
    : strongRequired ? [["12 or more characters", (p) => p.length >= 12], ["an uppercase letter", (p) => /[A-Z]/.test(p)],
      ["a lowercase letter", (p) => /[a-z]/.test(p)], ["a special character (like ! ? # %)", (p) => /[^A-Za-z0-9\s]/.test(p)]]
      : [["4 or more characters", (p) => p.length >= 4], ["not PASSWORD", (p) => p.length > 0 && p !== "PASSWORD"]];
  rules.push(["both boxes the same", (p) => p.length > 0 && p === again.value]);
  const list = h("ul", { class: "checklist small", "aria-live": "polite" });
  const update = () => fill(list, rules.map(([text, ok]) => {
    const met = ok(secret.value);
    return h("li", { class: met ? "ok-text" : "muted" }, h("span", { "aria-hidden": "true" }, met ? "✓ " : "• "), t(text),
      h("span", { class: "sr-only" }, met ? ` (${t("done")})` : ""));
  }));
  secret.addEventListener("input", update);
  again.addEventListener("input", update);
  update();
  return h("div", { class: "requirements" }, h("p", { class: "small" }, t(pin ? "Your PIN needs:" : "Your password needs:")), list,
    !pin && !strongRequired ? h("p", { class: "muted small" }, t("For phones and other computers later, it must be strong: at least 12 characters, with uppercase, lowercase and a special character.")) : null);
}
async function showSecurity(firstTime = false) {
  if ($("#security")) return;
  let local = false, strongRequired = false;
  try {
    const a = await (await fetch("/api/auth", { credentials: "same-origin" })).json();
    local = !!a.local; strongRequired = !!a.strong_required;
  } catch (_) { /* offline: the server still checks */ }
  if ($("#security")) return;
  let mode = hubInfo && hubInfo.auth && !hubInfo.auth.default ? hubInfo.auth.mode : "password";
  if (mode === "pin" && (!local || strongRequired)) mode = "password";  // PINs only work on the server's own computer
  const close = () => { const m = $("#security"); if (m) m.remove(); };
  const box = h("div", { class: "modal compact" });
  const render = (error) => {
    const pin = mode === "pin";
    const kind = pin ? "PIN" : "password";
    const extra = pin ? { inputmode: "numeric", maxlength: 8, autocomplete: "off" } : { autocomplete: "new-password" };
    const secret = h("input", { type: "password", ...extra });
    const again = h("input", { type: "password", ...extra });
    const save = async (e) => {
      e.preventDefault();
      if (secret.value !== again.value) return render(`The two ${kind}s don't match.`);
      try {
        await api("/api/auth/change", { method: "POST", body: { mode, secret: secret.value } });
        close();
        toast(`Your new ${kind} is saved`);
        refreshStatus();
      } catch (err) { if (!(err instanceof Unauthorized)) render(err.message); }
    };
    fill(box,
      h("h2", { id: "security-title" }, firstTime ? "Choose your own password" : "Sign-in"),
      firstTime ? h("p", {}, hubInfo && hubInfo.auth && hubInfo.auth.temporary
        ? "You're signed in with the one-time password Craft Conductor made when it first started. Choose your own to protect this control panel."
        : "You're signed in with the default password, PASSWORD, which anyone could guess. Pick how you'd like to protect this control panel.") : null,
      h("div", { class: "choices" }, AUTH_MODES.map(([m, label, desc]) => h("button", {
        type: "button", class: "choice" + (mode === m ? " selected" : ""), disabled: m === "pin" && (!local || strongRequired),
        onclick: () => { mode = m; render(); },
      }, h("strong", {}, label), h("span", { class: "small muted" }, m === "pin" && strongRequired ? "Not with remote access on."
        : m === "pin" && !local ? "Only available on the server's own computer." : m === "password" && strongRequired ? "A strong one: see below." : desc)))),
      h("form", { class: "mt", onsubmit: save },
        h("div", { class: "grid" }, h("label", {}, `New ${kind}`, pwField(secret)), h("label", {}, `Type it again`, pwField(again))),
        requirements(pin, strongRequired, secret, again),
        h("p", { class: "error" }, error || ""),
        h("div", { class: "row" },
          h("button", { class: "btn primary", type: "submit" }, "Save"),
          h("button", { class: "btn ghost", type: "button", onclick: () => {
            if (firstTime) { try { sessionStorage.setItem(PROMPT_KEY, "1"); } catch (_) {} }
            close();
          } }, firstTime ? "Not now" : "Cancel")),
        h("p", { class: "muted small" }, "Everyone else is signed out when this changes. Forgot it later? Run ",
          h("code", {}, "craft-conductor web-password --reset"), " on the server.")));
    const first = box.querySelector("input");
    if (first) first.focus();
  };
  render();
  document.body.append(h("div", { class: "modal-backdrop", id: "security", role: "dialog", "aria-modal": "true", "aria-labelledby": "security-title" }, box));
}
function promptDismissed() { try { return !!sessionStorage.getItem(PROMPT_KEY); } catch (_) { return false; } }

// ------------------------------------------------------------ craft-conductor self-update
// The running Craft Conductor (selfupdate.Updater) is the one source of truth about its update:
// hubInfo.self_update is null (nothing newer is known) or the release with its `phase` (available,
// downloading, installing, restarting, failed), whether Later was pressed (`deferred`, which lasts
// until Craft Conductor restarts) and the last failure. This page only shows what it is told.
//   * the prompt appears by itself only for an `available`, not deferred update;
//   * the red dots show while any update is known, Later or not;
//   * "Update now" swaps the prompt for the update screen at once, and that screen follows the update
//     through the restart and reloads this same tab when the new version answers.
const OLD_DISMISS_KEY = "craft-conductor-dismissed-update";  // (earlier versions remembered Later for good)
try { localStorage.removeItem(OLD_DISMISS_KEY); } catch (_) { /* private mode */ }
const UPDATE_MARK = "craft-conductor-updating";  // this tab's: {from, to} while an update is under way
const RESTART_TIMEOUT_MS = 5 * 60 * 1000;        // how long the restart may take: servers stop first, and a new copy that doesn't come up is replaced by the old one after 3 minutes (rollback.py)
const UPDATE_STAGES = [["preparing", "Preparing update"], ["downloading", "Downloading update"], ["verifying", "Verifying update"],
  ["installing", "Installing update"], ["checking", "Checking the new version"], ["restarting", "Restarting Craft Conductor"]];
let updateWatch = null;  // the update screen's state, while it's open

// The red dot: Craft Conductor settings → About & updates → Check for Craft Conductor updates.
function updateDot(label = "A Craft Conductor update is available") {
  return h("span", { class: "update-dot" + (hubInfo && hubInfo.self_update ? "" : " hidden"), "data-update-dot": "", role: "img", "aria-label": label });
}
function updateDots() {
  const on = !!(hubInfo && hubInfo.self_update);
  for (const el of document.querySelectorAll("[data-update-dot]")) el.classList.toggle("hidden", !on);
}
function updateMark() { try { return JSON.parse(sessionStorage.getItem(UPDATE_MARK) || "null"); } catch (_) { return null; } }
function setUpdateMark(m) { try { if (m) sessionStorage.setItem(UPDATE_MARK, JSON.stringify(m)); else sessionStorage.removeItem(UPDATE_MARK); } catch (_) { /* private mode */ } }

function releaseBlurb(u) {  // a line or two of what's new (text only: it comes from the release page)
  const text = String(u.notes || "").replace(/[#*`>_\[\]]+/g, "").replace(/\s+/g, " ").trim();
  return text.length > 220 ? text.slice(0, 220).replace(/\s\S*$/, "") + "…" : text;
}

// Called with each fresh look at the update. `manual`: the person asked (Check for Craft Conductor
// updates): offer it even if Later was pressed.
function offerSelfUpdate(u, manual = false) {
  if (!u || !u.in_progress) closeToast("update-elsewhere");
  if (!u) return;
  if (u.in_progress) {
    if (updateMark()) watchUpdate(u.version, u.current, u);  // (this tab asked for it, and was reloaded)
    else updateElsewhere(u);                                 // (someone else did: this page offers to reload when it's done)
    return;
  }
  if (updateWatch) return;
  if (!manual && (u.phase !== "available" || u.deferred)) return;
  const blurb = releaseBlurb(u);
  if (!document.getElementById("self-update")) bellNote(`Craft Conductor ${u.version}${u.prerelease ? " (beta)" : ""} is available`, { sid: null, key: `self-update:${u.version}` });
  stickyToast("self-update", [
    h("strong", {}, `Craft Conductor ${u.version}${u.prerelease ? " (beta)" : ""} is available`),
    h("div", { class: "small muted" }, `You have ${u.current}. `, u.url ? h("a", { href: u.url, target: "_blank", rel: "noopener noreferrer" }, "What's new ↗") : null),
    blurb ? h("div", { class: "small mt-s" }, blurb) : null,
    u.can_install ? h("p", { class: "small" }, "Craft Conductor installs the update, stops your Minecraft servers cleanly (with a 1-minute warning if players are online) and restarts on the new version. This page reconnects by itself; you'll need to sign in again.") : null,
    u.can_install ? null : h("div", { class: "small" }, u.reason),
    u.failure ? h("div", { class: "small bad-text" }, `The last attempt failed: ${u.failure.message}`) : null,
    h("div", { class: "row mt-s" },
      u.can_install ? h("button", { class: "btn primary small", onclick: () => startSelfUpdate(u) }, "Update now") : null,
      h("button", { class: "btn small", onclick: () => deferSelfUpdate(u) }, "Later")),
  ]);
}

// Later: no automatic prompt until Craft Conductor is restarted (Craft Conductor remembers that, not this page).
async function deferSelfUpdate(u) {
  closeToast("self-update");
  try {
    const r = await api("/api/self-update/later", { method: "POST", body: { version: u.version } });
    if (hubInfo) hubInfo.self_update = r.self_update;
  } catch (e) { if (!(e instanceof Unauthorized) && !(e instanceof TypeError)) toast(e.message, true); }  // (TypeError: Craft Conductor isn't answering, as when a restart failed)
  updateDots();
}

// Another browser or computer is updating Craft Conductor: say so (this page keeps working until the
// service restarts), and offer the new version when it's running (see noteServer).
function updateElsewhere(u) {
  const label = (UPDATE_STAGES.find(([k]) => k === u.stage) || UPDATE_STAGES[0])[1];
  const text = `Craft Conductor is being updated from another device (${label.toLowerCase()}…). This page offers the new version when it's ready.`;
  const box = document.getElementById("update-elsewhere");
  if (box) { box.querySelector("span").textContent = t(text); return; }
  bellNote("Craft Conductor is being updated from another device.", { sid: null, key: `update-elsewhere:${u.version}` });
  stickyToast("update-elsewhere", [h("span", {}, text)], { blocking: false });
}

// What this page knows of the running copy: the version it was loaded from, and how the last update ended.
// A different version means Craft Conductor was updated (by someone else, or at the keyboard): the person
// is asked to launch it, and the page reloads only when they accept. A last update that didn't work is
// said once, with the version that's running (the old one, put back). `last`: {ok, reverted, from, to, at}.
let loadedVersion = null, seenUpdateAt = 0;
function noteServer(version, last) {
  if (!version) return;
  const at = last ? last.at || 0 : 0;
  if (loadedVersion === null) { loadedVersion = version; seenUpdateAt = at; return; }
  if (updateWatch) return;  // (the update screen is following it)
  if (at > seenUpdateAt) {
    seenUpdateAt = at;
    if (last.ok === false) announceUpdateFailed(last);
  }
  if (version !== loadedVersion) offerLaunch(version);
}
function osNotify(title, body, tag, key = tag) {  // (a notification from the browser, when this one is set up for them and the page is in the background)
  const prefs = notifyPrefs();
  if (!document.hidden || !prefs || !prefs.on || !prefs.update || !("Notification" in window) || Notification.permission !== "granted") return;
  try {
    const n = new Notification(title, { body, icon: "/icon.png", tag });
    n.onclick = () => { window.focus(); n.close(); };
    bellNote(title, { more: body, sid: null, from: "browser", key: `browser:${key}` });
  } catch (_) { /* not allowed */ }
}
function offerLaunch(version) {
  osNotify("Craft Conductor has been updated", "Click to launch the new version.", "cc-updated", `cc-updated:${version}`);
  bellNote(`Craft Conductor has been updated to ${version}`, { sid: null, key: `self-updated:${version}` });
  stickyToast("self-updated", [
    h("strong", {}, `Craft Conductor has been updated to ${version}`),
    h("p", { class: "small" }, "Launch the new version to keep using Craft Conductor. This page reloads, and you may need to sign in again."),
    h("div", { class: "row mt-s" }, h("button", { class: "btn primary small", onclick: () => location.reload() }, "Launch the new version")),
  ]);
}
function updateFailedText(last) {
  return `The update to Craft Conductor ${last.to} didn't work` + (last.reverted ? `, so Craft Conductor ${last.from} is back.` : ".");
}
function announceUpdateFailed(last) {
  toast(updateFailedText(last), true);
  osNotify("The Craft Conductor update didn't work", updateFailedText(last), "cc-update-failed");
}
async function versionWatch() {  // (also while signed out: this is public and small)
  if (updateWatch || uninstalling) return;
  try {
    const a = await (await fetch("/api/auth", { credentials: "same-origin", cache: "no-store" })).json();
    noteServer(a.version, a.last_update);
  } catch (_) { /* not answering: nothing to say */ }
}
setInterval(versionWatch, 15000);

// Update now: the prompt goes and the update screen takes its place at once; Craft Conductor starts
// the update once, however many times this is pressed (or from however many browsers).
async function startSelfUpdate(u) {
  if (updateWatch) return;
  closeToast("self-update");
  const w = watchUpdate(u.version, u.current, { phase: "downloading", stage: "preparing" }, false);
  try {
    await api("/api/self-update/apply", { method: "POST", body: { version: u.version } });
  } catch (e) {
    if (e instanceof Unauthorized) { closeUpdateScreen(w); return; }
    updateFailed(w, e.message, null);  // (refused: nothing was started)
    return;
  }
  updateTick(w);
}

// The update screen. Returns its state; `poll` false waits for the caller to start polling.
function watchUpdate(expected, from, u, poll = true) {
  if (updateWatch) return updateWatch;
  const w = updateWatch = { expected, from, steps: [], down: false, lostAt: null, timer: null, closed: false,
    resultBefore: (hubInfo && hubInfo.update_result && hubInfo.update_result.at) || 0, box: h("div", { class: "modal compact toast-dialog update-screen" }) };
  w.overlay = h("div", { class: "modal-backdrop blur", id: "self-updating", role: "alertdialog", "aria-modal": "true", "aria-labelledby": "self-updating-title" }, w.box);
  document.body.append(w.overlay);
  setUpdateMark({ from, to: expected });
  paintUpdate(w, u);
  if (poll) updateTick(w);
  return w;
}

function stepNote(w, text) {  // what the page saw, for "View update log" when Craft Conductor itself can't say
  if (w.steps[w.steps.length - 1] && w.steps[w.steps.length - 1].text === text) return;
  w.steps.push({ at: new Date(), text });
}

function paintUpdate(w, u) {
  const stage = (u && u.stage) || "preparing";
  const known = UPDATE_STAGES.findIndex(([k]) => k === stage);
  const label = (UPDATE_STAGES[known] || UPDATE_STAGES[0])[1];
  const p = u && u.progress && u.progress.total ? u.progress : null;  // (only when Craft Conductor really knows the size)
  stepNote(w, label);
  const key = `${stage}|${p ? Math.floor(100 * p.done / p.total) : ""}`;
  if (w.view === key) return;  // (nothing new to show: leave the screen alone)
  w.view = key;
  fill(w.box,
    h("h2", { id: "self-updating-title" }, "Updating Craft Conductor…"),
    h("p", { class: "small muted" }, `${w.from} → ${w.expected}`),
    h("p", { id: "self-updating-stage", role: "status", "aria-live": "polite" }, label + "…",
      p ? ` ${Math.min(100, Math.floor(100 * p.done / p.total))}%` : ""),
    p ? h("progress", { max: p.total, value: p.done, "aria-label": "Downloading update" }) : h("progress", { "aria-label": label }),
    h("ul", { class: "update-steps small" }, UPDATE_STAGES.map(([k, text], i) =>
      h("li", { class: i < known ? "done" : i === known ? "now" : "", "aria-current": i === known ? "step" : null }, (i < known ? "✓ " : i === known ? "› " : "· ") + text))),
    h("p", { class: "small muted" }, "Keep this page open: it reconnects by itself once the new version is running."));
}

function paintRestarting(w, waitedSeconds) {
  stepNote(w, "Restarting Craft Conductor (waiting for it to answer)");
  const key = `restarting|${Math.floor(waitedSeconds / 5)}`;
  if (w.view === key) return;
  w.view = key;
  fill(w.box,
    h("h2", { id: "self-updating-title" }, "Restarting Craft Conductor…"),
    h("p", { class: "small muted" }, `${w.from} → ${w.expected}`),
    h("p", { id: "self-updating-stage", role: "status", "aria-live": "polite" }, "Waiting for the new version to start…"),
    h("progress", { "aria-label": "Restarting Craft Conductor" }),
    h("p", { class: "small muted" }, `Your servers are stopped first, which can take a minute. This page reconnects by itself${waitedSeconds > 20 ? ` (waiting ${waitedSeconds} s)` : ""}.`));
}

// The update didn't work. `log`: lines Craft Conductor kept (null: only what this page saw).
// `restart`: it was installed but the new copy didn't answer (so: Retry connection, not Try again).
function updateFailed(w, message, log, restart = false, reverted = false) {
  if (w.closed) return;
  clearTimeout(w.timer);
  w.view = "failed";
  stepNote(w, `Failed: ${message}`);
  const lines = log && log.length ? log : w.steps.map((x) => `${x.at.toLocaleTimeString()} ${x.text}`);
  const how = h("div", { class: "hidden small", id: "update-manual" },
    h("p", {}, "Close any Craft Conductor window that's still open, then start Craft Conductor again the way you usually do (the shortcut or program you opened it with, or ",
      h("code", {}, "craft-conductor start"), "). Then press Retry connection."));
  const logBox = h("pre", { class: "hidden update-log small", id: "update-log" }, lines.join("\n"));
  const toggle = (el) => el.classList.toggle("hidden");
  fill(w.box,
    h("h2", { id: "self-updating-title" }, restart ? "Craft Conductor could not restart after the update." : "The update didn't finish."),
    h("p", {}, message),
    restart ? null : h("p", { class: "small muted" }, `Craft Conductor ${w.from} ${reverted ? "was put back and " : ""}is still running. You can try again, or keep using it.`),
    h("div", { class: "row mt-s" },
      restart
        ? h("button", { class: "btn primary small", onclick: () => retryConnection(w) }, "Retry connection")
        : h("button", { class: "btn primary small", onclick: () => retryUpdate(w) }, "Try again"),
      h("button", { class: "btn small", onclick: () => toggle(logBox) }, "View update log"),
      restart ? h("button", { class: "btn small", onclick: () => toggle(how) }, "Restart Craft Conductor manually") : null,
      h("button", { class: "btn small ghost", onclick: () => dismissUpdateFailure(w) }, "Close")),
    how, logBox);
}

function closeUpdateScreen(w) {
  w.closed = true;
  clearTimeout(w.timer);
  w.overlay.remove();
  if (updateWatch === w) updateWatch = null;
  setUpdateMark(null);
}
// Close after a failure: don't prompt again by itself (the dots stay, and so does "Check for updates").
async function dismissUpdateFailure(w) {
  closeUpdateScreen(w);
  if (hubInfo && hubInfo.self_update) await deferSelfUpdate(hubInfo.self_update);
}
function retryUpdate(w) {
  const u = hubInfo && hubInfo.self_update;
  closeUpdateScreen(w);
  if (u) startSelfUpdate(u);
}
function retryConnection(w) {
  w.lostAt = Date.now();
  paintRestarting(w, 0);
  updateTick(w);
}

// One look at the service: is it the expected version yet? (Craft Conductor itself says what "expected"
// means: ?expected= is compared there, so 0.25.0-beta.1 and 0.25.0b1 are the same version.)
async function updateTick(w) {
  if (w.closed) return;
  clearTimeout(w.timer);
  const q = "?expected=" + encodeURIComponent(w.expected);
  let state = null, up = false, matches = false, version = null, last = null;
  try {
    const res = await fetch("/api/self-update" + q, { credentials: "same-origin", cache: "no-store", headers: { "X-CRAFT-CONDUCTOR": "1" } });
    up = true;
    if (res.ok) {
      const d = await res.json();
      version = d.version; matches = !!d.matches; state = d.self_update || null; last = d.update_result || null;
    } else {  // answering, but not saying (the restart signed everyone out): the sign-in page says which version it is
      const d = await (await fetch("/api/auth" + q, { credentials: "same-origin", cache: "no-store" })).json();
      version = d.version; matches = !!d.matches; last = d.last_update || null;
    }
  } catch (_) { /* not answering: restarting */ }
  if (w.closed) return;
  if (matches) { finishUpdate(w); return; }
  const again = (ms) => { w.timer = setTimeout(() => updateTick(w), ms); };
  if (!up) {
    w.down = true;
    if (!w.lostAt) w.lostAt = Date.now();
    const waited = Math.round((Date.now() - w.lostAt) / 1000);
    if (waited * 1000 > RESTART_TIMEOUT_MS) { updateFailed(w, "The new version didn't answer in time.", null, true); return; }
    paintRestarting(w, waited);
    again(1500);
  } else if (state && state.in_progress) {
    paintUpdate(w, state);
    again(1000);
  } else if (state && state.phase === "failed") {
    updateFailed(w, state.error || "The update failed.", state.failure && state.failure.log, false, !!(state.failure && state.failure.reverted));
  } else if (w.down && last && last.ok === false && (last.at || 0) > w.resultBefore) {
    finishReverted(w, last);  // the new version didn't come up, and the old one was put back
  } else if (w.down) {  // it came back, but not as the new version
    updateFailed(w, `Craft Conductor started again, but it's still version ${version}, not ${w.expected}.`, null, true);
  } else if (state) {   // answering, nothing under way, no failure: it ended without installing
    updateFailed(w, "The update stopped before it was installed.", null, false);
  } else {              // (signed out, or nothing to say yet: keep looking)
    again(1500);
  }
}

// The update didn't work and the old version is back: this same tab reloads into it and says so.
function finishReverted(w, last) {
  w.closed = true;
  setUpdateMark({ failed: true, from: last.from, to: last.to, reverted: !!last.reverted });
  fill(w.box, h("h2", { id: "self-updating-title" }, "The update didn't work"),
    h("p", { role: "status" }, `Craft Conductor ${last.from} is back. Opening it…`));
  location.reload();
}

// The new version is answering: this same tab goes to it (no new tab, no new history entry).
function finishUpdate(w) {
  w.closed = true;
  fill(w.box, h("h2", { id: "self-updating-title" }, "Craft Conductor is updated"), h("p", { role: "status" }, `Opening version ${w.expected}…`));
  location.reload();  // (this tab, not a new one; location.replace of the same address would only move to its #fragment)
}

// Which versions Craft Conductor offers to update to: stable (the default) or betas too.
function updateChannelPicker(current) {
  const sel = h("select", { "aria-label": "Craft Conductor updates", onchange: async () => {
    const r = await act(() => api("/api/self-update/channel", { method: "POST", body: { channel: sel.value } }),
      sel.value === "beta" ? "You'll be offered beta versions too" : "You'll only be offered stable versions");
    if (!r) { sel.value = current || "stable"; return; }
    current = r.channel;
    closeToast("self-update");
    updateDots();
    offerSelfUpdate(r.self_update, true);
  } },
    h("option", { value: "stable" }, "Stable versions only (recommended)"),
    h("option", { value: "beta" }, "Beta versions too (early, less tested)"));
  sel.value = current || "stable";
  return h("label", { class: "mt-s" }, "Updates", sel,
    h("span", { class: "muted small" }, "Every update is checked against the checksum published with it before it's installed, and Craft Conductor never goes back to an older version: after leaving beta, the next update is the next stable version."));
}

// ------------------------------------------------------------- first-time guide
// Someone new (roadmap 43) is walked through the normal pages: New server one section at a time
// (views.setup), then hints on the new server's Friends page. It shows by itself once (Show all
// options turns it off), and Help or the Servers page start it again.
let guideOffered = false;
const guideOn = () => !!(hubInfo && hubInfo.guide && hubInfo.guide.active);
// Changes to the guide, counted: a refresh asked before one answers with the guide as it was, so it keeps
// the newer one (or Show all options could bring the guide back a moment later).
let guideChanges = 0;
async function guideAct(action, extra = {}) {
  guideChanges++;
  const r = await api("/api/hub/guide", { method: "POST", body: { action, ...extra } }).catch(() => null);
  guideChanges++;
  if (r && hubInfo) hubInfo.guide = r;
  return r;
}
async function loadHub(url = "/api/hub") {
  const changes = guideChanges;
  const hb = await api(url);
  if (changes !== guideChanges && hubInfo && hubInfo.guide) hb.guide = hubInfo.guide;
  return hb;
}
function offerGuide(hb) {
  const g = hb.guide;
  if (!g || g.asked || guideOffered || (hb.role && hb.role !== "owner")) return;
  if ($("#security") || $("#notice") || $("#locations") || (hb.locations && !hb.locations.chosen && hb.locations.choosable && !hb.single)) {
    setTimeout(() => hubInfo && offerGuide(hubInfo), 1500);
    return;
  }
  guideOffered = true;
  guideAct("start").then((r) => { if (r && ["servers", "new"].includes(currentName)) openGuided(); });
}
function hideGuide() { guideOffered = false; }  // (signed out: offered again once signed in, if still unasked)
function openGuided() {
  setupState.guideAt = "quick";
  if (currentName === "new" && current && current.refresh) current.refresh(); else location.hash = "#new";
}
async function startGuide() {
  if (await guideAct("start")) openGuided();
}
// A hint on the new server's Friends page while the guide is on, until Got it (the last one ends it).
function guideHint(id, text, tip) {
  const g = hubInfo && hubInfo.guide;
  if (!guideOn() || !g.made || (g.hints || []).includes(id)) return null;
  const box = h("div", { class: "guide-hint", role: "note" }, ccSvg("compass", "cc-inline-icon"), h("strong", {}, text), infoTip(tip),
    h("button", { type: "button", class: "btn small", onclick: async () => { box.remove(); await guideAct("hint", { hint: id }); } }, "Got it"));
  return box;
}

// Warnings about this computer (health.py): little disk space, the CPU busy for minutes, memory
// running out. Above every page while they last; Hide hides one until it changes.
let healthShown = "";
const healthHidden = new Set();
function renderHealth(warnings) {
  const show = warnings.filter((w) => !healthHidden.has(w.id + w.title));
  const key = JSON.stringify(show);
  if (key === healthShown) return;
  healthShown = key;
  let box = $("#health");
  if (!show.length) { if (box) box.remove(); return; }
  if (!box) { box = h("div", { id: "health", class: "health", role: "status" }); $("#stage").before(box); }
  fill(box, show.map((w) => h("div", { class: `notice small ${w.level === "bad" ? "bad" : "warn"} row` },
    h("div", { class: "grow" }, h("strong", {}, t(w.title)), " ", h("span", {}, t(w.detail))),
    h("button", { class: "btn small ghost", onclick: () => { healthHidden.add(w.id + w.title); renderHealth(warnings); } }, "Hide"))));
}

// This tab reloaded itself into the new version: say so once. (A mark left by an update that never
// happened is dropped.)
function settleUpdateMark(hb) {
  const m = updateMark();
  if (!m || updateWatch || (hb.self_update && hb.self_update.in_progress)) return;
  setUpdateMark(null);
  if (m.failed) toast(updateFailedText(m), true);  // (m: {from, to, reverted}, like the result it came from)
  else if (hb.version === m.to) toast(`Craft Conductor is updated to ${hb.version}`);
}

// ------------------------------------------------------------------- status
async function refreshStatus() {
  // (only the servers' messages newer than the bell has: #241)
  try { hubInfo = await loadHub(bell.noticed ? `/api/hub?notices_since=${bell.noticed}` : "/api/hub"); } catch (e) {
    if (!(e instanceof Unauthorized)) { $("#state-pill").textContent = t("reconnecting"); $("#state-pill").className = "pill"; }
    return;
  }
  const hb = hubInfo;
  bellSignedIn(hb);
  noteRecovered(hb.recovered);
  noteNotices(hb.notices);
  styleSignedIn(hb);
  chimeFor(hb.servers);
  $("#version").textContent = "v" + hb.version + " beta";
  $("#version").title = t("Craft Conductor is in beta: expect some rough edges, and keep backups.");
  $("#quit").classList.toggle("hidden", !!hb.single || (hb.role && hb.role !== "owner"));
  document.body.classList.toggle("viewer", !!server && !can("server.power"));  // no Start, Stop or Restart for them
  if (!hb.notice_accepted) { showNotice(); return; }
  noteServer(hb.version, hb.update_result);
  updateDots();
  settleUpdateMark(hb);
  offerSelfUpdate(hb.self_update);
  if (hb.auth && hb.auth.default && !hb.auth.managed && !promptDismissed()) showSecurity(true);
  offerLocations(hb);  // (where files go: once, after the password)
  offerGuide(hb);
  renderHealth(hb.health || []);
  if (hb.single && !server && hb.servers.length === 1) { location.hash = `#s/${hb.servers[0].id}/dashboard`; return; }
  renderNav();
  if (!server) {
    if (current && current.onHub) current.onHub(hb);
    return;
  }
  const want = server;
  let s;
  try { s = await api("/api/status"); } catch (e) {
    if (e instanceof Unauthorized) return;
    if (/no server with that id/.test(e.message)) { toast(e.message, true); location.hash = "#servers"; }
    return;
  }
  if (want !== server) return;  // switched servers meanwhile
  status = s;
  const pill = $("#state-pill");
  if (pill.textContent !== t(s.state)) pill.textContent = t(s.state);  // (a status region: said again on every change, #217)
  pill.className = "pill " + s.state;
  const srvMain = s.motd || s.id;
  const srvSub = s.minecraft ? ` · Minecraft ${s.minecraft} · ${s.loader}` : " · not installed yet";
  fill($("#server-title"), h("span", { class: "server-name-main" }, srvMain), h("span", { class: "server-name-sub" }, srvSub));
  const busy = !!s.job;
  $("#job").classList.toggle("hidden", !busy);
  $("#job-name").textContent = busy ? s.job.name + "…" : "";
  $("#btn-start").disabled = busy || s.state !== "stopped" || s.setup_pending;
  $("#btn-stop").disabled = (busy && !s.job.can_stop) || s.state === "stopped";  // (a restart giving players their minute can be stopped, #205)
  $("#btn-restart").disabled = busy || s.state !== "running";
  const dot = $("#nav-update-dot");
  if (dot) dot.classList.toggle("hidden", !(s.update && !s.update.up_to_date && s.update.target));

  if (s.last_job && s.last_job.finished !== lastJobSeen) {
    if (lastJobSeen !== null) toast(`${s.last_job.name}: ${s.last_job.message}`, !s.last_job.ok);
    lastJobSeen = s.last_job.finished;
    if (current && current.onJobDone) current.onJobDone();
  } else if (lastJobSeen === null) {
    lastJobSeen = s.last_job ? s.last_job.finished : 0;
  }
  document.body.classList.toggle("setup-mode", !!s.setup_pending);
  if (s.setup_pending && currentName !== "setup") { location.hash = link("setup"); return; }
  if (!s.setup_pending && currentName === "setup" && !s.job) { setupFinished(); return; }
  if (current && current.onStatus) current.onStatus(s);
}

// Before starting a server: does it fit in this computer's memory next to the running ones?
// (limits.py) Asks when it doesn't; the server still starts if the person says so.
async function memoryOkToStart(sid, name) {
  const plan = await api(`/api/hub/memory?adding=${encodeURIComponent(sid)}`).catch(() => null);
  if (plan && plan.fits && plan.fits_free === false) {  // (other programs use much of it now, #187)
    return ask(t("Start {name}? It would be given {gb} GB of memory, and only {free} GB is free on this computer now: other programs use the rest.")
      .replace("{name}", name).replace("{gb}", plan.adding_gb).replace("{free}", plan.available_gb)
      + "\n\n" + t("It may slow right down, or Windows may fill the disk making room. Close other programs, or give the server less memory (Settings → Memory)."),
    { ok: "Start anyway", id: "memory-start" });
  }
  if (!plan || plan.fits || !plan.total_gb) return true;
  return ask(t("Start {name}? The servers would be given {after} GB of memory, and this computer has {total} GB.")
    .replace("{name}", name).replace("{after}", plan.after_gb).replace("{total}", plan.total_gb)
    + "\n\n" + t("It may slow right down, or a server may crash. Give servers less memory (Settings → Memory), or stop one first."),
  { ok: "Start anyway", id: "memory-start" });
}
// Start, Stop and Restart count once per press: the button is off from the moment it's pressed, so a
// double-click's second press does nothing (rather than a "busy: start is running" error), and the
// status (refreshed every 2 seconds anyway) then says what can be pressed.
function pressOnce(handler) {
  return async (e) => {
    const btn = e.currentTarget;
    if (btn.disabled) return;
    btn.disabled = true;
    try { await handler(); } finally { refreshStatus(); }
  };
}
$("#btn-start").addEventListener("click", pressOnce(async () => {
  if (!server || await memoryOkToStart(server, (status && (status.motd || status.id)) || server)) {
    const keep = server ? await startChoice(server) : {};  // (outside the Schedule's hours: how long to keep it on)
    if (keep) await act(() => api("/api/server/start", { method: "POST", body: keep }));
  }
}));
// Stopping asks only when someone is connected (nobody to disconnect otherwise), from here and from a server's card alike.
// When the number isn't known (the page has just loaded), it asks.
async function confirmStop(players, name = null) {
  if (players === 0) return true;
  return ask(!name ? "Stop the server? Players will be disconnected."
    : typeof players === "number" ? `Stop ${name}? ${players} player(s) will be disconnected.` : `Stop ${name}? Players will be disconnected.`,
  { id: "stop-server", ok: "Stop" });
}
$("#btn-stop").addEventListener("click", pressOnce(async () => {
  const here = ((hubInfo && hubInfo.servers) || []).find((s) => s.id === server);
  if (await confirmStop(here ? here.players : undefined)) await act(() => api("/api/server/stop", { method: "POST" }));
}));
// With players on, it asks first: Yes warns them in game and restarts a minute later, No leaves the server
// running (#205). Nobody on: straight away. (When the number isn't known yet, it asks.)
$("#btn-restart").addEventListener("click", pressOnce(async () => {
  const here = ((hubInfo && hubInfo.servers) || []).find((s) => s.id === server);
  if (here && here.players === 0) return act(() => api("/api/server/restart", { method: "POST" }));
  if (!(await ask("Players online. Do you want to give them a minute warning and restart?", { ok: "Yes", cancel: "No" }))) return;
  await act(() => api("/api/server/restart", { method: "POST", body: { warn: true } }),
    "The players were told \"Server restarting in 60 seconds\"");
}));

// -------------------------------------------------------------------- views
const views = {};

// A live server console: output plus a command box, on the Dashboard (`tools`: buttons at the top right of its card).
const CONSOLE_VIEW_KEY = "craft-conductor-console-view";
function consolePanel({ compact = false, tools = null, activity = null } = {}) {
  const out = h("div", { class: "console cc-terminal-box" + (compact ? " compact" : ""), role: "log", "aria-label": "Server console", "aria-live": "off", tabindex: "0" });  // (read on purpose, not aloud by itself: #238)
  const input = h("input", { placeholder: "Type a server command, e.g. say hello  (↑/↓ for history)", autocomplete: "off",
    "aria-label": "Server command" });
  const history = []; let hi = 0; let seq = 0;

  const cls = (line) => line.user ? "l-user" : /\/(ERROR|FATAL)\]|Exception/.test(line.text) ? "l-error cc-log-error" : /\/WARN\]/.test(line.text) ? "l-warn cc-log-warning" : /Done \(|joined the game|Server ready/i.test(line.text) ? "cc-log-success" : "";
  const poll = oneAtATime(async () => {  // (also right after a command is sent)
    if (!can("logs.view")) return;  // (reading the console is a permission of its own)
    const r = await api(`/api/console?since=${seq}`).catch(() => null);
    if (!r || !r.lines.length) return;
    const stick = out.scrollHeight - out.scrollTop - out.clientHeight < 40;
    seq = r.last;
    const frag = document.createDocumentFragment();
    for (const l of r.lines) {
      const stamp = l.text.match(/^\[[0-9: .-]+\]/);
      frag.append(h("div", { class: "cc-log-line " + cls(l) },
        stamp ? h("span", { class: "cc-log-timestamp" }, stamp[0]) : null,
        stamp ? l.text.slice(stamp[0].length) : l.text));
    }
    out.append(frag);
    while (out.childElementCount > (compact ? 500 : 3000)) out.firstChild.remove();
    if (stick) out.scrollTop = out.scrollHeight;
  });
  const send = async () => {
    const command = input.value.trim();
    if (!command) return;
    history.push(command); hi = history.length;
    input.value = "";
    await act(() => api("/api/command", { method: "POST", body: { command } }));
    poll();
  };
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") send();
    else if (e.key === "ArrowUp" && hi > 0) { input.value = history[--hi]; e.preventDefault(); }
    else if (e.key === "ArrowDown") { hi = Math.min(history.length, hi + 1); input.value = history[hi] || ""; }
  });
  // `activity`: Craft Conductor's own log for this server, the other side of the Activity / Console switch (only it,
  // for someone who may not read the console).
  const reads = can("logs.view");
  let view = reads ? "console" : "activity";
  if (activity && reads) { try { if (localStorage.getItem(CONSOLE_VIEW_KEY) === "activity") view = "activity"; } catch (_) { /* private mode */ } }
  const title = h("h3", {});
  const actBox = activity ? h("div", { class: "console activity-log" + (compact ? " compact" : ""), role: "log", "aria-label": "Activity", tabindex: "0" }, activity) : null;
  const show = () => {
    title.textContent = t(view === "activity" ? "Activity" : "Live console");
    out.hidden = view !== "console";
    if (actBox) actBox.hidden = view !== "activity";
  };
  const viewSwitch = activity && reads ? h("fieldset", { class: "cc-style-switch console-view" },
    h("legend", { class: "sr-only" }, "What the box shows"),
    [["activity", "Activity"], ["console", "Console"]].map(([v, label]) => h("label", {},
      h("input", { type: "radio", name: "console-view", value: v, checked: view === v, "data-fkey": "console-view-" + v, onchange: () => {
        view = v; show();
        try { localStorage.setItem(CONSOLE_VIEW_KEY, v); } catch (_) { /* private mode */ }
      } }), h("span", {}, label)))) : null;
  show();
  const toolsShown = [...(tools || []), viewSwitch].filter(Boolean);
  const el = h("section", { class: "card cc-panel cc-console-widget " + (compact ? "console-panel" : "console-wrap"), "aria-label": "Live console" },
    toolsShown.length ? h("div", { class: "console-head" }, title, h("div", { class: "row console-tools" }, toolsShown)) : title,
    reads ? out : null, actBox, can("console.execute") ? h("div", { class: "console-input" },
      h("div", { class: "cc-cmd-wrap" }, ccSvg("cmd", "cc-cmd-icon"), input),
      h("button", { class: "btn cc-send-btn", onclick: send }, "Send"))
      : isOwner() ? null : h("p", { class: "muted small" }, "Typing commands is the owner's (addresses and folders are hidden here)."));
  return { el, input, poll };
}

// A player's face, cut from their skin (served by Craft Conductor), or a lettered tile if there's none.
const skinFails = new Set();
function playerHead(name, size = 32) {
  const c = h("canvas", { width: size, height: size, class: "head", "aria-hidden": "true" });
  const ctx = c.getContext("2d");
  ctx.imageSmoothingEnabled = false;
  const tile = () => {
    let hash = 0;
    for (const ch of name) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
    ctx.fillStyle = `hsl(${hash % 360} 45% 38%)`;
    ctx.fillRect(0, 0, size, size);
    ctx.fillStyle = "#fff";
    ctx.font = `bold ${Math.round(size * 0.55)}px system-ui, sans-serif`;
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(name.charAt(0).toUpperCase(), size / 2, size / 2 + 1);
  };
  if (skinFails.has(name)) { tile(); return c; }
  const img = new Image();
  img.addEventListener("load", () => {
    ctx.drawImage(img, 8, 8, 8, 8, 0, 0, size, size);        // face
    if (img.height >= 64) ctx.drawImage(img, 40, 8, 8, 8, 0, 0, size, size);  // hat layer
  });
  img.addEventListener("error", () => { skinFails.add(name); tile(); });
  img.src = scoped(`/api/players/skin?name=${encodeURIComponent(name)}`);
  return c;
}

function setMetricValue(el, raw) {
  const s = t(raw);
  let m = s.match(/^([0-9.,]+)(%)$/);
  if (m) { fill(el, m[1], h("small", { class: "cc-metric-unit" }, m[2])); return; }
  m = s.match(/^([^/]+?)\s*(\/.*)$/);
  if (m) { fill(el, m[1].trim(), h("small", { class: "cc-metric-unit" }, " " + m[2].trim())); return; }
  m = s.match(/^([0-9.,]+)\s+(TPS)$/);
  if (m) { fill(el, m[1], h("small", { class: "cc-metric-unit" }, " " + m[2])); return; }
  el.textContent = s;
}

function meter(label, iconKey) {
  const value = h("strong", {});
  const fillBar = h("div", { class: "bar-fill" });
  const note = h("div", { class: "sr-only" });  // (the details: read by screen readers, and the card's tooltip)
  const el = h("div", { class: "card meter cc-metric-card" },
    h("div", { class: "meter-head" }, h("span", {}, label), iconKey ? ccSvg(iconKey, "cc-metric-badge") : null, value),
    h("div", { class: "bar", "aria-hidden": "true" }, fillBar), note);
  return {
    el,
    set(pct, text, sub) {
      setMetricValue(value, text);
      note.textContent = t(sub || "");
      if (sub) el.title = t(sub); else el.removeAttribute("title");
      const p = pct === null || pct === undefined ? 0 : Math.max(0, Math.min(100, pct));
      fillBar.style.width = p + "%";  // CSSOM, allowed by the CSP (unlike style attributes)
      fillBar.className = "bar-fill" + (p >= 90 ? " bad" : p >= 75 ? " warn" : "");
    },
  };
}

// playit.gg: friends join through its tunnels instead of port forwarding. It's an outside
// service, so say so wherever it's set up, and check it's working (on the Dashboard).
function playitNote() {
  return h("div", { class: "notice warn small" }, "⚠ ",
    "playit.gg is a separate company: friends can't join while it's down, and Craft Conductor can't fix that.",
    infoTip("It's run by its own company, not by Craft Conductor: when it has problems, or its program isn't running on this computer, friends can't connect through it, and Craft Conductor can't fix that. ",
      "Craft Conductor checks the tunnel and shows on the Dashboard whether it's working. ",
      h("a", { href: "https://playit.gg/download", target: "_blank", rel: "noopener noreferrer" }, "Get playit ↗"), " · ",
      h("a", { href: "https://status.playit.gg", target: "_blank", rel: "noopener noreferrer" }, "playit.gg status ↗")));
}
const TUNNEL_ICON = { ok: "✓", wrong: "⚠", down: "✗", stopped: "•", off: "•" };
function tunnelCard() {
  const box = h("div");
  const load = async (now = false) => {
    if (!isOwner()) return;  // (this computer's tunnel: the owner's)
    const r = await api(`/api/tunnel${now ? "?now=1" : ""}`).catch(() => null);
    if (!r || !r.address) { fill(box); return; }
    const st = r.status || { status: "stopped", words: "" };
    fill(box, h("div", { class: "card mt" }, h("h3", {}, "playit.gg tunnel"),
      h("div", { class: `row doctor-item ${st.status === "ok" ? "ok" : st.status === "stopped" ? "info" : "bad"}` },
        h("span", { class: "doctor-icon", "aria-hidden": "true" }, TUNNEL_ICON[st.status] || "•"),
        h("div", { class: "grow" }, h("strong", {}, r.address), h("div", { class: "small" }, st.words),
          r.agent === false ? h("div", { class: "small bad-text" }, "The playit program isn't running on this computer: start it, and the tunnel comes back.") : null,
          st.checked ? h("div", { class: "muted small" }, `Checked ${ago(st.checked)}`) : null),
        h("button", { class: "btn small", onclick: () => load(true) }, "Check now")),
      st.status === "down" || st.status === "wrong" ? h("p", { class: "small mt-s" }, "Is it playit.gg? See ",
        h("a", { href: r.status_page, target: "_blank", rel: "noopener noreferrer" }, "their status page ↗"),
        ". Friends on your own network can still join with the Local link.") : null,
      h("p", { class: "muted small mt-s" }, "playit.gg is an outside service: disruptions on its side are out of Craft Conductor's control.")));
  };
  return { el: box, load };
}

// How friends outside your home join a server (reach.py): playit.gg (pre-selected), a port opened on
// the router, or only friends at home. The same words as reach.py (a test checks).
// (the one-line versions, kept on screen: the warnings above are behind their ⓘ)
const REACH_SHORT = {
  router: "An open port lets anyone on the internet reach this server: keep the whitelist on.",
  playit: "playit.gg is a separate company: you need an account (13 or older), friends can't join while it's down, and IP bans don't work through it.",
};
const REACH_TEXT = {
  router: "Opening a port on your router makes this server reachable by anyone on the internet, not just your friends. " +
    "Programs scan the whole internet for Minecraft servers all day, and a server they find can be joined and griefed. " +
    "Your home's internet address becomes public: anyone who joins can see it. " +
    "Keep the whitelist on, and close the port when you don't need it.",
  playit: "playit.gg is a separate company's service in the middle: everything players send goes through it, " +
    "you need a playit.gg account (13 or older), and when it has problems friends can't join through it. " +
    "It can add some lag: free tunnels aren't always routed through the nearest place. " +
    "Minecraft Java and Bedrock tunnels are free; playit.gg doesn't publish the free plan's exact limits, " +
    "and its plans can change. Players' own addresses don't reach the server, so IP bans don't work through it.",
  whitelist: "This server can be reached from the internet. With the whitelist off, anyone who finds it can join: " +
    "bots look for Minecraft servers all day, and strangers can grief your world.",
};
const REACH_WAYS = [
  ["playit", "🌍 playit.gg", "Free for Minecraft. Nothing is opened on your router: friends join through an address playit.gg gives you.", "globe"],
  ["forward", "🔓 Open a port on my router", "Friends join with your home's internet address. Craft Conductor picks the port to forward.", "unlock"],
  ["home", "🏠 Only friends at home", "Only people on this computer's Wi-Fi or network can join.", "home"],
];
function reachChoices(way, pick) {
  return h("div", { class: "choices", role: "group", "aria-label": "How friends outside your home join" },
    REACH_WAYS.map(([w, label, desc, icon]) => h("div", { class: "choice-wrap" },
      h("button", { type: "button", class: "choice" + (way === w ? " selected" : ""),
        "aria-pressed": String(way === w), "data-reach": w, onclick: () => pick(w) }, h("strong", {}, ccText(label, icon))),
      infoTip(desc))));
}
// Bedrock's ports, as one phrase: "UDP and TCP port 19132, and UDP port 19133" (Geyser's two connection methods, #211).
function bedrockPortsText(ports, port) {
  const list = ports && ports.length ? ports : [{ port, protocol: "UDP" }];
  const byPort = new Map();
  list.forEach((p) => byPort.set(p.port, [...(byPort.get(p.port) || []), p.protocol]));
  return [...byPort].map(([p, protos]) => `${protos.join(" and ")} port ${p}`).join(", and ");
}
// The ports to forward and why opening one is risky, next to the port-forwarding choice.
function forwardDetails(port, bedrock, lanIp, bedrockPorts) {
  return [h("div", { class: "notice warn small mt-s", role: "note" }, "⚠ ", REACH_SHORT.router, infoTip(REACH_TEXT.router)),
    h("p", { class: "small mt-s" }, "Forward ", h("strong", {}, `TCP port ${port}`),
      bedrock ? [" (and ", h("strong", {}, bedrockPortsText(bedrockPorts, bedrock)), " for Bedrock players)"] : null,
      ` on your router to this computer${lanIp ? ` (${lanIp})` : ""}.`,
      infoTip(`Craft Conductor picked ${bedrock ? "these ports" : "this port"}: not Minecraft's usual 25565, which bots try first, and not one another server or Craft Conductor uses. ` +
        "Craft Conductor can ask your router to do it (Craft Conductor settings → Router), and let it through Windows Firewall (Check my setup). By hand: Help → Router setup."))];
}
// The forwarded port chosen by hand (only when the owner switched that safety rule off: Advanced).
function ownPort(r, save) {
  const input = h("input", { type: "number", min: 1024, max: 65535, value: r.port, "aria-label": "Port to forward" });
  return h("details", { class: "small mt-s" }, h("summary", {}, "Choose the port yourself"),
    h("p", {}, "You switched off Craft Conductor's choice of port (Craft Conductor settings → Advanced). Any port from 1024 to 65535 that nothing else here uses, 25565 too (bots try that one first). The server needs to be stopped."),
    h("div", { class: "row" }, input, h("button", { class: "btn small", onclick: () => save(Number(input.value)) }, "Use this port")));
}
// Getting playit.gg's program, step by step (only when the button is pressed: nothing is
// downloaded before). On Windows, Craft Conductor downloads playit.gg's installer from its GitHub
// release and checks it before opening it; elsewhere, playit.gg's own steps.
function playitSetup(port, bedrock, address, saveAddress) {
  const box = h("div", { class: "playit-setup mt-s" });
  let timer = null, waits = 0;
  const later = (ms) => { clearTimeout(timer); timer = setTimeout(() => { if (box.isConnected) load(); }, ms); };
  const copyLine = (text) => h("div", { class: "row" }, h("code", { class: "grow mono small" }, text),
    h("button", { class: "btn small ghost", onclick: () => navigator.clipboard.writeText(text).then(() => toast("Copied")) }, "Copy"));
  const render = (st) => {
    const inst = st.install || { state: "idle" };
    const running = st.agent === true;
    const about = st.platform === "windows" ? infoTip("playit.gg's program is made by playit.gg's company, ", h("strong", {}, st.signer), ". Craft Conductor downloads its installer from playit.gg's GitHub release, " +
        "checks it (the SHA-256 GitHub lists for it, and the company's signature) and only then opens it. It's a separate program: it keeps running by itself, also when Craft Conductor is closed.")
      : st.platform === "linux" ? infoTip("From playit.gg's own package repository, signed with playit.gg's key. It's a separate program that keeps running by itself. Other Linux: ",
        h("a", { href: st.download_page, target: "_blank", rel: "noopener noreferrer" }, "playit.gg/download ↗"), ".")
      : infoTip("It's a separate program that keeps running by itself.");
    const get = st.platform === "windows" ? [
      inst.state === "downloading" ? h("p", { class: "small" }, inst.size ? `Downloading… ${Math.round(100 * inst.got / inst.size)}%` : "Downloading…")
        : inst.state === "opened" ? h("p", { class: "small ok-text" }, `playit.gg's installer ${inst.version} passed the checks and is open: follow its steps (Windows asks for permission).`)
        : inst.state === "error" ? h("div", { class: "notice bad small" }, inst.error) : null,
      hubInfo && hubInfo.local ? h("button", { class: "btn primary", disabled: inst.state === "downloading", onclick: async () => {
        const r = await act(() => api("/api/hub/playit/install", { method: "POST", body: {} }));
        if (r) render(r);
        later(1500);
      } }, "⬇ Download and install playit.gg")
        : h("p", { class: "muted small" }, "Press Download and install playit.gg in a browser on the server's own computer: the installer opens there."),
    ] : st.platform === "linux" ? [
      h("p", { class: "small" }, "In a terminal on this computer:"),
      st.apt.map(copyLine),
    ] : [h("p", { class: "small" }, "Get it from ", h("a", { href: st.download_page, target: "_blank", rel: "noopener noreferrer" }, "playit.gg/download ↗"), ".")];
    // Installed but not running (its service stopped, say): started, not downloaded again (#357).
    const stopped = [h("div", { class: "notice warn small" }, "playit.gg is installed on this computer, but it isn't running. ",
        st.platform === "windows" ? "Start it: open playit.gg from the Start menu (or start its playitd service in Services)."
          : st.platform === "linux" ? "Start it in a terminal:" : "Open playit.gg's program to start it."),
      st.platform === "linux" ? copyLine("sudo systemctl start playit") : null,
      h("button", { class: "btn small mt-s", onclick: () => load() }, "Check again")];
    const tunnelIn = h("input", { value: address || "", placeholder: "e.g. name.gl.joinmc.link", class: "mono", "aria-label": "playit.gg address" });
    fill(box,
      h("ol", { class: "steps" },
        h("li", {}, h("strong", {}, "Get playit.gg's program."), about, " ",
          running ? h("span", { class: "ok-text" }, "✓ It's running on this computer.") : st.installed ? stopped : get),
        h("li", {}, h("strong", {}, "Connect it to a playit.gg account."),
          infoTip("playit.gg's program shows a link to claim it: open it, and sign in or make a free account (you need to be 13 or older). Craft Conductor never sees your playit.gg account or its key.")),
        h("li", {}, h("strong", {}, "Add a tunnel. "), "On playit.gg, add a ", h("strong", {}, "Minecraft Java"), ` tunnel to this computer's port ${port}`,
          bedrock ? [", and a ", h("strong", {}, "Minecraft Bedrock"), ` tunnel to UDP port ${bedrock}`] : null, ". ",
          h("strong", {}, "Never"), ` point a tunnel at the control panel's port (${location.port || (location.protocol === "https:" ? 443 : 80)}): anyone on the internet could then reach it.`),
        h("li", {}, h("strong", {}, "Paste the address playit.gg gives it: "),
          infoTip("Craft Conductor then checks that friends reach this server through it, and shows it on the Dashboard."),
          h("div", { class: "row mt-s" }, tunnelIn, h("button", { class: "btn", onclick: () => saveAddress(tunnelIn.value.trim()) }, "Save")))),
      h("p", { class: "muted small" }, h("a", { href: st.guide, target: "_blank", rel: "noopener noreferrer" }, "playit.gg's help ↗"), " · ",
        h("a", { href: "https://status.playit.gg", target: "_blank", rel: "noopener noreferrer" }, "playit.gg status ↗")));
    // (while it downloads, or after the installer opened until the program runs, for 10 minutes at most: look again)
    if (inst.state === "downloading") later(1000);
    else if (!running && inst.state === "opened" && ++waits <= 120) later(5000);
  };
  const load = () => api("/api/hub/playit").then(render).catch(() => null);
  load();
  return box;
}
// A server's choice and what it needs, on its Friends page and in Sharing with friends.
function reachCard(sid, { compact = false } = {}) {
  const box = h("div", { class: compact ? "reach-row" : "card mt" });
  const path = `/api/servers/${encodeURIComponent(sid)}/reach`;
  const render = (r) => {
    const pick = async (way) => {
      if (way === r.way) return;
      if (way === "forward" && !(await ask(`Open a port on your router?\n\n${REACH_TEXT.router}`, { ok: "Pick a port", danger: true }))) return;
      const res = await act(() => api(path, { method: "POST", body: { way } }));
      if (res) { toast(res.message); render(res); }
    };
    const saveAddress = async (address) => {
      const res = await act(() => api(`/api/servers/${encodeURIComponent(sid)}/settings`, { method: "POST", body: { tunnel_address: address } }),
        address ? "playit.gg address saved" : "playit.gg address removed");
      if (res) api(path).then(render).catch(() => null);
    };
    const bedrock = r.bedrock && r.bedrock.on ? r.bedrock.port : null;
    fill(box, compact ? null : h("h3", {}, "Friends outside your home"),
      reachChoices(r.way || "", pick),
      // (the first-time guide: where to start)
      compact || r.way !== "playit" ? null : guideHint("network", "Works on any network",
        "playit.gg needs nothing opened on your router. Open a port on my router can be quicker. Only friends at home is for friends on your Wi-Fi."),
      !r.way ? h("p", { class: "muted small mt-s" }, "Not chosen yet: friends outside join the way you set up before.") : null,
      r.way === "playit" ? [h("div", { class: "notice warn small mt-s", role: "note" }, "⚠ ", REACH_SHORT.playit, infoTip(REACH_TEXT.playit)),
        compact ? null : playitSetup(r.port, bedrock, r.tunnel_address, saveAddress)] : null,
      r.way === "forward" ? forwardDetails(r.port, bedrock, r.lan_ip, r.bedrock && r.bedrock.ports) : null,
      r.way === "forward" && r.any_port && !compact ? ownPort(r, async (port) => {
        const res = await act(() => api(path, { method: "POST", body: { way: "forward", port } }));
        if (res) { toast(res.message); render(res); }
      }) : null,
      r.way === "home" ? h("p", { class: "small mt-s" }, "Friends outside your home can't join. Friends on your network use this computer's address" +
        (r.lan_ip ? ` (${r.lan_ip}:${r.port})` : "") + ".") : null,
      r.reachable.length ? h("p", { class: "small mt-s " + (r.whitelist_on ? "ok-text" : "bad-text") },
        r.whitelist_on ? ccText("🔒 The whitelist is on: only players you add can join. Add your friends (and yourself) on the Players page.", "lock", { inline: true })
          : "⚠ The whitelist is off, and this server can be reached from the internet: anyone who finds it can join.") : null);
  };
  api(path).then(render).catch((e) => { if (!(e instanceof Unauthorized)) fill(box, h("p", { class: "muted small" }, e.message)); });
  return box;
}

// Performance: ticks per second (20 = smooth), measured now and then while the Dashboard is
// open, with a small graph of the last hour, what to try when it's behind, and (with the spark
// mod) a 30-second profile for power users.
// The lag finder: 30 seconds of Minecraft's profiler plus the world's files, in plain words.
function lagBox() {
  const el = h("div", { class: "lag-box" });
  let timer = null, running = false, up = true, lastState = null, spark = null;
  const findings = (r) => h("ul", { class: "list" }, r.findings.map((f) => h("li", {}, h("div", { class: "grow" },
    h("strong", {}, f.title),
    f.detail ? h("div", { class: "small" }, f.detail) : null,
    f.places.length ? h("ul", { class: "small lag-places" }, f.places.map((p) => h("li", {}, ccLabel("📍", "pin", p)))) : null,
    f.mods.length ? h("div", { class: "small" }, t("From mods:") + " " + f.mods.join(", ")) : null,
    f.tip ? h("div", { class: "muted small" }, ccLabel("💡", "bulb", t(f.tip))) : null))));
  const render = (st) => {
    lastState = st;
    const job = st.finder && st.finder.state === "running" ? st.finder : null;
    const failed = st.finder && st.finder.state === "failed" ? st.finder.result : null;
    const r = st.report;
    running = !!job;
    fill(el,
      job ? h("div", {}, h("div", { class: "row small" }, h("span", { class: "spinner" }), h("span", { class: "grow" }, t(job.step || "Getting ready…")),
        h("button", { class: "link-btn", onclick: () => api("/api/performance/lag/stop", { method: "POST" }).catch(() => null) }, "Stop")))
        : h("button", { class: "btn", onclick: start, disabled: !up, "data-fkey": "find-lag",
            title: up ? "Watches the server for 30 seconds, then looks through the world, and says what's slowing it down." : "Start the server first" }, ccText("🐢 Why am I lagging?", "lag")),
      failed ? h("div", { class: "notice bad mt-s small" }, failed.error) : null,
      r && !job ? h("details", { class: "mt-s", open: Date.now() / 1000 - r.finished < 3600 },
        h("summary", {}, (r.automatic ? t("Looked by itself") : t("Last look")) + ` · ${ago(r.finished)}` + (r.tps ? ` · ${r.tps} TPS` : "")),
        h("p", { class: "small" }, t(r.summary)),
        r.findings.length ? findings(r) : null,
        r.note ? h("p", { class: "muted small" }, r.note) : null,
        // (more detail, for power users: a profile with the spark mod, on spark's website)
        spark && spark.on ? h("div", { class: "row mt-s small" }, h("span", { class: "muted" }, "More detail:"),
          h("button", { class: "btn small", onclick: () => act(() => api("/api/performance/spark", { method: "POST", body: {} })).then((x) => x && toast(x.message)) }, "Profile 30 s with spark"),
          spark.url ? h("a", { href: spark.url, target: "_blank", rel: "noopener noreferrer" }, "Latest spark report ↗") : null) : null) : null);
    if (job && !timer) timer = setInterval(poll, 2000);
    if (!job && timer) { clearInterval(timer); timer = null; }
  };
  const poll = async () => {
    if (timer && !el.isConnected) { clearInterval(timer); timer = null; return; }
    const st = await api("/api/performance/lag").catch(() => null);
    if (st) render(st);
  };
  async function start() {
    const r = await api("/api/performance/lag", { method: "POST", body: {} }).catch((e) => { toast(e.message, true); return null; });
    if (r) poll();
  }
  poll();
  const setUp = (v) => { if (v !== up) { up = v; if (lastState) render(lastState); } };
  const setSpark = (on, url) => {
    if (spark && spark.on === on && spark.url === url) return;
    spark = { on, url }; if (lastState) render(lastState);
  };
  return { el, poll, setUp, setSpark, get running() { return running; } };
}

// The last hour's speed, as a small line graph (20 TPS at the top).
function tpsGraph(samples) {
  const pts = samples.filter((x) => x.tps !== null).slice(-60);
  if (pts.length < 2) return null;
  const NS = "http://www.w3.org/2000/svg", W = 240, H = 40;
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("class", "tps-graph"); svg.setAttribute("role", "img");
  const low = Math.min(...pts.map((x) => x.tps));
  svg.setAttribute("aria-label", t("Speed over the last hour: lowest {low} TPS").replace("{low}", low.toFixed(1)));
  const t0 = pts[0].time, span = Math.max(1, pts[pts.length - 1].time - t0);
  const coords = pts.map((x) => [+(W * (x.time - t0) / span).toFixed(1), +(H - 2 - (H - 4) * Math.max(0, Math.min(20, x.tps)) / 20).toFixed(1)]);
  const d = coords.map(([x, y], i) => `${i ? "L" : "M"}${x},${y}`).join(" ");
  const defs = document.createElementNS(NS, "defs");
  const grad = document.createElementNS(NS, "linearGradient");
  const gid = "cc-tps-fill-" + (++tpsGradSeq);
  for (const [k, v] of [["id", gid], ["x1", "0"], ["y1", "0"], ["x2", "0"], ["y2", "1"]]) grad.setAttribute(k, v);
  const s1 = document.createElementNS(NS, "stop");
  s1.setAttribute("offset", "0%"); s1.setAttribute("stop-color", "currentColor"); s1.setAttribute("stop-opacity", "0.24");
  const s2 = document.createElementNS(NS, "stop");
  s2.setAttribute("offset", "100%"); s2.setAttribute("stop-color", "currentColor"); s2.setAttribute("stop-opacity", "0");
  grad.append(s1, s2); defs.append(grad);
  const area = document.createElementNS(NS, "path");
  area.setAttribute("d", `${d} L${coords[coords.length - 1][0]},${H} L${coords[0][0]},${H} Z`);
  area.setAttribute("fill", `url(#${gid})`); area.setAttribute("class", "tps-area");
  const line = document.createElementNS(NS, "path");
  line.setAttribute("d", d); line.setAttribute("fill", "none"); line.setAttribute("class", "tps-line");
  line.setAttribute("vector-effect", "non-scaling-stroke");
  const ref = document.createElementNS(NS, "line");
  for (const [k, v] of [["x1", 0], ["x2", W], ["y1", 2], ["y2", 2]]) ref.setAttribute(k, v);
  ref.setAttribute("class", "tps-ref"); ref.setAttribute("vector-effect", "non-scaling-stroke");
  svg.append(defs, area, ref, line);
  return svg;
}
let tpsGradSeq = 0;
// The Performance card in the Dashboard's top row: TPS now, and the graph where the others have their bar. What it
// means is the card's tooltip (and read by screen readers).
function perfMeter() {
  const value = h("strong", {}, "…");
  const graph = h("div", { class: "perf-graph" });
  const note = h("div", { class: "sr-only" });
  const el = h("div", { class: "card meter cc-metric-card cc-perf-card" },
    h("div", { class: "meter-head" }, h("span", {}, "Performance"), ccSvg("performance", "cc-metric-badge"), value), graph, note);
  let last = null;
  const say = (text, sub, status) => {
    setMetricValue(value, text);
    value.className = status === "warn" || status === "bad" ? `tps-value ${status}` : "";
    note.textContent = t(sub); el.title = t(sub);
  };
  const load = async () => {
    const r = await api("/api/performance").catch(() => null);
    if (!r) return null;
    last = r;
    if (!r.supported) { say("—", "This Minecraft version can't report its speed (it needs Minecraft 1.20.3 or newer, or Paper, Purpur, Forge or NeoForge)."); fill(graph); return r; }
    if (!r.running) { say("—", "Start the server to see how well it keeps up."); fill(graph); return r; }
    const c = r.current;
    say(c ? `${c.tps.toFixed(1)} TPS` : "…", r.words + (c && c.mspt !== null ? ` · ${c.mspt.toFixed(1)} ms per tick (under 50 keeps up)` : ""), r.status);
    fill(graph, tpsGraph(r.samples));
    return r;
  };
  return { el, load, get last() { return last; } };
}
// What slows a server down: shown under the console while it's behind.
const slowTips = () => h("details", { class: "small slow-tips" }, h("summary", {}, "What slows a server down"),
  h("ul", {},
    h("li", {}, "Exploring new terrain: pre-generate the world (the Chunky mod) so it's ready before people get there."),
    h("li", {}, "Lots of mobs, item farms or redstone clocks in loaded areas."),
    h("li", {}, "Too little memory: see Check my setup; or too much, without Aikar's flags (Settings)."),
    h("li", {}, "A heavy mod: Why am I lagging? names it, and a profile with spark shows more.")));

// Check my setup: what most often stops a server or friends, each with what to do. Testing from
// the internet asks an outside service, so it only runs when asked; the report (for a bug
// report) leaves secrets out.
const DOCTOR_ICON = { ok: "✓", warn: "⚠", bad: "✗", info: "ℹ" };
function openDoctor() {
  if ($("#doctor")) return;
  const list = h("ul", { class: "list doctor-list" }, h("li", { class: "muted" }, h("span", { class: "spinner" }), " Checking…"));
  const internet = h("div");
  // A fix Craft Conductor can do itself: one press, then the checks run again.
  const fix = async (c, btn) => {
    const body = { action: c.action };
    if (c.action === "eula") {
      if (!(await ask("Minecraft's End User License Agreement (EULA) is Mojang's terms for running a Minecraft server. " +
        "Read it at https://aka.ms/MinecraftEULA.\n\nDo you accept it?", { ok: "I accept the EULA" }))) return;
      body.accept = true;
    }
    if (c.action === "upnp") {
      if (!(await confirmUpnp())) return;
      body.accept = true;
    }
    if (c.action === "firewall-clean") {  // (another Craft Conductor on this computer may use those ports: say which rules)
      if (!(await ask(`Remove the old Windows Firewall rules?

${c.detail}

Windows asks for permission once. If another Craft Conductor on this computer uses these ports, press Keep.`,
        { ok: "Remove", cancel: "Keep" }))) return;
    }
    btn.disabled = true;
    try {
      const r = await api("/api/doctor/fix", { method: "POST", body });
      toast(r.message);
      load();
    } catch (e) { if (!(e instanceof Unauthorized)) toast(e.message, true); btn.disabled = false; }
  };
  const row = (c) => {
    const btn = c.action ? h("button", { class: "btn small primary", onclick: () => fix(c, btn) }, c.action_label) : null;
    return h("li", { class: `doctor-item ${c.status}` },
      h("span", { class: "doctor-icon", "aria-hidden": "true" }, DOCTOR_ICON[c.status] || "•"),
      h("div", { class: "grow" }, h("strong", {}, c.title), h("div", { class: "small" }, c.detail),
        c.fix ? h("div", { class: "small muted" }, "→ ", c.fix) : null,
        btn ? h("div", { class: "mt-s" }, btn) : null));
  };
  const load = async () => {
    try {
      const r = await api("/api/doctor");
      const order = { bad: 0, warn: 1, info: 2, ok: 3 };
      fill(list, [...r.checks].sort((a, b) => order[a.status] - order[b.status]).map(row));
    } catch (e) { if (!(e instanceof Unauthorized)) fill(list, h("li", { class: "bad-text" }, e.message)); }
  };
  const testBtn = h("button", { class: "btn", onclick: async () => {
    testBtn.disabled = true;
    fill(internet, h("p", { class: "muted small" }, h("span", { class: "spinner" }), " Asking ifconfig.co to connect to your server…"));
    try { fill(internet, h("ul", { class: "list doctor-list" }, row(await api("/api/doctor/internet", { method: "POST", body: {} })))); }
    catch (e) { if (!(e instanceof Unauthorized)) fill(internet, h("p", { class: "bad-text small" }, e.message)); }
    testBtn.disabled = false;
  } }, ccText("🌐 Test from the internet", "globe"));
  const close = () => { const m = $("#doctor"); if (m) m.remove(); document.removeEventListener("keydown", onKey); };
  const onKey = (e) => { if (!$("#doctor") || e.key === "Escape") close(); };  // (gone some other way: the listener goes too)
  document.addEventListener("keydown", onKey);
  const box = h("div", { class: "modal doctor" },
    h("div", { class: "row" }, h("h2", { id: "doctor-title", class: "grow" }, "Check my setup"),
      h("button", { class: "btn ghost small", onclick: close }, "Close")),
    list,
    h("h3", { class: "mt" }, "Can friends outside your home connect?"),
    h("p", { class: "muted small" }, "With the server running, this asks ifconfig.co (an outside service) to connect to your public address on the server's port. Nothing else is sent."),
    h("div", { class: "row" }, testBtn), internet,
    h("div", { class: "row mt" },
      h("button", { class: "btn small", onclick: load }, "Check again"),
      h("a", { class: "btn small ghost", href: scoped("/api/doctor/report"), download: "" }, "⬇ Report for a bug report"),
      h("span", { class: "muted small grow" }, "Logs and settings, with passwords, keys and invite secrets taken out.")));
  document.body.append(h("div", { class: "modal-backdrop", id: "doctor", role: "dialog", "aria-modal": "true", "aria-labelledby": "doctor-title" }, box));
  load();
}

// Playing on this computer too (offered in a browser on the server's own computer): Craft Conductor sets
// up this computer's Minecraft for the server, the way it does for friends, after saying what
// running both on one computer costs.
async function playHere(btn) {
  btn.disabled = true;
  try {
    const i = await api("/api/play-here");
    if (!i.installed) { toast("Finish setting up the server first.", true); return; }
    const need = i.server_gb + i.game_gb + 3;  // the server, the game, and the system with everything else
    const short = !!i.system_gb && need > i.system_gb;
    const heavy = i.mods >= 100;  // (20 players is Minecraft's default, so the player limit is said, not flagged)
    const text = [
      "Play on this computer too?",
      `${short ? "⚠ " : ""}Resource heavy: running both the game and the server takes a lot of memory (RAM) and CPU. ` +
        (i.system_gb ? `This computer has ${i.system_gb} GB: the server uses ${i.server_gb} GB, Minecraft about ${i.game_gb} GB, and the system and your other programs about 3 GB. ` : "") +
        (short ? "That's more than this computer has, so both the game and the server will lag, or crash. Give the server less memory (Settings), choose less for Minecraft, or play on another computer."
          : "If memory runs out, both the game and the server lag."),
      "Lag spikes: when players join or the server loads new terrain while you're in an intense moment, you may get severe frame drops in the game, or tick (TPS) lag on the server.",
      `${heavy ? "⚠ " : ""}Heavy modpacks: a heavy modpack or a large public server (15+ players) strains a personal computer heavily and is generally not recommended.` +
        ` This server has ${i.mods} mod${i.mods === 1 ? "" : "s"} and allows ${i.max_players} players at once.`,
    ].join("\n\n");
    // The general warning can be hidden; a problem with this computer or server is always said.
    if (!(await ask(text, { id: short || heavy ? null : "play-here", ok: "Set up Minecraft here" }))) return;
    await api("/api/play-here", { method: "POST", body: {} });
    toast("Minecraft setup opened in a new tab: pick your launcher and press the button.");
  } catch (e) {
    if (!(e instanceof Unauthorized)) toast(e.message, true);
  } finally {
    btn.disabled = false;
  }
}

// The Dashboard's Connected Players card: one compact row per player (online dot, head, name, role,
// ping, Kick); a press on the row opens the other actions. Names come from the status the Dashboard
// already polls; roles and ping come from one light call (/api/players/online, files only), so there is
// no request per player. Rows are updated in place, never rebuilt: the heads don't flicker, and the
// focus, the open actions and the scroll position stay where they are. Roles are only what is known
// for sure (operator, from ops.json, with its level when it isn't 4); ping is shown only when the
// server can say it, otherwise a dash that says why. The Whitelist and Broadcast panels under the
// list use the Players page's calls (and the server refuses them for a viewer, not just the page).
const NAME_OK = /^[A-Za-z0-9_]{1,16}$/;       // (a Minecraft name, as the server checks it)
const BROADCAST_MAX = 256;                    // (players.MAX_BROADCAST)
const OP_WORDS = { 1: "can ignore spawn protection", 2: "can use cheat commands like /gamemode and /give",
  3: "can also kick, ban and op players", 4: "can use every command, including /stop" };
const PING_MARK = { good: "●", fair: "◐", poor: "▲" };  // (a different shape for each, so colour is never the only sign)
const PING_WORDS = { good: "good connection", fair: "fair connection", poor: "poor connection" };
const PING_SHORT = { good: "good", fair: "fair", poor: "poor" };  // (on screen beside the number, #412)
// The reasons the server fills in ("needs Minecraft 1.17", "doesn't run on … yet") are matched back to
// their text with the {placeholder}, so they translate; every other reason is its own text.
const PING_REASONS = [
  [/^Craft Conductor's ping helper needs Minecraft (\S+) or newer on this server type\.$/, "Craft Conductor's ping helper needs Minecraft {version} or newer on this server type.", "{version}"],
  [/^Craft Conductor's ping helper doesn't run on (.+) yet\.$/, "Craft Conductor's ping helper doesn't run on {loader} yet.", "{loader}"],
];
function pingReason(text) {
  for (const [re, key, slot] of PING_REASONS) {
    const m = re.exec(text);
    if (m) return t(key).replace(slot, () => m[1]);
  }
  return t(text);
}

function playersCard(con) {
  const viewer = !can("players.moderate");   // look only: the list, none of the buttons
  const canMessage = can("console.execute");   // (Message types a console command)
  let names = [], max = 0, state = "stopped", info = null, selected = null, announced = null;
  let panel = null;                                          // "whitelist" or "broadcast" while one is open
  const rows = new Map();                                    // name -> its row, kept while the player is on
  let rowSeq = 0;
  const count = h("span", { class: "muted" });
  const live = h("div", { class: "sr-only", role: "status", "aria-live": "polite" });
  const list = h("ul", { class: "prows" });
  const scroll = h("div", { class: "player-scroll" }, list);
  const empty = h("p", { class: "empty" }, "Nobody online right now.");
  const pingWhy = h("p", { class: "small" });
  const pingNote = h("details", { class: "muted small hidden" }, h("summary", {}, "Why no ping?"), pingWhy);
  // Players' ping: with nobody online the card still says it can be turned on (or off): the helper is
  // Craft Conductor's own small mod or plugin, put on the server at its next start (pinghelper.py).
  const pingOn = h("button", { type: "button", class: "link-btn small hidden", onclick: () => setPing(true) }, "Show players' ping…");
  const pingOff = h("button", { type: "button", class: "link-btn small hidden", onclick: () => setPing(false) }, "Stop showing ping");
  const pingSwitch = can("mods.manage") ? h("div", { class: "ping-switch" }, pingOn, pingOff) : null;   // (those who may turn it on or off)
  const setPing = async (on) => {
    const question = on
      ? "Show players' ping?\n\nCraft Conductor adds its own small helper (a mod or plugin that only runs on the server) at the next restart. Players don't install anything."
      : "Stop showing players' ping?\n\nThe helper is taken off the server at the next restart.";
    if (!(await ask(question, { ok: on ? "Turn on" : "Stop" }))) return;
    const r = await act(() => api("/api/settings", { method: "POST", body: { player_ping: on } }), on ? "Ping shows after the next restart." : "Ping stops showing after the next restart.");
    if (r) poll(true);   // (the button swaps now, not at the next poll)
  };
  const showPingSwitch = () => {   // (the buttons stay in place: a focused one isn't rebuilt every poll)
    const mine = !!info && !!pingSwitch;
    pingOn.classList.toggle("hidden", !(mine && info.ping.can_turn_on));
    pingOff.classList.toggle("hidden", !(mine && info.ping.on));
    // (it's the answer to "Why no ping?" ("Ping is off for this server"): one or the other, not both)
    if (!pingOn.classList.contains("hidden")) pingNote.classList.add("hidden");
  };
  const mapLink = h("div");  // the web map, when there is one and it answers (Settings → Web map)
  (can("mods.view") ? api("/api/webmap") : Promise.reject(null)).then((r) => {
    if (r.kind && r.answers) fill(mapLink, h("a", { class: "btn small ghost mt-s", href: hubInfo && hubInfo.local ? r.local_url : r.lan_url || r.local_url,
      target: "_blank", rel: "noopener noreferrer" }, ccLabel("🗺", "map", `${t("See where everyone is on the map")} ↗`)));
  }).catch(() => null);

  const run = async (action, name) => {
    const CONFIRM = { kick: `Kick ${name}?`, ban: `Ban ${name}? They won't be able to join until pardoned.`,
      op: `Make ${name} an operator? Operators can run any command, including /stop and /op.` };
    if (CONFIRM[action] && !(await ask(CONFIRM[action], { id: action === "kick" ? "kick" : null, ok: action === "op" ? "Make operator" : action === "kick" ? "Kick" : "Ban", danger: action !== "op" }))) return;
    const r = await act(() => api("/api/players/action", { method: "POST", body: { action, name } }));
    if (r) { toast(r.message); setTimeout(poll, 800); }
  };
  const message = async (name) => {
    const text = await askText(`Message to ${name}:`, { ok: "Send" });
    if (!text || !text.trim()) return;
    await act(() => api("/api/command", { method: "POST", body: { command: `tell ${name} ${text.trim().replace(/\s+/g, " ")}` } }), `Sent to ${name}`);
    con.poll();
  };

  // ---- rows
  const open = (name) => {
    selected = selected === name ? null : name;
    for (const [n, row] of rows) row.show(n === selected);
  };
  const makeRow = (name) => {
    const dot = h("span", { class: "pdot", "aria-hidden": "true" });
    const badge = h("span", { class: "badge hidden" });
    const ping = h("span", { class: "ping none" });
    const line = [dot, h("span", { class: "sr-only" }, "Online"), playerHead(name, 34), h("span", { class: "pname" }, name), badge, ping];
    const row = { name, op: false, roleKey: "", pingKey: "?" };
    if (viewer) {
      row.li = h("li", { class: "prow" }, h("div", { class: "prow-line" }, h("div", { class: "prow-open" }, line)));
      row.show = () => null;
    } else {
      const id = `prow-${++rowSeq}`;
      const main = h("button", { type: "button", class: "prow-open", "aria-expanded": "false", "aria-controls": id,
        title: t("Manage {name}").replace("{name}", name), onclick: () => open(name) }, line);
      const opBtn = h("button", { class: "btn small", onclick: () => run(row.op ? "deop" : "op", name) });
      const acts = h("div", { class: "row player-actions hidden", id, role: "group", "aria-label": t("Actions for {name}").replace("{name}", name),
        onkeydown: (e) => { if (e.key === "Escape") { e.stopPropagation(); open(name); main.focus(); } } },
      canMessage ? h("button", { class: "btn small", onclick: () => message(name) }, "Message") : null,
      opBtn,
      h("button", { class: "btn small danger", onclick: () => run("ban", name) }, "Ban"),
      h("a", { class: "btn small ghost", href: link("players") }, "More…"));
      const kick = h("button", { type: "button", class: "btn small", "aria-label": t("Kick {name}").replace("{name}", name),
        onclick: () => run("kick", name) }, "Kick");
      row.li = h("li", { class: "prow" }, h("div", { class: "prow-line" }, main, kick), acts);
      row.show = (on) => { main.setAttribute("aria-expanded", String(on)); acts.classList.toggle("hidden", !on); };
      row.setOp = (op) => { opBtn.textContent = t(op ? "Remove op" : "Make op"); };
      row.setOp(false);
    }
    row.badge = badge; row.ping = ping;
    return row;
  };
  const showRole = (row, p) => {
    const op = !!(p && p.op), level = p && p.op ? p.op_level : null;
    const key = op ? `op:${level}` : "";
    if (key === row.roleKey) return;
    row.roleKey = key;
    row.op = op;
    if (row.setOp) row.setOp(op);
    row.badge.classList.toggle("hidden", !op);
    row.badge.textContent = op ? (level && level !== 4 ? `OP ${level}` : "OP") : "";
    row.badge.title = !op ? "" : level ? t("Operator, level {level}: {what}").replace("{level}", level).replace("{what}", t(OP_WORDS[level])) : t("Operator");
  };
  const showPing = (row, p) => {
    const ms = p && typeof p.ping_ms === "number" ? p.ping_ms : null;
    const key = ms === null ? `none:${info ? info.ping.available : ""}` : `${ms}:${p.ping_state}`;
    if (key === row.pingKey) return;
    row.pingKey = key;
    row.ping.className = "ping " + (ms === null ? "none" : p.ping_state);
    if (ms === null) {
      const why = info && !info.ping.available ? info.ping.reason : "";
      row.ping.title = pingReason(why);
      fill(row.ping, "—", h("span", { class: "sr-only" }, why ? t("Ping isn't available.") : t("Ping not read yet.")));
    } else {
      row.ping.title = t(PING_WORDS[p.ping_state]);
      fill(row.ping, h("span", { "aria-hidden": "true" }, PING_MARK[p.ping_state] + " "), `${ms} ms`,
        h("span", { class: "ping-word", "aria-hidden": "true" }, t(PING_SHORT[p.ping_state])),
        h("span", { class: "sr-only" }, ", " + t(PING_WORDS[p.ping_state])));
    }
  };

  // ---- what the screen reader hears: who joined or left, once, not on every poll
  const announce = () => {
    const now = new Set(names);
    if (announced !== null && state === "running") {
      const joined = names.filter((n) => !announced.has(n)), left = [...announced].filter((n) => !now.has(n));
      if (joined.length) setTimeout(poll, 0);   // (a new face: its role and ping now, not at the next poll)
      const who = (l) => l.length <= 3 ? l.join(", ") : t("{n} players").replace("{n}", l.length);
      const said = [joined.length ? t("{who} joined.").replace("{who}", who(joined)) : "", left.length ? t("{who} left.").replace("{who}", who(left)) : ""].filter(Boolean);
      if (said.length) live.replaceChildren(document.createTextNode(said.join(" ")));
    }
    announced = now;
  };

  // ---- the list, brought up to date in place
  const sync = () => {
    count.textContent = `${names.length} / ${max}`;
    announce();
    if (names.length && !info) poll();   // (the first look at who is on: roles now, not at the next poll)
    const here = new Set(names);
    if (selected && !here.has(selected)) selected = null;
    for (const [n, row] of rows) if (!here.has(n)) { row.li.remove(); rows.delete(n); }
    const byName = new Map(info ? info.players.map((p) => [p.name, p]) : []);
    let ref = list.firstElementChild;
    for (const n of names) {
      let row = rows.get(n);
      if (!row) { row = makeRow(n); rows.set(n, row); row.show(n === selected); }
      showRole(row, byName.get(n));
      showPing(row, byName.get(n));
      if (row.li === ref) ref = ref.nextElementSibling; else list.insertBefore(row.li, ref);  // (only what is out of place moves)
    }
    scroll.classList.toggle("hidden", !names.length);
    empty.classList.toggle("hidden", !!names.length);
    const noPing = names.length && info && !info.ping.available;
    pingNote.classList.toggle("hidden", !noPing);
    if (noPing) pingWhy.textContent = pingReason(info.ping.reason);
    showPingSwitch();
    if (!names.length) selected = null;
  };

  // ---- the Whitelist panel
  const wlSwitch = h("button", { type: "button", role: "switch", "aria-checked": "false", class: "switch", "aria-labelledby": "wl-title",
    onclick: () => wlAction(wlSwitch.getAttribute("aria-checked") === "true" ? "whitelist-off" : "whitelist-on") }, h("span", { class: "switch-text" }, "Off"));
  const wlNote = h("span", { class: "muted small" });
  const wlList = h("ul", { class: "list wl-list" });
  const wlName = h("input", { placeholder: "Player name", autocomplete: "off", maxlength: 16, "aria-label": "Name to whitelist",
    onkeydown: (e) => { if (e.key === "Enter" && !e.isComposing) wlAdd(); } });
  const wlError = h("div", { class: "bad-text small hidden", role: "alert" });
  let wlKey = "";
  const wlAction = async (action, name) => {
    const r = await act(() => whitelistOffAsked((extra) => api("/api/players/action", { method: "POST", body: { ...(name === undefined ? { action } : { action, name }), ...extra } })));
    if (r) { toast(r.message); poll(); setTimeout(poll, 800); }
    return r;
  };
  const wlAdd = async () => {
    const name = wlName.value.trim();
    wlError.classList.toggle("hidden", NAME_OK.test(name));
    if (!NAME_OK.test(name)) { wlError.textContent = t("A Minecraft name is 1 to 16 letters, numbers or _."); wlName.focus(); return; }
    if (await wlAction("whitelist-add", name)) wlName.value = "";
  };
  const renderWhitelist = () => {
    if (!info) return;
    const on = !!info.whitelist_enabled;
    wlSwitch.setAttribute("aria-checked", String(on));
    wlSwitch.firstChild.textContent = t(on ? "On" : "Off");
    wlNote.textContent = t(on ? "Only listed players can join." : "Anyone can join.");
    if (!info.whitelist) return;
    const key = info.whitelist.join("\n");
    if (key === wlKey) return;
    wlKey = key;
    fill(wlList, info.whitelist.length ? info.whitelist.map((n) => h("li", {}, h("span", { class: "grow pname" }, n),
      h("button", { class: "btn small", "aria-label": t("Remove {name} from the whitelist").replace("{name}", n),
        onclick: () => wlAction("whitelist-remove", n) }, "Remove"))) : h("li", { class: "empty" }, "Nobody whitelisted"));
  };
  const wlPanel = h("div", { class: "foot-panel hidden", id: "pc-whitelist", role: "group", "aria-labelledby": "wl-title" },
    h("div", { class: "row" }, h("strong", { id: "wl-title", class: "grow" }, "Whitelist"), wlSwitch),
    h("p", { class: "mt-s" }, wlNote),
    h("div", { class: "wl-scroll" }, wlList),
    h("div", { class: "row mt-s" }, wlName, h("button", { class: "btn small primary", onclick: wlAdd }, "Add")), wlError,
    h("p", { class: "small mt-s" }, h("a", { href: link("players") }, "Everything else is on the Players page →")));

  // ---- the Broadcast panel
  const bcText = h("input", { placeholder: "Message to everyone online", autocomplete: "off", maxlength: BROADCAST_MAX, "aria-label": "Message to everyone online",
    oninput: () => bcCount.textContent = `${bcText.value.length} / ${BROADCAST_MAX}`,
    onkeydown: (e) => { if (e.key === "Enter" && !e.isComposing) bcSend(); } });
  const bcCount = h("span", { class: "muted small bc-count" }, `0 / ${BROADCAST_MAX}`);
  const bcSendBtn = h("button", { class: "btn small primary", onclick: () => bcSend() }, "Send");
  const bcNote = h("p", { class: "muted small mt-s" }, "Sent with the server's say command, as one line. It shows in the console above.");
  const bcSend = async () => {
    const message = bcText.value.trim();
    if (!message) return;
    const r = await act(() => api("/api/broadcast", { method: "POST", body: { message } }));
    if (r) { bcText.value = ""; bcCount.textContent = `0 / ${BROADCAST_MAX}`; toast(r.message); con.poll(); }
  };
  const bcPanel = h("div", { class: "foot-panel hidden", id: "pc-broadcast", role: "group", "aria-label": "Broadcast" },
    h("div", { class: "row" }, bcText, bcCount, bcSendBtn), bcNote);

  // ---- the footer
  const toggles = {};
  const setPanel = (which) => {
    panel = panel === which ? null : which;
    for (const [name, [btn, box]] of Object.entries(toggles)) {
      btn.setAttribute("aria-expanded", String(panel === name));
      box.classList.toggle("hidden", panel !== name);
    }
    if (panel === "whitelist") { renderWhitelist(); poll(); }
    const field = panel === "whitelist" ? wlName : panel === "broadcast" ? bcText : null;
    if (field) field.focus();
  };
  const footBtn = (which, label, box) => {
    const btn = h("button", { type: "button", class: "btn small", "aria-expanded": "false", "aria-controls": box.id, onclick: () => setPanel(which) }, label);
    toggles[which] = [btn, box];
    return btn;
  };
  const foot = viewer ? null : h("div", { class: "row mt-s player-foot" },
    footBtn("whitelist", "Whitelist", wlPanel), footBtn("broadcast", "Broadcast", bcPanel));
  for (const box of [wlPanel, bcPanel]) box.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && panel) { e.stopPropagation(); const btn = toggles[panel][0]; setPanel(panel); btn.focus(); }
  });

  let asking = false, askAgain = false;
  let fresh = false;
  const poll = async (now) => {   // (poll(true): look again even with nobody online, after the ping switch changed)
    const wantNames = panel === "whitelist";
    if (now === true) fresh = true;
    if (!names.length && !wantNames && info && !fresh) return;   // (nobody to describe: nothing to ask, after the first look)
    if (asking) { askAgain = true; return; }   // (one question at a time; again right after if something changed meanwhile)
    asking = true; fresh = false;
    const r = await api(`/api/players/online${wantNames ? "?whitelist=1" : ""}`).catch(() => null);
    asking = false;
    if (askAgain) { askAgain = false; setTimeout(poll, 0); }
    if (!r) return;
    info = r;
    sync();
    if (panel === "whitelist") renderWhitelist();
  };
  const set = (list_, max_, state_) => {
    names = [...list_].sort((a, b) => a.toLowerCase() < b.toLowerCase() ? -1 : a.toLowerCase() > b.toLowerCase() ? 1 : 0);
    max = max_; state = state_;
    bcSendBtn.disabled = bcText.disabled = state !== "running";
    bcText.title = state === "running" ? "" : t("Start the server first");
    sync();
  };
  const el = h("div", { class: "card players-card" }, h("h3", {}, "Connected Players ", count), live, empty, scroll, pingNote,
    pingSwitch,
    foot, foot ? [wlPanel, bcPanel] : null, mapLink);
  return { el, set, poll };
}

views.dashboard = () => {
  const statusBody = h("dl", { class: "kv" });
  const events = h("div", { class: "events" },
    h("p", { class: "muted small activity-empty" }, "Nothing yet. What Craft Conductor does for this server shows here: starting and stopping it, backups, updates and problems."));
  const cpu = meter("CPU", "cpu"), mem = meter("RAM", "ram"), disk = meter("Disk", "disk"), players = meter("Players", "players");
  const perf = perfMeter();
  const lag = lagBox();
  const tun = tunnelCard();
  // The console lives here (there's no Console page any more), with the logs and crash reports folders at the top right
  // of its card (on this computer), and the switch between Activity (Craft Conductor's own log) and the console.
  const con = consolePanel({ compact: true, tools: [folderBtn("logs", "Logs folder"), folderBtn("crash", "Crash reports")], activity: events });
  // Under the console: Check my setup, Why am I lagging? and Play on this computer.
  const tools = h("div", { class: "row dash-tools" });
  const play = h("button", { class: "btn", "data-fkey": "play-here", onclick: () => playHere(play) }, ccText("🎮 Play on this computer", "play"));
  const renderTools = () => {
    const r = perf.last;
    if (r) lag.setSpark(!!r.spark, r.spark_url || null);
    refill(tools, JSON.stringify([r && r.running && r.status]),
      isOwner() ? h("button", { class: "btn", "data-fkey": "doctor", onclick: openDoctor }, ccText("🩺 Check my setup", "doctor")) : null,
      lag.el,
      hubInfo && hubInfo.local ? play : null,
      r && r.running && (r.status === "bad" || r.status === "warn") ? slowTips() : null);
  };
  const loadPerf = async () => { const r = await perf.load(); if (r) lag.setUp(!!r.running); renderTools(); };
  const pc = playersCard(con);
  const lagBanner = h("div");
  const problemBox = h("div");
  let problemShown = "";
  let evSeq = 0;

  const gb = (n) => n < 1024 ** 3 ? Math.round(n / 1024 ** 2) + " MB" : (n / 1024 ** 3).toFixed(n >= 10 * 1024 ** 3 ? 0 : 1) + " GB";
  const renderMeters = (s) => {
    players.set(s.max_players ? 100 * s.players.length / s.max_players : 0, `${s.players.length} / ${s.max_players}`, "Connected players");
    disk.set(s.disk && s.disk.total_bytes ? 100 * s.disk.used_bytes / s.disk.total_bytes : null,
      s.disk ? `${gb(s.disk.used_bytes)} / ${gb(s.disk.total_bytes)}` : "—",
      s.disk ? `used / total on this drive (${gb(s.disk.free_bytes)} free)` : "Disk usage unavailable");
    const r = s.resources;
    if (!r) {
      const idle = s.state === "starting" ? "starting…" : "server stopped";
      cpu.set(0, "—", idle); mem.set(0, "—", idle);
      return;
    }
    cpu.set(r.cpu_percent, r.cpu_percent === null ? "…" : `${Math.round(r.cpu_percent)}%`,
      `of ${r.cpus} CPU core${r.cpus === 1 ? "" : "s"}`);
    mem.set(100 * r.memory_bytes / r.memory_max_bytes, `${gb(r.memory_bytes)} / ${gb(r.memory_max_bytes)}`,
      "used / allowed" + (r.system_memory_bytes ? ` · this computer has ${gb(r.system_memory_bytes)}` : ""));
  };

  // What went wrong (a crash or a failed start), in plain words with the fixes Craft Conductor can do.
  const renderProblem = (p) => {
    const key = p ? JSON.stringify([p.time, p.fixed]) : "";
    if (key === problemShown) return;
    problemShown = key;
    if (!p) { fill(problemBox); return; }
    const press = async (a) => {
      if (a.kind === "backups") { location.hash = link("backups"); return; }
      const body = { kind: a.kind, filename: a.filename };
      if (a.kind === "eula") {
        if (!(await ask("Minecraft's End User License Agreement (EULA) is Mojang's terms for running a Minecraft server. " +
          "Read it at https://aka.ms/MinecraftEULA.\n\nDo you accept it?", { ok: "I accept the EULA" }))) return;
        body.accept = true;
      }
      const r = await act(() => api("/api/problem/fix", { method: "POST", body }), null);
      if (r) { toast(r.message); refreshStatus(); }
    };
    fill(problemBox, h("div", { class: "notice bad mt problem" },
      h("div", { class: "row" }, h("strong", { class: "grow" }, p.kind === "start" ? "The server didn't start: " : "The server crashed: ", p.title),
        h("span", { class: "muted small" }, ago(p.time))),
      h("p", { class: "small" }, p.words),
      p.evidence ? h("details", { class: "small" }, h("summary", {}, "What Minecraft said"), h("pre", { class: "log" }, p.evidence)) : null,
      p.fixed ? h("div", { class: "row mt-s" }, h("span", { class: "grow small ok-text" }, `✓ ${p.fixed}`),
        h("button", { class: "btn primary small", onclick: async () => { const keep = await startChoice(server); if (keep) act(() => api("/api/server/start", { method: "POST", body: keep }), "Starting…").then(() => press({ kind: "dismiss" })); } }, "Start the server"))
        : h("div", { class: "row mt-s" }, (p.actions || []).map((a) => h("button", { class: "btn small primary", onclick: () => press(a) }, a.label)),
          h("button", { class: "btn small ghost", onclick: () => press({ kind: "dismiss" }) }, "Dismiss"))));
  };

  const render = (s) => {
    renderProblem(s.problem);
    renderMeters(s);
    pc.set(s.players, s.max_players, s.state);
    const kv = (k, v) => h("div", { class: "kv-item" }, h("dt", {}, k), h("dd", {}, v));
    fill(statusBody,  // (the state: in the top bar)
      kv("Uptime", s.uptime ? fmtDuration(s.uptime) : "—"),
      kv("Minecraft", s.minecraft || "not installed"),
      kv("Loader", `${s.loader} ${s.loader_version || ""}`),
      kv("Java", s.java_major ? `Java ${s.java_major}${s.java_forced ? ` (forced ${s.java_forced})` : ""}` : "—"),
      kv("Mods", String(s.mods)),
      kv("Port", s.port),
    );
    const u = s.update;
    refill(lagBanner, JSON.stringify([u && u.lagging, s.minecraft]), u ? laggingNotice(u.lagging, s.minecraft) : null);
  };

  const pollEvents = async () => {
    const r = await api(`/api/events?since=${evSeq}`).catch(() => null);
    if (!r) return;
    evSeq = r.last;
    if (r.events.length) { const none = events.querySelector(".activity-empty"); if (none) none.remove(); }
    for (const e of r.events) {
      events.prepend(h("div", { class: "ev " + e.level }, h("time", {}, fmtClock(e.time)), h("span", {}, e.message)));
    }
    while (events.childElementCount > 200) events.lastChild.remove();
  };

  fill($("#main"),
    h("h1", { class: "view-title" }, "Dashboard"),
    problemBox,
    lagBanner,
    h("section", { class: "cc-panel cc-dashboard", "aria-label": "Server dashboard" },
      h("div", { class: "cc-telemetry-grid", "aria-label": "Server telemetry" }, cpu.el, mem.el, disk.el, players.el, perf.el),
      h("div", { class: "cc-dashboard-layout" },
        h("div", { class: "cc-dashboard-main" }, con.el, tools),
        h("aside", { class: "cc-dashboard-rail", "aria-label": "Server details" }, pc.el,
          card("Runtime Parameters", statusBody,
            h("div", { class: "row mt-s" }, folderBtn("server", "Server folder"), folderBtn("world", "World folder")))))),
    tun.el,
  );
  renderTools();
  if (status) render(status);
  every(3000, pollEvents);
  every(30000, loadPerf);
  every(60000, () => tun.load());
  every(1000, con.poll);
  every(5000, pc.poll);
  // (an old Console link: the command box, once the page is up; route() puts the focus on the page first)
  if (consoleWanted) { consoleWanted = false; setTimeout(() => { if (con.input.isConnected) con.input.focus(); }, 0); }
  return { onStatus: render };
};

let consoleWanted = false;  // (an old #s/<id>/console link: the Dashboard, with the console's box ready to type in)

// Mods holding back a newer Minecraft. After a month (and every month after) the admin is
// asked whether to remove them and update; "Keep waiting" hides it until the next reminder.
function laggingNotice(lag, installed, always = false) {
  if (!lag || !lag.mods.length) return null;
  const round = Math.floor(lag.days / lag.remind_days);
  const key = `craft-conductor-lag-${server}-${lag.version}-${round}`;
  let hidden = false;
  try { hidden = localStorage.getItem(key) === "1"; } catch (_) { /* private mode */ }
  if (!always && (!lag.due || hidden)) return null;
  const removable = lag.mods.filter((m) => m.config);
  const el = h("div", { class: "notice " + (lag.due ? "warn" : "") + " lagging" },
    h("strong", {}, lag.due ? `Minecraft ${lag.version} came out ${lag.days} days ago, and ${lag.mods.length === 1 ? "a mod hasn't" : `${lag.mods.length} mods haven't`} caught up`
      : `Minecraft ${lag.version} is out; waiting for ${lag.mods.length === 1 ? "a mod" : `${lag.mods.length} mods`} to support it`),
    h("p", { class: "small" }, `The server stays on Minecraft ${installed} until every mod supports ${lag.version}, so nothing breaks. ` +
      (lag.due ? "You can wait longer, or remove these mods and update now:" : `Craft Conductor reminds you ${lag.remind_days} days after the release if they still haven't. These are:`)),
    h("ul", { class: "small" }, lag.mods.map((m) => h("li", {}, h("strong", {}, m.name), m.required ? h("span", { class: "tag" }, "required") : null,
      h("span", { class: "muted" }, ` — ${m.reason}`)))),
    h("div", { class: "row" },
      removable.length ? h("button", { class: "btn " + (lag.due ? "danger" : "small"), onclick: async () => {
        const names = removable.map((m) => m.name).join(", ");
        if (!(await ask(`Remove ${names} from this server and update to Minecraft ${lag.version}?\n\n` +
          "Their blocks and items disappear from the world. A backup is made first, and the update rolls back if the new version fails to start. " +
          "You can add the mods back later, once they support the new version.", { ok: "Remove and update", danger: true }))) return;
        act(() => api("/api/updates/remove-and-upgrade", { method: "POST", body: { version: lag.version, mods: removable.map((m) => m.config) } }),
          `Removing ${removable.length} mod(s) and updating…`);
      } }, `Remove ${removable.length === 1 ? "it" : "them"} and update to ${lag.version}`) : null,
      lag.due && !always ? h("button", { class: "btn ghost", onclick: () => { try { localStorage.setItem(key, "1"); } catch (_) {} el.remove(); } }, "Keep waiting") : null));
  return el;
}

// Why a newer Minecraft isn't installable yet: the loader and every installed mod, coloured.
function openReadiness(versions, installed) {
  const body = h("div", { class: "readiness-body" }, h("p", { class: "muted" }, "Checking each mod…"));
  const pick = h("select", { "aria-label": "Minecraft version" }, versions.map((v) => h("option", { value: v }, `Minecraft ${v}`)));
  const legend = h("div", { class: "row small legend" },
    h("span", { class: "dotc green" }), "ready (a release build)",
    h("span", { class: "dotc yellow" }), "only an alpha/beta build (may be unstable)",
    h("span", { class: "dotc red" }), "no build yet",
    h("span", { class: "dotc unknown" }), "can't tell");
  const load = async () => {
    fill(body, h("p", { class: "muted" }, `Checking each mod for Minecraft ${pick.value}…`));
    const r = await api(`/api/updates/readiness?version=${encodeURIComponent(pick.value)}`).catch((e) => { fill(body, h("div", { class: "notice bad" }, e.message)); return null; });
    if (!r || r.minecraft !== pick.value) return;
    const row = (state, name, detail, extra) => h("li", { class: "ready-row " + state }, h("span", { class: "dotc " + state, title: state }),
      h("div", { class: "grow" }, h("strong", {}, name), extra || null, h("div", { class: "muted small" }, detail)));
    const n = r.counts;
    const verdict = r.loader.state === "red" ? `${r.loader.name} doesn't support Minecraft ${r.minecraft} yet, so nothing can move until it does.`
      : n.red ? `${n.red} mod${n.red === 1 ? " has" : "s have"} no build for Minecraft ${r.minecraft} yet.`
        : n.unknown || r.loader.state === "unknown" ? "Compatibility could not be confirmed for every file. Check local files on Mods and retry any failed lookups before upgrading."
        : n.yellow ? `Every mod has a build, but ${n.yellow} only ${n.yellow === 1 ? "has" : "have"} alpha/beta builds. Craft Conductor waits for releases unless you allow early builds.`
          : `Every installed mod has a release build for Minecraft ${r.minecraft}. Check this version to prepare an update and verify required dependencies.`;
    fill(body,
      h("div", { class: "notice " + (r.loader.state === "red" || n.red ? "bad" : n.yellow || n.unknown || r.loader.state === "unknown" ? "warn" : "ok") }, verdict),
      r.strategy === "mods-only" ? h("p", { class: "muted small" }, "This server is set to stay on its current Minecraft version. Check now only checks mod updates for that version. You can check this version explicitly below, or change Minecraft version in Settings.") : null,
      h("button", { class: "btn", onclick: async () => {
        const result = await act(() => api("/api/updates/check", { method: "POST", body: { target: r.minecraft } }), "Checking selected version…");
        if (result) closeBrowser();
      } }, `Check Minecraft ${r.minecraft}`),
      h("ul", { class: "list mt-s" },
        row(r.loader.state, `${r.loader.name[0].toUpperCase()}${r.loader.name.slice(1)} (server type)`,
          r.loader.state === "green" ? `ready (${r.loader.version})` : r.loader.state === "red" ? `no ${r.loader.name} build for Minecraft ${r.minecraft} yet` : "couldn't check it right now"),
        r.mods.map((m) => row(m.state, m.name,
          { green: "has a release build", yellow: `only ${m.channel} builds so far`, red: `no build for Minecraft ${r.minecraft} yet`, unknown: "can't tell (your own file, or the lookup failed)" }[m.state] +
            (m.installed === false ? " · added, installed with the next update" : ` · installed ${m.version}`),
          [m.needed_by ? h("span", { class: "tag" }, `needed by ${m.needed_by}`) : null, m.required ? null : h("span", { class: "tag" }, "optional")]))),
      r.mods.length ? null : h("p", { class: "empty" }, "No mods installed."));
  };
  pick.addEventListener("change", load);
  openSidePane(h("div", { class: "readiness" },
    h("div", { class: "row" }, h("h2", { class: "grow" }, "Why it's waiting"), pick,
      h("button", { class: "btn ghost small", onclick: () => closeBrowser() }, "Close")),
    h("p", { class: "muted small" }, `This server is on Minecraft ${installed || "(not installed yet)"}. Each installed mod, checked for the version above:`),
    legend, body), "Update readiness");
  load();
}

// Update rehearsal: the update tried on a copy of the server (world included) that runs for a
// few minutes where nobody can join; then a report, and "Update for real".
function rehearsalCard(c, applyNow, applyBtn) {
  const el = h("div", { class: "card" });
  const minutes = h("select", { "aria-label": "How long to watch the copy" },
    [[1, "1 minute"], [3, "3 minutes"], [5, "5 minutes"], [10, "10 minutes"]].map(([n, label]) => h("option", { value: n, selected: n === 3 }, label)));
  let timer = null;
  const stat = (label, value, cls = "") => h("div", { class: "rehearsal-stat " + cls }, h("span", { class: "muted small" }, label), h("strong", {}, value));
  const report = (r) => {
    const cur = r.fingerprint === c.fingerprint;
    const cm = r.complaints || { mods: [], other: { warnings: 0, errors: 0, examples: [] }, lag: { count: 0, worst_ms: 0 } };
    const tps = r.tps_avg === null || r.tps_avg === undefined ? "not measured"
      : `${r.tps_avg} TPS` + (r.tps_min !== null && r.tps_min < r.tps_avg ? ` (lowest ${r.tps_min})` : "");
    const cls = { good: "ok", warn: "warn", bad: "bad" }[r.verdict] || "bad";
    return h("div", {},
      h("div", { class: "notice " + cls }, h("strong", {}, { good: "✓ ", warn: "⚠ ", bad: "✗ " }[r.verdict] || ""), t(r.summary || r.error || "")),
      h("p", { class: "muted small" }, `Minecraft ${r.from || "?"} → ${r.to || "?"}, tried ${ago(r.finished)}` +
        (cur ? "." : ". That was for an earlier version of this update: test again to try this one.")),
      r.started ? h("div", { class: "rehearsal-stats" },
        stat("Started in", `${r.start_seconds} s`),
        stat("Kept up", tps, r.tps_avg !== null && r.tps_avg < 18 ? "bad-text" : ""),
        stat("Fell behind", cm.lag.count ? `${cm.lag.count} time(s), worst ${Math.round(cm.lag.worst_ms / 50)} ticks` : "never", cm.lag.count >= 3 ? "bad-text" : ""),
        stat("Ran for", `${r.minutes} min`)) : null,
      cm.mods.length ? h("div", { class: "mt-s" }, h("strong", {}, "Mods that complained in the log"),
        h("ul", { class: "list" }, cm.mods.map((m) => h("li", {}, h("details", { class: "grow" },
          h("summary", {}, h("strong", {}, m.name), " ",
            m.errors ? h("span", { class: "tag bad" }, `${m.errors} error(s)`) : null, " ",
            m.warnings ? h("span", { class: "tag" }, `${m.warnings} warning(s)`) : null),
          h("pre", { class: "rehearsal-lines" }, m.examples.join("\n"))))))) : null,
      cm.other.warnings + cm.other.errors ? h("details", { class: "mt-s" },
        h("summary", { class: "muted small" }, `${cm.other.warnings + cm.other.errors} other warning(s) not about a particular mod`),
        h("pre", { class: "rehearsal-lines" }, cm.other.examples.join("\n"))) : null,
      r.diagnosis && r.diagnosis.suspects && r.diagnosis.suspects.length ? h("p", { class: "small" }, t("Suspects:") + " " + r.diagnosis.suspects.map((x) => x.name).join(", ")) : null,
      r.last_lines ? h("details", { class: "mt-s" }, h("summary", { class: "muted small" }, "The copy's last lines"),
        h("pre", { class: "rehearsal-lines" }, r.last_lines.join("\n"))) : null,
      r.note ? h("p", { class: "muted small" }, r.note) : null,
      cur ? h("div", { class: "row mt-s" },
        h("button", { class: r.verdict === "bad" ? "btn danger" : "btn primary", onclick: applyNow }, r.verdict === "bad" ? "Update anyway" : "Update for real"),
        h("span", { class: "muted small" }, r.verdict !== "bad" ? "The real update still makes a backup first."
          : (r.diagnosis && r.diagnosis.suspects && r.diagnosis.suspects.length) || cm.mods.some((m) => m.errors)
            ? "Not recommended: fix the problem first (update or remove the mod named)." : "Not recommended: fix the problem first (see the copy's last lines).")) : null);
  };
  const render = (st) => {
    const job = st.rehearsal && st.rehearsal.state === "running" ? st.rehearsal : null;
    const last = st.rehearsal && st.rehearsal.state === "failed" ? st.rehearsal : null;
    if (st.report && st.report.fingerprint === c.fingerprint && ["good", "warn"].includes(st.report.verdict)) {
      applyBtn.textContent = t("Apply update") + " ✓";
      applyBtn.title = t("It worked on a copy of the server");
    }
    fill(el, h("h3", {}, "Test it on a copy first"),
      h("p", { class: "muted small" }, "Craft Conductor tries the update on a copy of the server for a few minutes, where nobody can join, then reports how it went. Your server isn't touched."),
      job ? h("div", {},
        h("div", { class: "row" }, h("span", { class: "grow" }, t(job.step || "Getting ready…")),
          h("button", { class: "link-btn", onclick: () => api("/api/updates/rehearsal/stop", { method: "POST" }).catch(() => null) }, "Stop")),
        (() => { const bar = h("div", { class: "bar" + (job.progress === null ? " indeterminate" : "") }, h("div", { class: "bar-fill" }));
          if (job.progress !== null) bar.firstChild.style.width = `${Math.round(job.progress * 100)}%`; return bar; })())
        : h("div", { class: "row" }, h("label", { class: "row small" }, "Watch it for", minutes),
          h("button", { class: "btn", onclick: start }, st.report ? "Test again" : "Test the update")),
      last && last.result ? h("div", { class: "notice bad mt-s" }, t("The test couldn't be done:") + " " + last.result.error) : null,
      st.report && !job ? h("div", { class: "mt-s" }, report(st.report)) : null);
    if (job && !timer) timer = setInterval(poll, 2000);
    if (!job && timer) { clearInterval(timer); timer = null; }
  };
  const poll = async () => {
    if (timer && !el.isConnected) { clearInterval(timer); timer = null; return; }  // (the page moved on)
    const st = await api("/api/updates/rehearsal").catch(() => null);
    if (st) render(st);
  };
  async function start() {
    const n = Number(minutes.value);
    if (!(await ask(`Test the update to Minecraft ${c.target} on a copy? Copying the server takes a moment (longer for a big world), ` +
      `then the copy runs for ${n} minute(s). The computer works harder meanwhile, and it needs free disk space for the copy.`, { id: "rehearse-update", ok: "Test it" }))) return;
    const r = await api("/api/updates/rehearsal", { method: "POST", body: { target: c.target, minutes: n } }).catch((e) => { toast(e.message, true); return null; });
    if (r) poll();
  }
  poll();
  return el;
}

// A server made from a modpack: its newer versions, what moving to one changes, and Update the pack
// (packupdate.py). Empty for other servers.
function modpackCard() {
  const box = h("div");
  api("/api/modpack").then((r) => {
    if (!r.pack) return;
    const out = h("div", { class: "mt-s", "aria-live": "polite" });
    const names = (list) => list.length > 6 ? `${listNames(list.slice(0, 6))} and ${list.length - 6} more` : listNames(list);
    const changes = (v, x, where) => {
      const lines = [
        x.minecraft ? `Minecraft moves to ${x.minecraft} (the world is upgraded; a backup is made first).` : null,
        x.loader_version ? `${LOADER_LABELS[x.loader] || x.loader} moves to ${x.loader_version}, the pack's build.` : null,
        x.added.length ? `Adds ${names(x.added)}.` : null,
        x.removed.length ? `Takes off ${names(x.removed)}.` : null,
        x.updated ? `${x.updated} mod(s) move to the pack's new files.` : null,
        x.kept_removed.length ? `${names(x.kept_removed)} stay${x.kept_removed.length === 1 ? "s" : ""} left out, as you chose.` : null,
        x.kept_held.length ? `${names(x.kept_held)} stay${x.kept_held.length === 1 ? "s" : ""} at the version you picked.` : null,
        x.friends_added.length || x.friends_removed.length || x.friends_updated
          ? `Friends' download: ${[x.friends_added.length ? `adds ${names(x.friends_added)}` : null, x.friends_removed.length ? `takes off ${names(x.friends_removed)}` : null,
            x.friends_updated ? `${x.friends_updated} mod(s) move to the pack's new files` : null].filter(Boolean).join(", ")}.` : null,
        "Its config files are updated too, except the ones you changed since (they're kept).",
      ].filter(Boolean);
      fill(where, h("div", { class: "notice mt-s" }, h("strong", {}, `Updating to ${x.name}:`), h("ul", { class: "list small" }, lines.map((l) => h("li", {}, l)))),
        can("updates.apply") ? h("div", { class: "row mt-s" }, h("button", { class: "btn primary", onclick: async () => {
          if (!(await ask(`Update the pack to ${x.name}?\n\nA backup is made first; if the server doesn't start on the new version, everything is put back as it was.`, { ok: "Update the pack" }))) return;
          act(() => api("/api/modpack/update", { method: "POST", body: { version: v.id } }), "Updating the pack…");
        } }, "Update the pack")) : null);
    };
    const look = async () => {
      fill(out, h("p", { class: "muted small" }, "Looking for newer versions of the pack…"));
      const v = await api("/api/modpack/check", { method: "POST", body: {} }).catch((e) => { fill(out, h("div", { class: "notice warn small" }, e.message)); return null; });
      if (!v) return;
      // (versions only for an older Minecraft aren't offered: the world can be damaged going back, #329)
      const older = v.older ? h("p", { class: "muted small mt-s" }, `${v.older} newer version${v.older === 1 ? "" : "s"} of the pack for an older Minecraft than this server's ` +
        `${v.world} ${v.older === 1 ? "isn't" : "aren't"} offered: opening the world in an older Minecraft can damage it. To play one, make a new server from it.`) : null;
      if (!v.newer.length) { fill(out, h("p", { class: "ok-text small" }, `✓ ${v.current ? v.current.name : r.pack.name} is the newest version of the pack for this server's Minecraft.`), older); return; }
      const pick = h("select", { "aria-label": "Version of the pack" }, v.newer.map((x) => h("option", { value: x.id },
        `${x.name}${x.minecraft.length ? ` (Minecraft ${x.minecraft[x.minecraft.length - 1]})` : ""}${x.channel !== "release" ? ` · ${x.channel}` : ""}`)));
      const see = async () => {
        const x = v.newer.find((y) => y.id === pick.value);
        fill(more, h("p", { class: "muted small" }, "Downloading the pack to see what changes…"));
        const d = await api("/api/modpack/check", { method: "POST", body: { version: x.id } }).catch((e) => { fill(more, h("div", { class: "notice warn small" }, e.message)); return null; });
        if (d) changes(x, d, more);
      };
      const more = h("div");
      fill(out, h("div", { class: "row wrap" }, pick, h("button", { class: "btn", onclick: see }, "See what changes")), older, more);
    };
    const loader = r.pack.loader_version ? ` and ${LOADER_LABELS[r.pack.loader] || r.pack.loader} at ${r.pack.loader_version}` : "";
    fill(box, card("Modpack", h("p", { class: "muted small" }, `This server was made from ${r.pack.name || "a modpack"}. Its mods are held at the pack's files${loader}, ` +
      "so players on the pack can join; a new version of the pack is what moves them on."),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: look }, "Look for a new version of the pack")), out));
  }).catch(() => {});
  return box;
}

views.updates = () => {
  const body = h("div");
  const load = async () => {
    const r = await api("/api/updates").catch(() => null);
    if (!r) return;
    const c = r.check;
    const s = status || {};
    const checkBtn = h("button", { class: "btn", onclick: () => act(() => api("/api/updates/check", { method: "POST", body: {} }), "Checking…") }, "Check now");
    // Betas are tried on a copy, so the real world never meets one.
    const betaCard = h("div");
    api("/api/beta").then((r) => {
      if (!r.betas.length || !r.copies) return;
      const pick = h("select", { "aria-label": "Beta version" }, r.betas.map((v) => h("option", { value: v }, `Minecraft ${v}`)));
      fill(betaCard, card(["Test a beta version", infoTip("Craft Conductor makes a separate copy of this server (world, mods and settings) on the beta, so this server and its world aren't touched. In the copy, mods that don't support the beta yet are left out. Delete the copy when you're done.")],
        h("p", { class: "muted small" }, "Try snapshots on a separate copy of this server."),
        h("div", { class: "row" }, pick, h("button", { class: "btn", onclick: async () => {
          if (!(await ask(`Make a copy of this server on Minecraft ${pick.value}? It appears in your server list as a separate server.`, { ok: "Make a copy" }))) return;
          act(() => api("/api/beta/test", { method: "POST", body: { version: pick.value } }), "Copying the server…");
        } }, "Make a test copy"))));
    }).catch(() => {});
    const packCard = modpackCard();
    if (!c) {
      fill(body, card(null, h("p", {}, "No update check has run yet."), checkBtn), packCard, h("div", { class: "mt" }, betaCard));
      return;
    }
    const applyNow = async () => {
      const running = s.state === "running";
      if (await ask(`Update to Minecraft ${c.target}?` + (running ? "\n\nPlayers get an in-game countdown, then the server restarts. A backup is made first and it rolls back automatically if the new version fails to start." : ""), { id: "update-minecraft", ok: "Update" }))
        act(() => api("/api/updates/apply", { method: "POST", body: { target: c.target } }), "Update started");
    };
    const applyBtn = h("button", {
      class: "btn primary", disabled: !can("updates.apply") || c.up_to_date || !c.target || c.manual.length > 0, onclick: applyNow,
      title: can("updates.apply") ? null : t("Applying updates is the owner's (or someone they gave it to)"),
    }, c.installed ? "Apply update" : "Install server");
    const rehearseCard = can("updates.apply") && c.installed && c.target && !c.up_to_date && !c.manual.length ? rehearsalCard(c, applyNow, applyBtn) : null;

    // Newer versions to explain, newest first (the blocked ones the check found, and the latest).
    const newer = [...new Set([c.latest, ...c.blocked.map((b) => b.minecraft)].filter((v) => v && v !== c.installed))];
    const summary = c.up_to_date
      ? h("div", { class: c.latest === c.installed ? "notice ok" : "notice warn" },
          c.latest === c.installed ? `Up to date on the latest release, Minecraft ${c.installed}.`
            : [s.strategy === "mods-only"
              ? `Up to date on Minecraft ${c.installed} (pinned to this version; checking mod updates only). `
              : s.mods === 0
                // (no mods hold it back: it only means the last check, made before this release or without it, didn't find it)
                ? `Up to date on Minecraft ${c.installed} (${ago(c.checked_at)}). Minecraft ${c.latest} is out. `
                : `Up to date on Minecraft ${c.installed} (newest version your mods support; ${c.latest} waiting). `,
              s.mods === 0 ? h("button", { class: "btn small primary", onclick: () => act(() => api("/api/updates/check", { method: "POST", body: {} }), "Checking…") }, "Check now") : null,
              h("button", { class: "btn small", onclick: () => openReadiness(newer, c.installed) }, "Show why")])
      : c.target
        ? h("div", { class: "notice warn" }, h("strong", {}, c.installed === c.target ? `Ready: mod updates for Minecraft ${c.target}`
            : `Ready: Minecraft ${c.installed || "(new install)"} → ${c.target}`),
            c.loader_version ? h("span", { class: "muted" }, `  (loader ${c.loader_version})`) : null)
        : h("div", { class: "notice bad" }, "No installable combination of Minecraft, loader and required mods was found.");

    const openManual = () => openManualDownloads({ items: c.manual,
      onArrived: (r) => { if (!r.left) { closeModManager(); load(); } } });
    const manualKey = c.manual.map((m) => m.filename).join("|");
    if (c.manual.length && manualKey !== manualShown) { manualShown = manualKey; openManual(); }  // (slides open once per set)
    const manual = c.manual.length ? card("Manual downloads needed",
      h("p", { class: "muted" }, `${c.manual.length} mod(s) can't be downloaded by Craft Conductor: their authors don't allow other apps to. ` +
        "Download each from CurseForge and drop the files on the panel (or copy them into the manual-downloads folder).",
        isOwner() ? " " + t("While the panel is open, Craft Conductor also finds them in your Downloads folder.") : ""),
      h("ul", { class: "list" }, c.manual.map((m) => h("li", {}, h("strong", {}, m.name), " ", h("code", {}, m.filename)))),
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: openManual }, "Download them by hand"),
        folderBtn("manual", "Manual-downloads folder"))) : null;

    const changes = c.changes.length ? card("Changes", h("ul", { class: "list" }, c.changes.map((line) =>
      h("li", { class: line.startsWith("+") ? "change-add" : line.startsWith("-") ? "change-rm" : "" }, line)))) : null;

    const blocked = c.blocked.length ? card("Newer versions that are blocked",
      h("div", { class: "row mb" }, h("button", { class: "btn small", onclick: () => openReadiness(newer, c.installed) }, "Show why, mod by mod")),
      h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Minecraft"), h("th", {}, "Waiting on"))),
        h("tbody", {}, c.blocked.map((b) => h("tr", {},
          h("td", {}, b.minecraft),
          h("td", {}, h("ul", { class: "list" },
            b.loader_missing ? h("li", {}, b.loader_reason || "Its server type has no build for this version yet") : null,
            b.blockers.map((x) => h("li", {}, h("div", {}, h("strong", {}, x.name), x.waiting ? h("span", { class: "tag" }, "optional") : null,
              h("div", { class: "muted small" }, x.reason)))))),
        ))))) : null;

    const dropped = c.dropped.length ? card("Left out (optional or client-only)",
      h("ul", { class: "list" }, c.dropped.map((x) => h("li", {}, h("div", {}, h("strong", {}, x.name), h("div", { class: "muted small" }, x.reason)))))) : null;


    fill(body, 
      summary,
      laggingNotice(c.lagging, c.installed, true),
      h("div", { class: "row mb mt-s" }, applyBtn, checkBtn, h("span", { class: "muted small" }, `Last checked ${ago(c.checked_at)}`)),
      manual, rehearseCard, changes, blocked, dropped, packCard, h("div", { class: "mt" }, betaCard));
  };
  fill($("#main"), h("h1", { class: "view-title" }, "Updates"), body);
  load();
  return { onJobDone: load };
};

views.players = () => {
  const body = h("div");
  const searchIn = h("input", { type: "search", placeholder: "Search players…", autocomplete: "off", "aria-label": t("Search players"), class: "grow" });
  const searchStatus = h("span", { class: "muted small" });
  const name = h("input", { placeholder: "Player name", autocomplete: "off", maxlength: 16, "aria-label": "Player name" });
  const reason = h("input", { placeholder: "Reason (optional, shown when kicked/banned)", maxlength: 200, "aria-label": "Reason (optional, shown when kicked/banned)" });
  let data = null;
  let expanded = null;  // `${where}:${name.toLowerCase()}` of the open player row

  const CONFIRM = {
    kick: (n) => `Kick ${n}?`, ban: (n) => `Ban ${n}? They won't be able to join until pardoned.`,
    "ban-ip": (n) => `Ban the IP address of ${n}? Everyone on that connection will be blocked.`,
    op: (n) => `Make ${n} an operator? Operators can run any command, including /stop and /op.`,
  };
  const run = async (action, target, why) => {
    if (CONFIRM[action] && !(await ask(CONFIRM[action](target), { id: action === "kick" ? "kick" : null, ok: action === "op" ? "Make operator" : action === "kick" ? "Kick" : "Ban", danger: action !== "op" }))) return;
    const r = await act(() => whitelistOffAsked((extra) => api("/api/players/action", { method: "POST", body: { action, name: target, reason: why || reason.value, ...extra } })));
    if (r) { toast(r.message); setTimeout(load, 800); }
  };
  // (data-fkey: where the focus goes when the list is rebuilt; Op and De-op, Ban and Pardon, are one place)
  const SLOT = { kick: "kick", op: "op", deop: "op", "whitelist-add": "wl", "whitelist-remove": "wl", ban: "ban", pardon: "ban", "ban-ip": "banip", "pardon-ip": "banip" };
  const btn = (label, action, target, cls = "", where = "") => h("button", { class: `btn small ${cls}`, "data-act": "player", "data-action": action,
    "data-target": target, "data-fkey": `${where}:${target}:${SLOT[action] || action}` }, label);
  delegate(body, {
    player: (b) => run(b.dataset.action, b.dataset.target),
    toggle: (b) => { expanded = expanded === b.dataset.key ? null : b.dataset.key; renderLists(); },
    whitelist: () => data && run(data.whitelist_enabled ? "whitelist-off" : "whitelist-on", ""),
  });

  const renderLists = () => {
    const r = data;
    if (!r) return;
    const term = searchIn.value.trim().toLowerCase();
    const matches = (s) => !term || String(s || "").toLowerCase().includes(term);
    const lc = (list) => new Set(list.map((x) => (x.name || "").toLowerCase()));
    const ops = lc(r.ops), wl = lc(r.whitelist), banned = lc(r.bans);
    const actionsFor = (n, where, id) => {
      const k = n.toLowerCase();
      return h("div", { class: "row wrap player-actions", id, role: "group", "aria-label": t("Actions for {name}").replace("{name}", n),
        onkeydown: (e) => { if (e.key === "Escape") { e.stopPropagation(); expanded = null; renderLists(); const b = body.querySelector(`[data-fkey="toggle:${where}:${k}"]`); if (b) b.focus(); } } },
        r.running && r.online.includes(n) ? btn("Kick", "kick", n, "", where) : null,
        ops.has(k) ? btn("De-op", "deop", n, "", where) : btn("Op", "op", n, "", where),
        r.whitelist_enabled || wl.has(k) ? (wl.has(k) ? btn("Un-whitelist", "whitelist-remove", n, "", where) : btn("Whitelist", "whitelist-add", n, "", where)) : null,
        banned.has(k) ? btn("Pardon", "pardon", n, "", where) : btn("Ban", "ban", n, "danger", where),
        r.running && r.online.includes(n) ? btn("Ban IP", "ban-ip", n, "danger", where) : null);
    };
    const tags = (n, { showOp = true } = {}) => {
      const k = n.toLowerCase();
      return [showOp && ops.has(k) ? h("span", { class: "tag ok" }, "op") : null, wl.has(k) ? h("span", { class: "tag" }, "whitelisted") : null,
              banned.has(k) ? h("span", { class: "tag bad" }, "banned") : null];
    };
    const playerList = (names, empty, where) => names.length
      ? h("ul", { class: "prows" }, names.map((n) => {
          const key = `${where}:${n.toLowerCase()}`;
          const open = expanded === key;
          const actId = `pacts-${where}-${n.toLowerCase().replace(/[^a-z0-9_-]/g, "_")}`;
          return h("li", { class: "prow" },
            h("div", { class: "prow-line" },
              h("button", { type: "button", class: "prow-open", "data-act": "toggle", "data-key": key, "data-fkey": `toggle:${key}`,
                "aria-expanded": String(open), "aria-controls": actId, title: t("Manage {name}").replace("{name}", n) },
                playerHead(n, 30),
                h("span", { class: "pname" }, n),
                tags(n, { showOp: where !== "online" }),
                h("span", { class: "muted small", "aria-hidden": "true" }, open ? "▾" : "▸"))),
            open ? actionsFor(n, where, actId) : null);
        }))
      : h("p", { class: "empty" }, term ? "No matching players" : empty);

    const onlineSet = new Set(r.online.map((n) => n.toLowerCase()));
    const allKnown = r.known.map((k) => k.name).filter((n) => n && !onlineSet.has(n.toLowerCase()));
    const online = r.online.filter(matches);
    const opList = r.ops.filter((o) => matches(o.name));
    const wlList = r.whitelist.filter((w) => matches(w.name));
    const banList = r.bans.filter((b) => matches(b.name));
    const ipBanList = r.ip_bans.filter((b) => matches(b.ip));
    const known = allKnown.filter(matches);
    const countLabel = (shown, total) => term ? `${shown} / ${total}` : String(total);
    const totalMatches = new Set([
      ...online.map((n) => n.toLowerCase()),
      ...opList.map((o) => (o.name || "").toLowerCase()),
      ...wlList.map((w) => (w.name || "").toLowerCase()),
      ...banList.map((b) => (b.name || "").toLowerCase()),
      ...ipBanList.map((b) => (b.ip || "").toLowerCase()),
      ...known.map((n) => n.toLowerCase()),
    ]).size;
    searchStatus.textContent = term ? `${totalMatches} matching` : "";

    refill(body, JSON.stringify([r, term, expanded]),   // (rebuilt when the lists, filter, or expanded row changed: see refill)
      r.running ? null : h("div", { class: "notice" }, "The server is stopped. Changes are written to its player files and apply when it starts. Kicking needs the server running."),
      !r.online_mode ? dismissible("offline-mode", h("div", { class: "notice warn" }, "online-mode is off: anyone can join with any name, so bans and the whitelist only match names, not accounts.")) : null,
      h("div", { class: "grid mt" },
        card(`Online now (${countLabel(online.length, r.online.length)})`, playerList(online, r.running ? "Nobody online" : "Server is stopped", "online")),
        card(`Operators (${countLabel(opList.length, r.ops.length)})`, opList.length ? h("ul", { class: "list" }, opList.map((o) => h("li", {},
          h("div", { class: "grow" }, h("strong", {}, o.name), h("span", { class: "tag" }, `level ${o.level}`)), btn("De-op", "deop", o.name, "", "ops"))))
          : h("p", { class: "empty" }, term ? "No matching players" : "No operators"))),
      h("div", { class: "grid mt" },
        card("Whitelist",
          h("div", { class: "row mb" },
            h("span", { class: "grow" }, "Whitelist is ", h("strong", {}, r.whitelist_enabled ? "on" : "off"),
              h("span", { class: "muted small" }, r.whitelist_enabled ? ": only listed players can join" : ": anyone can join")),
            h("button", { class: "btn small", "data-act": "whitelist", "data-fkey": "wl-toggle" }, r.whitelist_enabled ? "Turn off" : "Turn on")),
          wlList.length ? h("ul", { class: "list" }, wlList.map((w) => h("li", {}, h("div", { class: "grow" }, w.name), btn("Remove", "whitelist-remove", w.name, "", "wl"))))
            : h("p", { class: "empty" }, term ? "No matching players" : "Nobody whitelisted"),
          r.bedrock_prefix ? h("p", { class: "muted small mt-s" }, `Bedrock players: type ${r.bedrock_prefix} and their Xbox gamertag (not a Java name) in Add or manage a player, then press Whitelist.`) : null),
        card("Banned",
          banList.length || ipBanList.length ? h("ul", { class: "list" },
            banList.map((b) => h("li", {}, h("div", { class: "grow" }, h("strong", {}, b.name),
              h("div", { class: "muted small" }, [b.reason, b.created && `since ${b.created}`].filter(Boolean).join(" · "))), btn("Pardon", "pardon", b.name, "", "bans"))),
            ipBanList.map((b) => h("li", {}, h("div", { class: "grow" }, h("code", {}, b.ip),
              h("div", { class: "muted small" }, [b.reason, b.created && `since ${b.created}`].filter(Boolean).join(" · "))), btn("Pardon", "pardon-ip", b.ip, "", "bans"))))
            : h("p", { class: "empty" }, term ? "No matching players" : "Nobody banned"))),
      h("div", { class: "mt" }, card("Players who have joined before", playerList(known, "Nobody else has joined yet", "known"))),
    );
  };
  searchIn.addEventListener("input", renderLists);

  const load = async () => {
    const r = await api("/api/players").catch(() => null);
    if (!r) return;
    data = r;
    renderLists();
  };

  // Built once, outside the refreshed area, so typing isn't interrupted. An empty name says so (#238).
  const byName = (action) => {
    const who = name.value.trim();
    if (who) return run(action, who);
    toast(action === "ban-ip" ? "Type an IP address or a player name first." : "Type a player name first.", true);
    name.focus();
  };
  const searchBar = h("div", { class: "row mb" }, searchIn, searchStatus);
  const manage = card("Add or manage a player",
        h("div", { class: "row" }, name, reason),
        h("div", { class: "row mt-s" },
          ...[["Op", "op"], ["De-op", "deop"], ["Whitelist", "whitelist-add"], ["Un-whitelist", "whitelist-remove"], ["Kick", "kick"], ["Pardon", "pardon"]]
            .map(([label, action]) => h("button", { class: "btn", onclick: () => byName(action) }, label)),
          h("button", { class: "btn danger", onclick: () => byName("ban") }, "Ban"),
          h("button", { class: "btn danger", title: "Enter an IP address, or the name of an online player",
                        onclick: () => byName("ban-ip") }, "Ban IP")));
  const requests = joinRequestsCard(() => load());
  const activity = activityCard();
  fill($("#main"), h("h1", { class: "view-title" }, "Players"), requests.el, searchBar, manage, h("div", { class: "mt" }, body), h("div", { class: "mt" }, activity.el));
  load();
  every(5000, load);
  every(10000, requests.load);
  every(60000, activity.load);
  return {};
};

// Player activity (activity.py): who played and for how long, how busy each hour of the week is,
// and the quietest hour, which can become the nightly restart.
const weekdayName = (wd, style = "short") => new Date(2024, 0, 1 + wd).toLocaleDateString(LANG, { weekday: style });  // (1 January 2024 was a Monday)
const hourName = (hr) => new Date(2024, 0, 1, hr).toLocaleTimeString(LANG, { hour: "numeric", minute: "2-digit" });
function activityCard() {
  const body = h("div", {}, h("p", { class: "muted small" }, "Loading…"));
  const el = card("Player activity", body);
  let days = 30;
  const heatmap = (r) => {
    const top = Math.max(0.01, ...r.week.flat());
    const level = (v) => v <= 0 ? 0 : Math.min(4, 1 + Math.floor(3.999 * v / top));
    return h("div", { class: "heat-wrap" }, h("table", { class: "heat" },
      h("caption", { class: "sr-only" }, "Average players online, by day and hour"),
      h("thead", {}, h("tr", {}, h("td", {}), Array.from({ length: 24 }, (_, hr) =>
        h("th", { scope: "col", class: "small muted" }, hr % 3 === 0 ? String(hr) : h("span", { class: "sr-only" }, String(hr)))))),
      h("tbody", {}, r.week.map((row, wd) => h("tr", {}, h("th", { scope: "row", class: "small" }, weekdayName(wd)),
        row.map((v, hr) => {
          const words = `${weekdayName(wd, "long")} ${hourName(hr)}: ${v ? v.toFixed(1) : "0"} ${t("on average")}`;
          return h("td", { class: `heat-cell lvl${level(v)}`, title: words }, h("span", { class: "sr-only" }, words));
        }))))));
  };
  const load = async () => {
    const r = await api(`/api/players/activity?days=${days}`).catch(() => null);
    if (!r) { fill(body, h("p", { class: "muted small" }, "Couldn't load the player activity.")); return; }
    const periods = h("select", { class: "fit", "aria-label": "Period", onchange: (e) => { days = Number(e.target.value); load(); } },
      [[7, "Last 7 days"], [30, "Last 30 days"], [90, "Last 90 days"]].map(([v, l]) => h("option", { value: v }, l)));
    periods.value = String(days);
    if (!r.players.length) {
      fill(body, h("p", { class: "muted small" }, "Nobody has played since Craft Conductor started keeping track. Who plays when shows here, with the quietest time to restart the server."));
      return;
    }
    const q = r.quiet;
    const suggestion = !r.enough
      ? h("p", { class: "muted small" }, "After a few days of play, the quietest time to restart the server is suggested here.")
      : h("div", { class: "notice ok small row" },
        h("span", { class: "grow" }, t("Quietest time:") + " ", h("strong", {}, hourName(q.hour)),
          " ", q.average < 0.05 ? t("(nobody is usually on)") : `(${q.average.toFixed(1)} ${t("players on average")})`,
          r.busiest ? h("span", { class: "muted" }, " · " + t("busiest:") + ` ${weekdayName(r.busiest.weekday, "long")} ${hourName(r.busiest.hour)}`) : null,
          r.schedule_restart ? h("div", { class: "muted" }, t("Scheduled restart now:") + " " + t(r.schedule_restart_words || r.schedule_restart)) : null),
        r.schedule_restart === q.cron ? h("span", { class: "ok-text" }, "✓ The nightly restart is at this time")
          : !(can("settings.safe") && can("server.power")) ? null
          : h("button", { class: "btn small", onclick: () => act(() => api("/api/settings", { method: "POST", body: { schedule_restart: q.cron } }),
            "The server restarts every day at the quietest time").then(load) }, "Restart every day at this time"));
    fill(body,
      h("div", { class: "row" }, h("p", { class: "muted small grow" }, "Who played, when, and how busy each hour of the week is (your computer's time)."), periods),
      suggestion,
      heatmap(r),
      h("div", { class: "row small muted heat-key", "aria-hidden": "true" }, t("Quiet"), [0, 1, 2, 3, 4].map((n) => h("span", { class: `heat-cell lvl${n}` })), t("Busy")),
      h("h4", { class: "mt" }, "Who played"),
      h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, "Player"), h("th", {}, "Time played"), h("th", {}, "Visits"), h("th", {}, "Last seen"))),
        h("tbody", {}, r.players.map((p) => h("tr", {},
          h("td", {}, p.name, p.online ? h("span", { class: "tag ok" }, "online") : null),
          h("td", {}, fmtDuration(p.seconds)), h("td", {}, String(p.visits)), h("td", {}, p.online ? t("now") : ago(p.last_seen)))))));
  };
  load();
  return { el, load };
}

// Friends asking to be let in (their Craft Conductor sends their Minecraft name with the invite).
function joinRequestsCard(after = () => {}) {
  const answer = (name, allow) => act(() => api("/api/join-requests/answer", { method: "POST", body: { name, allow } }),
    allow ? `${name} can join now` : `Ignored ${name}`).then(() => { load(); after(); });
  const el = delegate(h("div"), { allow: (b) => answer(b.dataset.name, true), ignore: (b) => answer(b.dataset.name, false) });
  const load = async () => {
    const r = await api("/api/join-requests").catch(() => null);
    if (!r) return;
    if (!r.requests.length) { refill(el, "none"); return; }
    refill(el, JSON.stringify([r.whitelist_on, r.requests.map((x) => [x.name, ago(x.time)])]), h("div", { class: "card mb" }, h("h3", {}, "Asking to join"),
      h("p", { class: "muted small" }, r.whitelist_on ? "These friends used your invite and asked to be let in. Allow adds them to the whitelist."
        : "These friends asked to be let in. The whitelist is off, so anyone can join anyway; Allow adds them for when it's on."),
      h("ul", { class: "list" }, r.requests.map((x) => h("li", {},
        h("strong", { class: "grow" }, x.name, h("span", { class: "muted small" }, ` · ${ago(x.time)}`)),
        h("button", { class: "btn small primary", "data-act": "allow", "data-name": x.name, "data-fkey": `req:${x.name}:allow` }, "Allow"),
        h("button", { class: "btn small ghost", "data-act": "ignore", "data-name": x.name, "data-fkey": `req:${x.name}:ignore` }, "Ignore"))))));
  };
  return { el, load };
}

// Make a modpack…: the server's mods as a Modrinth .mrpack or a CurseForge .zip (links to the mod
// sites only, no jars or config files), with what can't go in and why. Changing the format asks again.
const PACK_LOADERS = ["fabric", "quilt", "forge", "neoforge"];
function makeModpack() {
  if ($("#make-modpack")) return;
  const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); } };
  const close = () => { document.removeEventListener("keydown", onKey, true); const m = $("#make-modpack"); if (m) m.remove(); };
  document.addEventListener("keydown", onKey, true);
  const body = h("div", { "aria-live": "polite" });
  const download = h("a", { class: "btn primary hidden", download: "" }, "Download");
  let asked = 0;
  const show = async (fmt) => {
    const mine = ++asked;
    download.classList.add("hidden");  // (the class: .btn would show a [hidden] one)
    fill(body, h("p", { class: "muted" }, "Asking the mod sites…"));
    const r = await api(`/api/modpack/make?format=${fmt}`).catch((e) => { fill(body, h("p", { class: "notice warn" }, e.message)); return null; });
    if (!r || mine !== asked) return;
    download.href = scoped(`/api/modpack/make/download?format=${fmt}`);
    download.classList.remove("hidden");
    fill(body,
      h("p", {}, t("{n} mod(s) go in").replace("{n}", r.included.length), h("span", { class: "muted small" }, ` · ${r.filename}`)),
      r.left_out.length ? [h("h3", { class: "mt-s" }, "Not included"),
        h("ul", { class: "list small" }, r.left_out.map((x) => h("li", {}, h("strong", {}, x.name), h("span", { class: "muted" }, ` — ${x.why}`))))] : null);
  };
  const choice = (fmt, label, checked) => h("label", { class: "row check-row" },
    h("input", { type: "radio", name: "pack-format", value: fmt, checked, onchange: () => show(fmt) }), h("span", {}, label));
  const box = h("div", { class: "modal" },
    h("h2", { id: "make-modpack-title" }, "Make a modpack",
      infoTip("A file players open in their launcher (Modrinth App, Prism, CurseForge) to get the same mods. It holds only links: no mod or config files.")),
    h("fieldset", { class: "choices" }, h("legend", { class: "small" }, "Format"),
      choice("mrpack", "Modrinth (.mrpack)", true), choice("curseforge", "CurseForge (.zip)", false)),
    body,
    h("div", { class: "row mt" }, download, h("button", { class: "btn ghost", type: "button", onclick: close }, "Close")));
  document.body.append(h("div", { class: "modal-backdrop", id: "make-modpack", role: "dialog", "aria-modal": "true", "aria-labelledby": "make-modpack-title" }, box));
  box.querySelector("input[name=pack-format]:checked").focus();  // (into the dialog: on its ⓘ, the tip would open by itself)
  show("mrpack");
}

views.mods = () => {
  const me = hubInfo && hubInfo.servers ? hubInfo.servers.find((x) => x.id === server) : null;
  const plugins = !!me && runsPlugins(me.loader);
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
      onclick: () => openConfigEditor(`${group.name} config`, group.files) },
      `⚙ Config${group.files.length > 1 ? ` (${group.files.length})` : ""}`) : null;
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
        modCheck.progress = j.total ? `${j.done} of ${j.total}` : ""; refreshModManager("server-mods");
      });
      if (result === null) return;  // (a newer check took over)
      modCheck = { result };
    } catch (e) {
      modCheck = { error: e.message };
    }
    renderServerOverview(); refreshModManager("server-mods");
  };
  const held = (key) => (info.held || {})[key] || null;
  const versionsFor = (key, source) => (source === "modrinth" || source === "curseforge") && key ? {
    key, held: held(key) ? held(key).version : null,
    load: () => api(`/api/mods/versions?key=${encodeURIComponent(key)}`),
    apply: async (version, label) => {
      const res = await act(() => api("/api/mods/pin", { method: "POST", body: { key, version } }));
      if (!res) return false;
      toast(version ? `Version ${label} picked: it's installed with the next update, and updates leave it there.`
        : "It follows the newest build again, from the next update.");
      versionLists.delete(key);
      await load();
      return true;
    } } : null;
  const heldLabel = (key) => held(key) ? held(key).number || "a picked version" : null;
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
    const them = entries.size === 1 ? "it" : "them";
    if (!(await ask(`${names} ${entries.size === 1 ? "is" : "are"} also in your friends' mods. Remove ${them} from their download too?\n\nCancel keeps ${them} for friends.`,
      { ok: "Remove from friends' mods" }))) return;
    await act(() => api("/api/client", { method: "POST", body: { mods: (info.players_mods || []).filter((x) => !entries.has(x)) } }),
      `${names} removed from your friends' mods`);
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
    const moved = r.moved || {};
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
    const movedNote = (key) => moved[key] ? { why: "It stopped the server: only players' computers can run it.",
      dismiss: async () => { await api("/api/mods/moved-seen", { method: "POST", body: { key } }).catch(() => null); delete moved[key]; } } : null;
    const items = [];
    const seen = new Set();
    const needersOf = (key) => configured.filter((c) => (c.deps || []).some((d) => d.key === key));
    // A mod you picked that another picked mod needs (Fabric API, needed by AppleSkin) is yours: one row,
    // saying who else needs it, and it doesn't go with them.
    const picked = new Set(configured.map((c) => c.key));
    const depsOf = (spec) => (spec.deps || []).filter((d) => !picked.has(d.key));
    const removeSpecs = async (specs, what) => {
      for (const x of specs) await removeOne(x);
      toast(`Removed ${what}. ${specs.length === 1 ? "It's" : "They're"} uninstalled at the next update, with dependencies nothing else needs.`);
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
        side: inst && inst.datapack ? null : sideFor(spec.key), moved: movedNote(spec.key),
        tags: [spec.required ? null : "optional", inst && inst.datapack ? "datapack" : null,
          others.length ? `also needed by ${others.map((c) => c.name).join(", ")}` : null,
          inst && spec.source && inst.source !== spec.source ? `from ${inst.source === "curseforge" ? "CurseForge" : "Modrinth"}` : null].filter(Boolean),
        warning: skipped.get(spec.key) || "",
        versions: inst && inst.datapack ? null : versionsFor(spec.key, (inst || spec).source), held: heldLabel(spec.key),
        problems: problemsFor(modCheck && modCheck.result, spec.key),
        detail: inst ? (inst.datapack ? "In the world's datapacks folder." : "")
          : skipped.has(spec.key) ? "Not installed." : "Added; installed with the next update.",
        controls: () => h("div", { class: "row wrap" },
          h("label", { class: "row small", title: "Required mods hold back Minecraft upgrades until they support the new version." },
            h("input", { type: "checkbox", checked: spec.required, onchange: async (e) => {
              await act(() => api("/api/mods/required", { method: "POST", body: { source: spec.source, id: spec.id, required: e.target.checked } }));
              await load();
            } }), "required"),
          serverConfigButton(spec.key)),
        remove: async () => {
          const shared = depsOf(spec).map((d) => [d, needersOf(d.key).filter((c) => c.key !== spec.key)]).filter(([, others]) => others.length);
          const going = depsOf(spec).filter((d) => !shared.some(([x]) => x.key === d.key));
          if (!(await ask(`Remove ${spec.name}?` +
            (going.length ? ` The mods it needs (${going.map((d) => d.name).join(", ")}) go too.` : "") +
            (shared.length ? ` ${shared.map(([d]) => d.name).join(", ")} ${shared.length === 1 ? "stays" : "stay"}, because other mods need ${shared.length === 1 ? "it" : "them"}.` : "") +
            " It's uninstalled at the next update.", { ok: "Remove", danger: true }))) return false;
          const changed = await removeSpecs([spec], spec.name);
          for (const [d, others] of shared) toast(`${d.name} wasn't removed: ${others.map((c) => c.name).join(" and ")} ${others.length === 1 ? "needs" : "need"} it too.`);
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
        warning: skipped.get(key) || "", detail: "", side: sideFor(key), moved: movedNote(key),
        versions: versionsFor(key, dep.source || (inst || {}).source || "modrinth"), held: heldLabel(key),
        problems: problemsFor(modCheck && modCheck.result, key),
        controls: () => serverConfigButton(key),
        remove: async () => {
          const needers = needersOf(key);
          if (!(await ask(`${dep.name} is needed by ${needers.map((c) => c.name).join(", ")}, so removing it removes ${needers.length === 1 ? "that mod" : "those mods"} too. Continue?`,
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
      side: m.datapack ? null : sideFor(m.key), moved: movedNote(m.key),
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
        controls: () => h("button", { class: "btn small", onclick: async () => {
          const res = await act(() => api("/api/mods/jar", { method: "POST", body: { name, action: on ? "disable" : "enable" } }));
          if (res) { toast(res.message); await load(); }
        } }, on ? "Switch off" : "Switch on"),
        remove: async () => {
          if (!(await ask(`Remove ${name}? The file is deleted.`, { ok: "Remove", danger: true }))) return false;
          const res = await act(() => api("/api/mods/jar", { method: "POST", body: { name, action: "remove" } }));
          if (!res) return false;
          toast(res.message); await load(); return true;
        },
      });
    }
    for (const x of r.skipped || []) if (!seen.has(x.key)) items.push({
      key: x.key, name: x.name || x.key, source: x.key.split(":")[0] || "unknown", warning: x.reason, origin: "not installed",
      side: sideFor(x.key), moved: movedNote(x.key),
    });
    return items.concat(playerItems(seen));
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
    const saveExtras = (mods) => api("/api/client", { method: "POST", body: { mods } });
    // On the server too (Both), or only there (Server): a server mod now, out of friends' extras.
    const toServer = (slug, name) => async (to) => {
      const [source, id] = slug.startsWith("curseforge:") ? ["curseforge", slug.slice(11)] : ["modrinth", slug];
      const res = await act(() => api("/api/mods/add", { method: "POST", body: { source, id } }));
      if (!res) return false;
      await saveExtras((f.mods || []).filter((x) => x !== slug)).catch((e) => toast(e.message, true));
      if (to === "server" && res.key) await api("/api/mods/side", { method: "POST", body: { key: res.key, side: "server" } }).catch((e) => toast(e.message, true));
      toast(`${name}: ${t(sideName(to))}. ${t("It's installed with the next update.")}`);
      await load();
    };
    const removeExtra = (slug, name) => async () => {
      if (!(await ask(`Remove ${name} from friends' download?`, { ok: "Remove", danger: true }))) return false;
      const res = await act(() => saveExtras((f.mods || []).filter((x) => x !== slug)), `${name} removed`);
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
          if (!(await ask(`Remove ${name} from friends' download?`, { ok: "Remove", danger: true }))) return false;
          const res = await act(() => api("/api/client/local/remove", { method: "POST", body: { name } }), `${name} removed`);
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
        (x.with.length ? `${x.mod} + ${x.with.join(" + ")}` : `${x.mod} (on its own)`) +
        " · " + t("reported by {n} people").replace("{n}", x.reports))),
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
            toast(`Removed ${res.outliers.map((o) => o.id).join(", ")}. They're uninstalled at the next update.`);
            load();
          },
        }),
        PACK_LOADERS.includes(info.loader) && info.minecraft && can("mods.view")
          ? h("button", { class: "btn", onclick: makeModpack }, "Make a modpack…") : null,
        hubInfo && hubInfo.local ? folderBtn("mods", plugins ? "Plugins folder" : "Mods folder") : null,
        hubInfo && hubInfo.local ? folderBtn("config", "Config folder") : null));
  };
  const load = async () => {
    const [r, cfg, fr] = await Promise.all([api("/api/mods").catch(() => null), can("files.read") ? api("/api/configs").catch(() => null) : null,
      !plugins && hubInfo && !hubInfo.single && can("friends.share") ? api("/api/client").catch(() => null) : null]);
    if (!r) return;
    info = r;
    friendInfo = fr && fr.available ? fr : null;
    cfgInfo = cfg;
    // Config files, matched to mods by the ids inside their jars.
    const groupByJar = new Map(((cfg && cfg.mods) || []).map((g) => [g.jar, g]));
    const groupFor = (key) => { const x = r.installed.find((m) => m.key === key); return x ? groupByJar.get(x.filename) : null; };
    const cfgBtn = (g) => g ? h("button", { class: "btn small", title: g.files.join("\n"), onclick: () => openConfigEditor(`${g.name} config`, g.files) },
      `⚙ Config${g.files.length > 1 ? ` (${g.files.length})` : ""}`) : null;
    fill(configsCard, cfg && (cfg.mods.length || cfg.other.length) ? card(["Mod config files",
      infoTip("Change how mods behave. Most changes apply when the server restarts; the previous version of a file is kept each time you save.")],
      h("ul", { class: "list" }, cfg.mods.map((g) => h("li", {},
        h("div", { class: "grow" }, h("strong", {}, g.name), h("div", { class: "small muted" }, g.files.join(", "))), cfgBtn(g))),
        cfg.other.length ? h("li", {}, h("div", { class: "grow" }, h("strong", {}, "Other config files"),
          h("div", { class: "small muted" }, `${cfg.other.length} file(s) not matched to an installed mod`)),
          h("button", { class: "btn small", onclick: () => openConfigEditor("Other config files", cfg.other) }, "⚙ Open")) : null))
      : null);
    // Each mod you added, with the mods installed because it needs them: they go together.
    const removeMods = async (specs, what) => {
      for (const x of specs) await removeOne(x);
      toast(`Removed ${what}. ${specs.length === 1 ? "It's" : "They're"} uninstalled at the next update, with dependencies nothing else needs.`);
      await load();
      await friendsToo(specs);
    };
    const needersOf = (depKey) => r.configured.filter((c) => c.deps.some((d) => d.key === depKey));
    fill(configured, r.configured.length ? h("ul", { class: "list" }, r.configured.flatMap((s) => [h("li", {},
      h("div", { class: "grow" }, h("strong", {}, s.name), h("span", { class: "tag" }, s.source), channelTag(s.channel)),
      h("label", { class: "row", title: "Every mod holds back Minecraft upgrades until it supports the new version." },
        h("input", { type: "checkbox", checked: s.required, onchange: (e) => act(() => api("/api/mods/required", { method: "POST", body: { source: s.source, id: s.id, required: e.target.checked } })) }),
        "required"),
      cfgBtn(groupFor(s.key)),
      h("button", { class: "btn danger small", onclick: async () => {
        // Dependencies another mod also needs stay; say so before and after.
        const shared = s.deps.map((d) => [d, needersOf(d.key).filter((c) => c.key !== s.key)]).filter(([, others]) => others.length);
        const going = s.deps.filter((d) => !shared.some(([x]) => x.key === d.key));
        if (!(await ask(`Remove ${s.name}?` +
          (going.length ? ` The mods it needs (${going.map((d) => d.name).join(", ")}) go too.` : "") +
          (shared.length ? ` ${shared.map(([d]) => d.name).join(", ")} ${shared.length === 1 ? "stays" : "stay"}, because other mods need ${shared.length === 1 ? "it" : "them"}.` : "") +
          " It's uninstalled at the next update.", { ok: "Remove", danger: true }))) return;
        removeMods([s], s.name);
        for (const [d, others] of shared) toast(`${d.name} wasn't removed: ${others.map((c) => c.name).join(" and ")} ${others.length === 1 ? "needs" : "need"} it too.`);
      } }, "Remove")),
      ...s.deps.map((d) => h("li", { class: "dep" },
        h("div", { class: "grow" }, "↳ ", h("strong", {}, d.name), h("span", { class: "tag" }, `needed by ${needersOf(d.key).map((c) => c.name).join(", ")}`)),
        h("button", { class: "btn ghost small", onclick: async () => {
          const needers = needersOf(d.key);
          if (await ask(`${d.name} is needed by ${needers.map((c) => c.name).join(", ")}, so removing it removes ${needers.length === 1 ? "that mod" : "those mods"} too. Continue?`, { ok: "Remove", danger: true }))
            removeMods(needers, needers.map((c) => c.name).join(", "));
        } }, "Remove")))])) : h("p", { class: "empty" }, "No mods configured."));

    fill(installed, 
      r.installed.length ? h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "Mod"), h("th", {}, "Version"), h("th", {}, "File"))),
        h("tbody", {}, r.installed.map((m) => h("tr", {},
          h("td", {}, m.name, m.dependency_of ? h("span", { class: "tag" }, `needed by ${(r.installed.find((x) => x.key === m.dependency_of) || {}).name || "another mod"}`) : null, m.manual ? h("span", { class: "tag warn" }, "manual") : null),
          h("td", {}, m.version), h("td", {}, h("code", {}, m.filename)))))) : h("p", { class: "empty" }, "Nothing installed yet."),
      (r.known_conflicts || []).length ? h("div", { class: "notice warn mt-s" }, h("strong", {}, "Other people found these don't work together: "),
        r.known_conflicts.map((x) => h("div", { class: "small" }, (x.with.length ? `${x.mod} + ${x.with.join(" + ")}` : `${x.mod} (on its own)`)
          + " · " + t("reported by {n} people").replace("{n}", x.reports))),
        h("div", { class: "small muted" }, "From Craft Conductor's shared list of mod conflicts. If the server starts fine, you can ignore this.")) : null,
      r.skipped.length ? h("div", { class: "notice warn mt-s" }, h("strong", {}, "Not installed: "),
        r.skipped.map((x) => h("div", { class: "small" }, `${x.key}: ${x.reason}`))) : null,
      r.unmanaged.length || (r.disabled || []).length ? h("div", { class: "mt-s" },
        h("h4", {}, runsPlugins(r.loader) ? "Plugins you added yourself" : "Jars you added yourself"),
        h("p", { class: "muted small" }, "Not updated by Craft Conductor. Switching one off keeps the file (as .jar.disabled) so you can switch it back on; changes apply at the next restart."),
        h("ul", { class: "list" },
          [...r.unmanaged.map((x) => [x, true]), ...(r.disabled || []).map((x) => [x, false])].map(([x, on]) => h("li", {},
            h("code", { class: "grow" }, x), on ? null : h("span", { class: "tag" }, "off"),
            h("button", { class: "btn small", onclick: () => act(() => api("/api/mods/jar", { method: "POST", body: { name: x, action: on ? "disable" : "enable" } })).then((res) => { if (res) { toast(res.message); load(); } }) }, on ? "Switch off" : "Switch on"),
            h("button", { class: "btn small ghost", onclick: async () => (await ask(`Remove ${x}? The file is deleted.`, { ok: "Remove", danger: true })) &&
              act(() => api("/api/mods/jar", { method: "POST", body: { name: x, action: "remove" } })).then((res) => { if (res) { toast(res.message); load(); } }) }, "Remove"))))) : null,
    );
    renderServerOverview();
    refreshModManager("server-mods");
    checkMods();
  };

  const picker = h("input", { type: "file", multiple: true, accept: ".jar", class: "hidden" });
  picker.addEventListener("change", async () => {
    for (const f of [...picker.files]) {
      const r = await api(`/api/mods/local?filename=${encodeURIComponent(f.name)}`, { method: "POST", raw: f })
        .catch((e) => { toast(`${f.name}: ${e.message}`, true); return null; });
      if (r) toast(r.managed ? `${r.name}: found on Modrinth, so Craft Conductor will keep it up to date` : `${r.name} added as your own file (Craft Conductor won't update it)`);
    }
    picker.value = "";
    load();
  });
  const sources = h("div", { class: "source-buttons" },
    h("button", { type: "button", class: "btn", onclick: () => picker.click() }, ccText("📁 Local files", "folder", { head: true }),
      h("span", { class: "small muted" }, ".jar files on this computer")),
    h("button", { type: "button", class: "btn", onclick: () => openBrowser({ type: "mod", target: server, loader: info.loader || "", version: info.minecraft || "" }) },
      ccText(plugins ? "🔎 Download plugins" : "🔎 Download mods", "search", { head: true }), h("span", { class: "small muted" }, plugins ? "Browse Modrinth and Hangar" : "Browse Modrinth and CurseForge")),
    hubInfo && hubInfo.single ? null : h("button", { type: "button", class: "btn", onclick: () => openBrowser({ type: "modpack", target: "setup" }) },
      ccText("📦 Modpacks", "box", { head: true }), h("span", { class: "small muted" }, "Start a new server from a pack")),
    picker);

  fill($("#main"), 
    h("h1", { class: "view-title" }, plugins ? "Plugins" : "Mods"),
    card(plugins ? "Add plugins" : "Add mods", sources,
      plugins ? h("p", { class: "muted small mt-s" }, "Paper and Purpur run Paper, Spigot and Bukkit plugins from their plugins folder. Players don't need them.") : null),
    h("div", { class: "mt" }, configsCard),
    h("div", { class: "mt" }, card(plugins ? "Plugins on this server" : "Mods on this server", overview)),
    h("div", { class: "mt" }, sets.el),
  );
  load();
  sets.load();
  return { onJobDone: () => { load(); sets.load(); }, refresh: load };
};

// Saved mod lists: keep the mods under a name, switch lists, and go back ("Before …" is saved
// by itself on every switch). Power users can download a list and load it on another server.
function modSetsCard(after) {
  const list = h("div");
  const name = h("input", { placeholder: "e.g. Survival with tech mods", maxlength: 60, "aria-label": t("Name of the saved mod list") });
  const file = h("input", { type: "file", accept: ".json,application/json", class: "hidden" });
  const load = async () => {
    const r = await api("/api/modsets").catch(() => null);
    if (!r) return;
    fill(list, r.sets.length ? h("ul", { class: "list" }, r.sets.map((x) => h("li", {},
      h("div", { class: "grow" }, h("strong", {}, x.name),
        h("div", { class: "muted small" }, `${x.mods.length} mod${x.mods.length === 1 ? "" : "s"}` + (x.minecraft ? ` · Minecraft ${x.minecraft}` : "") +
          (x.saved ? ` · saved ${ago(x.saved)}` : ""), x.mods.length ? h("span", { title: x.mods.join(", ") }, " ⓘ") : null)),
      h("button", { class: "btn small", onclick: async () => {
        if (!(await ask(`Switch to "${x.name}"?\n\nThe mods you have now are saved first as "Before ${x.name}", so you can switch back. The new list is installed with the next update.`, { ok: "Switch" }))) return;
        const res = await act(() => api("/api/modsets/restore", { method: "POST", body: { name: x.name } }));
        if (!res) return;
        toast(res.message);
        const mc = status && status.minecraft;
        if (mc && await ask(`Install the mods from "${x.name}" now?\n\nThe server updates its mods for Minecraft ${mc} and restarts (players get the countdown first).`, { ok: "Install now" }))
          await act(() => api("/api/updates/apply", { method: "POST", body: { target: mc } }), "Installing…");
        load(); after();
      } }, "Switch to it"),
      h("a", { class: "btn small ghost", href: scoped(`/api/modsets/export?name=${encodeURIComponent(x.name)}`), download: "", title: "Download as a file" }, "⬇"),
      h("button", { class: "btn small ghost", title: "Delete", onclick: async () => (await ask(`Delete the saved list "${x.name}"? The server's mods don't change.`, { ok: "Delete", danger: true })) &&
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
    h("div", { class: "row" }, name, h("button", { class: "btn", onclick: async () => {
      if (!name.value.trim()) { toast("Give the list a name.", true); return; }
      const r = await act(() => api("/api/modsets/save", { method: "POST", body: { name: name.value.trim() } }));
      if (r) { toast(r.message); name.value = ""; load(); }
    } }, "Save the current mods")),
    list,
    h("div", { class: "row mt-s small" }, h("button", { class: "btn small ghost", onclick: () => file.click() }, "Load a list from a file…"), file));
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
    note.textContent = `${w * d} chunk(s): ${w * 16} × ${d * 16} blocks, rounded out to whole chunks.`;
  };
  [x1, z1, x2, z2].forEach((el) => el.addEventListener("input", update));
  update();
  const close = () => $("#area-restore").remove();
  const go = async () => {
    const body = { name: b.name, dimension: dim.value, x1: Number(x1.value), z1: Number(z1.value), x2: Number(x2.value), z2: Number(z2.value) };
    if (!(await ask(`Put this area back as it was in ${b.name}? Everything else in the world stays as it is now. ` +
      "Craft Conductor backs up the world first, so you can undo it.", { ok: "Put it back", danger: true }))) return;
    const r = await act(() => api("/api/backups/area", { method: "POST", body }), "Putting the area back…");
    if (r) close();
  };
  document.body.append(h("div", { class: "modal-backdrop", id: "area-restore", role: "dialog", "aria-modal": "true" },
    h("div", { class: "modal" },
      h("h2", {}, "Put back an area"),
      h("p", { class: "small" }, "From ", h("code", {}, b.name), ". Type two opposite corners (the x and z numbers F3 shows in the game)."),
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

views.backups = () => {
  const list = h("div");
  const cloudBox = h("div");
  // Cloud backups (cloud.py): how each backup's copy is going (asked with the page's status), and what's
  // in the cloud (asked of the cloud only at first, after a copy finished, and on Try again).
  let cloud = null, cloudList = null, wantList = true, doneKey = null;
  const loadCloud = async () => {
    const r = await api("/api/backups/cloud" + (wantList ? "?list=1" : "")).catch(() => null);
    if (!r) return null;
    if (wantList && r.connected) { cloudList = r.error ? { error: r.error } : r.backups || []; wantList = false; }
    const done = Object.entries(r.copies).filter(([, c]) => c.state === "done").map(([n]) => n).sort().join("|");
    if (doneKey !== null && done !== doneKey) wantList = true;
    doneKey = done;
    cloud = r;
    return r;
  };
  const label = h("input", { placeholder: "label (optional)", "aria-label": t("Backup label (optional)") });
  const settingsBody = h("div");
  // Asked again when a job finished, when the server stopped or started (Restore… is for a stopped server), and
  // while a copy goes to the cloud; not with every status: the list was rebuilt each time, and the keyboard
  // focus (on Restore…, say) was lost every few seconds.
  let shownState = null, copying = false, asked = 0;
  const load = async () => {
    const mine = ++asked;  // (only the latest answer is shown: an older one arriving late doesn't undo it)
    const [r, c] = await Promise.all([api("/api/backups").catch(() => null), can("backups.make") ? loadCloud() : null]);
    if (!r || mine !== asked || !list.isConnected) return;
    copying = !!(c && Object.values(c.copies || {}).some((x) => x.state === "uploading" || x.state === "waiting"));
    const stopped = status && status.state === "stopped";
    const inCloud = new Set(Array.isArray(cloudList) ? cloudList.map((x) => x.name) : []);
    // (the Cloud column: for a server that copies there, or has copies there)
    const on = c && c.connected && (c.on || inCloud.size || Object.keys(c.copies).length) ? c : null;
    const copyNow = (b) => act(() => api("/api/backups/cloud/copy", { method: "POST", body: { name: b.name } }).then(load));
    const cloudCell = (b) => {
      const st = on.copies[b.name];
      if (st && st.state === "uploading") return h("div", { class: "cloud-st up" },
        h("span", {}, ccSvg("cloudUp", "cc-inline-icon"), t("Uploading {pct}%").replace("{pct}", st.pct || 0)), pctBar(st.pct || 0, "bar cloud-mini"));
      if (st && st.state === "waiting") return h("span", { class: "cloud-st muted" }, ccSvg("lag", "cc-inline-icon"), "Waiting");
      if (st && st.state === "failed") return h("div", { class: "cloud-st stack" },
        h("div", { class: "row" }, h("span", { class: "tag warn" }, ccSvg("warn", "cc-inline-icon"), "Not copied"),
          h("button", { type: "button", class: "link-btn small", "data-fkey": "copy:" + b.name, onclick: () => copyNow(b) }, "Try again")),
        h("div", { class: "small muted cloud-why" }, st.error));
      // (#404: its copy there was deleted to keep the number of copies, now or before: older than every copy there)
      const oldest = inCloud.size ? [...inCloud].sort()[0] : null;
      if ((st && st.state === "pruned") || (!inCloud.has(b.name) && oldest && b.name < oldest && inCloud.size >= (on.keep || Infinity)))
        return h("span", { class: "cloud-st muted", title: t("Only the newest {n} copies are kept in {cloud}").replace("{n}", on.keep).replace("{cloud}", on.label) }, "Not kept there");
      if ((st && st.state === "done") || inCloud.has(b.name)) return h("span", { class: "cloud-st ok-text" }, ccSvg("cloudCheck", "cc-inline-icon"), t("In {cloud}").replace("{cloud}", on.label));
      return h("button", { type: "button", class: "link-btn small", "data-fkey": "copy:" + b.name, title: t("Copy this backup to {cloud} now").replace("{cloud}", on.label), onclick: () => copyNow(b) }, "Copy now");
    };
    renderCloud(r.backups);
    const checked = (c) => !c ? h("span", { class: "muted small" }, "not checked")
      : c.ok ? h("span", { class: "small ok-text", title: c.detail }, "✓ checked")
        : h("span", { class: "small bad-text", title: c.detail }, `✗ ${c.detail}`);
    const rollBack = async (b) => {
      const c = await api(`/api/backups/changes?name=${encodeURIComponent(b.name)}`).catch(() => null);
      const undo = c && c.undo;
      const msg = !c || !c.snapshot
        ? `Replace the server's files with ${b.name}? Anything since then is lost. (An older backup: afterwards, run an update check to put the mod list right.)`
        : undo.length ? `Roll the whole server back to ${fmtTime(b.time)}? This undoes:\n\n${undo.slice(0, 12).map((x) => "• " + x).join("\n")}${undo.length > 12 ? `\n• …and ${undo.length - 12} more` : ""}\n\nWorld changes since then are lost too.`
          : `Roll the whole server back to ${fmtTime(b.time)}? Nothing but the world has changed since then; world changes since then are lost.`;
      if (!can("backups.restore")) { toast("Restoring backups is the owner's (or someone they gave it to).", true); return; }
      if (await ask(msg, { ok: c && c.snapshot ? "Roll back" : "Restore", danger: true }))
        act(() => api("/api/backups/restore", { method: "POST", body: { name: b.name } }), "Rolling back…");
    };
    const openRestoreChoice = (b) => {
      if ($("#restore-choice")) return;
      const noWorld = !!b.holds && !b.holds.includes("world");
      const close = () => { document.removeEventListener("keydown", onKey, true); const el = $("#restore-choice"); if (el) el.remove(); };
      const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); close(); } };
      document.addEventListener("keydown", onKey, true);
      const modal = h("div", { class: "modal-backdrop", id: "restore-choice", role: "dialog", "aria-modal": "true",
        "aria-labelledby": "restore-choice-title", onclick: (e) => { if (e.target === modal) close(); } },
        h("div", { class: "modal" },
          h("h2", { id: "restore-choice-title" }, "Restore from backup"),
          h("p", { class: "muted small" }, h("code", {}, b.name), ` · ${fmtTime(b.time)}`),
          h("div", { class: "choices two mt-s" },
            h("button", { type: "button", class: "choice", onclick: () => { close(); rollBack(b); } },
              h("strong", {}, b.snapshot ? "Roll back the whole server" : "Restore the whole server"),
              h("span", { class: "small muted" }, "Put the whole server (world, mods and settings) back to how it was in this backup.")),
            h("button", { type: "button", class: "choice", disabled: noWorld,
              onclick: () => { close(); openAreaRestore(b); } },
              h("strong", {}, "Put back an area…"),
              h("span", { class: "small muted" }, noWorld ? "This backup doesn't hold the world." : "Put back only part of the world; everything else stays as it is now."))),
          h("div", { class: "row mt" }, h("button", { type: "button", class: "btn ghost", onclick: close }, "Cancel"))));
      document.body.append(modal);
      modal.querySelector(".choice").focus();
    };
    const openBackupDetails = (b) => {
      if ($("#backup-details")) return;
      const close = () => { document.removeEventListener("keydown", onKey, true); const el = $("#backup-details"); if (el) el.remove(); };
      const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); close(); } };
      document.addEventListener("keydown", onKey, true);
      const lockedSet = new Set(b.locked || []);
      const includedList = !b.holds
        ? h("p", { class: "small muted" }, "Full server backup (created before per-item tracking).")
        : h("ul", { class: "list small" }, BACKUP_PARTS.map(([key, text]) => {
            const isLocked = key === "secrets" || key === "logs";
            const has = isLocked ? lockedSet.has(key) : b.holds.includes(key);
            return h("li", {}, h("span", { class: has ? "ok-text" : "muted" }, has ? "✓" : "—"), " ",
              h("span", { class: has ? "" : "muted" }, text));
          }));
      const changesBlock = b.changes === null || b.changes === undefined ? null : [
        h("h4", { class: "mt" }, "Changes since the previous backup"),
        b.changes.length
          ? h("ul", { class: "list snapshot-changes small" }, b.changes.map((line) => h("li", { class: line.startsWith("+") ? "change-add" : line.startsWith("−") ? "change-rm" : "" }, line)))
          : h("p", { class: "small muted" }, "Only the world changed since the previous backup."),
      ];
      const modal = h("div", { class: "modal-backdrop", id: "backup-details", role: "dialog", "aria-modal": "true",
        "aria-labelledby": "backup-details-title", onclick: (e) => { if (e.target === modal) close(); } },
        h("div", { class: "modal" },
          h("div", { class: "row modal-head" },
            h("h2", { id: "backup-details-title", class: "grow" }, "What was backed up?"),
            h("button", { type: "button", class: "btn ghost small", onclick: close }, "Close")),
          h("p", { class: "muted small" }, h("code", {}, b.name), ` · ${fmtTime(b.time)} · ${fmtBytes(b.size)}`,
            b.snapshot ? ` · Minecraft ${b.minecraft || "—"} · ${b.mods} mod(s)` : ""),
          h("h4", { class: "mt" }, "Included"),
          includedList,
          changesBlock,
          h("h4", { class: "mt" }, "Integrity check"),
          h("p", { class: "small" }, checked(b.check), b.check && b.check.detail ? h("span", { class: "muted" }, ` · ${b.check.detail}`) : null)));
      document.body.append(modal);
      modal.querySelector("button").focus();
    };
    const rowMeta = (b) => {
      const parts = [];
      if (b.snapshot) parts.push(`Minecraft ${b.minecraft || "—"} · ${b.mods} mod(s)`);
      if (b.changes && b.changes.length) parts.push(`${b.changes.length} change${b.changes.length === 1 ? "" : "s"}`);
      return h("div", { class: "small muted" },
        parts.length ? parts.join(" · ") + " · " : "",
        h("button", { type: "button", class: "link-btn small", "data-fkey": "details:" + b.name, onclick: () => openBackupDetails(b) }, "What was backed up?"));
    };
    const key = JSON.stringify([r.backups, on && [on.label, on.keep, on.copies], [...inCloud], stopped, LANG]);
    refill(list, key, r.backups.length ? h("table", { class: "backup-table" },
      h("thead", {}, h("tr", {}, h("th", {}, "Backup"), h("th", {}, "Created"), h("th", {}, "Size"), h("th", {}, "Can be restored"),
        on ? h("th", {}, "Cloud") : null, h("th", {}))),
      h("tbody", {}, r.backups.map((b) => h("tr", {},
        h("td", {}, h("code", {}, b.name), rowMeta(b)),
        h("td", {}, fmtTime(b.time)), h("td", {}, fmtBytes(b.size)),
        h("td", {}, checked(b.check), " ", h("button", { class: "link-btn small", "data-fkey": "check:" + b.name, title: "Read the whole backup to make sure it can be restored",
          onclick: () => act(() => api("/api/backups/check", { method: "POST", body: { name: b.name } }), "Checking the backup…") }, b.check ? "Check again" : "Check")),
        on ? h("td", {}, cloudCell(b)) : null,
        h("td", {}, h("button", {
          class: "btn small", disabled: !stopped, title: stopped ? "" : "Stop the server first", "data-fkey": "restore:" + b.name,
          onclick: () => openRestoreChoice(b),
        }, "Restore…")))))) : h("p", { class: "empty" }, "No backups yet."));
  };
  // In <cloud>: this server's backups there, older ones too; Download puts one back here (then Restore…).
  const renderCloud = (here) => {
    const c = cloud && cloud.connected ? cloud : null;
    if (!c || (!c.on && Array.isArray(cloudList) && !cloudList.length)) { refill(cloudBox, ""); return; }
    const local = new Set(here.map((b) => b.name));
    // (rebuilt only when it changed: the page's status comes every few seconds)
    const key = JSON.stringify([c.label, c.problem, cloudList, [...local], can("backups.restore")]);
    if (cloudBox._key === key) return;
    const items = Array.isArray(cloudList) ? cloudList : [];
    const when = (x) => { const d = new Date(x.time); return isNaN(d) ? "" : d.toLocaleString(); };
    const body = cloudList === null ? h("p", { class: "muted small" }, "Looking…")
      : cloudList.error ? [h("p", { class: "small bad-text" }, cloudList.error),
        h("button", { type: "button", class: "btn small", onclick: () => { wantList = true; cloudList = null; load(); } }, "Try again")]
      : !items.length ? h("p", { class: "empty" }, "No copies there yet.")
      : [h("p", { class: "muted small" }, t("Stored in {cloud}, including older copies no longer on this computer. Download puts a copy back in Backups above so you can restore it.").replace("{cloud}", c.label)),
        h("table", { class: "backup-table" },
          h("thead", {}, h("tr", {}, h("th", {}, "Backup"), h("th", {}, "Date"), h("th", {}, "Size"), h("th", {}))),
          h("tbody", {}, items.map((x) => h("tr", {},
            h("td", {}, h("code", {}, x.name), " ", local.has(x.name) ? h("span", { class: "tag" }, "Also on this computer") : h("span", { class: "tag ok" }, "Cloud only")),
            h("td", {}, when(x)), h("td", {}, fmtBytes(x.size)),
            h("td", {}, local.has(x.name) || !can("backups.restore") ? null : h("button", { type: "button", class: "btn small",
              onclick: () => act(() => api("/api/backups/cloud/fetch", { method: "POST", body: { name: x.name } }), "Downloading…") },
            ccSvg("download", "cc-btn-icon"), "Download"))))))];
    const total = items.reduce((n, x) => n + x.size, 0);
    refill(cloudBox, key, h("div", { class: "card" },
      h("div", { class: "row" }, h("h3", { class: "grow" }, ccSvg("cloud", "cc-inline-icon"), t("In {cloud}").replace("{cloud}", c.label)),
        items.length ? h("span", { class: "muted small" }, `${items.length === 1 ? t("1 copy") : t("{n} copies").replace("{n}", items.length)} · ${fmtBytes(total)}`) : null),
      c.problem ? h("p", { class: "small bad-text" }, c.problem) : null,
      body));
  };
  // Backup settings: what backups hold, how many are kept, and a copy somewhere else.
  const loadSettings = async () => {
    const [s, c] = await Promise.all([api("/api/settings").catch(() => null), api("/api/backups/cloud").catch(() => null)]);
    if (!s) return;
    const cloudOn = h("input", { type: "checkbox", checked: !!s.backup_cloud });
    const cloudKeep = h("input", { type: "number", min: 1, value: s.backup_cloud_keep, class: "cloud-keep" });
    const cloudRow = c && c.connected
      ? h("div", { class: "cloud-setting" },
        h("label", { class: "row check-row grow" }, cloudOn, h("strong", {}, t("Also copy to {cloud}").replace("{cloud}", c.label))),
        h("label", { class: "row cloud-keep-row" }, h("span", { class: "small" }, "Copies to keep there"), cloudKeep))
      : c ? h("div", { class: "cloud-setting muted small" }, ccSvg("cloud", "cc-inline-icon"), h("span", {}, "No cloud backup connected."), " ",
        h("a", { href: "#craft-conductor", onclick: () => { preferencesSection = "Folders"; } }, "Connect in Craft Conductor settings → Folders"))
        : null;
    const include = new Set(s.backup_include || []);
    const boxes = BACKUP_PARTS.map(([key, text]) => [key, h("input", { type: "checkbox", checked: include.has(key) }), text]);
    const keep = h("input", { type: "number", min: 1, value: s.backups_keep });
    const copyTo = h("input", { value: s.backup_copy_to || "", placeholder: "e.g. E:\\craft-conductor-backups, or a OneDrive / Google Drive folder",
      "aria-label": t("Also copy every backup to") });
    const copyKeep = h("input", { type: "number", min: 1, value: s.backup_copy_keep });
    fill(settingsBody,
      h("div", {}, boxes.map(([, box, text]) => h("label", { class: "row check-row small" }, box, h("span", {}, text)))),
      cloudRow,
      h("div", { class: "grid mt-s" },
        h("label", {}, "Backups to keep", keep),
        h("label", {}, h("span", {}, "Also copy every backup to", infoTip("A USB drive or a folder that syncs to the cloud, so a broken disk doesn't take the backups with it. Empty: no copies.")), copyTo,
          s.backup_copy_ok ? null : h("span", { class: "small bad-text" }, "That folder isn't there right now (is the drive plugged in?). Copies are skipped until it is.")),
        h("label", { class: "self-start" }, "Copies to keep there", copyKeep)),
      h("p", { class: "muted small" }, t("Scheduled backups:") + " ", h("a", { href: link("schedule") }, "Schedule")),
      h("div", { class: "row mt-s" }, h("button", { class: "btn primary", onclick: () => act(() => api("/api/settings", { method: "POST", body: {
        backup_include: boxes.filter(([, box]) => box.checked).map(([key]) => key),
        backups_keep: Number(keep.value) || 10, backup_copy_to: copyTo.value.trim(), backup_copy_keep: Number(copyKeep.value) || 10,
        ...(c && c.connected ? { backup_cloud: cloudOn.checked, backup_cloud_keep: Number(cloudKeep.value) || 10 } : {}),
      } }), "Saved").then(loadSettings) }, "Save backup settings")));
  };
  fill($("#main"),
    h("h1", { class: "view-title" }, "Backups"),
    card(["Create backup", infoTip("A backup is the whole server: the world, the mods and all the settings. One is made before every update. What goes in: Backup settings, below.")],
      h("div", { class: "row" }, label, h("button", { class: "btn primary", onclick: () => act(() => api("/api/backups/create", { method: "POST", body: { label: label.value } }), "Backing up…") }, "Back up now"))),
    card("Backups", h("div", { class: "row" }, h("p", { class: "muted small grow" }, "Stop the server before restoring."), folderBtn("backups", "Backups folder")), list),
    cloudBox,
    isOwner() ? card(["Backup settings", infoTip("What the backups you make, and the scheduled ones, hold. Backups made before an update or a new world always hold everything a roll back needs. Restoring a backup that left something out keeps the server's own copy of it.")], settingsBody) : null,
    card(["Moving the server to a different PC", infoTip("Backups are for this computer: what's locked in them only opens here, for your account. Export puts the server in one file, and you pick what goes in.")],
      h("p", { class: "muted small" }, "Use Export to move this server to another PC."),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: startExport }, "Export server…"))),
  );
  load();
  loadSettings();
  const onStatus = (s) => {
    const state = s ? s.state : null;
    if (state !== shownState || copying) { shownState = state; load(); }
  };
  return { onJobDone: load, onStatus };
};

views.java = () => {
  const body = h("div");
  const names = (list) => list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}` : list.join("");
  const use = (b, okMessage = "Saved. Applies at the next start.") => act(() => api("/api/java/use", { method: "POST", body: b }), okMessage).then(load);
  // A newer Java than Minecraft asks for: used only when you say so (some loaders and older mods break on one).
  const useNewer = async (major, path) => {
    if (await ask(`Use Java ${major} for this server?\n\nMinecraft asks for an older Java. A newer one works for most servers, but some server types and older mods break on one: if the server doesn't start, choose "auto" again.`, { ok: `Use Java ${major}` }))
      use(path ? { version: String(major), path } : { version: String(major) });
  };
  async function load() {
    const r = await api("/api/java").catch(() => null);
    if (!r) return;
    const c = r.choice;
    const pick = h("select", {}, h("option", { value: "auto" }, "auto (what Minecraft needs)"),
      [8, 11, 16, 17, 21, 25].map((v) => h("option", { value: String(v) }, `Java ${v}`)));
    pick.value = r.forced ? String(r.forced) : "auto";
    const major = h("input", { type: "number", min: 8, max: 99, value: r.required || 21, class: "narrow", "aria-label": "Java version to install" });
    const others = c && c.also && c.also.length ? h("span", { class: "muted" }, " · also used by ", names(c.also)) : null;
    const using = !c ? "—"
      : c.source === "shared" ? h("span", {}, h("strong", {}, `Shared Java ${c.major}`), " ", h("span", { class: "tag" }, c.release), others || h("span", { class: "muted" }, " · only this server uses it"))
      : c.source === "configured" ? h("span", {}, h("strong", {}, "Your own Java"), " at ", h("code", {}, c.binary), others)
      : c.source === "found" ? h("span", {}, h("strong", {}, "Your own Java"), " at ", h("code", {}, c.binary), h("span", { class: "muted" }, " · found on this computer; used from the next start"))
      : c.source === "default" ? h("span", {}, h("strong", {}, "This computer's Java"), " ", h("code", {}, c.binary), others)
      : c.source === "download" ? h("span", {}, h("strong", {}, "Nothing yet:"), ` Java ${c.wanted} will be downloaded (Eclipse Temurin) into the shared Java folder at the next start.`)
      : h("span", { class: "bad" }, c.note);
    const newer = c && c.newer && c.newer.length ? h("div", { class: "notice small mt-s" },
      c.newer.map((n) => h("div", { class: "row" },
        h("span", { class: "grow" }, `Java ${n.major} is already on this computer`, n.source === "shared" ? " (shared)" : h("span", {}, " at ", h("code", {}, n.path)),
          `. Minecraft asks for Java ${c.wanted}: a newer Java works for most servers, but some server types and older mods break on one.`),
        h("button", { class: "btn small", onclick: () => useNewer(n.major, n.source === "shared" ? null : n.path) }, `Use Java ${n.major}`)))) : null;
    const runtime = card("This server's Java", h("dl", { class: "kv" },
      h("dt", {}, "Needs"), h("dd", {}, r.required ? `Java ${r.required}` : "—", r.forced ? h("span", { class: "muted" }, ` (set to Java ${r.forced})`) : null),
      h("dt", {}, "Uses"), h("dd", {}, using),
      c && c.note && !["missing", "shared", "download"].includes(c.source) ? [h("dt", {}, "Why"), h("dd", { class: "small muted" }, c.note)] : null,
      h("dt", {}, "Auto-install"), h("dd", {}, r.auto_install ? "on" : "off")),
      c && c.source === "download" ? h("div", { class: "row mt-s" }, h("button", { class: "btn small", onclick: () => act(() => api("/api/java/install", { method: "POST", body: { major: c.wanted } }), "Downloading…") }, `Download Java ${c.wanted} now`)) : null,
      c && (c.source === "configured" || c.source === "found") ? h("div", { class: "row mt-s" }, h("button", { class: "btn small ghost", onclick: () => use({ version: "shared" }) }, "Use the shared Java instead")) : null,
      newer,
      h("label", { class: "mt-s" }, "Run the server on",
        h("div", { class: "row" }, pick, h("button", { class: "btn primary", onclick: () => (pick.value !== "auto" && r.required && Number(pick.value) > r.required ? useNewer(Number(pick.value)) : use({ version: pick.value })) }, "Save"))));
    const releases = r.shared.flatMap((s) => s.releases.map((j) => h("tr", {},
      h("td", {}, String(s.major)),
      h("td", {}, h("span", { class: "tag" }, j.release), j.newest ? null : h("span", { class: "small muted" }, j.running ? " older: a running server still uses it (removed after it restarts)" : " older: removed soon")),
      h("td", {}, j.bytes ? fmtBytes(j.bytes) : "—"),
      h("td", {}, j.newest ? (s.used_by.length ? names(s.used_by) : h("span", { class: "muted" }, "no server")) : ""),
      h("td", {}, j.newest && !s.used_by.length ? h("button", { class: "btn small ghost", onclick: async () => {
        if (await ask(`Remove the shared Java ${s.major}?`, { ok: "Remove", danger: true })) act(() => api("/api/java/remove", { method: "POST", body: { major: s.major } }), "Removed").then(load);
      } }, "Remove") : null))));
    const savedBytes = r.shared.reduce((sum, s) => sum + (s.releases[0].bytes || 0) * Math.max(0, s.used_by.length - 1), 0);
    const shared = card(["Shared Java", infoTip("One copy of each Java version for every server on this computer. A running server keeps its Java until it restarts; an older release is removed once no server runs on it.")],
      h("p", { class: "muted small" }, h("code", {}, r.store), " ", folderBtn("java", "Open it")),
      r.shared.length ? h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, "Java"), h("th", {}, "Release"), h("th", {}, "Size"), h("th", {}, "Used by"), h("th", {}, ""))),
        h("tbody", {}, releases)) : h("p", { class: "muted" }, "Nothing downloaded yet."),
      savedBytes ? h("p", { class: "small" }, `Shared instead of one copy per server: ${fmtBytes(savedBytes)} saved.`) : null,
      h("div", { class: "row mt-s" },
        h("button", { class: "btn small", onclick: () => act(() => api("/api/java/update", { method: "POST" }), "Checking for new Java releases…") }, "Update shared Java"),
        major, h("button", { class: "btn small", onclick: () => act(() => api("/api/java/install", { method: "POST", body: { major: Number(major.value) } }), "Downloading…") }, "Install")));
    const usable = (f) => !f.problem && f.major && r.required && f.major >= r.required && !(c && c.binary === f.path);
    const found = card(["Found on this computer", infoTip("Java you installed yourself, from your settings, java on the PATH, JAVA_HOME and the usual install folders. Each is only asked its version until a server is set to use it.")],
      r.found.length ? h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, "Java"), h("th", {}, "Kind"), h("th", {}, "Where"), h("th", {}, ""))),
        h("tbody", {}, r.found.map((f) => h("tr", {},
          h("td", {}, f.major ? String(f.major) : "?"),
          h("td", {}, [f.arch, f.vendor].filter(Boolean).join(" · ") || "—"),
          h("td", {}, h("code", {}, f.path), f.problem ? h("div", { class: "small muted" }, f.problem) : null),
          h("td", {}, usable(f) ? h("button", { class: "btn small ghost", onclick: () => f.major === r.required ? use({ version: "auto", path: f.path }) : useNewer(f.major, f.path) }, f.major === r.required ? "Use this one" : `Use Java ${f.major}`) : null))))) : h("p", { class: "muted" }, "None found."),
      h("div", { class: "row mt-s" }, h("button", { class: "btn small ghost", onclick: () => act(() => api("/api/java/scan", { method: "POST" })).then(load) }, "Look again")));
    const old = r.old_folder ? h("div", { class: "notice small" },
      h("strong", {}, "An old Java folder: "), "before version 0.23 this server kept its own copy of Java in ", h("code", {}, r.old_folder),
      ` (${fmtBytes(r.old_bytes)}). It isn't used any more: delete that folder by hand to free the space. `, folderBtn("old-java", "Open it")) : null;
    fill(body, old, h("div", { class: "grid" }, runtime, shared), found);
  }
  fill($("#main"), h("h1", { class: "view-title" }, "Java"), body);
  load();
  return { onJobDone: load };
};

// A schedule as simple choices (off, every day at…, every week on…, every few hours), stored as a
// cron expression; "Custom" shows the expression itself, for anything else.
// ------------------------------------------------------------------ Schedule (roadmap 45)
// A server's hours, a week of windows it runs in ("mon 18:00-23:00", half hours: schedule.py), set on its
// Schedule page: a timeline per day on a computer (drag a bar's ends, click a rail to add, click a bar or a
// day for its sheet), a list of days on a phone, each day's sheet with drum pickers; and the scheduled
// restart and backups (cron underneath, simple choices on top). Times follow this computer's clock and the
// browser's 12- or 24-hour habit.
const HOURS_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const HOURS_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const HOURS_FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const HOUR12 = (() => {
  try { return !!new Intl.DateTimeFormat(undefined, { hour: "numeric" }).resolvedOptions().hour12; } catch (_) { return false; }
})();
function slotTime(slot) {  // "6:00 PM" or "18:00"; 48 is the day's end (12:00 AM, 24:00)
  const hr = Math.floor(slot / 2) % 24, mi = slot % 2 ? "30" : "00";
  if (!HOUR12) return `${String(slot === 48 ? 24 : hr).padStart(2, "0")}:${mi}`;
  return `${hr % 12 || 12}:${mi} ${hr < 12 ? "AM" : "PM"}`;
}
function slotShort(slot) {  // "6p", "6:30p" or "18", "18:30" (the timeline)
  const hr = Math.floor(slot / 2) % 24, half = slot % 2 ? ":30" : "";
  if (!HOUR12) return `${slot === 48 ? 24 : hr}${half}`;
  return `${hr % 12 || 12}${half}${hr < 12 ? "a" : "p"}`;
}
function parseWindow(text) {
  const m = /^(mon|tue|wed|thu|fri|sat|sun) (\d{1,2}):(00|30)-(\d{1,2}):(00|30)$/.exec(String(text).trim().toLowerCase());
  return m ? [HOURS_KEYS.indexOf(m[1]), Number(m[2]) * 2 + (m[3] === "30" ? 1 : 0), Number(m[4]) * 2 + (m[5] === "30" ? 1 : 0)] : null;
}
function windowText(d, a, b) {
  const hm = (s) => `${String(Math.floor(s / 2)).padStart(2, "0")}:${s % 2 ? "30" : "00"}`;
  return `${HOURS_KEYS[d]} ${hm(a)}-${hm(b)}`;
}
// Sorted, with windows that touch or overlap joined.
function normalizeDay(list) {
  const out = [];
  for (const [a, b] of [...list].filter(([x, y]) => x < y).sort((x, y) => x[0] - y[0])) {
    const last = out[out.length - 1];
    if (last && a <= last[1]) last[1] = Math.max(last[1], b); else out.push([a, b]);
  }
  return out;
}
function hoursWeek(items) {
  const days = HOURS_KEYS.map(() => []);
  for (const x of items || []) { const w = parseWindow(x); if (w) days[w[0]].push([w[1], w[2]]); }
  return days.map(normalizeDay);
}
const weekItems = (week) => week.flatMap((day, d) => day.map(([a, b]) => windowText(d, a, b)));
const dayText = (day) => (day.length ? day.map(([a, b]) => `${slotTime(a)} – ${slotTime(b)}`).join(", ") : t("Off"));
function hoursSummary(week) {  // "Mon–Fri 6:00 PM – 11:00 PM · Sat 10:00 AM – 12:00 AM"
  const parts = [];
  for (let d = 0; d < 7;) {
    const text = week[d].length ? dayText(week[d]) : "";
    let e = d;
    while (e + 1 < 7 && (week[e + 1].length ? dayText(week[e + 1]) : "") === text) e++;
    if (text) parts.push(`${t(HOURS_DAYS[d])}${e > d ? "–" + t(HOURS_DAYS[e]) : ""} ${text}`);
    d = e + 1;
  }
  return parts.join(" · ");
}
// When the hours next start or stop the server from `now` (as schedule.next_change): {at: Date, starts}.
function hoursNext(week, now = new Date()) {
  const slots = [];
  for (let d = 0; d < 7; d++) for (let i = 0; i < 48; i++) slots.push(week[d].some(([a, b]) => a <= i && i < b));
  if (!slots.some(Boolean) || slots.every(Boolean)) return null;
  const nowSlot = ((now.getDay() + 6) % 7) * 48 + now.getHours() * 2 + (now.getMinutes() >= 30 ? 1 : 0);
  const base = new Date(now);
  base.setMinutes(now.getMinutes() < 30 ? 0 : 30, 0, 0);
  for (let step = 1; step <= 336; step++) {
    const i = (nowSlot + step) % 336;
    if (slots[i] !== slots[(i + 335) % 336]) return { at: new Date(base.getTime() + step * 1800000), starts: slots[i] };
  }
  return null;
}
function whenWords(at, now = new Date()) {  // "today 6:00 PM", "tomorrow 4:00 AM", "Friday 6:00 PM"
  const day = new Date(at); day.setHours(0, 0, 0, 0);
  const today = new Date(now); today.setHours(0, 0, 0, 0);
  const diff = Math.round((day - today) / 86400000);
  const slot = at.getHours() * 2 + (at.getMinutes() >= 30 ? 1 : 0);
  return `${diff === 0 ? t("today") : diff === 1 ? t("tomorrow") : t(HOURS_FULL[(at.getDay() + 6) % 7])} ${slotTime(slot)}`;
}
const HOURS_PRESETS = {
  evenings: () => HOURS_KEYS.map((_, d) => (d < 4 ? [[36, 46]] : d === 4 ? [[36, 48]] : d === 5 ? [[20, 48]] : [[20, 44]])),
  clear: () => HOURS_KEYS.map(() => []),
};
// When the players are usually on (Player activity): the hours with players at least a quarter of the time.
async function hoursFromPlayers() {
  const r = await api("/api/players/activity?days=30").catch(() => null);
  if (!r || !r.week || !r.week.flat().some((x) => x > 0)) { toast("Not enough play yet: Player activity needs a few days of play.", true); return null; }
  const top = Math.max(...r.week.flat());
  return r.week.map((hours) => normalizeDay(hours.map((v, hr) => (v >= Math.max(0.25, top * 0.25) ? [hr * 2, hr * 2 + 2] : [0, 0]))));
}

// Cron as the Schedule writes it (minute hour * * weekdays): the times a day has, for the timeline's pins.
function cronField(part, lo, hi) {
  const out = new Set();
  for (const item of part.split(",")) {
    const m = /^(\*|\d+(?:-\d+)?)(?:\/(\d+))?$/.exec(item);
    if (!m) return null;
    let [a, b] = m[1] === "*" ? [lo, hi] : m[1].split("-").map(Number);
    if (b === undefined) b = m[2] ? hi : a;
    for (let v = a; v <= b; v += Number(m[2] || 1)) out.add(v === 7 && hi === 7 ? 0 : v);
  }
  return out;
}
function cronDayTimes(expr) {  // [[slot position (half hours, may be fractional) …] × Mon…Sun], or null
  const p = String(expr || "").trim().split(/\s+/);
  if (p.length !== 5 || p[2] !== "*" || p[3] !== "*") return null;
  const mins = cronField(p[0], 0, 59), hrs = cronField(p[1], 0, 23), dows = cronField(p[4], 0, 7);
  if (!mins || !hrs || !dows) return null;
  return HOURS_KEYS.map((_, d) => (dows.has((d + 1) % 7) ? [...hrs].flatMap((hr) => [...mins].map((mi) => hr * 2 + mi / 30)) : []));
}
// The scheduled restart as day chips and a time ("M H * * days"), or null for one written by hand.
function readRestart(expr) {
  if (!expr) return { days: new Set(), time: "04:00" };
  const m = /^(\d{1,2}) (\d{1,2}) \* \* (\*|[0-7](?:,[0-7])*)$/.exec(expr.trim());
  if (!m) return null;
  const days = m[3] === "*" ? new Set([0, 1, 2, 3, 4, 5, 6]) : new Set(m[3].split(",").map((x) => Number(x) % 7));
  return { days, time: `${m[2].padStart(2, "0")}:${m[1].padStart(2, "0")}` };
}
function writeRestart(r) {
  if (!r.days.size) return "";
  const [hr, mi] = (r.time || "04:00").split(":").map(Number);
  return `${mi} ${hr} * * ${r.days.size === 7 ? "*" : [...r.days].sort().join(",")}`;
}
const BACKUP_CHOICES = [["", "Off"], ["0 * * * *", "Every hour"], ["0 */2 * * *", "Every 2 hours"], ["0 */3 * * *", "Every 3 hours"],
  ["0 */6 * * *", "Every 6 hours"], ["0 */12 * * *", "Every 12 hours"], ["daily", "Every day at…"]];
function readBackup(expr) {
  expr = (expr || "").trim();
  if (BACKUP_CHOICES.some(([v]) => v === expr)) return { choice: expr, time: "03:00" };
  const m = /^(\d{1,2}) (\d{1,2}) \* \* \*$/.exec(expr);
  return m ? { choice: "daily", time: `${m[2].padStart(2, "0")}:${m[1].padStart(2, "0")}` } : null;
}
function writeBackup(b) {
  if (b.choice !== "daily") return b.choice;
  const [hr, mi] = (b.time || "03:00").split(":").map(Number);
  return `${mi} ${hr} * * *`;
}

// A drum (a scroll wheel that snaps to one value, like a phone's time picker). Arrow keys move it too.
function drum(labels, index, onPick, label) {
  const ITEM = 44;
  const el = h("div", { class: "drum", role: "spinbutton", tabindex: "0", "aria-label": label,
    "aria-valuemin": "0", "aria-valuemax": String(labels.length - 1) },
    labels.map((x) => h("div", { class: "drum-item" }, x)));
  let current = index, timer = null;
  const mark = () => {
    el.setAttribute("aria-valuenow", String(current));
    el.setAttribute("aria-valuetext", labels[current]);
    [...el.children].forEach((c, i) => c.classList.toggle("on", i === current));
  };
  const set = (i, smooth = false, tell = true) => {
    i = Math.max(0, Math.min(labels.length - 1, i));
    const changed = i !== current;
    current = i;
    el.scrollTo({ top: i * ITEM, behavior: smooth ? "smooth" : "auto" });
    mark();
    if (changed && tell) onPick(i);
  };
  el.addEventListener("scroll", () => {
    clearTimeout(timer);
    timer = setTimeout(() => set(Math.round(el.scrollTop / ITEM), false), 120);
  });
  el.addEventListener("keydown", (e) => {
    const step = { ArrowUp: -1, ArrowDown: 1, PageUp: -4, PageDown: 4 }[e.key];
    if (step) { e.preventDefault(); set(current + step, true); }
    else if (e.key === "Home") { e.preventDefault(); set(0, true); }
    else if (e.key === "End") { e.preventDefault(); set(labels.length - 1, true); }
  });
  el.addEventListener("click", (e) => {
    const i = [...el.children].indexOf(e.target.closest(".drum-item"));
    if (i >= 0) set(i, true);
  });
  mark();
  requestAnimationFrame(() => set(current, false, false));  // (once it's on the page and has a height)
  return el;
}
// A time of day as drums: hour, :00 or :30, and AM/PM on 12-hour computers. `end`: 24:00 (or 12:00 AM)
// is the day's end, slot 48.
function timeDrums(slot, end, onPick, label) {
  let hr = Math.floor(slot / 2) % 24, half = slot % 2;
  if (end && slot === 48) hr = HOUR12 ? 0 : 24;
  const tell = () => {
    let s = hr * 2 + half;
    if (end && (s === 0 || hr === 24)) s = 48;
    onPick(Math.min(48, s));
  };
  const minutes = drum(["00", "30"], half, (i) => { half = i; if (hr === 24) half = 0; tell(); }, `${label}: ${t("minutes")}`);
  if (!HOUR12) {
    const hours = Array.from({ length: end ? 25 : 24 }, (_, i) => String(i).padStart(2, "0"));
    return h("div", { class: "drums" }, drum(hours, hr, (i) => { hr = i; tell(); }, `${label}: ${t("hour")}`), h("span", { class: "drum-colon" }, ":"), minutes);
  }
  let h12 = hr % 12 || 12, pm = hr >= 12;
  const hours = Array.from({ length: 12 }, (_, i) => String(i + 1));
  const set24 = () => { hr = (h12 % 12) + (pm ? 12 : 0); tell(); };
  return h("div", { class: "drums" },
    drum(hours, h12 - 1, (i) => { h12 = i + 1; set24(); }, `${label}: ${t("hour")}`), h("span", { class: "drum-colon" }, ":"), minutes,
    drum(["AM", "PM"], pm ? 1 : 0, (i) => { pm = i === 1; set24(); }, `${label}: AM/PM`));
}
// A day's sheet: its windows, each from and to a time, + Add hours, and Copy to other days.
function openDaySheet(d, week, onDone) {
  if ($("#day-sheet")) return;
  let rows = week[d].map(([a, b]) => ({ a, b }));
  const copyTo = new Set();
  const list = h("div", { class: "sheet-rows" });
  const error = h("p", { class: "small bad-text", role: "alert" });
  const close = () => { document.removeEventListener("keydown", onKey, true); backdrop.remove(); };
  const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); } };
  const render = () => {
    fill(list, rows.length ? rows.map((r, i) => h("div", { class: "sheet-row" },
      h("div", { class: "sheet-times" },
        h("div", {}, h("span", { class: "small muted" }, "From"), timeDrums(r.a, false, (s) => { r.a = s; }, `${t(HOURS_FULL[d])} ${t("from")}`)),
        h("div", {}, h("span", { class: "small muted" }, "To"), timeDrums(r.b, true, (s) => { r.b = s; }, `${t(HOURS_FULL[d])} ${t("to")}`))),
      h("button", { type: "button", class: "btn ghost small", "aria-label": t("Delete these hours"), onclick: () => { rows.splice(i, 1); render(); } }, "Delete")))
      : h("p", { class: "muted small" }, "Off all day."));
  };
  const add = h("button", { type: "button", class: "btn small", onclick: () => {
    const from = rows.length ? Math.min(46, rows[rows.length - 1].b + 2) : 36;
    rows.push({ a: from, b: Math.min(48, from + 4) });
    render();
  } }, "+ Add hours");
  const chips = h("div", { class: "row wrap" }, HOURS_KEYS.map((_, x) => x === d ? null : h("button", { type: "button", class: "chip",
    "aria-pressed": "false", onclick: (e) => {
      const on = !copyTo.has(x);
      if (on) copyTo.add(x); else copyTo.delete(x);
      e.currentTarget.setAttribute("aria-pressed", String(on));
    } }, t(HOURS_DAYS[x]))));
  const done = h("button", { type: "button", class: "btn primary", onclick: () => {
    if (rows.some((r) => r.b <= r.a)) { error.textContent = t("Each one must end after it starts."); return; }
    const day = normalizeDay(rows.map((r) => [r.a, r.b]));
    week[d] = day;
    for (const x of copyTo) week[x] = day.map((w) => w.slice());
    close();
    onDone();
  } }, "Done");
  const backdrop = h("div", { class: "modal-backdrop sheet-backdrop", id: "day-sheet", role: "dialog", "aria-modal": "true", "aria-labelledby": "day-sheet-title",
    onclick: (e) => { if (e.target === backdrop) close(); } },
    h("div", { class: "modal day-sheet" },
      h("h2", { id: "day-sheet-title" }, t(HOURS_FULL[d])),
      list, add, error,
      h("details", { class: "mt-s" }, h("summary", {}, "Copy to other days"), chips),
      h("div", { class: "row mt" }, done, h("button", { type: "button", class: "btn ghost", onclick: close }, "Cancel"))));
  render();
  document.addEventListener("keydown", onKey, true);
  document.body.append(backdrop);
  (list.querySelector(".drum") || add).focus();
}

// Start pressed outside the server's hours: how long to keep it on. Resolves {keep} or null (Cancel).
function askKeepOn(hours) {
  return new Promise((resolve) => {
    if ($("#keep-on")) { resolve(null); return; }
    const at = (ms) => new Date(Date.now() + ms).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    const finish = (value) => { document.removeEventListener("keydown", onKey, true); backdrop.remove(); resolve(value); };
    const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finish(null); } };
    const choice = (keep, title, sub, first) => h("button", { type: "button", class: "keep-choice" + (first ? " suggested" : ""), onclick: () => finish({ keep }) },
      h("span", { class: "grow" }, h("strong", {}, title), h("span", { class: "small muted block" }, sub)), h("span", { "aria-hidden": "true" }, "›"));
    const summary = hoursSummary(hoursWeek(hours));
    const backdrop = h("div", { class: "modal-backdrop", id: "keep-on", role: "dialog", "aria-modal": "true", "aria-labelledby": "keep-on-title" },
      h("div", { class: "modal keep-on" },
        h("div", { class: "row keep-head" }, h("span", { class: "keep-icon" }, navIcon("#schedule")),
          h("div", {}, h("h2", { id: "keep-on-title" }, "Start outside scheduled hours"),
            h("p", { class: "small muted" }, t("Scheduled {hours}. Keep it running:").replace("{hours}", summary)))),
        choice("1h", t("For 1 hour"), t("Stops at {time}").replace("{time}", at(3600000)), true),
        choice("2h", t("For 2 hours"), t("Stops at {time}").replace("{time}", at(7200000))),
        choice("stop", t("Until I stop it"), t("Runs until you press Stop")),
        h("div", { class: "row keep-foot" }, h("button", { type: "button", class: "btn ghost", onclick: () => finish(null) }, "Cancel"))));
    document.addEventListener("keydown", onKey, true);
    document.body.append(backdrop);
    backdrop.querySelector(".keep-choice").focus();
  });
}
// Before a start: {} to start as usual, {keep} after the question (outside the hours), null when cancelled.
async function startChoice(sid) {
  const st = sid === server && status ? status : await api(`/api/servers/${encodeURIComponent(sid)}/status`).catch(() => null);
  const hrs = st && st.hours;
  if (!hrs || !hrs.active || hrs.on) return {};
  return askKeepOn(hrs.hours || []);
}

views.schedule = () => {
  const main = $("#main");
  let s = null, week = null, use = false, restart = null, backup = null, auto = null, waitOn = true, waitMin = 30, backupFirst = true;
  let restartEmpty = false, cronRestart = "", cronBackup = "";
  const body = h("div", {}, h("p", { class: "muted small" }, "Loading…"));
  const setEdited = (on) => { edited = on; };
  let edited = false;
  guardLeave(body, () => edited, { save: () => save(), discard: () => { edited = false; } });
  const changed = () => { setEdited(true); render(); };
  const preset = async (name) => {
    if (name === "copy") week = week.map((day, d) => (d > 0 && d < 5 ? week[0].map((w) => w.slice()) : day));
    else if (name === "players") { const w = await hoursFromPlayers(); if (!w) return; week = w; }
    else week = HOURS_PRESETS[name]();
    changed();
  };
  // The timeline: a rail per day, the hours as bars (drag their ends), the restart and backup pins.
  const timeline = () => {
    const pinsR = cronDayTimes(restart ? writeRestart(restart) : cronRestart) || HOURS_KEYS.map(() => []);
    const pinsB = cronDayTimes(backup ? writeBackup(backup) : cronBackup) || HOURS_KEYS.map(() => []);
    const axis = h("div", { class: "sched-axis", "aria-hidden": "true" }, h("span"),
      h("div", { class: "sched-axis-track" }, [0, 6, 12, 18, 24, 30, 36, 42, 48].map((slot) => {
        const tick = h("span", {}, slotShort(slot));
        tick.style.left = `${slot / 48 * 100}%`;
        return tick;
      })));
    const rows = HOURS_KEYS.map((_, d) => {
      const rail = h("div", { class: "sched-rail" });
      const slotAt = (e) => Math.max(0, Math.min(48, Math.round((e.clientX - rail.getBoundingClientRect().left) / rail.offsetWidth * 48)));
      rail.addEventListener("pointerdown", (e) => {
        if (e.target !== rail || !use) return;
        const at = Math.max(0, Math.min(44, Math.floor((e.clientX - rail.getBoundingClientRect().left) / rail.offsetWidth * 48) - 1));
        const next = week[d].find(([a]) => a > at);
        week[d] = normalizeDay([...week[d], [at, Math.min(next ? next[0] : 48, at + 4)]]);
        changed();
      });
      for (const p of [...pinsR[d].map((x) => ["restart", x]), ...pinsB[d].map((x) => ["backup", x])]) {
        const pin = h("span", { class: `sched-pin pin-${p[0]}`, title: `${t(p[0] === "restart" ? "Restart" : "Backup")} ${slotTime(Math.round(p[1]))}` });
        pin.style.left = `${p[1] / 48 * 100}%`;
        rail.append(pin);
      }
      week[d].forEach(([a, b], i) => {
        const inside = [...pinsR[d], ...pinsB[d]].filter((x) => x > a && x < b).sort((x, y) => x - y);
        let best = [a, b], edges = [a, ...inside, b];
        for (let j = 1; j < edges.length; j++) if (edges[j] - edges[j - 1] > best[1] - best[0]) best = [edges[j - 1], edges[j]];
        const label = h("span", { class: "sched-label" }, `${slotShort(a)} – ${slotShort(b)}`);
        const bar = h("button", { type: "button", class: "sched-bar", "aria-label": `${t(HOURS_FULL[d])} ${slotTime(a)} – ${slotTime(b)}`,
          onclick: () => openDaySheet(d, week, () => changed()) }, label);
        const place = () => {
          bar.style.left = `${a / 48 * 100}%`;
          bar.style.width = `${(b - a) / 48 * 100}%`;
          label.textContent = `${slotShort(a)} – ${slotShort(b)}`;
          label.style.left = `${((best[0] + best[1]) / 2 - a) / (b - a) * 100}%`;
          label.classList.toggle("hidden", best[1] - best[0] < 3);
        };
        const grip = (side) => {
          const g = h("span", { class: `sched-grip grip-${side}`, "aria-hidden": "true" });
          g.addEventListener("pointerdown", (e) => {
            e.preventDefault(); e.stopPropagation();
            g.setPointerCapture(e.pointerId);
            const lo = i > 0 ? week[d][i - 1][1] : 0, hi = i + 1 < week[d].length ? week[d][i + 1][0] : 48;
            const move = (ev) => {
              const at = slotAt(ev);
              if (side === "start") a = Math.max(lo, Math.min(b - 1, at)); else b = Math.min(hi, Math.max(a + 1, at));
              best = [a, b];
              place();
            };
            const up = () => {
              g.removeEventListener("pointermove", move);
              week[d][i] = [a, b];
              week[d] = normalizeDay(week[d]);
              changed();
            };
            g.addEventListener("pointermove", move);
            g.addEventListener("pointerup", up, { once: true });
          });
          g.addEventListener("click", (e) => e.stopPropagation());
          return g;
        };
        bar.append(grip("start"), grip("end"));
        place();
        rail.append(bar);
      });
      return h("div", { class: "sched-row" },
        h("button", { type: "button", class: "sched-day", "aria-label": t("Edit {day}").replace("{day}", t(HOURS_FULL[d])),
          onclick: () => openDaySheet(d, week, () => changed()) }, t(HOURS_DAYS[d])), rail);
    });
    return h("div", { class: "sched-timeline" }, h("div", { class: "sched-well" }, axis, rows),
      h("div", { class: "row wrap sched-legend small muted" },
        h("span", {}, h("span", { class: "legend-bar", "aria-hidden": "true" }), " ", t("Server on")),
        h("span", {}, h("span", { class: "sched-pin pin-restart static", "aria-hidden": "true" }), " ", t("Restart")),
        h("span", {}, h("span", { class: "sched-pin pin-backup static", "aria-hidden": "true" }), " ", t("Backup")),
        h("span", { class: "grow" }), h("span", {}, "Click an empty spot to add hours · drag a bar's ends in 30-minute steps")));
  };
  // On a phone: a row per day, tapped for its sheet.
  const dayList = () => h("div", { class: "sched-days" },
    h("p", { class: "small muted" }, "Tap a day to edit"),
    HOURS_KEYS.map((_, d) => h("button", { type: "button", class: "sched-day-row", onclick: () => openDaySheet(d, week, () => changed()) },
      h("strong", {}, t(HOURS_DAYS[d])), h("span", { class: "grow" + (week[d].length ? "" : " muted") }, dayText(week[d])), h("span", { "aria-hidden": "true" }, "›"))));
  const render = () => {
    if (!s) return;
    const next = use ? hoursNext(week) : null;
    const seg = (on, label) => h("button", { type: "button", role: "radio", class: "seg", "aria-checked": String(use === on),
      onclick: () => { if (use !== on) { use = on; changed(); } } }, label);
    const presets = h("select", { class: "sched-presets-menu", "aria-label": t("Presets"), onchange: (e) => { const v = e.target.value; e.target.value = ""; if (v) preset(v); } },
      h("option", { value: "" }, "Presets"), h("option", { value: "evenings" }, "Evenings & weekends"), h("option", { value: "copy" }, "Copy Mon to weekdays"),
      h("option", { value: "players" }, "When my players are on"), h("option", { value: "clear" }, "Clear"));
    const hoursPart = h("div", { class: "sched-hours" + (use ? "" : " is-off") },
      h("div", { class: "row wrap sched-presets" },
        h("button", { type: "button", class: "btn", onclick: () => preset("evenings") }, "Evenings & weekends"),
        h("button", { type: "button", class: "btn", onclick: () => preset("copy") }, "Copy Mon to weekdays"),
        h("button", { type: "button", class: "btn", onclick: () => preset("players") }, "When my players are on"),
        h("span", { class: "grow" }),
        h("button", { type: "button", class: "btn ghost", onclick: () => preset("clear") }, "Clear")),
      timeline(), dayList(),
      h("div", { class: "row wrap sched-end mt" }, h("span", { class: "muted" }, "When hours end"),
        h("label", { class: "row check-row" }, h("input", { type: "checkbox", checked: waitOn, onchange: (e) => { waitOn = e.target.checked; setEdited(true); } }),
          h("span", {}, "Wait for players to leave, up to"),
          h("select", { "aria-label": t("Minutes to wait"), onchange: (e) => { waitMin = Number(e.target.value); setEdited(true); } },
            [10, 15, 30, 60, 120].map((m) => h("option", { value: String(m), selected: m === waitMin }, `${m} min`)))),
        h("label", { class: "row check-row" }, h("input", { type: "checkbox", checked: backupFirst, onchange: (e) => { backupFirst = e.target.checked; setEdited(true); } }),
          h("span", {}, "Back up first"))));
    if (!use) hoursPart.inert = true;
    const runCard = card(null,
      h("div", { class: "row wrap sched-head" },
        h("h3", {}, "Running hours", infoTip("The server starts and stops by itself with its hours (this computer's clock). Starting it outside them asks how long to keep it on.")),
        next ? h("span", { class: "sched-next" }, t(next.starts ? "Next: starts {when}" : "Next: stops {when}").replace("{when}", whenWords(next.at))) : null,
        h("span", { class: "grow" }), presets,
        h("div", { class: "seg-group", role: "radiogroup", "aria-label": t("Running hours") }, seg(true, "Use a schedule"), seg(false, "No schedule"))),
      use ? null : h("p", { class: "muted small" }, "Runs from Start until Stop."),
      hoursPart);
    // Maintenance: the scheduled restart and backups.
    const chips = restart ? h("div", { class: "row wrap" }, [1, 2, 3, 4, 5, 6, 0].map((dow, i) => h("button", { type: "button", class: "chip",
      "aria-pressed": String(restart.days.has(dow)), "aria-label": t(HOURS_FULL[i]),
      onclick: () => { if (restart.days.has(dow)) restart.days.delete(dow); else restart.days.add(dow); changed(); } }, t(HOURS_DAYS[i]).slice(0, 1)))) : null;
    const restartCard = h("div", { class: "sched-task" }, h("h3", {}, "Scheduled restart"),
      restart ? [chips, h("div", { class: "row wrap mt-s" },
        h("input", { type: "time", value: restart.time, "aria-label": t("Restart time"), onchange: (e) => { restart.time = e.target.value || "04:00"; changed(); } }),
        h("label", { class: "row check-row" }, h("input", { type: "checkbox", checked: restartEmpty, onchange: (e) => { restartEmpty = e.target.checked; setEdited(true); } }),
          h("span", {}, "Skip if players are online")))]
        : h("p", { class: "small" }, t("Set by hand: {cron} (Advanced)").replace("{cron}", cronRestart)));
    const backupCard = h("div", { class: "sched-task" }, h("h3", {}, "Scheduled backups"),
      backup ? [h("select", { "aria-label": t("Scheduled backups"), onchange: (e) => { backup.choice = e.target.value; changed(); } },
        BACKUP_CHOICES.map(([v, label]) => h("option", { value: v, selected: v === backup.choice }, label))),
      backup.choice === "daily" ? h("input", { type: "time", class: "mt-s", value: backup.time, "aria-label": t("Backup time"), onchange: (e) => { backup.time = e.target.value || "03:00"; changed(); } }) : null,
      h("p", { class: "small muted" }, "Green pins on the timeline.")]
        : h("p", { class: "small" }, t("Set by hand: {cron} (Advanced)").replace("{cron}", cronBackup)));
    const restartCron = h("input", { class: "mono", value: restart ? writeRestart(restart) : cronRestart, placeholder: "0 4 * * *", "aria-label": t("Restart (cron)") });
    const backupCron = h("input", { class: "mono", value: backup ? writeBackup(backup) : cronBackup, placeholder: "0 */6 * * *", "aria-label": t("Backups (cron)") });
    const advanced = h("details", { class: "sched-advanced" }, h("summary", {}, "Advanced (cron)"),
      h("p", { class: "small muted" }, "Five parts: minute, hour, day of the month, month, day of the week (0 or 7 is Sunday)."),
      h("div", { class: "grid" }, h("label", {}, "Restart", restartCron), h("label", {}, "Backups", backupCron)),
      h("button", { type: "button", class: "btn small mt-s", onclick: () => {
        cronRestart = restartCron.value.trim(); cronBackup = backupCron.value.trim();
        restart = readRestart(cronRestart); backup = readBackup(cronBackup);
        changed();
      } }, "Use these"));
    const autoRow = auto && auto.supported ? h("div", { class: "row wrap sched-note" },
      h("span", { class: "grow" }, "Schedules only run while Craft Conductor is open."),
      h("label", { class: "row check-row" }, h("input", { type: "checkbox", checked: auto.on, onchange: async (e) => {
        const r = await act(() => api("/api/hub/autostart", { method: "POST", body: { on: e.target.checked } }),
          e.target.checked ? "Craft Conductor starts with Windows" : "Craft Conductor won't start with Windows");
        if (r) auto = r; else e.target.checked = !e.target.checked;
      } }), h("span", {}, "Start Craft Conductor with Windows")))
      : h("p", { class: "small muted" }, "Schedules only run while Craft Conductor is open.");
    const tasksCard = card(["Maintenance tasks", infoTip("A scheduled restart gives players the in-game countdown first. Backups run whether the server is on or off.")],
      h("div", { class: "sched-tasks" }, restartCard, backupCard), autoRow,
      h("div", { class: "row wrap mt" }, h("button", { type: "button", class: "btn primary", onclick: () => save() }, "Save schedule"),
        h("button", { type: "button", class: "btn ghost", onclick: () => { edited = false; load(); } }, "Reset"),
        h("span", { class: "grow" }), advanced));
    fill(body, runCard, h("div", { class: "mt" }, tasksCard));
  };
  const save = async () => {
    const sent = { hours_on: use, hours: weekItems(week), hours_wait_for_players: waitOn, hours_wait_minutes: waitMin,
      hours_backup_first: backupFirst, schedule_restart: restart ? writeRestart(restart) : cronRestart,
      schedule_backup: backup ? writeBackup(backup) : cronBackup, restart_when_empty: restartEmpty };
    if (!isOwner()) for (const k of Object.keys(sent)) if (!(k in s)) delete sent[k];
    const r = await act(() => api("/api/settings", { method: "POST", body: sent }), "Schedule saved");
    if (r) { edited = false; load(); }
    return !!r;
  };
  const load = async () => {
    const r = await api("/api/settings").catch((e) => { fill(body, h("div", { class: "notice bad" }, e.message)); return null; });
    if (!r) return;
    s = r;
    week = hoursWeek(r.hours || []);
    use = !!r.hours_on;
    waitOn = r.hours_wait_for_players !== false; waitMin = r.hours_wait_minutes || 30; backupFirst = r.hours_backup_first !== false;
    restartEmpty = !!r.restart_when_empty;
    cronRestart = r.schedule_restart || ""; cronBackup = r.schedule_backup || "";
    restart = readRestart(cronRestart); backup = readBackup(cronBackup);
    if (auto === null) auto = isOwner() ? await api("/api/hub/autostart").catch(() => ({ supported: false })) : { supported: false };
    render();
  };
  fill(main, h("h1", { class: "view-title" }, "Schedule"), body);
  load();
  return { refresh: () => {} };
};

// World tools: game rules with what they do, the world border, and pre-generating terrain
// with Chunky. They use the running server's own commands.
function worldTools() {
  const body = h("div", {}, h("p", { class: "muted small" }, "Loading…"));
  const el = h("div", { class: "card mt" }, h("h3", {}, "World tools"), body);
  let poll = null;
  const addChunky = async () => {
    const r = await act(() => api("/api/mods/add", { method: "POST", body: { source: "modrinth", id: "chunky", required: false } }));
    if (!r) return;
    const st = status || {};
    if (st.minecraft && await ask(`Chunky is added. Install it now?\n\nThe server updates its mods for Minecraft ${st.minecraft} and restarts (players get the countdown first).`, { ok: "Install now" }))
      await act(() => api("/api/updates/apply", { method: "POST", body: { target: st.minecraft } }), "Installing Chunky…");
    else toast("Chunky is added: it's installed with the next update.");
  };
  const load = async () => {
    const r = await api("/api/world/tools").catch(() => null);
    if (!r) return;
    clearTimeout(poll);
    if (!r.running) { fill(body, h("p", { class: "muted small" }, "Start the server to change game rules, world border, or terrain pre-generation.")); return; }
    const rule = (x) => {
      const input = x.kind === "bool" ? h("input", { type: "checkbox", checked: x.value === "true" }) : h("input", { type: "number", value: x.value, class: "narrow" });
      input.addEventListener("change", () => act(() => api("/api/world/rule", { method: "POST", body: { rule: x.id, value: x.kind === "bool" ? String(input.checked) : input.value } }), `${x.id} changed`));
      return h("label", { class: "row rule" }, input, h("span", { class: "grow" }, h("code", {}, x.id), " ", h("span", { class: "muted small" }, x.words)));
    };
    const otherName = h("input", { placeholder: "any game rule", class: "mono" }), otherValue = h("input", { placeholder: "true, false or a number", class: "mono" });
    const size = h("input", { type: "number", min: 16, placeholder: "e.g. 10000", value: r.border && r.border < 59999968 ? Math.round(r.border) : "" });
    const bx = h("input", { type: "number", value: 0, class: "narrow", "aria-label": "Centre X" }), bz = h("input", { type: "number", value: 0, class: "narrow", "aria-label": "Centre Z" });
    const radius = h("select", {}, [["1000", "1,000 blocks (quick)"], ["2500", "2,500 blocks"], ["5000", "5,000 blocks (hours)"], ["10000", "10,000 blocks (a long while)"]].map(([v, t]) => h("option", { value: v }, t)));
    const pg = r.progress;
    const chunkyAct = (action, extra = {}) => act(() => api("/api/world/chunky", { method: "POST", body: { action, ...extra } }), null).then((x) => { if (x) toast(x.message); setTimeout(load, 1500); });
    fill(body,
      h("h4", {}, "Game rules"),
      r.rules.length ? h("div", { class: "rules" }, r.rules.map(rule)) : h("p", { class: "muted small" }, "The server didn't say its game rules (it may still be starting)."),
      h("details", { class: "small mt-s" }, h("summary", {}, "Another game rule (power users)"),
        h("div", { class: "row mt-s" }, otherName, otherValue, h("button", { class: "btn small", onclick: () => otherName.value.trim() &&
          act(() => api("/api/world/rule", { method: "POST", body: { rule: otherName.value.trim(), value: otherValue.value.trim().toLowerCase() } }), "Game rule changed") }, "Set"))),
      h("h4", { class: "mt" }, "World border", infoTip("A border keeps the world a size this computer can handle and players can find each other in.")),
      h("p", { class: "muted small" }, r.border && r.border < 59999968 ? `The world is ${Math.round(r.border).toLocaleString()} blocks wide.` : "No border: the world goes on (almost) for ever."),
      h("div", { class: "row" }, h("label", {}, "Width (blocks)", size), h("label", {}, "Centre X", bx), h("label", {}, "Centre Z", bz),
        h("button", { class: "btn", onclick: () => size.value && act(() => api("/api/world/border", { method: "POST", body: { diameter: Number(size.value), x: Number(bx.value), z: Number(bz.value) } }), "World border set").then(load) }, "Set border")),
      h("h4", { class: "mt" }, "Pre-generate terrain", infoTip("Making new terrain is the heaviest thing a server does. Generating it ahead of time, while nobody's playing, means no lag spikes when people explore.")),
      r.chunky ? [
        pg ? h("div", { class: "mt-s" }, h("div", { class: "bar" }, h("span", { class: "bar-fill", "data-pct": String(pg.percent || 0) })),
          h("div", { class: "muted small" }, pg.running ? `${(pg.percent || 0).toFixed(1)}% done` : "Finished (or stopped).")) : null,
        h("div", { class: "row mt-s" }, radius, h("button", { class: "btn primary", onclick: () => chunkyAct("start", { radius: Number(radius.value), x: Number(bx.value), z: Number(bz.value) }) }, "Start"),
          h("button", { class: "btn small", onclick: () => chunkyAct("pause") }, "Pause"), h("button", { class: "btn small", onclick: () => chunkyAct("continue") }, "Continue"),
          h("button", { class: "btn small ghost", onclick: () => chunkyAct("cancel") }, "Cancel"))]
        : h("div", { class: "row" }, h("button", { class: "btn", onclick: addChunky }, "Add Chunky"), infoTip("A free mod (from Modrinth) that pre-generates the world.")));
    body.querySelectorAll(".bar-fill[data-pct]").forEach((b) => { b.style.width = `${b.dataset.pct}%`; });
    if (pg && pg.running) poll = setTimeout(load, 10000);
  };
  return { el, load };
}

// The web map (webmap.py): BlueMap (3D) or Dynmap, a live map of the world in a browser tab.
function webMapCard() {
  const body = h("div", {}, h("p", { class: "muted small" }, "Loading…"));
  const el = h("div", { class: "card mt" }, h("h3", {}, "Web map", infoTip("A live map of the world that you and your friends open in a browser: see the terrain, builds and who is where.")), body);
  const add = async (kind, name) => {
    const r = await act(() => api("/api/webmap/add", { method: "POST", body: { kind } }));
    if (!r) return;
    const st = status || {};
    if (st.minecraft && await ask(`${name} is added. Install it now?\n\nThe server updates its mods for Minecraft ${st.minecraft} and restarts (players get the countdown first).`, { ok: "Install now" }))
      await act(() => api("/api/updates/apply", { method: "POST", body: { target: st.minecraft } }), `Installing ${name}…`);
    else toast(`${name} is added: it's installed with the next update.`);
    load();
  };
  const load = async () => {
    const r = await api("/api/webmap").catch(() => null);
    if (!r) return;
    if (!r.kind) {
      // Only the maps that have a build for this server (false: none; null: couldn't check, so the add itself tells).
      const offered = [["bluemap", "BlueMap", "3D, looks like the game. Needs more disk space and a while to draw the first time."],
        ["dynmap", "Dynmap", "Flat, like a road map. Lighter."]].filter(([kind]) => (r.available || {})[kind] !== false);
      fill(body,
        r.listed ? h("p", { class: "small" }, `${r.maps[r.listed]} is added and is installed with the next update.`)
          : !r.runs_mods ? h("p", { class: "muted small" }, "A web map needs a server that runs mods or plugins; this one runs plain Minecraft.")
          : !offered.length ? h("p", { class: "muted small" }, `BlueMap and Dynmap don't support Minecraft ${r.minecraft || "this version"} yet.`)
          : h("div", { class: "row wrap" }, offered.map(([kind, name, about]) =>
            h("span", { class: "row" }, h("button", { class: "btn", onclick: () => add(kind, name) }, `Add ${name}`), infoTip(about)))));
      return;
    }
    const portIn = h("input", { type: "number", min: 1024, max: 65535, value: r.port, class: "narrow", "aria-label": "Map port" });
    fill(body,
      r.accepted === false ? h("div", { class: "notice warn small" },
        h("p", {}, "BlueMap draws the map with Minecraft's own textures, which it downloads from Mojang. It waits for your OK."),
        h("button", { class: "btn small primary", onclick: () => act(() => api("/api/webmap/accept", { method: "POST", body: {} }), "BlueMap starts drawing the map").then(load) }, "OK, download them")) : null,
      !r.configured ? h("p", { class: "muted small" }, `${r.name} sets itself up the first time the server starts with it.`)
        : r.answers ? h("div", { class: "row" }, h("span", { class: "ok-text small grow" }, `✓ ${r.name} is running.`),
          h("a", { class: "btn small primary", href: hubInfo && hubInfo.local ? r.local_url : r.lan_url || r.local_url, target: "_blank", rel: "noopener noreferrer" }, "Open the map ↗"))
          : h("p", { class: "muted small" }, r.running ? `${r.name} isn't answering on port ${r.port} yet (it can take a minute after the server starts).` : "Start the server to see the map."),
      r.lan_url ? h("p", { class: "small" }, "On your network: ", h("code", {}, r.lan_url)) : null,
      h("p", { class: "muted small" }, "Anyone with the address can see the map.", infoTip(`Friends outside your home need the map's port forwarded on the router, like the game's. Remove ${r.name} on the Mods page to stop it.`)),
      r.configured ? h("div", { class: "row" }, h("label", {}, "Port", portIn),
        h("button", { class: "btn small", onclick: () => act(() => api("/api/webmap/port", { method: "POST", body: { port: Number(portIn.value) } })).then((x) => { if (x) toast(x.message); load(); }) }, "Change port")) : null);
  };
  return { el, load };
}

// Discord's own instructions for making a webhook (a server's Settings, #37).
const DISCORD_WEBHOOK_HELP = "https://support.discord.com/hc/en-us/articles/228383668-Intro-to-Webhooks";

// The picture players see next to a server in Minecraft's server list (#50): any picture, made 64 × 64 here
// (the middle square of one that isn't square); servericon.py checks it.
function serverIconCard(thisServer) {
  const el = h("div", { class: "card mt" });
  let stamp = (thisServer() || {}).icon || null;
  const picker = h("input", { type: "file", accept: "image/*", class: "hidden", "aria-label": "Choose a picture for the server icon" });
  const remember = (v) => {  // (the server's card on Your servers shows it too)
    stamp = v;
    const me = thisServer();
    if (me) me.icon = v;
    render();
  };
  picker.onchange = () => {
    const file = picker.files[0];
    picker.value = "";
    if (!file) return;
    act(async () => {
      let picture;
      try { picture = await createImageBitmap(file); } catch { throw new Error(t("That file isn't a picture this browser can open.")); }
      const canvas = h("canvas", { width: 64, height: 64 });
      const g = canvas.getContext("2d");
      g.imageSmoothingQuality = "high";
      const side = Math.min(picture.width, picture.height);
      g.drawImage(picture, (picture.width - side) / 2, (picture.height - side) / 2, side, side, 0, 0, 64, 64);
      const r = await api("/api/server-icon", { method: "POST", body: { png: canvas.toDataURL("image/png").split(",")[1] } });
      remember(r.icon);
    }, "Server icon saved. Minecraft shows it from the next restart.");
  };
  const render = () => {
    if (!can("settings.safe")) { el.classList.add("hidden"); return; }
    el.classList.remove("hidden");
    fill(el, h("h3", {}, "Server icon",
        infoTip("The picture next to this server in Minecraft's server list. Any picture works: it's cut to a 64 × 64 square. It shows from the next restart.")),
      h("div", { class: "row" },
        stamp ? h("img", { class: "server-icon", src: `${scoped("/api/server-icon")}?v=${stamp}`, alt: t("This server's icon"), width: 64, height: 64 })
          : h("span", { class: "muted" }, "Now: Minecraft's own picture"),
        h("button", { class: "btn", type: "button", onclick: () => picker.click() }, "Choose a picture…"),
        stamp ? h("button", { class: "btn ghost", type: "button",
          onclick: () => act(async () => { await api("/api/server-icon/remove", { method: "POST", body: {} }); remember(null); },
            "Server icon removed. Minecraft's own picture is back from the next restart.") }, "Remove") : null,
        picker));
  };
  render();
  return el;
}

views.settings = () => {
  const form = h("form", { class: "card" });
  let edited = false;  // changes not saved yet
  // Save settings and Cancel stay at the bottom of the screen while the settings are in view.
  const saveBtn = h("button", { class: "btn primary", type: "submit" }, "Save settings");
  const cancelBtn = h("button", { class: "btn", type: "button", disabled: true, onclick: () => { setEdited(false); load(); toast("Changes cancelled"); } }, "Cancel");
  const barNote = h("span", { class: "muted small grow", role: "status" });
  const bar = h("div", { class: "save-bar" }, saveBtn, cancelBtn, barNote);
  const setEdited = (on) => {
    edited = on;
    cancelBtn.disabled = !on;
    bar.classList.toggle("edited", on);
    barNote.textContent = t(on ? "You have changes that aren't saved." : "Memory, port and advanced changes apply at the next restart.");
  };
  setEdited(false);
  form.addEventListener("input", () => setEdited(true));
  form.addEventListener("change", () => setEdited(true));
  let save = async () => false;
  guardLeave(form, () => edited, { save: () => save(), discard: () => setEdited(false) });
  const load = async () => {
    const s = await api("/api/settings").catch(() => null);
    if (!s) return;
    const f = {};
    const sel = (k, opts, labels = {}) => (f[k] = h("select", {}, opts.map((o) => h("option", { value: o }, labels[o] || o))), f[k].value = s[k], f[k]);
    const txt = (k, extra = {}) => (f[k] = h("input", { value: s[k], ...extra }));
    // (each box beside its words, whatever the width: see .checks and .check-row)
    const chk = (k, text, tip) => h("label", { class: "row check-row" }, (f[k] = h("input", { type: "checkbox", checked: s[k] })), h("span", {}, text, tip ? infoTip(tip) : null));
    const advanced = { ...s.properties };
    const advancedEl = h("details", { class: "advanced mt-l" },
      h("summary", {}, "Advanced server settings"),
      h("p", { class: "muted small" }, "Additional server.properties options (apply on next restart)."),
      propsEditor(s.properties_schema, advanced));
    fill(form,
      h("h3", {}, "Updates"),
      h("div", { class: "grid" },
        h("label", {}, "Minecraft version", sel("strategy", s.choices.strategy, {
          "latest-compatible": "Newest version your mods support (recommended)",
          "latest": "Newest version (waits for all mods)",
          "mods-only": "Stay on this version (mods still update)" })),
        h("label", {}, "Mod builds to use", sel("mod_channel", s.choices.mod_channel, {
          release: "Releases only", beta: "Releases and betas", alpha: "Releases, betas, and alphas" })),
        h("label", {}, "Check every (e.g. 6h, 30m)", txt("check_interval")),
        h("label", {}, "In-game warnings (minutes)", txt("warn_minutes", { value: s.warn_minutes.join(", "), placeholder: "10, 5, 1" }))),
      h("div", { class: "checks mt" },
        chk("auto_upgrade", "Auto-update", "Applies updates automatically. New Minecraft versions wait until every mod supports them."),
        chk("wait_for_empty", "Wait until nobody is online"),
        chk("verify_boot", "Test-boot and roll back on failure"),
        chk("rehearse", "Test new Minecraft versions on a copy first"),
        chk("find_lag", "Auto-diagnose lag", "Automatically profiles and reports the cause when the server keeps lagging with players online.")),
      h("h3", { class: "mt-l" }, "Server"),
      h("div", { class: "grid" },
        h("label", {}, "Memory (e.g. 6G)", txt("memory")),
        h("label", {}, "Port players connect to", txt("port", { type: "number", min: 1024, max: 65535 })),
        h("label", {}, "Discord webhook URL", txt("discord_webhook", { type: "url", placeholder: "https://discord.com/api/webhooks/…" }),
          h("a", { class: "small", href: DISCORD_WEBHOOK_HELP, target: "_blank", rel: "noopener noreferrer" }, "How to make a webhook ↗")),
        // Limits (limits.py): CPU cores where the computer allows it, and a lower priority everywhere.
        s.can_pin_cores ? h("label", {}, h("span", {}, "CPU cores", infoTip("Leaves the other cores to the rest of this computer (and other servers). Applies at the next start.")),
          (f.cpu_cores = h("select", {}, h("option", { value: "0" }, t("All ({n})").replace("{n}", s.cpu_count)),
            Array.from({ length: Math.max(0, s.cpu_count - 1) }, (_, i) => h("option", { value: String(i + 1), selected: s.cpu_cores === i + 1 }, String(i + 1)))))) : null),
      h("div", { class: "checks mt" },
        chk("restart_on_crash", "Restart after crashes"),
        chk("aikar_flags", "Use Aikar's flags", "Tuned garbage-collection settings that reduce lag spikes with 16 GB+ RAM."),
        h("label", { class: "row check-row" },
          (f.priority = h("input", { type: "checkbox", checked: s.priority === "low" })),
          h("span", {}, "Lower CPU priority", infoTip("Other programs and servers get priority when the CPU is busy.")))),
      h("h3", { class: "mt-l" }, "playit.gg tunnel"),
      h("div", { class: "grid" },
        h("label", {}, h("span", {}, "playit.gg address", infoTip("For friends outside your home when you can't forward ports: their game joins through this Java tunnel address. Leave empty to use your own address.")),
          txt("tunnel_address", { placeholder: "e.g. name.gl.joinmc.link (optional)", class: "mono" }))),
      playitNote(),
      h("p", { class: "muted small mt-l" }, "Backup retention and external copy settings are on the Backups page."),
      advancedEl,
      bar,
    );
    if (!isOwner()) for (const k of ["discord_webhook", "port", "tunnel_address"]) {  // (the owner's: not shown to others)
      const l = f[k] && f[k].closest("label");
      if (l) l.classList.add("hidden");
    }
    form.onsubmit = (e) => { e.preventDefault(); save(); };
    save = async () => {
      const body = {
        strategy: f.strategy.value, mod_channel: f.mod_channel.value, check_interval: f.check_interval.value.trim(),
        warn_minutes: f.warn_minutes.value.split(",").map((x) => x.trim()).filter(Boolean).map(Number),
        auto_upgrade: f.auto_upgrade.checked, wait_for_empty: f.wait_for_empty.checked, verify_boot: f.verify_boot.checked,
        rehearse: f.rehearse.checked, find_lag: f.find_lag.checked, memory: f.memory.value.trim(),
        priority: f.priority.checked ? "low" : "normal", ...(f.cpu_cores ? { cpu_cores: Number(f.cpu_cores.value) } : {}), discord_webhook: f.discord_webhook.value.trim(),
        port: Number(f.port.value),
        restart_on_crash: f.restart_on_crash.checked, aikar_flags: f.aikar_flags.checked,

        tunnel_address: f.tunnel_address.value.trim(),
        properties: changedProps(advanced, s.properties),
      };
      if (!isOwner()) for (const k of Object.keys(body)) if (k !== "properties" && !(k in s)) delete body[k];  // (the owner's settings)
      const gb = memoryGb(body.memory);
      if (gb > AIKAR_ABOVE_GB && !body.aikar_flags && can("runtime.configure")) {
        offerAikar(gb, () => { f.aikar_flags.checked = true; act(() => api("/api/settings", { method: "POST", body: { aikar_flags: true } }), "Aikar's flags on").then(load); });
      }
      const r = await act(async () => {  // ("Settings saved" only when they were: keeping the whitelist on saves nothing)
        const saved = await whitelistOffAsked((extra) => api("/api/settings", { method: "POST", body: { ...body, ...extra } }));
        if (saved) toast("Settings saved");
        return saved;
      });
      if (r) setEdited(false);
      load();
      return !!r;
    };
  };
  const thisServer = () => hubInfo && hubInfo.servers ? hubInfo.servers.find((x) => x.id === server) : null;
  const danger = delegate(h("div", { class: "card danger-zone mt" }), {
    delete: () => { const me = thisServer(); if (me) deleteServer(me, () => { location.hash = "#servers"; }); } });
  const renderDanger = () => {
    const me = thisServer();
    if (!me || hubInfo.single || !can("server.delete")) { refill(danger, "none"); danger.classList.add("hidden"); return; }
    danger.classList.remove("hidden");
    refill(danger, JSON.stringify([me.id, me.name, me.state, me.folder]), h("h3", {}, "Delete this server"),
      h("div", { class: "row" },
        h("span", { class: "grow muted" }, "Remove from your list, with an option to also delete world, mods, and backups."),
        h("button", { class: "btn danger", "data-act": "delete", "data-fkey": "delete" }, "Delete server…")));
  };
  // Move to another computer: export everything to one file, import it there.
  const exportCard = h("div", { class: "card mt" });
  const loadExports = async () => {
    const r = can("server.export") ? await api("/api/export").catch(() => null) : null;
    if (!r) { exportCard.classList.add("hidden"); return; }
    fill(exportCard, h("h3", {}, "Move to another computer", infoTip("Export saves this server in one .zip, and you pick what goes in: the world, mods, settings, player lists, backups. " +
        "On the other computer, install Craft Conductor, then choose Import a server on the server list. The world is saved first, " +
        "so this works while the server runs. Passwords, keys and IP addresses stay behind unless you pick them: then they're locked " +
        "with a password Craft Conductor makes. To carry the export, copy it or press Download (moving the file itself can keep it " +
        "readable by this computer's account only).")),
      h("p", { class: "muted small" }, "Package this server into a .zip to move to another computer."),
      h("div", { class: "row" },
        h("button", { class: "btn primary", disabled: !!(status && status.job), onclick: startExport }, "Export server…")),
      r.exports.length ? h("table", { class: "mt-s" },
        h("thead", {}, h("tr", {}, h("th", {}, "Export"), h("th", {}, "Made"), h("th", {}, "Size"), h("th", {}))),
        h("tbody", {}, r.exports.map((x) => h("tr", {},
          h("td", {}, h("code", {}, x.name)), h("td", {}, fmtTime(x.created)), h("td", {}, fmtBytes(x.size)),
          h("td", { class: "row" },
            h("a", { class: "btn small", href: scoped(`/api/export/download?name=${encodeURIComponent(x.name)}`), download: x.name }, "Download"),
            h("button", { class: "btn small danger", onclick: async () => (await ask(`Delete ${x.name}?`, { ok: "Delete", danger: true })) && act(() => api("/api/export/delete", { method: "POST", body: { name: x.name } }), "Deleted").then(loadExports) }, "Delete"))))))
        : null,
      h("div", { class: "row mt-s" }, h("p", { class: "muted small grow" }, "Exports are kept in ", h("code", {}, r.folder)),
        folderBtn("exports", "Exports folder"), folderBtn("server", "Server folder")));
  };
  const worldCard = card(["World", infoTip("The current world is backed up first (see Backups), so you can go back.")],
    h("p", { class: "muted small" }, "Replace with a singleplayer world or a world .zip."),
    h("div", { class: "row" },
      h("button", { class: "btn", onclick: () => pickWorld(async (w) => {
        if (!(await ask(`Replace this server's world with ${w.name}? The current world is backed up first.`, { ok: "Replace", danger: true }))) return;
        await act(() => api("/api/world/replace", { method: "POST", body: { world: w.world } }), "Replacing the world…");
      }) }, "Replace the world…"),
      folderBtn("world", "World folder")));
  worldCard.classList.add("mt");
  const tools = worldTools();
  const map = webMapCard();
  const iconCard = serverIconCard(thisServer);
  fill($("#main"), h("h1", { class: "view-title" }, "Server settings"), form, iconCard, worldCard, tools.el, map.el, exportCard, danger);
  tools.load();
  map.load();
  load();
  loadExports();
  renderDanger();
  return { onStatus: renderDanger, onJobDone: loadExports };
};

// ------------------------------------------------------------------ friends
// A download friends run to set up their Minecraft for this server (mods and all).
// Bedrock players (phones, tablets, Windows, consoles) join a Java server through Geyser, with
// Floodgate so they don't need a Java account. Both are mods (or plugins on Paper) from Modrinth.
function bedrockCard() {
  const box = h("div");
  const load = async () => {
    const r = await api("/api/bedrock").catch(() => null);
    if (!r) return;
    if (!r.supported) {
      fill(box, card("Bedrock players (phones, tablets, consoles)",
        h("p", { class: "muted small" }, "Players on Minecraft Bedrock can join through Geyser, which runs on Fabric, Quilt, NeoForge, Paper and Purpur servers. This server's type doesn't support it.")));
      return;
    }
    const turnOn = h("button", { class: "btn primary", onclick: async () => {
      turnOn.disabled = true;
      try {
        const check = await api("/api/bedrock/check");
        const missing = check.mods.filter((m) => !r[m.id]);
        if (!(await confirmEarly(missing))) { turnOn.disabled = false; return; }
        for (const mod of missing) {
          await api("/api/mods/add", { method: "POST", body: { ...mod, required: true } });
        }
        if (await ask(`Geyser and Floodgate are added. Install them now?\n\nThe server updates its mods for Minecraft ${r.minecraft} and restarts (players get the countdown first). Otherwise they're installed with the next update.`, { ok: "Install now" })) {
          await act(() => api("/api/updates/apply", { method: "POST", body: { target: r.minecraft } }), "Installing Geyser and Floodgate…");
        } else toast("Added: they're installed with the next update.");
      } catch (e) { if (!(e instanceof Unauthorized)) toast(e.message, true); }
      turnOn.disabled = false;
      load();
    } }, "Let Bedrock players join");
    const on = r.geyser && r.floodgate;
    fill(box, card(["Bedrock players (phones, tablets, consoles)", infoTip("Friends playing Minecraft on a phone, tablet, Windows (the Microsoft Store version) or a console can join too, through ",
        h("a", { href: "https://geysermc.org", target: "_blank", rel: "noopener noreferrer" }, "Geyser ↗"),
        ". They sign in with their own Microsoft account; they don't need Java Edition. Xbox, PlayStation and Switch can't add servers by themselves; GeyserMC's guide shows the workarounds.")],
      on ? [
        h("div", { class: `notice ${r.installed ? "ok" : "warn"} mt-s` }, r.installed ? "Bedrock players can join." : "Added: installed with the next update (Updates page)."),
        h("ul", { class: "small mt-s" },
          h("li", {}, "In Bedrock: add a server with the same address as your Java friends use, and port ", h("strong", {}, String(r.port)), ".",
            infoTip("On Windows, Win+R and ", h("code", {}, `minecraft://?addExternalServer=Server|<address>:${r.port}`), " adds it straight away (the Bedrock invite link shows how too).")),
          h("li", {}, "Friends outside your home: also forward ", h("strong", {}, bedrockPortsText(r.ports, r.port)), " on your router.", infoTip("See Help → Router setup.")),
          h("li", {}, "With the whitelist on, add a Bedrock player on the Players page: a dot (.) and their Xbox gamertag, not their Java name."))]
        : [h("p", { class: "small" }, "Allow phones, tablets, and consoles to join via Geyser."),
          h("div", { class: "row mt-s" }, turnOn, infoTip("Adds the Geyser and Floodgate mods from Modrinth; remove them on the Mods page any time."))]));
  };
  load();
  return box;
}

// How long friends' invite links work. They're shared (a Discord channel, a group chat), so they
// can't be single-use: they stop by themselves instead, and can be stopped or replaced any time.
function linkLifetime(d, done) {
  const label = (n) => n === 1 ? "1 day" : n === 3 ? "3 days (a weekend)" : `${n} days`;
  const sel = h("select", { "aria-label": "How long invite links work", onchange: async () => {
    const r = await act(() => api("/api/client", { method: "POST", body: { link_days: Number(sel.value) } }),
      `The links work for ${label(Number(sel.value))} from now`);
    if (r) done(r); else sel.value = String(d.link_days);
  } }, (d.link_day_choices || [1, 3, 7]).map((n) => h("option", { value: String(n) }, label(n))));
  sel.value = String(d.link_days);
  return h("div", { class: "mt-s" },
    h("label", { class: "row" }, h("span", {}, "Links work for", infoTip("Anyone with a link can use it until it stops, so a link posted in a Discord channel works for everyone there. " +
        "A link works for a week at most: while no link works, the download port is closed. " +
        "Changing this starts the time again from now; it also applies to new links. Friends who already set up keep playing after a link stops, but need a new link to update their game.")), sel));
}

views.friends = () => {
  const body = h("div");
  let data = null;
  const save = async (changes, message) => {
    const r = await act(() => api("/api/client", { method: "POST", body: changes }), message);
    if (r) { data = r; render(); announceAlsoOnServer(r); }
    if (r && changes.enabled === false) offerStaleShareRule();
    return r;
  };
  // Switched off: if nothing shares the download any more, the Windows Firewall rule Craft Conductor made for its port can go.
  const offerStaleShareRule = async () => {
    if (!(hubInfo && hubInfo.local)) return;
    const rules = await api("/api/hub/firewall-rules?share=1").then((x) => x.rules || []).catch(() => []);
    if (rules.length) offerRemoveFirewallRules("friends' downloads", rules);
  };
  const reload = async () => { const r = await api("/api/client").catch(() => null); if (r) { data = r; render(); } };
  // Will players' Minecraft start with what they get (filecheck.py): after every change to their mods.
  // Until it does, the invite links are held back (and links already sent are paused).
  let playersCheck = null, playersFor = "";
  const checkPlayers = async () => {
    const d = data || {};
    if (!d.enabled || !d.pack) return;
    const sig = JSON.stringify([d.mods, d.held, (d.pack.mods || []).map((m) => m.project + "@" + m.version), d.local_mods]);
    if (sig === playersFor) return;  // (each set of mods is checked once: again after a change)
    playersFor = sig;
    playersCheck = { running: true };
    try {
      const result = await runFileCheck(`players:${server}`, "/api/mods/filecheck", {}, (j) => {
        playersCheck.progress = j.total ? `${j.done} of ${j.total}` : "";
      });
      if (result === null) return;
      playersCheck = { result };
    } catch (e) {
      playersCheck = { error: e.message };
    }
    render();
  };
  const playersBlocked = () => !!(data && data.pack && (data.pack.problems || []).length) || fileCheckBad(playersCheck, "client");
  // Mods the server's mods need on players' computers are added by themselves; say so once.
  const announceCompanions = (d) => {
    const key = `craft-conductor-companions-${server}`;
    let seen = [];
    try { seen = JSON.parse(localStorage.getItem(key) || "[]"); } catch (_) { /* private mode */ }
    const fresh = ((d.pack && d.pack.mods) || []).filter((m) => m.needed_by && !seen.includes(m.project));
    if (!fresh.length) return;
    const byMod = new Map();
    for (const m of fresh) byMod.set(m.needed_by, [...(byMod.get(m.needed_by) || []), m.name]);
    for (const [by, names] of byMod) toast(`Added ${names.join(", ")} for players, because ${by} needs ${names.length === 1 ? "it" : "them"} on their computers.`);
    try { localStorage.setItem(key, JSON.stringify([...seen, ...fresh.map((m) => m.project)])); } catch (_) { /* private mode */ }
  };

  const render = () => {
    const d = data;
    if (!d.available) {
      fill(body, card(null, h("p", {}, "Friend downloads are part of Craft Conductor's server list. Start Craft Conductor by double-clicking it (or `craft-conductor start`) to use them.")));
      return;
    }
    // The friends' download is always on: a server added since (imported, or made with `craft-conductor create`) is
    // switched on the first time its Friends page opens.
    if (!d.enabled) { fill(body, h("p", { class: "muted" }, "Making friends' invite links…")); save({ enabled: true }, null); return; }
    const s = d.share || {};
    const links = d.links || {};
    const linkRow = (label, hint, url) => {
      const input = h("input", { readonly: true, value: url, class: "grow mono", "aria-label": label });
      return h("div", { class: "invite" }, h("strong", {}, label), h("div", { class: "muted small" }, hint),
        h("div", { class: "row" }, input, h("button", { class: "btn primary", onclick: async () => {
          try { await navigator.clipboard.writeText(input.value); toast(`${label} copied`); }
          catch (_) { input.select(); document.execCommand("copy"); toast(`${label} copied`); }
        } }, "Copy")));
    };
    const findIp = h("button", { class: "btn", onclick: async () => {
      findIp.disabled = true;
      const r = await act(() => api("/api/hub/share/public-ip", { method: "POST", body: {} }));
      findIp.disabled = false;
      if (r) { toast(`Your public address is ${r.ip}`); data = await api("/api/client"); render(); }
    } }, links.internet ? "Refresh public IP" : ccText("🌐 Use my public IP", "globe"));
    const pack = d.pack;
    fill(body,
      guideHint("help", "Help for this page", "Press Help at the top, or F1, to read about the page you're on. It opens beside the page."),
      card(["Invite links", infoTip("Send your friends a link by Discord, text, or email. They click it, press ", h("strong", {}, "Download"), " and run the file: Craft Conductor adds a ",
          h("strong", {}, (status && status.motd) || "server"), " instance to their launcher (Minecraft Launcher, Prism Launcher, Modrinth App or CurseForge: they choose) with the right ",
          "Minecraft version, server type and mods, and puts this server in their multiplayer list. They sign in with their own Minecraft account as usual. Next time, the link opens their Craft Conductor directly. ",
          "🔒 Friends' Craft Conductor connects to this computer over HTTPS, and only to this computer: the invite carries its security fingerprint.")],
        playersBlocked() ? h("div", { class: "notice bad", role: "alert" },
          h("strong", {}, "Invite links paused: "),
          "players' Minecraft won't start with these mods yet. Fix the mods to resume links automatically.",
          h("div", { class: "row mt-s" }, h("a", { class: "btn attention", href: `#s/${server}/mods` }, "Fix on the Mods page"))) :
        d.expired ? h("div", { class: "notice warn" }, h("strong", {}, "These links expired"),
          d.expires ? ` (${fmtTime(d.expires)}). ` : ". ",
          "Existing players can still connect; make new links for new installs or updates.") : [
          guideHint("invite", "Send to friends", "Copy a link and send it by Discord, text or email. It sets up their Minecraft with the right mods and adds your server."),
          links.local ? linkRow("Local link", `Same Wi-Fi or local network (${s.lan_ip})`, links.local) : null,
          links.internet ? linkRow("Internet link", `Outside your network (${s.address})`, links.internet)
            : h("div", { class: "invite" }, h("strong", {}, "Internet link"),
              h("div", { class: "muted small" }, "Click Use my public IP below for friends outside your network.")),
          h("p", { class: "small" }, d.expires ? ccLabel("🔒", "lock", `Expires ${fmtTime(d.expires)}`)
            : "Active until replaced or stopped.")],
        linkLifetime(d, (r) => { data = r; render(); }),
        playersBlocked() ? null : h("div", { class: "row mt-s" }, d.expired ? null : findIp,
          !d.expired && (links.internet || links.local) ? h("button", { class: "btn", onclick: () => openDiscord(links) }, ccText("💬 Post to Discord", "chat")) : null,
          h("button", { class: d.expired ? "btn primary" : "btn ghost", onclick: async () => {
            if (d.expired || await ask("Make new links? The old ones stop working (friends who already set up keep playing, but can't update until they get a new link).", { ok: "Make new links", danger: true })) {
              act(() => api("/api/client/new-link", { method: "POST", body: {} }), "New links made").then((r) => { if (r) { data = r; render(); } });
            }
          } }, d.expired ? "Make new links" : "New links"),
          !d.expired && (links.internet || links.local) ? h("button", { class: "btn ghost", onclick: async () => {
            if (await ask("Stop these links now? Nobody else can set up with them. Friends who already set up keep playing, but can't update their game until they get a new link.", { ok: "Stop the links", danger: true })) {
              act(() => api("/api/client/stop-link", { method: "POST", body: {} }), "Links stopped").then((r) => { if (r) { data = r; render(); offerStaleShareRule(); } });
            }
          } }, "Stop these links") : null),
        !playersBlocked() && (links.internet || links.local) ? h("details", { class: "mt-s small" }, h("summary", {}, "Advanced: invite codes and security"),
          h("p", { class: "muted" }, ccText("🔒 Friends' Craft Conductor connects to this computer over HTTPS and only to this computer: the invite carries its security fingerprint. ", "lock", { inline: true }),
            "The link's invite is after the #, which browsers never send anywhere; the page is Craft Conductor's own, on GitHub."),
          h("p", { class: "muted" }, "For ", h("code", {}, "craft-conductor join <code>"), " or pasting into Craft Conductor:"),
          [["Local", links.local], ["Internet", links.internet]].filter(([, l]) => l).map(([label, l]) =>
            h("div", { class: "row mt-s" }, h("span", { class: "tag" }, label),
              h("input", { readonly: true, value: l.split("#")[1].split("/")[0], class: "grow mono", "aria-label": `${label} invite code` })))) : null,
        (() => {
          const why = infoTip("For the internet link, friends' Craft Conductor downloads the setup from this computer: forward TCP port ", h("strong", {}, String(s.port)),
            " on your router to this computer (Craft Conductor settings → Router can do it, and takes it back once no link works). ",
            "The port is only open while a link works. How friends join the game itself is chosen under Friends outside your home, above. ",
            "Your public address can change; press the button again if friends can't connect. You can also type an address (e.g. a domain) under ",
            h("a", { href: "#craft-conductor" }, "Craft Conductor settings → Connections → Sharing with friends"), ".");
          return s.error ? h("div", { class: "notice bad mt-s" }, s.error, why)
            : h("p", { class: "muted small" }, d.expired ? "" : s.running ? `Sharing on port ${s.port}.` : "Sharing starts in a few seconds.", why);
        })()),
      h("div", { class: "mt" }, card("What friends get",
        d.pack_error ? h("div", { class: "notice warn" }, d.pack_error)
          : !pack ? h("p", { class: "empty" }, "Install the server first; the mod summary appears once it's set up.")
          : [h("p", {}, `Minecraft ${pack.minecraft} with ${pack.loader === "vanilla" ? "no mod loader" : pack.loader + " " + pack.loader_version}, ${pack.memory_gb} GB of memory.`),
             // One mod list: the mods are chosen (and their side) on the Mods page.
             d.loader === "vanilla" || runsPlugins(d.loader) ? null : (() => {
               const all = [...(pack.mods || []), ...(pack.manual || [])];
               const both = all.filter((m) => m.side === "both").length;
               return h("div", { class: "row wrap mt-s" },
                 h("span", { class: "grow" }, `${all.length} ${t("mods")}: ${both} ${t("Both")}, ${all.length - both} ${t("Players")}`,
                   infoTip("Both: the server's mods that players need too. Players: mods only friends' Minecraft gets (a minimap, shaders). Change either on the Mods page.")),
                 h("a", { class: "btn ghost small", href: `#s/${server}/mods` }, "Edit on Mods page →"));
             })(),
             friendProblems(pack, "mt-s"),
             pack.manual.length ? h("div", { class: "notice warn mt-s" }, `${pack.manual.length} mod(s) require a manual download. Open Manage Mods on the Mods page for details.`) : null,
             pack.skipped.length ? h("div", { class: "notice warn mt-s" }, `${pack.skipped.length} mod(s) are currently left out. Open Manage Mods on the Mods page for details.`) : null],
        h("label", { class: "mt" }, "Memory for friends' Minecraft",
          (() => { const sel = h("select", { onchange: (e) => save({ memory_gb: Number(e.target.value) }, "Saved") },
            [2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 20, 24, 28, 32].map((g) => h("option", { value: String(g) }, `${g} GB`))); sel.value = String(d.memory_gb); return sel; })()))),
    );
    announceCompanions(d);
    checkPlayers();
  };
  fill($("#main"), h("h1", { class: "view-title" }, "Friends"), isOwner() ? reachCard(server) : null, h("div", { class: "mt" }, body),
    h("div", { class: "mt" }, bedrockCard()));
  api("/api/client").then((r) => { data = r; render(); }).catch((e) => { if (!(e instanceof Unauthorized)) toast(e.message, true); });
  return { refresh: reload };
};

// ---------------------------------------------------------- reusable mod management
// What the mod loader would refuse on players' computers (clientpack.py runs its check on the files).
const friendProblems = (pack, spacing) => (pack && (pack.problems || []).length) ? h("div", { class: `notice bad ${spacing}` },
  h("strong", {}, "Players' Minecraft won't start with these mods: "),
  pack.problems.map((x) => h("div", { class: "small" }, x.text)),
  h("div", { class: "small mt-s" }, "Remove the mod that needs something, or pick a version of it that works with the others, in Manage Mods on the Mods page.")) : null;

// Server mods, friends' mods and single-player mods all use the same compact summary and
// right-side drawer. The item source stays the existing resolver/API data: this is presentation,
// not a second dependency model.
function modSummaryCounts(items) {
  const active = (items || []).filter((m) => !m.removed && !m.excludedFromCount);
  return {
    total: active.length,
    dependencies: active.filter((m) => m.dependency).length,
    early: active.filter((m) => m.channel === "beta" || m.channel === "alpha").length,
    removed: (items || []).filter((m) => m.removed).length,
  };
}
// A Manage Mods button for mods that need you (`alert` says why: a mod with no build here, mods to
// download by hand): it glows lava orange and pulses, and says why on hover (screen readers hear it
// as the button's description; its name stays the same). `id`: to find it again (see setupAttention).
const manageButton = (label, open, { alert = "", id = null, small = false } = {}) =>
  h("button", { type: "button", id, class: "btn" + (small ? " small" : "") + (alert ? " attention" : ""), onclick: open, title: alert || null },
    label);
function modSummary(items, { noun = "mods", manage = "Manage Mods", open, extra = null, alert = "", id = null } = {}) {
  const n = modSummaryCounts(items);
  if ((items || []).some((m) => m.side)) {  // one mod list: how many on each side
    const sides = sideCounts(items);
    const moved = (items || []).filter((m) => m.moved).length;
    return h("div", { class: "mod-summary", "data-mod-summary": noun },
      h("div", { class: "mod-summary-stats" },
        h("div", { class: "side-counts" }, h("strong", {}, `${n.total} ${t(noun)}`),
          SIDES.map(([side, label]) => sides[side] ? h("span", { class: `side-count side-${side}` },
            h("span", { class: "side-dot", "aria-hidden": "true" }), `${sides[side]} ${t(label)}`) : null)),
        h("div", { class: "muted small" }, [`${n.dependencies} ${t("dependencies")}`, n.early ? `${n.early} ${t("Beta/Alpha")}` : null,
          moved ? `${moved} ${t("moved to Players")}` : null, n.removed ? `${n.removed} ${t("manually removed")}` : null].filter(Boolean).join(" · "))),
      extra,
      manageButton(manage, open, { alert, id }));
  }
  return h("div", { class: "mod-summary", "data-mod-summary": noun },
    h("div", { class: "mod-summary-stats" },
      h("div", {}, h("strong", {}, n.total), ` ${noun} added`),
      h("div", {}, h("strong", {}, n.dependencies), " added automatically as dependencies"),
      h("div", {}, h("strong", {}, n.early), " are Beta or Alpha releases"),
      n.removed ? h("div", { class: "warn-text" }, h("strong", {}, n.removed), " manually removed") : null),
    extra,
    manageButton(manage, open, { alert, id }));
}
// One mod list: where each mod goes. The app sets it (the mod sites' word, the mod's own file, or a
// guess for some CurseForge mods), and one click changes it (sides.py).
const SIDES = [["both", "Both", "Server & friends"], ["server", "Server", "Server only"], ["players", "Players", "Friends only"]];
const sideName = (side) => (SIDES.find(([s]) => s === side) || SIDES[0])[1];
function sideTag(side, { guessed = false, options = null, onPick = null, name = "" } = {}) {
  const inner = [h("span", { class: "side-dot", "aria-hidden": "true" }), h("span", {}, sideName(side)),
    guessed ? h("span", { class: "side-q", "aria-hidden": "true" }, "?") : null];
  const tip = guessed ? infoTip("Guessed; change it if needed.") : null;
  if (!onPick) return h("span", { class: `side-tag side-${side}`, title: guessed ? t("Guessed; change it if needed.") : null }, inner);
  const btn = h("button", { type: "button", class: `side-tag side-${side}`, "aria-haspopup": "menu", "aria-expanded": "false",
    "aria-label": `${name ? name + ": " : ""}${t(sideName(side))}${guessed ? " ?" : ""}`,
    onclick: () => openSideMenu(btn, side, options || SIDES.map(([s]) => s), onPick) },
    inner, h("span", { class: "side-caret", "aria-hidden": "true" }, "▾"));
  return tip ? h("span", { class: "side-wrap" }, btn, tip) : btn;
}
function openSideMenu(anchor, current, options, onPick) {
  const old = $("#side-menu");
  if (old) old.remove();
  const close = (focus = true) => {
    menu.remove();
    anchor.setAttribute("aria-expanded", "false");
    document.removeEventListener("pointerdown", outside, true);
    if (focus && anchor.isConnected) anchor.focus();
  };
  const outside = (e) => { if (!menu.contains(e.target) && e.target !== anchor && !anchor.contains(e.target)) close(false); };
  const items = SIDES.filter(([s]) => options.includes(s)).map(([s, label, desc]) => h("button", {
    type: "button", role: "menuitemradio", class: `side-item side-${s}`, "aria-checked": String(s === current),
    onclick: async () => { close(); if (s !== current) await onPick(s); },
  }, h("span", { class: "side-dot", "aria-hidden": "true" }), h("span", { class: "grow" }, h("strong", {}, label), h("span", { class: "small muted" }, desc)),
  s === current ? h("span", { class: "side-check", "aria-hidden": "true" }, "✓") : null));
  const menu = h("div", { id: "side-menu", class: "side-menu", role: "menu", "aria-label": "Where it goes",
    onkeydown: (e) => {
      const list = [...menu.querySelectorAll(".side-item")];
      const i = list.indexOf(document.activeElement);
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
      else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        list[(i + (e.key === "ArrowDown" ? 1 : list.length - 1)) % list.length].focus();
      } else if (e.key === "Tab") close(false);
    } }, items);
  document.body.append(menu);
  const r = anchor.getBoundingClientRect();
  const below = r.bottom + 6 + menu.offsetHeight < window.innerHeight;
  menu.style.top = `${Math.max(8, below ? r.bottom + 6 : r.top - 6 - menu.offsetHeight)}px`;  // (CSSOM, allowed by the CSP)
  menu.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - menu.offsetWidth - 8))}px`;
  anchor.setAttribute("aria-expanded", "true");
  document.addEventListener("pointerdown", outside, true);
  (menu.querySelector('[aria-checked="true"]') || items[0]).focus();
}
// The mods on each side, for the summaries ("12 mods · 7 Both · 3 Server · 2 Players").
function sideCounts(items) {
  const n = { both: 0, server: 0, players: 0 };
  for (const m of items || []) if (m.side && !m.removed && !m.excludedFromCount && n[m.side.value] !== undefined) n[m.side.value]++;
  return n;
}
let modManagerOpen = null;
let manualShown = "";  // the manual downloads the panel last slid open for (by itself, once)
// `instant`: closed by the page (another one opening, a button leading elsewhere), not by you, so
// its `onClose` (what to point out next) isn't run.
function closeModManager(instant = false) {
  if (!modManagerOpen) return;
  const { backdrop, focus, onClose } = modManagerOpen;
  modManagerOpen = null;
  $("#main").inert = false;
  if (!instant && focus && focus.isConnected) focus.focus({ preventScroll: true });
  if (!instant && onClose) onClose();
  if (instant || lessMotion()) { backdrop.remove(); return; }
  backdrop.classList.add("leaving");
  setTimeout(() => backdrop.remove(), 220);
}
function refreshModManager(owner) {
  if (modManagerOpen && (!owner || modManagerOpen.owner === owner)) modManagerOpen.render();
}
function openModManager({ title, description = "", owner = "", getItems, getHeader = null, onChange = null, onClose = null, footer = null, empty = "No mods selected.", showCounts = true, focusProblem = true }) {
  closeModManager(true);
  const body = h("div", { class: "mod-manager-body" });
  const focus = document.activeElement;
  const render = () => {
    const all = getItems ? getItems() : [];
    const counts = modSummaryCounts(all);
    // One mod list: a filter by side (All, Server, Players, Both) when the mods have one.
    const sided = all.some((m) => m.side);
    const sides = sideCounts(all);
    const filter = sided && modManagerOpen && modManagerOpen.filter || "all";
    const items = filter === "all" ? all : all.filter((m) => m.side && m.side.value === filter);
    const setFilter = (f) => { if (modManagerOpen) modManagerOpen.filter = f; render(); };
    const filterRow = sided ? h("div", { class: "side-filter", role: "group", "aria-label": "Show" },
      [["all", "All", counts.total], ["server", "Server", sides.server], ["players", "Players", sides.players], ["both", "Both", sides.both]].map(([f, label, n]) =>
        h("button", { type: "button", class: "side-pill" + (f === "all" ? "" : ` side-${f}`), "aria-pressed": String(filter === f), onclick: () => setFilter(f) },
          f === "all" ? null : h("span", { class: "side-dot", "aria-hidden": "true" }), h("span", {}, label), h("span", { class: "side-n" }, String(n))))) : null;
    const rows = items.length ? items.map((m) => {
      const source = m.source ? m.source[0].toUpperCase() + m.source.slice(1) : "";
      const meta = [
        m.version && !(m.versions && !m.removed) ? `Version ${m.version}` : null,  // (else its button says it)
        source || null,
      ].filter(Boolean);
      const tags = [
        m.removed ? h("span", { class: "tag warn" }, "manually removed") : null,
        m.dependency ? h("span", { class: "tag" }, m.neededBy ? `dependency · needed by ${m.neededBy}` : "dependency") : null,
        !m.dependency && m.origin && !(m.side && m.origin === "selected by you") ? h("span", { class: "tag" }, m.origin) : null,
        m.channel === "beta" || m.channel === "alpha" ? h("span", { class: "tag warn" }, m.channel) : null,
        ...(m.tags || []).map((x) => h("span", { class: "tag" }, x)),
      ];
      const action = m.removed ? m.restore : m.remove;
      const actionLabel = m.removed ? "Restore" : (m.removeLabel || "Remove");
      const picking = modManagerOpen && modManagerOpen.picking === m.key;
      const pick = (open) => { if (modManagerOpen) modManagerOpen.picking = open ? m.key : null; render(); };
      // A version picked in Change version, or a fix the check offered ("Use Iris 1.10.9").
      const applied = async (versionId, label) => {
        const done = await m.versions.apply(versionId, label);
        if (done === false) return;
        if (modManagerOpen) modManagerOpen.picking = null;
        if (onChange) onChange();
        render();
      };
      const problems = m.problems || [];
      const fixes = m.versions ? problems.flatMap((x) => x.fixes || []).filter((f) => f.key === m.versions.key) : [];
      return h("div", { class: "mod-manager-row" + (m.removed ? " removed" : "") + (problems.length ? " has-problem" : ""), "data-key": m.key },
        h("div", { class: "grow" },
          h("div", { class: "mod-manager-name" }, h("strong", {}, m.name || m.key || "Mod"), tags,
            m.held ? h("span", { class: "tag warn", title: t("Updates leave it at this version until you pick Newest again (Change version).") }, `held at ${m.held}`) : null,
            meta.length ? h("span", { class: "muted small" }, meta.join(" · ")) : null),
          m.warning ? h("div", { class: "small bad-text mt-s" }, m.warning) : null,
          problems.map((x) => h("div", { class: "small bad-text mt-s", role: "status" }, "⛔ ", x.text)),
          fixes.length ? h("div", { class: "row wrap mt-s" }, fixes.map((f) =>
            h("button", { type: "button", class: "btn small primary", onclick: () => applied(f.version_id, f.version) }, f.text))) : null,
          m.detail ? h("div", { class: "muted small mt-s" }, m.detail) : null,
          m.content ? (typeof m.content === "function" ? m.content() : m.content) : null,
          // Moved to Players by itself (it stopped the server): said once, until Got it.
          m.moved ? h("div", { class: "side-note mt-s", role: "status" }, ccText("⚠ Moved to Players", "info", { inline: true }), infoTip(m.moved.why),
            h("button", { type: "button", class: "btn small", onclick: async () => { await m.moved.dismiss(); render(); } }, "Got it")) : null,
          picking ? versionPanel(m, () => pick(false), applied) : null),
        m.controls ? (typeof m.controls === "function" ? m.controls() : m.controls) : null,
        m.side ? sideTag(m.side.value, { guessed: m.side.guessed, options: m.side.options, name: m.name || m.key,
          onPick: m.side.set ? async (side) => { const done = await m.side.set(side); if (done === false) return; if (onChange) onChange(); render(); } : null }) : null,
        // Its version: the button to change it (Change version).
        m.versions && !m.removed ? h("button", { type: "button", class: "btn small" + (m.version ? " ghost mod-version" : ""), "aria-expanded": String(!!picking),
          "aria-label": m.version ? `${t("Change version")} ${m.version}` : null, title: m.version ? t("Change version") : null,
          onclick: () => pick(!picking) }, m.version || "Change version") : null,
        action ? h("button", { type: "button", class: "btn small" + (m.removed ? "" : " danger"), onclick: async () => {
          const changed = await action();
          if (changed === false) return;
          if (!m.removed && m.undoNote && m.restore) undoToast(`Removed ${m.name}. ${m.undoNote}`, async () => {
            await m.restore();
            if (onChange) onChange();
            render();
          });
          if (onChange) onChange();
          render();
        } }, actionLabel) : null);
    }) : [h("p", { class: "empty" }, empty)];
    fill(body,
      getHeader ? getHeader(counts) : null,
      filterRow,
      !showCounts ? null : h("div", { class: "mod-manager-counts muted small" },
        `${counts.total} total · ${counts.dependencies} dependencies · ${counts.early} Beta/Alpha` +
        (counts.removed ? ` · ${counts.removed} manually removed` : "")),
      h("div", { class: "mod-manager-list" }, rows));
  };
  const close = () => closeModManager();
  const panel = h("section", { class: "mod-manager-drawer", role: "dialog", "aria-modal": "true", "aria-labelledby": "mod-manager-title" },
    h("div", { class: "mod-manager-head" },
      h("div", { class: "grow" }, h("h2", { id: "mod-manager-title" }, title),
        description ? h("p", { class: "muted small" }, description) : null)),
    body, footer ? h("div", { class: "mod-manager-foot" }, footer) : null);
  const rail = backRail(close);
  const backdrop = h("div", { class: "mod-manager-backdrop", onclick: (e) => { if (e.target === backdrop) close(); } }, rail, panel);
  $("#main").inert = true;
  $("#stage").append(backdrop);
  modManagerOpen = { owner, backdrop, focus, render, onClose, picking: null, filter: "all" };
  render();
  rail.focus({ preventScroll: true });
  // A mod that won't start with the others: the list opens on it.
  const first = focusProblem ? body.querySelector(".mod-manager-row.has-problem") : null;
  if (first) requestAnimationFrame(() => first.scrollIntoView({ block: "center", behavior: lessMotion() ? "auto" : "smooth" }));
}

// Change version: every build of the mod, newest first. Release builds are always listed; beta and
// alpha ones when asked for. A build that isn't made for this Minecraft version is marked (it may
// not start: the check says so). `m.versions`: { key (the mod's own: "modrinth:<id>"), held (its
// held build's id, or null), load() -> its builds (list_builds in web.py), apply(id or null for the
// newest, its version number) }.
const versionLists = new Map();  // mod key -> its builds, while the page is open
function versionPanel(m, close, applied) {
  const box = h("div", { class: "version-picker mt-s", role: "group", "aria-label": `Versions of ${m.name}` },
    h("div", { class: "row small" }, h("span", { class: "spinner" }), t("Loading versions…")));
  const shown = { beta: false, alpha: false };
  const CHANNEL = { release: "Release", beta: "Beta", alpha: "Alpha" };
  const day = (d) => d ? new Date(d).toLocaleDateString() : "";
  const draw = (data) => {
    const held = data.versions.find((v) => v.id === data.held);
    if (held && held.channel !== "release") shown[held.channel] = true;  // (what it's held at is always listed)
    const builds = data.versions.filter((v) => v.channel === "release" || shown[v.channel]);
    const select = h("select", { "aria-label": `Version of ${m.name}` },
      h("option", { value: "" }, t("Newest (updates by itself)")),
      builds.map((v) => h("option", { value: v.id },
        `${v.number} · ${CHANNEL[v.channel] || v.channel} · ${day(v.date)}` +
        (v.here ? "" : ` · ⚠ made for Minecraft ${v.minecraft.slice(-3).join(", ") || "?"}`) +
        (v.id === data.installed ? ` (${t("installed")})` : ""))));
    select.value = data.held && builds.some((v) => v.id === data.held) ? data.held : "";
    const note = h("div", { class: "small", role: "status" });
    const explain = () => {
      const v = data.versions.find((x) => x.id === select.value);
      note.className = "small" + (v && !v.here ? " bad-text" : " muted");
      note.textContent = !v ? t("Follows the newest build for this Minecraft version, as updates come.")
        : v.here ? `${m.name} ${v.number} is made for Minecraft ${data.minecraft}. Updates leave it at this version.`
          : `${m.name} ${v.number} is made for Minecraft ${v.minecraft.join(", ")}, not ${data.minecraft}: it may not start. The check says so before anything is installed.`;
    };
    select.addEventListener("change", explain);
    explain();
    const chip = (kind, label) => h("button", { type: "button", class: "btn small chip" + (kind === "release" || shown[kind] ? " on" : ""),
      "aria-pressed": String(kind === "release" || shown[kind]), disabled: kind === "release",
      title: kind === "release" ? "Release builds are always listed" : null,
      onclick: () => { shown[kind] = !shown[kind]; draw(data); } }, label);
    fill(box,
      h("div", { class: "row wrap version-kinds" }, chip("release", "Show release builds"), chip("beta", "Show beta builds"), chip("alpha", "Show alpha builds")),
      builds.length ? select : h("p", { class: "muted small" }, t("No builds of this kind for this server type.")),
      builds.length ? note : null,
      h("div", { class: "row" },
        h("button", { type: "button", class: "btn small primary", onclick: async () => {
          const v = data.versions.find((x) => x.id === select.value);
          await applied(v ? v.id : null, v ? v.number : null);
        } }, "Use this version"),
        h("button", { type: "button", class: "btn small ghost", onclick: close }, "Cancel")));
  };
  const key = m.versions.cacheKey || m.versions.key || m.key;
  (versionLists.has(key) ? Promise.resolve(versionLists.get(key)) : m.versions.load()).then((data) => {
    versionLists.set(key, data);
    draw({ ...data, held: m.versions.held !== undefined ? m.versions.held : data.held });
  }).catch((e) => fill(box, h("div", { class: "small bad-text" }, e.message)));
  return box;
}

// Will the mods start: the mod loader's own check, done on the files (filecheck.py). It runs in the
// background; `onProgress` hears which file it's on. Only the newest run for each `slot` counts.
const fileChecks = new Map();  // slot -> the newest run's number
async function runFileCheck(slot, url, body, onProgress = null) {
  const mine = (fileChecks.get(slot) || 0) + 1;
  fileChecks.set(slot, mine);
  const started = await api(url, { method: "POST", body });
  if (!started.id) return started;  // (a single server answers at once)
  for (;;) {
    await new Promise((r) => setTimeout(r, 900));
    if (fileChecks.get(slot) !== mine) return null;  // (a newer check took over)
    const j = await api(`/api/hub/mods/check?id=${started.id}`);
    if (j.state === "running") { if (onProgress) onProgress(j); continue; }
    if (fileChecks.get(slot) !== mine) return null;
    if (j.state === "failed") throw new Error(j.error || "the check failed");
    return j.result;
  }
}
// What a check found about one mod (it complains, or it's the one needed), on `side` (or both).
const problemsFor = (result, key, side = null) => ((result && result.problems) || [])
  .filter((p) => (!side || p.side === side) && key && (p.key === key || p.needs_key === key));
// The notice over a mod list while it's checked, and what it found. `check`: { running, progress,
// result, error }.
function fileCheckNotice(check, side, what) {
  if (!check) return null;
  if (check.running) return h("div", { class: "notice mb small row", role: "status" }, h("span", { class: "spinner" }),
    check.progress ? `Checking that the mods start together… (${check.progress})` : t("Checking that the mods start together…"));
  if (check.error) return h("div", { class: "notice warn mb small" }, `Couldn't check that the mods start together: ${check.error}`);
  const found = ((check.result && check.result.problems) || []).filter((p) => !side || p.side === side);
  return found.length ? h("div", { class: "notice bad mb", role: "alert" },
    h("strong", {}, what),
    h("ul", { class: "small" }, found.map((p) => h("li", {}, p.text))),
    h("div", { class: "small" }, "Use a version that's offered, pick one with Change version, or remove the mod.")) : null;
}
// Whether a finished check found problems on `side` (or either).
const fileCheckBad = (check, side = null) => !!(check && !check.running && check.result &&
  (check.result.problems || []).some((p) => !side || p.side === side));

// ------------------------------------------------------------------ folder browser
// A folder on the computer Craft Conductor runs on. A page can't give the server a real path, so
// the server lists the folders in each folder (never the files in them, never links: folders.py),
// and a box takes a typed path. The owner's only. `actions`: the buttons at the bottom, each
// { label, primary, pick(path) }; the browser closes when `pick` is done, unless it gives false.
function openFolderBrowser({ title, intro = "", start = "", actions, newFolder = false }) {
  const old = document.getElementById("folder-browser");
  if (old) old.remove();
  const box = h("input", { type: "text", class: "grow", spellcheck: "false", "aria-label": "Folder",
    placeholder: "Type a folder's full path, or open one below" });
  const list = delegate(h("div", { class: "folder-list" }), { open: (b) => show(b.dataset.path) });
  const note = h("div", { class: "small bad-text", role: "alert" });
  let shown = null;  // the folder listed (its real path); null on "This computer"
  const buttons = actions.map((a) => h("button", { type: "button", class: "btn" + (a.primary ? " primary" : ""), disabled: true,
    onclick: () => choose(a) }, a.label));
  // New folder… (choosing where files are kept): made in the folder listed, then opened.
  const make = newFolder ? h("button", { type: "button", class: "btn", disabled: true, onclick: async () => {
    const name = await askText("Name of the new folder", { ok: "Make it", maxLength: 100 });
    if (!name || !shown) return;
    try {
      list.replaceChildren();
      const mine = ++asked;
      const r = await api("/api/hub/folders/new", { method: "POST", body: { parent: shown, name } });
      if (mine === asked) showListing(r);
    }
    catch (e) { if (!(e instanceof Unauthorized)) note.textContent = e.message; show(shown); }
  } }, "New folder…") : null;
  // (`nearest`: opening on a folder that isn't made yet shows the nearest one there, #145)
  // (only the last folder asked for is shown: the first listing, still on its way, mustn't replace one opened since)
  let asked = 0;
  const show = async (path, nearest = false) => {
    note.textContent = "";
    const mine = ++asked;
    const typed = box.value;
    let r;
    try {
      r = await api(path ? `/api/hub/folders?path=${encodeURIComponent(path)}${nearest ? "&nearest=1" : ""}` : "/api/hub/folders");
    } catch (e) {
      if (mine === asked && !(e instanceof Unauthorized)) note.textContent = e.message;
      return false;
    }
    if (mine !== asked) return false;
    showListing(r, box.value !== typed);  // (a path typed meanwhile stays in the box, to be opened)
    return true;
  };
  // Browse…: the computer's own folder picker (File Explorer's on Windows), opened on the screen of the computer
  // Craft Conductor runs on: offered only in a browser there (#229). What comes back is opened like a typed path.
  const browse = h("button", { type: "button", class: "btn hidden", onclick: async () => {
    note.textContent = "";
    browse.disabled = true;
    try {
      const r = await api("/api/hub/folders/pick", { method: "POST", body: { start: shown || box.value.trim(), title } });
      if (r.path) await show(r.path);
    } catch (e) { if (!(e instanceof Unauthorized)) note.textContent = e.message; }
    finally { browse.disabled = false; }
  } }, "Browse…");
  const showListing = (r, keepTyped = false) => {
    browse.classList.toggle("hidden", !(r.picker && hubInfo && hubInfo.local));
    shown = r.path;
    if (!keepTyped) box.value = r.path || "";
    buttons.forEach((b) => { b.disabled = !r.path; });
    if (make) make.disabled = !r.path;
    fill(list,
      r.path ? h("button", { type: "button", class: "folder-row", "data-act": "open", "data-path": r.parent || "" }, r.parent ? "⬆ Up" : "⬆ This computer") : null,
      r.folders.map((f) => h("button", { type: "button", class: "folder-row", "data-act": "open", "data-path": f.path },
        h("span", { "aria-hidden": "true" }, "📁 "), f.name)),
      r.folders.length ? null : h("p", { class: "muted small" }, r.path ? "There are no folders in here." : "No folders to show."),
      r.more ? h("p", { class: "muted small" }, "Only the first 1,000 folders are shown: type the path of the one you want.") : null);
  };
  const onKey = (e) => {  // (a question on top, like New folder…'s name, answers Escape itself)
    if (!backdrop.isConnected) { document.removeEventListener("keydown", onKey, true); return; }
    if (e.key === "Escape" && !document.querySelector(".toast-dialog")) { e.preventDefault(); e.stopPropagation(); close(); }
  };
  const close = () => { document.removeEventListener("keydown", onKey, true); backdrop.remove(); };
  const choose = async (a) => {
    const typed = box.value.trim();
    if (typed && typed !== shown && !(await show(typed))) return;  // (a path typed but not opened yet)
    if (shown && (await a.pick(shown)) !== false) close();
  };
  box.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); show(box.value.trim()); } });
  const backdrop = h("div", { class: "modal-backdrop", id: "folder-browser", role: "dialog", "aria-modal": "true", "aria-labelledby": "folder-browser-title" },
    h("div", { class: "modal folder-browser" },
      h("h2", { id: "folder-browser-title" }, title),
      intro ? h("p", { class: "small" }, intro) : null,
      h("div", { class: "row" }, box, h("button", { type: "button", class: "btn", onclick: () => show(box.value.trim()) }, "Open"), browse, make),
      note, list,
      h("p", { class: "muted small" }, "These are the folders on the computer Craft Conductor runs on."),
      h("div", { class: "row mt" }, buttons, h("button", { type: "button", class: "btn ghost", onclick: close }, "Cancel"))));
  document.addEventListener("keydown", onKey, true);
  document.body.append(backdrop);
  show(start, true).then(() => box.focus());
}

// ------------------------------------------------------------------ where files are kept
// Servers, backups and exports each have a folder (locations.py): chosen once after the first
// sign-in (offerLocations), and changed in Craft Conductor settings → Folders, which moves what's there.
const PLACES = [
  ["servers", "Servers", "Worlds, mods and settings: one folder per server."],
  ["backups", "Backups", "One folder per server, with its backups."],
  ["exports", "Exports", "Servers packed to move to another computer."],
];
const placeName = (kind) => (PLACES.find((p) => p[0] === kind) || [kind, kind])[1];
// Where a place is, shown in a row: `places` as GET /api/hub/locations says them.
const placeText = (places, kind) => kind === "backups" && !places.backups ? t("In each server's own folder") : places[kind];
// Change… for one place: the folder browser, where a new folder can be made too.
function choosePlace(kind, places, pick) {
  const parent = (p) => p && p.replace(/[\\/][^\\/]+[\\/]?$/, "");
  openFolderBrowser({ title: `Where should Craft Conductor keep ${t(placeName(kind)).toLowerCase()}?`, newFolder: true,
    start: (kind === "backups" && !places.backups ? parent(places.servers) : places[kind]) || "",
    intro: "Open the folder, or make a new one with New folder…, then press Use this folder. It must be new or empty if there's something to move into it.",
    actions: [{ label: "Use this folder", primary: true, pick }] });
}
// Choosing places (`wanted`: kind -> folder, "" for backups in each server's folder): what it would
// do is asked first, then it's saved and what's there moved, with `onMove(status)` as it goes.
async function changePlaces(wanted, onMove) {
  let plan;
  try { plan = await api("/api/hub/locations", { method: "POST", body: wanted }); } catch (e) {
    if (!(e instanceof Unauthorized)) toast(e.message, true, 12000);
    return null;
  }
  if (plan.busy.length) { toast(`Stop these first: ${plan.busy.join("; ")}. Then try again.`, true, 12000); return null; }
  const moves = plan.changes.filter((x) => x.count);
  if (moves.length || plan.warnings.length) {
    const lines = moves.map((x) => `${t(placeName(x.kind))}: ${x.count} ${x.count === 1 ? t("folder") : t("folders")} (${fmtBytes(x.size)}), ` +
      `from ${x.from || t("each server's own folder")} to ${x.to || t("each server's own folder")}.`);
    if (!(await ask([moves.length ? t("Move what's there now?") : t("Use this folder?"), ...lines, ...plan.warnings, ...plan.keeps,
      ...(moves.length ? [t("Each file is copied and checked before the old one is deleted. The servers concerned can't start until it's done.")] : [])].join("\n\n"),
      { ok: moves.length ? "Move" : "Use it anyway" }))) return null;
  }
  let r;
  try { r = await api("/api/hub/locations", { method: "POST", body: { ...wanted, go: true } }); } catch (e) {
    if (!(e instanceof Unauthorized)) toast(e.message, true, 12000);
    return null;
  }
  let move = r.move;
  while (move && move.running) {
    if (onMove) onMove(move);
    await new Promise((done) => setTimeout(done, 1000));
    const now = await api("/api/hub/locations").catch(() => null);
    move = now ? now.move : move;
    if (now) r.locations = now;
  }
  if (move && move.ok === false) { toast(`The files weren't moved: ${move.message} Everything is where it was.`, true, 15000); return null; }
  toast(move && move.left && move.left.length ? t("Moved. Some old files were in use: they're still in their old place.") : t("Saved."));
  return r.locations;
}
const moveLine = (move) => h("div", { class: "notice mt-s", role: "status" }, h("span", { class: "spinner" }), " ",
  `Moving the ${t(placeName(move.kind)).toLowerCase()}… ${Math.round((move.progress || 0) * 100)}%`);
// The three places, each with Change… (`onPick(kind, path)`), and for backups, back to each server's folder.
function placeRows(places, onPick, { fixed = false } = {}) {
  return h("div", { class: "place-rows" }, PLACES.map(([kind, label, what]) => h("div", { class: "place-row" },
    h("div", { class: "grow" }, h("strong", {}, label), h("div", {}, h("code", {}, placeText(places, kind))), h("div", { class: "muted small" }, what)),
    fixed ? null : h("div", { class: "row" },
      kind === "backups" && places.backups ? h("button", { type: "button", class: "btn ghost small", onclick: () => onPick(kind, "") }, "Keep them in each server's folder") : null,
      h("button", { type: "button", class: "btn small", onclick: () => choosePlace(kind, places, (path) => onPick(kind, path)) }, "Change…")))));
}
// The first time (after choosing your password): where files go. An install that already has
// servers shows where they are; changing one moves them, asked first.
let locationsOffered = false;
async function offerLocations(hb) {
  const l = hb.locations;
  if (!l || l.chosen || !l.choosable || hb.single || !isOwner() || locationsOffered || $("#locations")) return;
  if ($("#security") || $("#notice") || (hb.auth && hb.auth.default && !promptDismissed())) return;  // (the password first)
  locationsOffered = true;
  const r = await api("/api/hub/locations").catch(() => null);
  if (!r) { locationsOffered = false; return; }
  const draft = { servers: r.servers, backups: r.backups || "", exports: r.exports };
  const box = h("div", { class: "modal" });
  const render = (moving = null, error = "") => fill(box,
    h("h2", { id: "locations-title" }, "Where should Craft Conductor keep your files?"),
    h("p", {}, "Servers, their backups and exports can each go in a folder of your choice. These are where Craft Conductor keeps them unless you change them."),
    placeRows({ ...draft, backups: draft.backups || null }, (kind, path) => { draft[kind] = path; render(); }, { fixed: !!moving }),
    h("p", { class: "muted small" }, "You can change these later in Craft Conductor settings → Folders: Craft Conductor moves what's there for you."),
    error ? h("p", { class: "error" }, error) : null,
    moving ? moveLine(moving) : h("div", { class: "row mt" }, h("button", { type: "button", class: "btn primary", onclick: save }, "Use these folders")));
  const save = async () => {
    const done = await changePlaces(draft, (m) => render(m));
    if (!done) { render(); return; }
    $("#locations").remove();
    refreshStatus();
  };
  render();
  document.body.append(h("div", { class: "modal-backdrop", id: "locations", role: "dialog", "aria-modal": "true", "aria-labelledby": "locations-title" }, box));
  const first = box.querySelector("button.primary");
  if (first) first.focus();
}
// Craft Conductor settings → Folders: where files are kept, each with Change… (it moves what's there).
function locationsCard() {
  const box = h("div", { class: "mb" });
  let places = null, moving = null;
  const render = () => fill(box, places ? card("Where files are kept",
    places.why_not ? h("p", { class: "small" }, places.why_not)
      : h("p", { class: "muted small" }, "Moving a folder copies and verifies files first. Stop affected servers before changing."),
    placeRows(places, async (kind, path) => {
      const done = await changePlaces({ [kind]: path }, (m) => { moving = m; render(); });
      moving = null;
      if (done) places = done;
      render();
    }, { fixed: !!places.why_not || !!moving }),
    moving ? moveLine(moving) : null,
    hubInfo && hubInfo.local && !places.single ? h("div", { class: "row mt-s" },
      ["servers", "exports", ...(places.backups ? ["backups"] : [])].map((what) => h("button", { type: "button", class: "btn ghost small",
        onclick: () => api("/api/hub/open", { method: "POST", body: { what } }).catch((e) => { if (!(e instanceof Unauthorized)) toast(e.message, true); }) },
      ccLabel("📂", "folder", `${t(placeName(what))} folder`)))) : null) : null);
  api("/api/hub/locations").then((r) => {
    places = r;
    render();
    // A move cut off last time and put back: said once in this browser, not at every visit (#141). (A move
    // that failed from this page was said when it failed.)
    if (r.move && r.move.recovered && r.move.message && !moveSaid(r.move)) toast(r.move.message, true, 15000);
  }).catch(() => {});
  return box;
}
const MOVE_SAID_KEY = "craft-conductor-move-said";
function moveSaid(move) {
  try {
    if (localStorage.getItem(MOVE_SAID_KEY) === String(move.started)) return true;
    localStorage.setItem(MOVE_SAID_KEY, String(move.started));
  } catch (_) { /* private mode: said at each visit */ }
  return false;
}
// Craft Conductor settings → Folders → Cloud backups (cloud.py): one cloud for every server's backups,
// connected here once; each server turns it on in its Backup settings. Signing in works from any device:
// the link is the service's own page, and on another device the address the browser ends on is pasted back.
// A thin bar filled to pct (set through CSSOM: the CSP blocks style attributes).
function pctBar(pct, cls = "bar") {
  const fillEl = h("div", { class: "bar-fill" });
  fillEl.style.width = `${Math.max(0, Math.min(100, Math.round(pct)))}%`;
  return h("div", { class: cls, "aria-hidden": "true" }, fillEl);
}
const CLOUD_ICONS = { drive: "drive", dropbox: "dropbox", onedrive: "onedrive", s3: "bucket" };
function cloudCard() {
  const box = h("div", { class: "mb" });
  let info = null, pick = "drive", s3Form = false, then = null, error = "", timer = null, shown = false, pastedText = "";
  const s3 = { provider: "Cloudflare", endpoint: "", region: "", bucket: "", key_id: "" };
  const busy = () => info && ((info.download && info.download.state === "downloading") || (info.signin && info.signin.state === "waiting"));
  const show = (r) => {
    info = r;
    if (info.download && info.download.state === "error") { error = `rclone wasn't downloaded: ${info.download.error}`; then = null; }
    if (then && info.installed) { const next = then; then = null; next(); }
    if (info.signin && info.signin.state === "failed" && !info.connected) error = info.signin.error || "The sign-in didn't work.";
    if (info.connected) s3Form = false;
    render();
    clearTimeout(timer);
    if (box.isConnected) shown = true;
    // (asked again every 2 seconds only while it's downloading rclone or waiting for a sign-in, and the page is open)
    if (busy() && (box.isConnected || !shown)) timer = setTimeout(load, 2000);
  };
  const failed = (e) => { if (!(e instanceof Unauthorized)) { error = e.message; render(); } };
  const load = () => api("/api/hub/cloud").then(show).catch(failed);
  const post = (path, body = {}) => { error = ""; return api(path, { method: "POST", body }).then(show).catch(failed); };
  // rclone is downloaded (checked) the first time a cloud is connected; then what was asked goes on.
  const withTool = (next) => {
    error = "";
    if (info.installed) return next();
    then = next;
    return post("/api/hub/cloud/download");
  };
  const signIn = (service) => withTool(() => post("/api/hub/cloud/signin", { service }));
  const title = (extra) => h("div", { class: "row cloud-head" }, h("h3", { class: "grow" }, "Cloud backups",
    infoTip("A copy of your backups in the cloud, safe if this computer breaks or is stolen. Connect here, then turn it on in each server's Backup settings.")), extra);
  const helper = () => {
    const d = info.download || {};
    if (d.state === "downloading") {
      const pct = d.size ? Math.round(100 * d.got / d.size) : 0;
      return h("div", { class: "cloud-helper", role: "status" }, ccSvg("download", "cc-inline-icon"),
        h("div", { class: "grow" }, h("div", {}, t("Downloading rclone… {pct}%").replace("{pct}", pct)), pctBar(pct, "bar mt-s")));
    }
    return info.installed ? null : h("div", { class: "cloud-helper" }, ccSvg("download", "cc-inline-icon"),
      h("span", {}, "First use downloads a small free helper program (rclone, about 30 MB)."));
  };
  const errorLine = () => error ? h("p", { class: "small bad-text", role: "alert" }, error) : null;
  const svcIcon = (service) => ccSvg(CLOUD_ICONS[service] || "cloud", "cc-inline-icon");
  const notConnected = () => [
    title(null),
    h("p", { class: "muted small" }, "Connect once, then turn on per server in Backup settings."),
    h("div", { class: "cloud-services", role: "group", "aria-label": t("Cloud") }, Object.entries(info.services).map(([key, label]) =>
      h("button", { type: "button", class: "cloud-service", "aria-pressed": String(pick === key),
        onclick: () => { pick = key; error = ""; render(); } }, svcIcon(key), label))),
    helper(), errorLine(),
    h("div", { class: "row mt-s" }, h("button", { type: "button", class: "btn primary", disabled: !info.available || busy(),
      onclick: () => { if (pick === "s3") { s3Form = true; error = ""; render(); } else signIn(pick); } }, "Connect")),
    info.available ? null : h("p", { class: "small bad-text" }, "Cloud backups aren't available on this computer's system."),
    h("p", { class: "muted small" }, "iCloud Drive: use its synced folder in each server's Backup settings instead."),
  ];
  const signingIn = () => {
    const sg = info.signin;
    const pasted = h("input", { type: "url", class: "mono", placeholder: "http://127.0.0.1:53682/?code=…", "aria-label": t("The address the browser ended on"),
      autocomplete: "off", spellcheck: "false", value: pastedText, "data-fkey": "cloud-pasted" });
    pasted.addEventListener("input", () => { pastedText = pasted.value; });
    const finish = () => post("/api/hub/cloud/signin/finish", { url: pasted.value.trim() });
    pasted.addEventListener("keydown", (e) => { if (e.key === "Enter") finish(); });
    const name = info.services[sg.service] || sg.service;
    return [
      title(h("span", { class: "cloud-chip" }, svcIcon(sg.service), name)),
      h("ol", { class: "cloud-steps" },
        h("li", {}, h("span", { class: "cloud-step" }, "1"), h("div", { class: "grow row" },
          sg.link ? h("a", { class: "btn primary", href: sg.link, target: "_blank", rel: "noopener noreferrer" }, t("Sign in to {service}").replace("{service}", name), ccSvg("ext", "cc-inline-icon cloud-ext"))
            : h("button", { type: "button", class: "btn primary", disabled: true }, "Getting the link…"),
          h("span", { class: "muted small" }, "Opens in a new tab"))),
        h("li", {}, h("span", { class: "cloud-step" }, "2"), h("div", { class: "grow" },
          h("p", { class: "small" }, "On this computer it finishes by itself. Elsewhere, the browser ends on a page that won't load: copy its address and paste it here."),
          h("div", { class: "row cloud-paste" }, pasted, h("button", { type: "button", class: "btn", onclick: finish }, "Finish"))))),
      sg.error ? h("p", { class: "small bad-text", role: "alert" }, sg.error) : errorLine(),
      h("div", { class: "row cloud-wait", role: "status" }, h("span", { class: "spinner" }), h("span", { class: "grow muted" }, "Waiting for sign-in…"),
        h("button", { type: "button", class: "btn ghost small", onclick: () => post("/api/hub/cloud/signin/cancel") }, "Cancel")),
    ];
  };
  const s3Fields = () => {
    const provider = h("select", { "aria-label": t("Storage type") }, Object.entries(info.providers).map(([key, label]) =>
      h("option", { value: key, selected: key === s3.provider }, label)));
    const field = (key, attrs = {}) => { const el = h("input", { value: s3[key], autocomplete: "off", spellcheck: "false", "data-fkey": `cloud-${key}`, ...attrs });
      el.addEventListener("input", () => { s3[key] = el.value; }); return el; };
    provider.addEventListener("change", () => { s3.provider = provider.value; });
    const secret = h("input", { type: "password", autocomplete: "new-password", "aria-label": t("Secret key") });
    const endpoint = field("endpoint", { type: "url", class: "mono", placeholder: "https://…" });
    const connect = () => withTool(() => post("/api/hub/cloud/s3", { ...s3, provider: provider.value, secret: secret.value }));
    return [
      title(h("button", { type: "button", class: "link-btn small", onclick: () => { s3Form = false; error = ""; render(); } }, "Change service")),
      h("div", { class: "grid cloud-s3" },
        h("label", {}, "Storage type", provider),
        h("label", {}, "Region (optional)", field("region", { placeholder: "auto" })),
        h("label", { class: "cloud-wide" }, "Endpoint", endpoint),
        h("label", { class: "cloud-wide" }, "Bucket", field("bucket", { class: "mono" })),
        h("label", {}, "Access key ID", field("key_id", { class: "mono" })),
        h("label", {}, "Secret key", pwField(secret))),
      helper(), errorLine(),
      h("div", { class: "row mt-s" }, h("button", { type: "button", class: "btn primary", disabled: busy(), onclick: connect }, "Connect"),
        h("button", { type: "button", class: "btn ghost", onclick: () => { s3Form = false; error = ""; render(); } }, "Cancel")),
    ];
  };
  const disconnect = async () => {
    if (await ask(t("Disconnect {cloud}? Copies already in the cloud stay there; new backups stay on this computer only.").replace("{cloud}", info.label), { ok: "Disconnect", danger: true }))
      post("/api/hub/cloud/disconnect");
  };
  const servers = () => info.servers === 1 ? t("1 server") : t("{n} servers").replace("{n}", info.servers);
  const connected = () => {
    const sp = info.space || {};
    const used = sp.used !== undefined ? sp.used : sp.total !== undefined && sp.free !== undefined ? sp.total - sp.free : null;
    const total = sp.total || (used !== null && sp.free !== undefined ? used + sp.free : 0);
    return [
      title(h("span", { class: "pill running" }, "Connected")),
      h("div", { class: "cloud-box" },
        h("div", { class: "row" }, h("strong", { class: "grow cloud-name" }, svcIcon(info.service), info.label,
          info.bucket ? h("code", {}, info.bucket) : null), h("span", { class: "muted small" }, servers())),
        h("div", { class: "grid cloud-meta" },
          h("div", {}, h("div", { class: "muted small" }, "Folder"), h("code", {}, info.folder)),
          used !== null && total ? h("div", {}, h("div", { class: "muted small" }, "Space"),
            h("div", {}, sp.free !== undefined ? t("{used} used · {free} free").replace("{used}", fmtBytes(used)).replace("{free}", fmtBytes(sp.free))
              : t("{used} used").replace("{used}", fmtBytes(used)))) : null),
        used !== null && total ? pctBar(100 * used / total) : null,
        h("p", { class: "muted small" }, info.names.length ? t("Copying from:") + " " + info.names.join(", ")
          : t("No server copies its backups here yet: turn it on in each server's Backups → Backup settings."))),
      errorLine(),
      h("div", { class: "row mt-s" },
        h("button", { type: "button", class: "btn", onclick: () => api("/api/hub/cloud/test", { method: "POST", body: {} })
          .then((r) => { error = ""; toast(t("{cloud} answered.").replace("{cloud}", r.label)); show(r); }).catch(failed) }, "Test"),
        h("button", { type: "button", class: "btn danger", onclick: disconnect }, "Disconnect"),
        h("span", { class: "muted small" }, "Copies already in the cloud stay there.")),
    ];
  };
  const paused = () => {
    const s3Cloud = info.service === "s3";
    return [
      title(h("span", { class: "pill starting" }, "Paused")),
      h("div", { class: "notice warn" },
        h("strong", {}, ccSvg("warn", "cc-inline-icon"), s3Cloud ? t("{cloud}: the keys stopped working").replace("{cloud}", info.label)
          : t("{cloud} sign-in expired").replace("{cloud}", info.label)),
        h("p", { class: "small" }, s3Cloud ? "Backups on this computer keep running. Enter the keys again to resume cloud copies."
          : "Backups on this computer keep running. Sign in again to resume cloud copies.")),
      h("p", { class: "muted small" }, t("Folder:") + " ", h("code", {}, info.folder), ` · ${servers()}`),
      helper(), errorLine(),
      h("div", { class: "row mt-s" },
        s3Cloud ? h("button", { type: "button", class: "btn primary", onclick: () => { s3Form = true; s3.bucket = info.bucket; error = ""; render(); } }, "Change keys")
          : h("button", { type: "button", class: "btn primary", disabled: busy(), onclick: () => signIn(info.service) }, "Sign in again"),
        h("button", { type: "button", class: "btn ghost", onclick: disconnect }, "Disconnect")),
    ];
  };
  // (rebuilt only when what it shows changed: the poll every 2 seconds keeps what's being typed, and the focus)
  const render = () => {
    if (!info) return;
    const waiting = info.signin && info.signin.state === "waiting";
    if (!waiting) pastedText = "";
    refill(box, JSON.stringify([info, pick, s3Form, error]), h("div", { class: "card cloud-card" }, waiting ? signingIn() : s3Form ? s3Fields()
      : info.connected ? (info.problem ? paused() : connected()) : notConnected()));
  };
  load();
  return box;
}

// Import a server…: the exports in the exports folder, each with Import; Another file… for one from elsewhere.
async function openExportsList({ pick, take }) {
  const r = await api("/api/hub/exports").catch((e) => { if (!(e instanceof Unauthorized)) toast(e.message, true); return null; });
  if (!r) return;
  const close = () => { document.removeEventListener("keydown", onKey, true); backdrop.remove(); };
  const onKey = (e) => {
    if (!backdrop.isConnected) { document.removeEventListener("keydown", onKey, true); return; }
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
  };
  const backdrop = h("div", { class: "modal-backdrop", id: "exports-list", role: "dialog", "aria-modal": "true", "aria-labelledby": "exports-list-title" },
    h("div", { class: "modal" },
      h("h2", { id: "exports-list-title" }, "Import a server"),
      h("p", { class: "small" }, "Exports in ", h("code", {}, r.folder), ", or choose Another file…"),
      r.exports.length ? h("div", { class: "mod-manager-list" }, r.exports.map((x) => h("div", { class: "mod-manager-row" },
        h("div", { class: "grow" }, h("strong", {}, x.name),
          h("div", { class: "muted small" }, [x.server, fmtBytes(x.size), fmtTime(x.created)].filter(Boolean).join(" · "))),
        h("button", { type: "button", class: "btn small primary", onclick: () => { close(); take(x); } }, "Import"))))
        : h("p", { class: "empty" }, "There are no exports in the exports folder yet."),
      h("div", { class: "row mt" }, h("button", { type: "button", class: "btn", onclick: () => { close(); pick(); } }, "Another file…"),
        h("button", { type: "button", class: "btn ghost", onclick: close }, "Cancel"))));
  document.addEventListener("keydown", onKey, true);
  document.body.append(backdrop);
  const first = backdrop.querySelector("button.primary, button");
  if (first) first.focus();
}

// Mods to download by hand, found where the browser saved them (handdownload.py): in this
// computer's Downloads folder, the folders the owner said to always look in, and one chosen just
// this time. Only the owner's: they're this computer's own folders.
const handWhere = (where) => where === "Downloads" ? t("your Downloads folder") : where;
function handFoundToast(found, left) {
  if (!found.length) return;
  const where = [...new Set(found.map((x) => handWhere(x.where)))].join(", ");
  toast(`Found ${found.map((x) => x.name).join(", ")} in ${where}. ` +
    (left ? `${left} still to download.` : t("All the mods to download by hand are in.")));
}
function handWrongToasts(wrong, told) {  // (`told`: what was already said, once each)
  for (const w of wrong) {
    if (told.has(`${w.filename}|${w.where}`)) continue;
    told.add(`${w.filename}|${w.where}`);
    toast(`${w.filename} in ${handWhere(w.where)} isn't the file CurseForge lists (another version, or a download that ` +
      "went wrong): download it again from its link.", true, 12000);
  }
}
// Where Craft Conductor looks (the look's answer): Downloads, and the folders it always looks in, each with ✕.
function handPlaces(places, onChange) {
  if (!places) return null;
  const forget = async (path) => {
    const r = await api("/api/hub/manual/folders", { method: "POST", body: { remove: path } })
      .catch((e) => { if (!(e instanceof Unauthorized)) toast(e.message, true); return null; });
    if (r) onChange(r);
  };
  return h("div", { class: "small mt-s hand-places" },
    places.downloads ? h("div", {}, t("Craft Conductor looks for them by itself in your Downloads folder"), " ", h("code", {}, places.downloads))
      : h("div", {}, "Craft Conductor can't see a Downloads folder on this computer. Press Choose the folder… to say where you saved them."),
    places.folders.length ? h("div", { class: "row mt-s" }, h("span", {}, "It always looks in:"),
      places.folders.map((p) => h("span", { class: "tag" }, h("code", {}, p),
        h("button", { type: "button", class: "btn ghost small", title: `Stop looking in ${p}`, onclick: () => forget(p) }, "✕")))) : null);
}
// On another device (a phone, say), what's downloaded is saved there: the parts about the computer's
// Downloads folder and its folders don't apply, so they're left out there (#361).
const handOnThisComputer = () => !hubInfo || !!hubInfo.local;
const handOtherDevice = (how = "press Load downloaded mods or drag the files here") => handOnThisComputer() ? null
  : h("p", { class: "small notice warn mt-s" }, t("Downloads are saved on this device, not on the computer Craft Conductor runs on: {how}.")
    .replace("{how}", t(how)));
// "Choose the folder…": the folder browser, then look there always (`always(path, places)`) or just this time (`once(path)`).
function chooseHandFolder(places, { once, always }) {
  openFolderBrowser({ title: "Where did you save the mods?", start: (places && places.downloads) || "",
    intro: "Open the folder you saved the downloaded mods in. Craft Conductor looks only for the mods it's waiting for, " +
      "by their names, and checks each one against CurseForge's checksum.",
    actions: [
      { label: "Always look here", primary: true, pick: async (path) => {
        const r = await api("/api/hub/manual/folders", { method: "POST", body: { add: path } })
          .catch((e) => { if (!(e instanceof Unauthorized)) toast(e.message, true); return null; });
        if (!r) return false;
        always(path, r);
      } },
      { label: "Just this time", pick: (path) => { once(path); } },
    ] });
}
// After a look in a folder that was just chosen: say so when none of the mods were there.
function handNoneIn(path, r) {
  if (r && !r.found.some((x) => x.where === path)) toast(`None of the mods Craft Conductor is waiting for are in ${path}.`, true);
}

// Mods whose authors don't let other apps download them (CurseForge): a panel slides in from the
// right with a link to each file's page and, at the bottom, a box to drop the downloaded files on.
// The server matches each file to its mod by CurseForge's checksum, so what it's called doesn't matter.
// For the owner, it also looks for them in Downloads while the panel is open (`manualPanelLook`).
let manualPanelLook = null;
const manualPanelPoll = () => { if (manualPanelLook) manualPanelLook(); };
function openManualDownloads({ items, intro, onArrived = null, onStop = null }) {
  const got = new Set();
  const look = isOwner() ? { places: null, clicked: new Set(), wrong: new Map(), told: new Set(), once: null, ask: false, busy: null } : null;
  const here = handOnThisComputer();  // (elsewhere it still looks, quietly: a file downloaded on the computer arrives too)
  const getItems = () => items.map((m) => ({
    key: m.filename, name: m.name, detail: look && look.wrong.has(m.filename) && !got.has(m.filename)
      ? `${m.filename} · ${t("The file there is another one (another version, or a download that went wrong): download it again from its link.")}`
      : m.filename,
    tags: [got.has(m.filename) ? "✓ received" : look && look.wrong.has(m.filename) ? "wrong file" : "waiting for the file"],
    controls: got.has(m.filename) ? null
      : h("a", { class: "btn small primary", href: m.url, target: "_blank", rel: "noopener noreferrer",
        onclick: () => { if (look) look.clicked.add(m.filename); } }, "Download ↗"),
  }));
  const left = () => items.filter((m) => !got.has(m.filename)).length;
  const note = h("div", { class: "small mt-s", role: "status" });
  const take = async (files) => {
    for (const f of files) {
      if (!/\.jar$/i.test(f.name)) { toast(`${f.name} isn't a mod (.jar) file`, true); continue; }
      note.textContent = `Checking ${f.name}…`;
      try {
        const r = await api(`/api/manual/upload?filename=${encodeURIComponent(f.name)}`, { method: "POST", raw: f });
        got.add(r.filename);
        toast(`${r.name} is in`);
        if (onArrived) onArrived(r);
      } catch (e) { if (!(e instanceof Unauthorized)) toast(e.message, true); }
    }
    note.textContent = left() ? `${left()} still to go.` : "All the mods are in.";
    refreshModManager("manual-downloads");
    renderLook();
  };
  const picker = h("input", { type: "file", accept: ".jar", multiple: true, class: "hidden" });
  picker.addEventListener("change", () => { take([...picker.files]); picker.value = ""; });
  const drop = h("div", { class: "drop-zone", tabindex: "0", role: "button", "aria-label": "Drag mods that were downloaded here, or choose the files",
    onclick: () => picker.click(),
    onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); picker.click(); } } },
    h("strong", {}, "Drag mods that were downloaded here"),
    h("div", { class: "muted small" }, "Or click to choose them. Each file is checked against CurseForge's checksum, so it doesn't matter what it's called."),
    note);
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); take([...e.dataTransfer.files]); });
  // The owner's: found in Downloads (and the folders it always looks in) while the panel is open,
  // every 5 s and at once when the page is seen again (after downloading one on CurseForge's page).
  const lookBox = h("div", { class: "mb-s" });
  const renderLook = () => {
    if (!look) return;
    const waiting = left();
    const choose = () => chooseHandFolder(look.places, {
      once: (path) => { look.once = path; lookNow(true).then((r) => handNoneIn(path, r)); },
      always: (path, places) => { look.places = places; lookNow(true).then((r) => handNoneIn(path, r)); } });
    fill(lookBox, !waiting ? null : !here ? handOtherDevice("drag the files onto the box below, or tap it to choose them") : [
      look.ask || (look.places && !look.places.downloads) ? h("div", { class: "notice warn row mt-s", role: "status" },
        h("span", { class: "grow" }, look.places && !look.places.downloads ? "Where did you save the mods?" : "Not found in your Downloads folder. Where did you save it?"),
        h("button", { type: "button", class: "btn small primary", onclick: choose }, "Choose the folder…")) : null,
      handPlaces(look.places, (places) => { look.places = places; renderLook(); }),
      look.ask || (look.places && !look.places.downloads) ? null
        : h("div", { class: "row mt-s" }, h("button", { type: "button", class: "btn small", onclick: choose }, "Choose the folder…"))]);
  };
  const lookNow = (chosen = false) => {
    if (!look || !drop.isConnected) { if (manualPanelLook === lookNow) manualPanelLook = null; return Promise.resolve(null); }
    if (look.busy) return chosen ? look.busy.then(() => lookNow(true)) : look.busy;
    if (!left()) return Promise.resolve(null);
    look.busy = api("/api/manual/look", { method: "POST", body: look.once ? { folder: look.once } : {} }).then((r) => {
      for (const x of r.found) { got.add(x.filename); look.wrong.delete(x.filename); }
      for (const w of r.wrong) look.wrong.set(w.filename, w.where);
      handWrongToasts(r.wrong, look.told);
      handFoundToast(r.found, left());
      look.places = { downloads: r.downloads, folders: r.folders };
      look.ask = items.some((m) => !got.has(m.filename) && look.clicked.has(m.filename));
      if (r.found.length) {
        note.textContent = left() ? `${left()} still to go.` : "All the mods are in.";
        if (onArrived) onArrived({ ...r.found[r.found.length - 1], left: r.left });
      }
      renderLook();
      refreshModManager("manual-downloads");
      return r;
    }).catch((e) => { if (chosen && !(e instanceof Unauthorized)) toast(e.message, true); return null; })
      .finally(() => { look.busy = null; });
    return look.busy;
  };
  openModManager({
    title: "Download these mods by hand", owner: "manual-downloads", showCounts: false, empty: "Nothing to download.",
    description: (intro || "Their authors don't let other apps download them. Download each file from CurseForge, then drag it onto the box at the bottom.") +
      (look && here ? " " + t("Craft Conductor also finds them in your Downloads folder by itself.") : ""),
    getItems,
    footer: [lookBox, drop, picker, onStop ? h("div", { class: "row mt-s" }, h("span", { class: "grow muted small" }, "Changed your mind?"),
      h("button", { type: "button", class: "btn small danger", onclick: onStop }, "Stop setting up")) : null],
  });
  // A file dropped beside the box mustn't make the browser open it instead of this page.
  const backdrop = drop.closest(".mod-manager-backdrop");
  if (backdrop) for (const type of ["dragover", "drop"]) backdrop.addEventListener(type, (e) => e.preventDefault());
  if (look) {
    manualPanelLook = lookNow;
    if (polling(manualPanelPoll)) lookNow(); else every(5000, manualPanelPoll);
  }
}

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
      toast(`${mods.length} mod(s) added`);
      closeBrowser();
      refresh();
    },
    pickPack: (pack, info = null) => {
      setupChoosePack(pack);
      Object.assign(setupState, { loader: pack.loader, minecraft: pack.minecraft });
      loadSetupModpack(pack, info);
      toast(`Modpack loaded: ${pack.name}`);
      closeBrowser();
      if (currentName === "new" || currentName === "setup") refresh(); else location.hash = "#new";
    },
    changed: () => { closeBrowser(); refresh(); },
  });
  openSidePane(b.el, "Mod browser", b.stop);
  b.start();
}
// The page slides left into a narrow rail (click it or press Escape to go back) and ``el``
// takes the screen: the mod browser, and the Updates tab's "Show why".
// The "‹ Back to …" bar on the left of the mod picker, the map preview and Manage Mods (their only way back, with Escape).
function backRail(onclick) {
  const back = { setup: "setup", new: "setup", mods: "Mods", friends: "Friends", updates: "Updates" }[currentName] || "the page";
  return h("button", { type: "button", class: "browse-rail", title: `Back to ${back} (Esc)`, "aria-label": `Back to ${back}`, onclick },
    h("span", { class: "rail-arrow" }, "‹"), h("span", { class: "rail-label" }, `Back to ${back}`));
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
    if (helpDrawer === d && d.section === title) fill(d.body, h("div", { class: "notice bad" }, `Couldn't load the manual (${e.message}).`));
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
  }).catch((e) => fill(d.menu, h("div", { class: "notice bad" }, `Couldn't load the manual (${e.message}).`)));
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

// ------------------------------------------------------------ world generation
// The World card's "World generation & map preview": world-generation mods (ticking one adds it
// to the new server) and a map of the seed, made by a private throwaway server with those mods.
const WORLD_TYPES = [["minecraft:normal", "Normal", "The usual Minecraft world."], ["minecraft:large_biomes", "Large biomes", "Biomes 4× bigger."],
  ["minecraft:amplified", "Amplified", "Huge mountains (needs a fast computer)."], ["minecraft:flat", "Flat", "Superflat, for building."],
  ["minecraft:single_biome_surface", "Single biome", "One biome everywhere."]];
const MAP_SIZES = [[128, "256 × 256 (quick)"], [256, "512 × 512"], [512, "1024 × 1024 (slow)"]];
const biomeLabel = (id) => {
  const [ns, name] = id.includes(":") ? id.split(":") : ["minecraft", id];
  const words = name.replace(/[_/]/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1) + (ns === "minecraft" ? "" : ` (${ns})`);
};
function randomSeed() {
  const b = new Uint32Array(2);
  crypto.getRandomValues(b);
  return String((BigInt(b[0] & 0x7fffffff) << 32n | BigInt(b[1])) * (b[0] & 0x80000000 ? -1n : 1n));
}

// New server → Quick start. Mods are Modrinth slugs; all run on the server only, so friends join
// with plain Minecraft.
const PERFORMANCE_MODS = [["lithium", "Lithium"], ["ferrite-core", "FerriteCore"], ["krypton", "Krypton"]];
const SETUP_PRESETS = [
  { icon: "🟩", svg: "block", name: "Vanilla Minecraft with friends", desc: "Newest Vanilla with a one-click friend installer.",
    loader: "vanilla", mods: [], friends: true, memory: [2, 4] },
  { icon: "⚡", svg: "bolt", name: "Smooth survival", desc: "Fabric with performance mods (Lithium, FerriteCore, Krypton). Friends join with plain Minecraft.",
    loader: "fabric", mods: PERFORMANCE_MODS, memory: [3, 6] },
  { icon: "🗺️", svg: "map", name: "New lands to explore", desc: "Fabric with Terralith (~100 biomes) and performance mods. Friends join with plain Minecraft.",
    loader: "fabric", mods: [["terralith", "Terralith"], ...PERFORMANCE_MODS.slice(0, 2)], memory: [4, 6] },
  { icon: "🧩", svg: "puzzle", name: "Plugins (Paper)", desc: "Fast Paper server for plugins. Friends join with plain Minecraft.",
    loader: "paper", mods: [], memory: [3, 6] },
  { icon: "📦", svg: "box", name: "A modpack", desc: "Browse Modrinth or CurseForge modpacks.", modpack: true },
];
async function applyPreset(p, opts) {
  if (p.modpack) { openBrowser({ type: "modpack", target: "setup", loader: "" }); return; }
  const st = setupState;
  setupChoosePack(null);
  Object.assign(st, { loader: p.loader, minecraft: "latest", localMods: [], friends: true, presetName: p.name });  // (friends' download: always)
  st.mods.clear();
  const [lo, hi] = p.memory;
  st.memory_gb = Math.max(lo, Math.min(hi, opts.memory_gb || lo));
  for (const [slug, name] of p.mods) await setupAddMod(slug, name);
  toast(`Starting point: ${p.name}.`);
  setupChanged();
  if (current && current.refresh) current.refresh();
}

// The explorable map: the previewed world in tiles, dragged around and zoomed (from 4 pixels a
// block out to 32 blocks a pixel). "Make this area" asks the private server for the land in
// view; "Keep making the map as I move" does that by itself.
const MAP_LEVELS = [1, 2, 4, 8, 16];  // blocks a pixel the server draws tiles at
const MAP_AUTO_KEY = "craft-conductor-map-auto";
let mapAuto = (() => { try { return localStorage.getItem(MAP_AUTO_KEY) === "on"; } catch (_) { return false; } })();

// Points of interest (preview.py's landmarks): the villages, temples and other structures Minecraft
// placed. A map starts clean (the land and the spawn): they give away what players would otherwise
// find by exploring, so they're only fetched (from their own address) once Show Points of Interest
// is ticked, and the first time for a world (its seed and type) says so. The answer and the tick
// last for that world until the page is reloaded; every other world starts hidden again.
const poiAllowed = new Set();  // worlds whose warning was answered "Show"
const poiShown = new Set();    // worlds whose points of interest are on the map
const poiWorld = (m) => `${m.seed}\n${m.level_type}`;
const POI_WARNING = "Show points of interest on the map?\n\n"
  + "They mark the villages, temples, strongholds and other structures players would normally find by exploring. The land stays the same.\n\n"
  + "In speedruns without a set seed, knowing where they are is an unfair advantage. Some players call looking a “soft cheat”.";
function poiMark(l) {
  const words = `${t(l.name)}: x ${l.x}, z ${l.z}`;
  return h("span", { class: "map-mark", title: words, role: "img", "aria-label": words }, l.symbol);
}
function poiList(marks, onPick) {
  if (!marks.length) return h("p", { class: "muted small" }, "No points of interest (villages, temples and the like) in the land made so far.");
  const counts = {};
  for (const l of marks) counts[l.name] = (counts[l.name] || 0) + 1;
  return h("details", { class: "small mt-s landmarks" },
    h("summary", {}, t("Points of interest:") + " " + Object.entries(counts).map(([n, c]) => `${c} × ${t(n)}`).join(", ")),
    h("ul", { class: "list compact" }, marks.slice(0, 60).map((l) => h("li", {}, h("span", { "aria-hidden": "true" }, l.symbol + " "),
      h("span", { class: "grow" }, t(l.name)),
      onPick ? h("button", { type: "button", class: "link-btn", onclick: () => onPick(l) }, `x ${l.x}, z ${l.z}`) : h("code", {}, `x ${l.x}, z ${l.z}`)))));
}
// A map's points of interest: `layer` goes over the map, `controls` (the tick, how loading went and
// the list) under it. The map never waits for them, and when they can't be loaded only this says so,
// with Try again. One for each map shown, kept when the still map becomes the explorable one, which
// calls attach() with where marks go now, and refresh() when it has new land.
function poiLayer(m) {
  const world = poiWorld(m);
  const layer = h("div", { class: "map-layer map-marks" });
  const box = h("input", { type: "checkbox", checked: poiShown.has(world) });
  const status = h("span", { class: "small", role: "status" });
  const listBox = h("div");
  let marks = [], found = null, gen = 0;
  let place = () => {}, onPick = null;
  const placeAll = () => { for (const [l, el] of marks) place(l, el); };
  const clear = () => {
    gen++;  // (a reply on its way is dropped)
    marks = []; found = null;
    layer.replaceChildren(); listBox.replaceChildren(); status.replaceChildren();
  };
  const load = async () => {
    const mine = ++gen;
    fill(status, h("span", { class: "muted" }, "Loading points of interest…"));
    let r;
    try { r = await api(`/api/hub/map/poi?id=${m.id}`); }
    catch (e) {
      if (mine !== gen) return;
      if (e instanceof Unauthorized) { status.replaceChildren(); return; }
      fill(status, h("span", { class: "bad-text" }, "Couldn't load the points of interest."), " ",
        h("button", { type: "button", class: "link-btn", onclick: () => load() }, "Try again"));
      return;
    }
    if (mine !== gen || !box.checked) return;
    status.replaceChildren();
    found = r.landmarks || [];
    marks = found.map((l) => [l, poiMark(l)]);
    layer.replaceChildren(...marks.map(([, el]) => el));
    placeAll();
    fill(listBox, poiList(found, onPick));
  };
  box.addEventListener("change", async () => {
    if (!box.checked) { poiShown.delete(world); clear(); return; }
    if (!poiAllowed.has(world)) {
      box.checked = false;  // (until the question is answered)
      if (!(await ask(POI_WARNING, { ok: "Show Points of Interest", cancel: "Keep Hidden", safe: true }))) return;
      poiAllowed.add(world);
      box.checked = true;
    }
    poiShown.add(world);
    load();
  });
  if (box.checked) load();
  return {
    layer, placeAll,
    controls: h("div", { class: "poi" }, h("div", { class: "row small" },
      h("label", { class: "row" }, box, h("span", {}, "Show Points of Interest")), status), listBox),
    attach(where, pick = null) {
      place = where; onPick = pick;
      placeAll();
      if (found) fill(listBox, poiList(found, onPick));
    },
    refresh() { if (box.checked) load(); },
  };
}

function mapExplorer(m, info, readout, poi) {
  const id = m.id;
  const home = info.spawn ? { x: info.spawn.x, z: info.spawn.z }
    : info.areas.length ? { x: info.areas[0][0], z: info.areas[0][1] } : { x: 0, z: 0 };
  const view = { x: home.x, z: home.z, bpp: 0.5 };  // the block in the middle; blocks a screen pixel
  let state = info;
  const layer = h("div", { class: "map-layer" });
  const spawn = h("span", { class: "map-spawn", title: "Spawn" });
  const status = h("div", { class: "map-status small" });
  const frame = h("div", { class: "map-frame map-live", tabindex: "0", "aria-label": "Map: drag to move, scroll to zoom" }, layer, poi.layer, spawn, status);
  let left = 0, top = 0;  // the block at the frame's top left corner (from the last draw)
  const tiles = new Map();
  let regions = new Set(state.regions.map(([x, z]) => `${x},${z}`));
  const auto = h("input", { type: "checkbox", checked: mapAuto, onchange: () => {
    mapAuto = auto.checked;
    try { localStorage.setItem(MAP_AUTO_KEY, mapAuto ? "on" : "off"); } catch (_) { /* private mode */ }
  } });
  const makeBtn = h("button", { type: "button", class: "btn small" }, "Make this area");
  const size = () => ({ w: frame.clientWidth || 600, hgt: frame.clientHeight || 600 });

  const draw = () => {
    const { w, hgt } = size();
    const level = MAP_LEVELS.reduce((best, l) => (l <= Math.max(1, view.bpp) ? l : best), 1);
    const span = 256 * level;  // blocks a tile covers
    left = view.x - (w / 2) * view.bpp; top = view.z - (hgt / 2) * view.bpp;
    const want = new Set();
    for (let tx = Math.floor(left / span); tx <= Math.floor((left + w * view.bpp) / span); tx++) {
      for (let tz = Math.floor(top / span); tz <= Math.floor((top + hgt * view.bpp) / span); tz++) {
        let any = false;  // only ask for tiles where the world has land files
        for (let rx = Math.floor(tx * span / 512); rx <= Math.floor(((tx + 1) * span - 1) / 512) && !any; rx++)
          for (let rz = Math.floor(tz * span / 512); rz <= Math.floor(((tz + 1) * span - 1) / 512) && !any; rz++)
            any = regions.has(`${rx},${rz}`);
        if (!any) continue;
        const key = `${level}:${tx}:${tz}`;
        want.add(key);
        let img = tiles.get(key);
        if (!img) {
          img = h("img", { alt: "", draggable: "false", class: "map-tile" });
          img.dataset.v = "";
          tiles.set(key, img);
          layer.append(img);
        }
        if (img.dataset.v !== String(state.version)) {
          img.dataset.v = String(state.version);
          img.src = `/api/hub/map/tile?id=${id}&s=${level}&x=${tx}&z=${tz}&v=${state.version}`;
        }
        const px = span / view.bpp;  // (positions set here: the page's CSP allows no inline styles)
        img.style.left = `${(tx * span - left) / view.bpp}px`;
        img.style.top = `${(tz * span - top) / view.bpp}px`;
        img.style.width = img.style.height = `${px}px`;
      }
    }
    for (const [key, img] of tiles) if (!want.has(key)) { img.remove(); tiles.delete(key); }
    if (state.spawn) {
      spawn.classList.remove("hidden");
      spawn.style.left = `${(state.spawn.x - left) / view.bpp}px`;
      spawn.style.top = `${(state.spawn.z - top) / view.bpp}px`;
    } else spawn.classList.add("hidden");
    poi.placeAll();
    const r = visibleRadius();
    makeBtn.disabled = !!(state.job && state.job.state === "running");
    makeBtn.title = `About ${estimate(r)} for ${Math.round(r * 2)} × ${Math.round(r * 2)} blocks`;
  };
  const visibleRadius = () => { const { w, hgt } = size(); return Math.min(1024, Math.max(64, Math.ceil(Math.max(w, hgt) * view.bpp / 2 / 16) * 16)); };
  const chunksFor = (r) => (2 * r / 16 + 1) ** 2;
  const estimate = (r) => {
    const s = Math.round(chunksFor(r) / (state.rate || 60));
    return s < 90 ? `${Math.max(5, s)} seconds` : `${Math.round(s / 60)} minutes`;
  };
  // Whether the land in view has all been made (the squares made so far cover it).
  const covered = () => {
    const { w, hgt } = size();
    const pts = [];
    for (let i = 0; i <= 4; i++) for (let j = 0; j <= 4; j++)
      pts.push([view.x + (i / 4 - 0.5) * w * view.bpp, view.z + (j / 4 - 0.5) * hgt * view.bpp]);
    return pts.every(([x, z]) => state.areas.some(([ax, az, r]) => Math.abs(x - ax) <= r && Math.abs(z - az) <= r));
  };

  const make = async (quiet = false) => {
    const r = visibleRadius();
    const secs = chunksFor(r) / (state.rate || 60);
    if (!quiet && secs > 60 && !(await ask(`Make ${Math.round(r * 2)} × ${Math.round(r * 2)} blocks of this world? ` +
      `It takes about ${estimate(r)}, and the computer works hard meanwhile (the fans may spin up).`, { id: "map-make-area", ok: "Make it" }))) return;
    const res = await api("/api/hub/map/explore", { method: "POST", body: { id, x: Math.round(view.x), z: Math.round(view.z), radius: r } })
      .catch((e) => { if (!quiet && !(e instanceof Unauthorized)) toast(e.message, true); return null; });
    if (res) { state = { ...state, job: res }; showStatus(); watch(); }
  };
  makeBtn.addEventListener("click", () => make());

  const showStatus = () => {
    const j = state.job;
    if (j && j.state === "running") {
      fill(status, h("span", {}, `${t(j.step)}${j.progress !== null && j.progress !== undefined ? ` ${Math.round(j.progress * 100)}%` : ""}`),
        h("button", { type: "button", class: "link-btn", onclick: () => api("/api/hub/map/stop", { method: "POST", body: { id } }).catch(() => null) }, "Stop"));
      status.classList.remove("hidden");
    } else if (j && j.state === "failed") {
      fill(status, h("span", { class: "bad-text" }, j.error));
      status.classList.remove("hidden");
    } else status.classList.add("hidden");
  };
  let polling = null;
  const watch = () => {
    if (polling) return;
    polling = setInterval(async () => {
      if (!frame.isConnected) { clearInterval(polling); polling = null; return; }
      const r = await api(`/api/hub/map?id=${id}`).catch(() => null);
      if (!r) return;
      const grew = r.version !== state.version;
      state = r;
      regions = new Set(r.regions.map(([x, z]) => `${x},${z}`));
      showStatus();
      if (grew) { draw(); poi.refresh(); }  // (new land may have new points of interest: asked for only while they're shown)
      if (!r.job || r.job.state !== "running") { clearInterval(polling); polling = null; draw(); }
    }, 1500);
  };

  // Moving and zooming
  let drag = null, autoTimer = null;
  const moved = () => {
    draw();
    clearTimeout(autoTimer);
    autoTimer = setTimeout(() => { if (frame.isConnected && auto.checked && !covered() && !(state.job && state.job.state === "running") && view.bpp <= 4) make(true); }, 900);
  };
  frame.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY }; frame.setPointerCapture(e.pointerId); frame.classList.add("dragging"); });
  frame.addEventListener("pointerup", () => { drag = null; frame.classList.remove("dragging"); });
  frame.addEventListener("pointermove", (e) => {
    const r = frame.getBoundingClientRect();
    const k = frame.clientWidth ? r.width / frame.clientWidth : 1;  // (the page may be zoomed: see Display)
    if (drag) {
      view.x -= (e.clientX - drag.x) / k * view.bpp;
      view.z -= (e.clientY - drag.y) / k * view.bpp;
      drag = { x: e.clientX, y: e.clientY };
      moved();
    }
    const bx = Math.floor(view.x + ((e.clientX - r.left) / k - frame.clientWidth / 2) * view.bpp);
    const bz = Math.floor(view.z + ((e.clientY - r.top) / k - frame.clientHeight / 2) * view.bpp);
    readout.textContent = `x ${bx}, z ${bz}`;
    clearTimeout(frame.biomeTimer);
    frame.biomeTimer = setTimeout(async () => {
      const b = await api(`/api/hub/map/biome?id=${id}&x=${bx}&z=${bz}`).catch(() => null);
      if (b && readout.textContent === `x ${bx}, z ${bz}`) readout.textContent = `x ${bx}, z ${bz} · ${b.made ? (b.biome ? biomeLabel(b.biome) : "") : t("not made yet")}`;
    }, 150);
  });
  const zoom = (factor, cx = null, cy = null) => {
    const { w, hgt } = size();
    const next = Math.min(32, Math.max(0.25, view.bpp * factor));
    if (cx !== null) {  // keep the block under the pointer where it is
      view.x += (cx - w / 2) * (view.bpp - next);
      view.z += (cy - hgt / 2) * (view.bpp - next);
    }
    view.bpp = next;
    moved();
  };
  frame.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = frame.getBoundingClientRect(), k = frame.clientWidth ? r.width / frame.clientWidth : 1;
    zoom(e.deltaY > 0 ? 1.25 : 0.8, (e.clientX - r.left) / k, (e.clientY - r.top) / k);
  }, { passive: false });
  frame.addEventListener("keydown", (e) => {
    const step = 64 * view.bpp;
    const keys = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (keys[e.key]) { e.preventDefault(); view.x += keys[e.key][0]; view.z += keys[e.key][1]; moved(); }
    else if (e.key === "+" || e.key === "=") zoom(0.8);
    else if (e.key === "-") zoom(1.25);
  });
  // (a map taken off the page has a last change of size: then the observer lets go of it)
  const resized = new ResizeObserver(() => { if (frame.isConnected) draw(); else resized.disconnect(); });
  resized.observe(frame);

  const tools = h("div", { class: "row map-tools mt-s" },
    h("button", { type: "button", class: "btn small", title: "Zoom in", "aria-label": "Zoom in", onclick: () => zoom(0.5) }, "+"),
    h("button", { type: "button", class: "btn small", title: "Zoom out", "aria-label": "Zoom out", onclick: () => zoom(2) }, "−"),
    h("button", { type: "button", class: "btn small", onclick: () => { view.x = home.x; view.z = home.z; view.bpp = 0.5; moved(); } }, "⌖ Back to spawn"),
    makeBtn,
    h("label", { class: "row small" }, auto, h("span", {}, "Keep making the map as I move")));
  poi.attach((l, el) => {
    el.style.left = `${(l.x - left) / view.bpp}px`;
    el.style.top = `${(l.z - top) / view.bpp}px`;
  }, (l) => { view.x = l.x; view.z = l.z; view.bpp = 0.5; moved(); frame.focus(); });
  showStatus();
  if (state.job && state.job.state === "running") watch();
  setTimeout(draw, 0);
  return { el: h("div", {}, frame, tools) };
}

function openWorldPanel() {
  const refresh = () => { if (current && current.refresh) current.refresh(); };
  const p = worldPanel({ close: () => { closeBrowser(); refresh(); }, changed: refresh });
  openSidePane(p.el, "World generation", p.stop);
  p.start();
}

function worldPanel(host) {
  const st = setupState;
  const P = st.properties;
  st.previews = st.previews || [];
  const moddable = !!(st.loader && st.loader !== "vanilla");
  const plugins = runsPlugins(st.loader);
  let poll = null, shown = null;

  // --- the world's settings (the same ones as on the World card)
  const seed = h("input", { value: P["level-seed"] || "", maxlength: 64, placeholder: "Random", "aria-label": "Seed",
    oninput: (e) => { P["level-seed"] = e.target.value; }, onchange: () => host.changed() });
  const dice = h("button", { type: "button", class: "btn", title: "A random seed", "aria-label": "A random seed",
    onclick: () => { seed.value = P["level-seed"] = randomSeed(); host.changed(); } }, h("i", { class: "cc-emoji", "aria-hidden": "true" }, "🎲"), ccSvg("dice"));
  const type = h("select", { "aria-label": "World type", onchange: () => { P["level-type"] = type.value; host.changed(); } },
    WORLD_TYPES.map(([v, label]) => h("option", { value: v }, label)));
  type.value = P["level-type"] || "minecraft:normal";
  // Maps are always made with villages, temples and other structures (hidden unless Show Points of
  // Interest is ticked); whether the server's world has them stays on the World card, said here
  // only when it won't.
  const noStructures = P["generate-structures"] === "false" ? h("p", { class: "muted small" },
    "The map is made with villages, temples and other structures; this server's world won't have them (World → Villages, temples and other structures).") : null;
  const size = h("select", { "aria-label": "Map size" }, MAP_SIZES.map(([v, label]) => h("option", { value: String(v) }, label)));
  size.value = String(st.previewSize || 128);
  size.addEventListener("change", () => { st.previewSize = Number(size.value); });
  const go = h("button", { type: "button", class: "btn primary" }, ccText("🗺️ Preview map", "map"));
  const compare = h("button", { type: "button", class: "btn", title: "Maps of 10 random seeds side by side, to pick from" }, "Compare 10 seeds");

  // --- world-generation mods
  const list = h("div", { class: "browse-results" });
  const q = h("input", { type: "search", placeholder: plugins ? "Search world generation plugins…" : "Search world generation mods…", "aria-label": "Search" });
  const inServer = h("span", { class: "grow muted small" });
  let timer;
  const countMods = () => {
    const all = [...st.mods.values()];
    const n = all.filter((m) => m.explicit).length, needed = all.length - n;
    inServer.textContent = !n ? "No mods yet: the map shows plain Minecraft."
      : needed ? `The map is made with all ${n} of the server's ${plugins ? "plugins" : "mods"} and the ${needed} they need.`
        : `The map is made with all ${n} of the server's ${plugins ? "plugins" : "mods"}.`;
  };
  // A tick changed the server's mods (and perhaps the ones they need): the rows' ticks follow, in place.
  const syncTicks = () => list.querySelectorAll("input[data-mod]").forEach((b) => { b.checked = st.mods.has(b.dataset.mod); });
  // The results keep coming as the list scrolls (pager.js), like the mod browser's.
  const pager = searchPager({
    list,
    url: "/api/hub/browse/search",
    row: (m) => {
      const key = setupModKey(m);
      const box = h("input", { type: "checkbox", checked: st.mods.has(key), "data-mod": key, "aria-label": `Use ${m.name}`, onchange: async (e) => {
        if (e.target.checked) {
          if (!(await confirmEarly([m]))) { e.target.checked = false; return; }
          await setupAddMod(key, m.name, m.channel && m.channel !== "release" ? m.channel : null);
          setupAlsoForFriends(key);
        } else await setupRemoveServerMod(key);
        syncTicks();
        countMods();
        host.changed();
      } });
      return h("label", { class: "result" }, box,
        m.icon ? h("img", { src: m.icon, alt: "", loading: "lazy", referrerpolicy: "no-referrer" }) : h("div", { class: "noicon" }),
        h("div", { class: "info" }, h("div", { class: "name" }, m.name, " ", channelTag(m.channel)), h("div", { class: "desc" }, m.summary),
          h("a", { class: "small", href: m.url || `https://modrinth.com/mod/${m.slug || m.id}`, target: "_blank", rel: "noopener noreferrer",
            onclick: (e) => e.stopPropagation() }, "About it ↗")));
    },
    empty: () => h("p", { class: "empty" }, "Nothing found for this Minecraft version. Try other words."),
    failed: (e) => !(e instanceof Unauthorized),
  });
  const search = () => {
    if (!moddable) {
      pager.stop();
      fill(list, h("p", { class: "empty" }, "Vanilla servers don't run mods. Pick Fabric, NeoForge, Forge, Quilt or Paper under 1. Server type to add world generation mods."));
      return;
    }
    pager.search({ type: "mod", q: q.value.trim(), source: "modrinth", sort: q.value.trim() ? "relevance" : "downloads",
      category: "worldgen", version: setupModVersion(), loader: st.loader });
  };
  q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(search, 350); });

  // --- the map
  const right = h("div", { class: "browse-right world-map-pane" });
  const empty = () => h("div", { class: "empty-map" },
    h("h2", {}, "See the world before you make it"),
    h("p", {}, "Pick a seed (empty for a random one) and press Preview map. Craft Conductor makes the world with the server's mods and draws it from above."),
    h("p", { class: "muted small" }, "It takes a minute or two, longer with many mods or a big map. Nothing is installed for the server until you create it."));
  const strip = () => st.galleryDone && st.galleryDone.maps.length && !st.galleryJob ? h("div", { class: "mt" },
    h("button", { type: "button", class: "btn small", onclick: () => gallery(st.galleryDone) }, "← Back to the seeds compared"))
    : st.previews.length > 1 ? h("div", { class: "mt" }, h("h3", {}, "Earlier maps"),
    h("div", { class: "map-strip" }, st.previews.map((m) => h("button", { type: "button", class: "map-thumb" + (shown === m.id ? " selected" : ""),
      title: `Seed ${m.seed}`, onclick: () => showMap(m) },
      h("img", { src: `/api/hub/preview/map?id=${m.id}`, alt: "" }), h("span", { class: "small" }, m.seed))))) : null;
  const showMap = (m) => {
    shown = m.id;
    const meta = m.map;
    const readout = h("div", { class: "map-readout small" }, "Point at the map to see where it is.");
    const img = h("img", { src: `/api/hub/preview/map?id=${m.id}`, alt: `Map of seed ${m.seed}`, class: "world-map" });
    const pct = (v) => `${Math.max(0, Math.min(100, v * 100))}%`;
    const spawn = h("span", { class: "map-spawn", title: "Spawn" });
    const inside = (v, o) => v >= o && v < o + meta.size;
    if (meta.spawn && inside(meta.spawn.x, meta.x) && inside(meta.spawn.z, meta.z)) {
      spawn.style.left = pct((meta.spawn.x - meta.x) / meta.size);  // (styles set here: the page's CSP allows no inline ones)
      spawn.style.top = pct((meta.spawn.z - meta.z) / meta.size);
    } else spawn.classList.add("hidden");
    const poi = poiLayer(m);  // (hidden unless asked for: see poiLayer)
    poi.attach((l, el) => {
      el.style.left = pct((l.x - meta.x) / meta.size);
      el.style.top = pct((l.z - meta.z) / meta.size);
    });
    const frame = h("div", { class: "map-frame" }, img, poi.layer, spawn);
    frame.addEventListener("mousemove", (e) => {
      const r = img.getBoundingClientRect();
      const bx = Math.floor(meta.x + (e.clientX - r.left) / r.width * meta.size);
      const bz = Math.floor(meta.z + (e.clientY - r.top) / r.height * meta.size);
      const b = meta.biomes, row = b.grid[(bz >> 4) - b.chunk_z];
      const i = row ? row[(bx >> 4) - b.chunk_x] : -1;
      readout.textContent = `x ${bx}, z ${bz}` + (i >= 0 ? ` · ${biomeLabel(b.names[i])}` : "");
    });
    const same = (P["level-seed"] || "") === m.seed && (P["level-type"] || "minecraft:normal") === m.level_type;
    const typeName = (WORLD_TYPES.find(([v]) => v === m.level_type) || [, m.level_type])[1];
    const biomes = meta.biomes.names.length;
    fill(right,
      h("div", { class: "row" }, h("div", { class: "grow" }, h("h2", {}, `Seed ${m.seed}`),
        h("div", { class: "muted small" }, `${t(typeName)} · ${m.mods.length ? `${m.mods.length} mod(s)` : "no mods"} · ${biomes} biome(s) in view`)),
        same ? h("span", { class: "tag" }, "✓ The server's seed") : h("button", { type: "button", class: "btn primary", onclick: () => {
          seed.value = P["level-seed"] = m.seed; type.value = P["level-type"] = m.level_type;
          host.changed(); toast(`The server will use seed ${m.seed}`); showMap(m);
        } }, "Use this seed")),
      frame, poi.controls, readout,
      h("p", { class: "muted small", id: "map-note" }, "North is up; one pixel is one block, around the spawn point (★)."),
      strip());
    // The world is still here (the newest preview): make the map explorable.
    api(`/api/hub/map?id=${m.id}`).then((info) => {
      if (shown !== m.id || !frame.isConnected) return;
      const ex = mapExplorer(m, info, readout, poi);
      frame.replaceWith(ex.el);
      const note = document.getElementById("map-note");
      if (note) note.textContent = t("Drag to move; scroll (or + and −) to zoom. Make this area makes the land in view.");
    }).catch(() => null);
  };
  const showJob = (job) => {
    const bar = h("div", { class: "bar" + (job.progress === null ? " indeterminate" : "") }, h("span", { class: "bar-fill" }));
    if (job.progress !== null) bar.firstChild.style.width = `${Math.round(job.progress * 100)}%`;
    fill(right, h("h2", {}, `Seed ${job.seed}`),
      h("div", { class: "row mt-s" }, h("span", { class: "grow" }, job.step, job.progress !== null ? ` ${Math.round(job.progress * 100)}%` : ""),
        h("span", { class: "muted small" }, `${Math.floor(job.elapsed / 60)}:${String(job.elapsed % 60).padStart(2, "0")}`)),
      bar, h("p", { class: "muted small" }, "You can close this and keep setting up the server: the map carries on, and it's here when you come back."),
      strip());
  };
  // --- the seed gallery: 10 random seeds, one after another
  let gpoll = null;
  const gallery = (g) => {
    const cur = g.current;
    const tiles = g.maps.map((m) => h("button", { type: "button", class: "map-thumb gallery-thumb", title: `Seed ${m.seed}`, onclick: () => {
      st.previews = [m, ...st.previews.filter((x) => x.id !== m.id)].slice(0, 14); showMap(m); } },
      h("img", { src: `/api/hub/preview/map?id=${m.id}`, alt: `Map of seed ${m.seed}` }),
      h("span", { class: "small" }, m.seed), h("span", { class: "muted small" }, `${m.map.biomes.names.length} biome(s)`)));
    for (let i = g.maps.length + (cur ? 1 : 0); i < (g.state === "running" ? g.count : 0); i++) tiles.push(h("div", { class: "gallery-wait" }, "…"));
    if (cur) tiles.splice(g.maps.length, 0, h("div", { class: "gallery-wait" }, h("span", { class: "spinner" }),
      h("span", { class: "small" }, `${t(cur.step)}${cur.progress !== null ? ` ${Math.round(cur.progress * 100)}%` : ""}`)));
    fill(right,
      h("div", { class: "row" }, h("h2", { class: "grow" }, "Compare seeds"),
        g.state === "running" ? h("span", { class: "muted small" }, `${Math.min(g.index, g.count)} / ${g.count} · ${Math.floor(g.elapsed / 60)}:${String(g.elapsed % 60).padStart(2, "0")}`) : null),
      g.state === "running" ? h("p", { class: "muted small" }, "Pick one when you see one you like: press it to look closer and use its seed. You can close this panel meanwhile.")
        : g.state === "failed" ? h("div", { class: "notice bad" }, h("strong", {}, "The maps couldn't be made"), h("div", {}, g.error))
          : h("p", { class: "muted small" }, g.maps.length ? "Press a map to look closer and use its seed." : "Stopped before the first map."),
      h("div", { class: "gallery-grid" }, tiles),
      g.failed ? h("p", { class: "muted small" }, `${g.failed} map(s) couldn't be made and were skipped.`) : null);
  };
  const watchGallery = () => {
    clearInterval(gpoll);
    compare.textContent = t("Stop comparing");
    compare.onclick = () => api("/api/hub/preview/gallery/cancel", { method: "POST", body: { id: st.galleryJob } }).catch(() => null);
    go.disabled = true;
    const tick = async () => {
      if (!el.isConnected) { clearInterval(gpoll); return; }
      const g = await api(`/api/hub/preview/gallery?id=${st.galleryJob}`).catch(() => null);
      if (!g) { clearInterval(gpoll); st.galleryJob = null; galleryIdle(); return; }
      gallery(g);
      if (g.state !== "running") { clearInterval(gpoll); st.galleryDone = g; st.galleryJob = null; galleryIdle(); }
    };
    tick();
    gpoll = setInterval(tick, 1500);
  };
  const galleryIdle = () => {
    compare.textContent = t("Compare 10 seeds");
    compare.onclick = startGallery;
    go.disabled = false;
  };
  async function startGallery() {
    const times = st.previews.map((m) => m.elapsed).filter((x) => x > 0);
    const each = times.length ? Math.max(30, times.reduce((a, b) => a + b, 0) / times.length) : 90;
    const mins = Math.max(5, Math.round(each * 10 / 60));
    if (!(await ask(`Make maps of 10 random seeds? It takes about ${mins} minutes (each map is a fresh world), and the computer works hard the whole time: the fans may spin up and games may run slower. You can keep setting up the server meanwhile.`,
      { id: "seed-gallery", ok: "Make 10 maps" }))) return;
    const body = { loader: st.loader, minecraft: st.minecraft, level_type: type.value, structures: true,
      radius: Number(size.value), mods: [...st.mods].filter(([, m]) => m.explicit).map(([k]) => k), channels: earlyChannels(), datapacks: setupDatapacks(), count: 10 };
    const r = await act(() => api("/api/hub/preview/gallery", { method: "POST", body }), null);
    if (!r) return;
    st.galleryJob = r.id;
    watchGallery();
  }
  galleryIdle();

  const running = () => {
    compare.disabled = true;
    go.textContent = t("Stop");
    go.classList.remove("primary");
    go.onclick = async () => { if (st.previewJob) await api("/api/hub/preview/cancel", { method: "POST", body: { id: st.previewJob } }).catch(() => null); };
  };
  const idle = () => {
    compare.disabled = false;
    go.textContent = t("🗺️ Preview map");
    go.classList.add("primary");
    go.onclick = start;
  };
  const watch = () => {
    clearInterval(poll);
    running();
    const tick = async () => {
      if (!el.isConnected) { clearInterval(poll); return; }  // (the panel was closed; the map carries on)
      const job = await api(`/api/hub/preview?id=${st.previewJob}`).catch(() => null);
      if (!job) { clearInterval(poll); st.previewJob = null; idle(); return; }
      if (job.state === "running") { showJob(job); return; }
      clearInterval(poll);
      st.previewJob = null;
      idle();
      if (job.state === "done") { st.previews = [job, ...st.previews.filter((m) => m.id !== job.id)].slice(0, 12); showMap(job); }
      else if (job.state === "failed") fill(right, h("div", { class: "notice bad" }, h("strong", {}, "The map couldn't be made"), h("div", {}, job.error)), strip());
      else fill(right, empty(), strip());
    };
    tick();
    poll = setInterval(tick, 1000);
  };
  async function start() {
    const body = { loader: st.loader, minecraft: st.minecraft, seed: seed.value.trim(), level_type: type.value, structures: true,
      radius: Number(size.value), mods: [...st.mods].filter(([, m]) => m.explicit).map(([k]) => k), channels: earlyChannels(), datapacks: setupDatapacks() };
    const r = await act(() => api("/api/hub/preview", { method: "POST", body }), null);
    if (!r) return;
    st.previewJob = r.id;
    if (!seed.value.trim()) toast(`A random seed: ${r.seed}`);
    watch();
  }
  idle();

  const el = h("div", { class: "browse" },
    h("div", { class: "browse-left" },
      h("div", { class: "browse-filters" },
        h("div", { class: "row" }, h("strong", { class: "grow" }, "World generation"),
          st.loader ? h("span", { class: "tag" }, st.loader) : null,
          h("button", { class: "btn ghost small", onclick: () => host.close() }, "Close")),
        h("label", {}, "Seed", h("div", { class: "row" }, seed, dice)),
        h("div", { class: "row" }, type, size),
        noStructures,
        h("div", { class: "row" }, go, compare),
        h("h3", { class: "mt-s" }, plugins ? "World generation plugins" : "World generation mods"),
        moddable ? q : null),
      list,
      h("div", { class: "browse-footer" }, inServer)),
    right);
  return { el, start: () => {
    if (!st.loader) { fill(right, h("div", { class: "notice warn" }, "Pick a server type first (1. Server type)."));  go.disabled = true; }
    else if (st.previewJob) watch();
    else if (st.galleryJob) watchGallery();
    else if (st.galleryDone && st.galleryDone.maps.length) gallery(st.galleryDone);
    else if (st.previews.length) showMap(st.previews[0]);
    else fill(right, empty());
    search();
    countMods();
  }, stop: () => pager.stop() };
}

function browserPanel(params, host) {
  const kind = params.get("type") === "modpack" ? "modpack" : "mod";
  const target = params.get("target") || "setup";
  const loader = params.get("loader") || "";
  const noun = runsPlugins(loader) ? "plugin" : kind;
  const forPlayers = params.get("side") === "client";  // the Friends page: mods for players' computers
  // One mod list: every mod in one search, each saying where it goes (Server, Players, Both).
  const anySide = kind === "mod" && !forPlayers;
  const base = target === "setup" ? "/api/hub/browse" : `/api/servers/${encodeURIComponent(target)}/browse`;
  const st = { q: "", source: "modrinth", sort: "relevance", category: "", env: "", version: params.get("version") || "",
    selected: new Map(), active: null, early: false, hidden: 0, earlyHidden: 0, addedHidden: 0 };
  // Mods already on the server or in friends' mods ("source:id" or "source:slug"): left out of the results.
  let added = new Set();
  const isAdded = (m) => added.has(`${m.source}:${m.id}`) || (!!m.slug && added.has(`${m.source}:${m.slug}`));
  const loadAdded = async () => {
    if (kind !== "mod") return;
    if (target === "setup") { added = setupAddedKeys(); return; }
    const r = await api(`/api/servers/${encodeURIComponent(target)}/browse/added`).catch(() => null);
    added = new Set((r && r.keys) || []);
  };
  const earlyBox = h("input", { type: "checkbox", onchange: (e) => { st.early = e.target.checked; search(); } });
  const earlyRow = kind === "mod" && !forPlayers ? h("label", { class: "row small early-opt", title: EARLY_WARNING }, earlyBox,
    h("span", {}, "Also show mods with only alpha/beta builds (less stable)")) : null;
  const list = h("div", { class: "browse-results" });
  const details = h("div", { class: "browse-right" }, h("p", { class: "empty" }, `Pick a ${noun} on the left to read about it here.`));
  const count = h("span", { class: "grow muted small" });
  const addBtn = h("button", { class: "btn primary" + (kind === "modpack" ? " hidden" : ""), disabled: true }, `Add selected ${noun}s`);
  guardLeave(addBtn, () => st.selected.size > 0);  // picked, not added yet
  const q = h("input", { type: "search", placeholder: `Search ${noun}s…`, "aria-label": "Search" });
  const sort = h("select", { "aria-label": "Sort by" }, [["relevance", "Best match"], ["downloads", "Most downloaded"],
    ["follows", "Most followed"], ["newest", "Newest"], ["updated", "Recently updated"]].map(([v, l]) => h("option", { value: v }, l)));
  const source = h("select", { "aria-label": "Source" }, h("option", { value: "modrinth" }, "Modrinth"),
    (kind === "mod" || kind === "modpack") && noun !== "plugin" && !forPlayers ? h("option", { value: "curseforge" }, "CurseForge") : null,
    kind === "mod" && noun === "plugin" && !forPlayers ? h("option", { value: "hangar" }, "Hangar (PaperMC)") : null);
  // Modrinth's environment tags: where each mod runs (every mod, or one side's).
  const envSel = kind === "mod" && noun !== "plugin" ? h("select", { "aria-label": "Runs on", title: "Where the mods run (Modrinth's environment tags)" },
    forPlayers ? [["", "Client-side and both"], ["only", "Client-side only"], ["both", "Both (client and server)"]].map(([v, l]) => h("option", { value: v }, l))
      : [["", "All sides"], ["server", "Server only"], ["players", "Players only"], ["both", "Both"]].map(([v, l]) => h("option", { value: v }, l))) : null;
  // Where it will go once added; CurseForge doesn't say (a guess: Both).
  const envTag = (m) => kind !== "mod" || noun === "plugin" ? null
    : m.environment ? sideTag({ server: "server", client: "players", both: "both" }[m.environment] || "both")
      : m.source === "curseforge" ? sideTag("both", { guessed: true }) : null;
  let cfKey = null;  // whether a CurseForge API key is set (asked once)
  const category = h("select", { "aria-label": "Category" }, h("option", { value: "" }, "All categories"));
  const version = h("input", { value: st.version, placeholder: "Any version", "aria-label": "Minecraft version", class: "narrow" });
  let timer;

  const fmtNum = (n) => n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(n);
  // What a ticked mod brings along (the page adds those too).
  const needs = async (m) => {
    if (m.source !== "modrinth" || m.deps || forPlayers || m.environment === "client") return;
    const reqBase = target === "setup" ? "/api/hub/mods/requires" : `/api/servers/${encodeURIComponent(target)}/mods/requires`;
    const p = new URLSearchParams({ id: m.id });
    if (m.channel && m.channel !== "release") p.set("channel", m.channel);
    if (target === "setup" && loader) p.set("loader", loader);
    if (st.version || target === "setup") p.set("version", st.version);
    const r = await api(`${reqBase}?${p}`).catch(() => null);
    if (!r) return;
    m.deps = r.deps.map((d) => d.name);
    m.bad = r.compatible ? "" : r.reason;
    updateFooter();
  };
  const updateFooter = () => {
    const n = st.selected.size;
    const extra = [...new Set([...st.selected.values()].flatMap((m) => m.deps || []))];
    const bad = [...st.selected.values()].filter((m) => m.bad);
    count.textContent = kind === "modpack" ? (st.active ? "" : "Pick a modpack to see its versions.")
      : n ? `${n} selected: ${[...st.selected.values()].map((m) => m.name).slice(0, 3).join(", ")}${n > 3 ? "…" : ""}` +
        (extra.length ? ` · also adds ${extra.join(", ")} (needed)` : "") + (bad.length ? ` · ⚠ ${bad.map((m) => m.bad).join("; ")}` : "")
        : `Tick the ${noun}s you want.`;
    addBtn.disabled = kind === "modpack" ? true : n === 0;
  };
  // CurseForge only answers apps with an API key (free); explain and take one here.
  const keyPanel = () => {
    const input = h("input", { type: "password", placeholder: "Paste your CurseForge API key", autocomplete: "off", "aria-label": "CurseForge API key" });
    const save = h("button", { class: "btn primary", onclick: async () => {
      save.disabled = true;
      try {
        await api("/api/hub/curseforge", { method: "POST", body: { key: input.value } });
        cfKey = true;
        toast("CurseForge key saved. It works for all your servers.");
        loadCategories();
        search();
      } catch (e) { if (!(e instanceof Unauthorized)) toast(e.message, true); save.disabled = false; }
    } }, "Save key");
    fill(list, h("div", { class: "notice key-panel" },
      h("strong", {}, "CurseForge needs an API key"),
      h("p", { class: "small" }, "CurseForge only lets apps search it with a key. It's free and takes a minute:"),
      h("ol", { class: "small" },
        h("li", {}, "Open ", h("a", { href: "https://console.curseforge.com/", target: "_blank", rel: "noopener noreferrer" }, "console.curseforge.com ↗"), " and sign in (a CurseForge or Google account works)."),
        h("li", {}, "Go to ", h("strong", {}, "API keys"), " and copy your key."),
        h("li", {}, "Paste it here. Craft Conductor checks it with CurseForge and keeps it in Craft Conductor settings.")),
      h("div", { class: "row" }, input, save)));
  };
  // The results keep coming as the list scrolls (pager.js): each change of words or filters
  // starts again from the first page.
  const query = () => {
    const p = new URLSearchParams({ type: kind, q: st.q, source: st.source, sort: st.sort });
    if (st.category) p.set("category", st.category);
    if (st.early) p.set("early", "1");
    if (forPlayers) p.set("side", "client");
    else if (anySide && noun !== "plugin") p.set("side", "any");
    if (st.env && st.source === "modrinth") p.set("env", st.env);
    p.set("version", st.version);
    if (loader) p.set("loader", loader);
    return p;
  };
  const pager = searchPager({
    list,
    url: `${base}/search`,
    row: (m) => resultRow(m),
    leaveOut: isAdded,
    empty: () => h("p", { class: "empty" }, "Nothing found. Try other words or fewer filters."),
    onPage: (r, first) => {
      st.hidden = (first ? 0 : st.hidden) + (r.hidden || 0);
      st.earlyHidden = (first ? 0 : st.earlyHidden) + (r.early_hidden || 0);
      st.addedHidden = (first ? 0 : st.addedHidden) + (r.left_out || 0);
      hiddenNote();
    },
    failed: (e) => !(e instanceof Unauthorized),
  });
  const search = async () => {
    if (st.source === "curseforge") {
      if (cfKey === null) cfKey = (await api("/api/hub/curseforge").catch(() => ({ set: false }))).set;
      if (!cfKey) { pager.stop(); keyPanel(); updateFooter(); return; }
    }
    st.hidden = st.earlyHidden = st.addedHidden = 0;
    pager.search(query());
    updateFooter();
  };
  // Search results the chosen version can't run, and mods already added, are left out; say so
  // (counting every batch).
  const hiddenNote = () => {
    const where = `${loader ? loader + " " : ""}Minecraft ${st.version}`;
    const builds = st.version && (st.hidden || st.earlyHidden);
    pager.head.replaceChildren(...(builds || st.addedHidden ? [h("p", { class: "muted small hidden-note" },
      st.addedHidden ? `${st.addedHidden} already added, hidden. ` : "",
      builds && st.hidden ? `${st.hidden} result(s) hidden: no build for ${where}. ` : "",
      builds && st.earlyHidden ? [`${st.earlyHidden} only ${st.earlyHidden === 1 ? "has" : "have"} alpha/beta builds. `,
        h("button", { class: "link-btn", onclick: () => { earlyBox.checked = st.early = true; search(); } }, "Show them")] : null)] : []));
  };
  const resultRow = (m) => {
    const key = `${m.source}:${m.id}`;
    const box = kind === "mod" ? h("input", { type: "checkbox", checked: st.selected.has(key), "aria-label": `Select ${m.name}`,
      onclick: (e) => e.stopPropagation(),
      onchange: (e) => { if (e.target.checked) { st.selected.set(key, m); needs(m); } else st.selected.delete(key); updateFooter(); } }) : null;
    return h("div", { class: "result" + (st.active === key ? " active" : ""), tabindex: "0", role: "button",
      onclick: () => showDetails(m), onkeydown: (e) => { if (e.key === "Enter") showDetails(m); } },
      box || h("span"),
      m.icon ? h("img", { src: m.icon, alt: "", loading: "lazy", referrerpolicy: "no-referrer" }) : h("div", { class: "noicon" }),
      h("div", { class: "info" },
        h("div", { class: "name" }, m.name, m.author ? h("span", { class: "muted small" }, ` by ${m.author}`) : null, " ", channelTag(m.channel), " ", envTag(m)),
        h("div", { class: "desc" }, m.summary),
        h("div", { class: "muted small" }, `⬇ ${fmtNum(m.downloads)}`, m.follows ? ` · ♥ ${fmtNum(m.follows)}` : "",
          m.updated ? ` · updated ${new Date(m.updated).toLocaleDateString()}` : "")));
  };
  // A row's tick and highlight, changed in place (the list isn't drawn again).
  const tick = (key) => {
    const box = pager.el(key) && pager.el(key).querySelector("input[type=checkbox]");
    if (box) box.checked = st.selected.has(key);
  };
  const highlight = (key) => {
    list.querySelectorAll(".result.active").forEach((el) => el.classList.remove("active"));
    if (pager.el(key)) pager.el(key).classList.add("active");
  };
  const showDetails = async (m) => {
    st.active = `${m.source}:${m.id}`;
    highlight(st.active);
    el.classList.add("showing");  // (a phone: the mod's page over the list)
    fill(details, toList(), h("p", { class: "empty" }, `Loading ${m.name}…`));
    const p = await api(`${base}/project?source=${m.source}&id=${encodeURIComponent(m.id)}`).catch((e) => { toast(e.message, true); return null; });
    if (!p || st.active !== `${m.source}:${m.id}`) return;
    const key = `${p.source}:${p.id}`;
    const pick = kind === "mod" ? h("button", { class: "btn" + (st.selected.has(key) ? "" : " primary"), onclick: () => {
      if (st.selected.has(key)) st.selected.delete(key); else { st.selected.set(key, m); needs(m); }
      pick.classList.toggle("primary", !st.selected.has(key));
      pick.textContent = t(st.selected.has(key) ? "✓ Selected" : "Select");
      tick(key); updateFooter();
    } }, st.selected.has(key) ? "✓ Selected" : "Select") : null;
    const versionSel = kind === "modpack" && p.versions.length ? h("select", { "aria-label": "Modpack version" },
      p.versions.map((v) => h("option", { value: v.id }, `${v.name} · Minecraft ${v.minecraft.join(", ")} · ${v.loaders.join(", ")}`))) : null;
    // The pack is read (downloaded, its mods looked up) while the browser stays open, which takes
    // a while for a big one; setup comes back once it's loaded, with the pack's own loader and
    // Minecraft version (a CurseForge file's tags often leave the loader out: RLCraft doesn't say Forge).
    const usePack = kind === "modpack" ? h("button", { class: "btn primary", disabled: !versionSel, onclick: async () => {
      const v = p.versions.find((x) => x.id === versionSel.value);
      usePack.disabled = versionSel.disabled = true;
      usePack.textContent = t("Loading modpack…");
      toast(`Loading ${p.name}: please wait until the modpack is loaded`);
      const info = await api(`/api/hub/modpack/preview?version=${encodeURIComponent(v.id)}`).catch((err) => {
        if (!(err instanceof Unauthorized)) toast(err.message, true);
        return null;
      });
      usePack.disabled = versionSel.disabled = false;
      usePack.textContent = t("Use this modpack");
      if (!info || !usePack.isConnected) return;  // (failed, or another pack was opened meanwhile)
      const tagged = v.loaders.find((l) => ["fabric", "neoforge", "forge", "quilt"].includes(l));
      const pack = { project: p.id, source: p.source, version_id: v.id, name: p.name, version: v.name, icon: p.icon,
        minecraft: info.minecraft || v.minecraft[0] || "", loader: info.loader || tagged || "vanilla" };
      if (host) host.pickPack(pack, info);
      else {
        setupChoosePack(pack);
        Object.assign(setupState, { loader: pack.loader, minecraft: pack.minecraft });
        loadSetupModpack(pack, info);
        location.hash = "#new";
      }
    } }, "Use this modpack") : null;
    fill(details, toList(),
      h("div", { class: "browse-head" },
        p.icon ? h("img", { src: p.icon, alt: "", referrerpolicy: "no-referrer" }) : h("div", { class: "noicon" }),
        h("div", { class: "grow" }, h("h2", {}, p.name), h("div", { class: "muted" }, p.summary),
          h("div", { class: "muted small" }, `⬇ ${fmtNum(p.downloads)}`, p.follows ? ` · ♥ ${fmtNum(p.follows)}` : "",
            p.license ? ` · ${p.license}` : "", p.updated ? ` · updated ${new Date(p.updated).toLocaleDateString()}` : "")),
        h("div", { class: "row" }, pick,
          h("a", { class: "btn ghost", href: p.url, target: "_blank", rel: "noopener noreferrer" }, `Open on ${p.source === "curseforge" ? "CurseForge" : "Modrinth"} ↗`))),
      kind === "modpack" ? h("div", { class: "card mt-s" }, h("label", {}, "Version", versionSel || h("p", { class: "empty" }, "No versions.")),
        h("p", { class: "muted small" }, "The new server is set up with this pack's Minecraft version, mod loader, server mods and configs, and stays on that Minecraft version." +
          (p.source === "curseforge" ? " CurseForge packs don't say which mods are only for players: when the author publishes a server pack, the mods it leaves out go in your friends' download instead." : "")),
        h("div", { class: "row mt-s" }, usePack)) : null,
      p.categories.length ? h("div", { class: "mt-s" }, p.categories.map((c) => h("span", { class: "tag" }, c))) : null,
      p.gallery.length ? h("div", { class: "gallery mt" }, p.gallery.map((g) => h("a", { href: g.url, target: "_blank", rel: "noopener noreferrer" },
        h("img", { src: g.url, alt: g.title || "", loading: "lazy", referrerpolicy: "no-referrer" })))) : null,
      Object.keys(p.links).length ? h("div", { class: "row mt-s small" }, Object.entries(p.links).map(([k, v]) =>
        h("a", { href: v, target: "_blank", rel: "noopener noreferrer" }, k.replace("_url", "").replace(/^./, (x) => x.toUpperCase()) + " ↗"))) : null,
      h("div", { class: "mt" }, richText(p.body, p.body_format)));
    details.scrollTop = 0;
  };

  addBtn.addEventListener("click", async () => {
    const mods = [...st.selected.values()].map((m) => ({ source: m.source, id: m.id, slug: m.slug, name: m.name,
      environment: m.environment, channel: m.channel && m.channel !== "release" ? m.channel : null }));
    if (!(await confirmEarly(mods))) return;
    if (forPlayers && target === "setup") {  // a new server: kept with the setup form until it's created
      for (const m of mods) {
        const key = m.slug || m.id;
        setupState.clientMods.set(key, m.name);
        setupState.clientMeta.set(key, { channel: m.channel, environment: m.environment });
      }
      setupState.friends = true;
      toast(`Added ${mods.map((m) => m.name).join(", ")} to your friends' download`);
      // The ones that also run on the server go in the server's mods too, with what they need.
      for (const m of mods.filter((x) => x.environment === "both" && !setupHasServerMod(setupModKey(x)))) {
        const needs = await setupAddAlsoOnServer(setupModKey(m), m.name, m.channel);
        toast(alsoOnServerMessage(m.name, needs));
      }
      if (host) host.changed(); else location.hash = "#new";
      return;
    }
    if (forPlayers) {  // extras in the friends' download (their dependencies come along there)
      const cur = await api(`/api/servers/${encodeURIComponent(target)}/client`).catch(() => null);
      if (!cur) return;
      const r = await act(() => api(`/api/servers/${encodeURIComponent(target)}/client`, { method: "POST",
        body: { mods: [...new Set([...cur.mods, ...mods.map((m) => m.slug || m.id)])],
          // (early builds agreed to here hold for the friends' download and the server's copy too, #165)
          channels: Object.fromEntries(mods.filter((m) => m.channel && m.channel !== "release").map((m) => [m.slug || m.id, m.channel])) } }),
        `Added ${mods.map((m) => m.name).join(", ")} for players`);
      if (r) announceAlsoOnServer(r);
      if (r && host) host.changed();
      return;
    }
    if (target === "setup") {
      if (host) { host.addMods(mods); return; }
      setupAddFromBrowser(mods);
      location.hash = "#new";
      return;
    }
    let r = await act(() => api(`/api/servers/${encodeURIComponent(target)}/mods/add-many`, { method: "POST", body: { mods } }));
    if (!r) return;
    r = await addManyEarly(target, mods, r);
    toast(`Added ${r.added.length} mod(s)` + (r.skipped.length ? `; skipped ${r.skipped.map((x) => `${x.name} (${x.reason})`).join(", ")}` : ""), r.skipped.length > 0);
    if ((r.players || []).length) toast(`${listNames(r.players)}: ${t("Players")}. ${t("Only players' computers run it: it's in friends' download.")}`);
    announceForPlayers(r);
    const ticked = [...st.selected.entries()];
    st.selected.clear(); updateFooter();
    for (const [key, m] of ticked) {  // the ones added leave the list (still open on its own page)
      if (!r.added.includes(m.name)) { tick(key); continue; }
      added.add(key);
      if (pager.el(key)) { pager.el(key).remove(); st.addedHidden++; }
    }
    hiddenNote();
    if (host) host.changed();
  });
  q.addEventListener("input", () => { st.q = q.value.trim(); clearTimeout(timer); timer = setTimeout(() => search(), 350); });
  sort.addEventListener("change", () => { st.sort = sort.value; search(); });
  source.addEventListener("change", () => {
    st.source = source.value; st.category = "";
    if (envSel) envSel.classList.toggle("hidden", st.source !== "modrinth");  // CurseForge has no such tags
    loadCategories(); search();
  });
  category.addEventListener("change", () => { st.category = category.value; search(); });
  if (envSel) envSel.addEventListener("change", () => { st.env = envSel.value; search(); });
  version.addEventListener("change", () => { st.version = version.value.trim(); search(); });
  const loadCategories = async () => {
    const r = await api(`${base}/categories?type=${kind}&source=${st.source}`).catch(() => null);
    fill(category, h("option", { value: "" }, "All categories"), r ? r.categories.map((c) => h("option", { value: c.id }, c.name)) : []);
  };

  // On a phone the results get the screen (#331): the filters other than the search fold into Filters, the
  // Add selected bar stays at the bottom, and a mod's page opens over the list (Back to the list).
  const phoneWide = window.matchMedia("(max-width: 760px)");
  const filters = h("details", { class: "browse-more", open: !phoneWide.matches }, h("summary", {}, "Filters"),
    h("div", { class: "browse-more-rows" },
      h("div", { class: "row" }, source, sort),
      envSel ? h("div", { class: "row" }, envSel) : null,
      h("div", { class: "row" }, category, version),
      earlyRow));
  phoneWide.addEventListener("change", () => { if (filters.isConnected && !phoneWide.matches) filters.open = true; });
  const el = h("div", { class: "browse mod-browser" },
    h("div", { class: "browse-left" },
      h("div", { class: "browse-filters" },
        h("div", { class: "row" }, h("strong", { class: "grow" }, forPlayers ? "Mods for players" : { modpack: "Modpacks", plugin: "Plugins", mod: "Mods" }[noun]),
          loader ? h("span", { class: "tag" }, loader) : null,
          host ? null : h("a", { class: "btn ghost small", href: target === "setup" ? "#new" : `#s/${target}/mods` }, "Back")),  // (in a side pane: its "Back to …" bar)
        q,
        filters),
      list,
      h("div", { class: "browse-footer" }, count, addBtn)),
    details);
  const toList = () => h("button", { type: "button", class: "btn small browse-back", onclick: () => {
    el.classList.remove("showing");
    const active = list.querySelector(".result.active");
    if (active) active.focus();
  } }, "← Back to the list");
  return { el, start: () => { q.focus(); loadCategories(); loadAdded().then(search); }, stop: () => pager.stop() };
}

// ------------------------------------------------------------ advanced settings
// Every other server.properties setting, grouped; edits `values` (key -> string) in place.
const WORLD_CARD_PROPS = ["level-seed", "level-type", "generate-structures", "hardcore"];
function propsEditor(schema, values) {
  const pretty = (c) => c.replace(/^minecraft:/, "").replace(/_/g, " ").replace(/^./, (x) => x.toUpperCase());
  const field = (p) => {
    const set = (v) => { values[p.key] = String(v); };
    const hint = p.help ? h("span", { class: "muted small" }, p.help) : null;
    if (p.kind === "bool") {
      return h("label", { class: "row prop-bool" },
        h("input", { type: "checkbox", checked: values[p.key] === "true", onchange: (e) => set(e.target.checked) }),
        h("span", {}, p.label, hint ? h("br") : null, hint));
    }
    let input;
    if (p.kind === "int") input = h("input", { type: "number", min: p.min, max: p.max, value: values[p.key], oninput: (e) => set(e.target.value) });
    else if (p.kind === "choice") {
      input = h("select", { onchange: (e) => set(e.target.value) }, p.choices.map((c) => h("option", { value: c }, pretty(c))));
      input.value = values[p.key];
    } else input = h("input", { value: values[p.key], maxlength: p.max_len || null, oninput: (e) => set(e.target.value) });
    return h("label", {}, p.label, input, hint);
  };
  const groups = [...new Set(schema.map((p) => p.group))];
  return h("div", { class: "props" }, groups.map((g) => h("fieldset", {},
    h("legend", {}, g), h("div", { class: "grid" }, schema.filter((p) => p.group === g).map(field)))));
}
// Only the settings that differ from `base`, so untouched ones keep Minecraft's own defaults.
function changedProps(values, base) {
  return Object.fromEntries(Object.entries(values).filter(([k, v]) => v !== base[k]));
}

// ------------------------------------------------------------------ help
// The router guide: shown on the Help page, and under a new server's progress (friends
// outside your home can only join once the router passes Minecraft's port to this computer).
function routerHelp(opts = {}) {
  const mc = opts.port || 25565;
  const share = opts.sharePort || ((hubInfo && hubInfo.share && hubInfo.share.port) || 8766);
  const ip = opts.lanIp || (hubInfo && hubInfo.share && hubInfo.share.lan_ip) || "this computer's address";
  return h("div", { class: "help-router" },
    h("p", {}, "Friends on your home Wi-Fi can join straight away. Friends ", h("strong", {}, "anywhere else"),
      " reach your server through your router, which has to be told to pass Minecraft's port on to this computer. That's called ",
      h("strong", {}, "port forwarding"), ", and you set it up once:"),
    h("div", { class: "notice" }, h("strong", {}, "Let Craft Conductor try first: "), "many routers can do it by themselves (UPnP). Switch on ",
      h("a", { href: "#craft-conductor" }, "Craft Conductor settings → Connections → Sharing with friends → Router → Automatic port forwarding (UPnP)"),
      " and Craft Conductor says whether it worked. If it didn't, or you'd rather not, do it by hand:"),
    h("div", { class: "notice warn small" }, h("strong", {}, "Before you open a port: "), REACH_TEXT.router,
      " Can't, or would rather not? Choose playit.gg under Friends outside your home, on the server's Friends page."),
    h("p", { class: "small muted" }, "Choosing Open a port on my router there makes Craft Conductor pick the port (not 25565, which bots try first) and say which one to forward. Never forward the control panel's port."),
    h("img", { class: "help-img", src: "/help-network.svg", alt: "A friend on the internet connects to your router, which forwards port " + mc + " to this computer." }),
    h("ol", { class: "steps" },
      h("li", {}, "Give this computer a fixed address on your network, so the rule keeps working: in the router's ", h("strong", {}, "LAN / DHCP"),
        " settings, look for ", h("em", {}, "address reservation"), " or ", h("em", {}, "static lease"), ` and reserve ${ip} for it.`),
      h("li", {}, "Open your router's page in a browser. It's usually ", h("code", {}, "http://192.168.0.1"), " or ", h("code", {}, "http://192.168.1.1"),
        ", and the address and admin password are often on a sticker on the router."),
      h("li", {}, "Find ", h("strong", {}, "Port Forwarding"), ". Routers also call it Virtual Server, NAT, Port Mapping, or Applications & Gaming."),
      h("li", {}, "Add a rule: protocol ", h("strong", {}, "TCP"), ", external and internal port ", h("strong", {}, String(mc)),
        ", to ", h("strong", {}, ip), ". That's Minecraft."),
      h("li", {}, "If friends download their setup from you over the internet, add a second rule for port ", h("strong", {}, String(share)),
        " the same way. Craft Conductor only answers on it while an invite link works (a week at most)."),
      h("li", {}, "Save, then test: ask a friend (or use your phone with Wi-Fi off) to connect.")),
    h("img", { class: "help-img", src: "/help-router.svg", alt: "An example port forwarding rule: Minecraft, TCP, port " + mc + ", to this computer's address." }),
    h("div", { class: "notice warn" }, h("strong", {}, "Every router is different. "),
      "The menus and names above are typical, not exact. If you can't find the setting, check your router's manual or its maker's support site ",
      "(search for your router's model and “port forwarding”), or ask your internet provider. Some providers share one public address between ",
      "customers (called CGNAT); port forwarding can't work then, and they may give you your own address if you ask."),
    h("p", { class: "muted small" }, `Only forward the ports above. Never forward the control panel's port (${location.port || (location.protocol === "https:" ? 443 : 80)}): to manage Craft Conductor from elsewhere, use `,
      h("button", { type: "button", class: "link-btn", onclick: openRemoteAccess }, "Remote access & phones"), " instead."));
}

// A picture of a screen (webui/screenshots: example servers, retaken by tests/test_screenshots.py),
// with what it shows underneath. Pressing it opens it full size. (A phone's screen is shown narrow.)
function screenshot(name, caption) {
  const src = `/screenshots/${name}.png`;
  return h("figure", { class: "help-shot" },
    h("a", { href: src, target: "_blank", rel: "noopener noreferrer", title: "Open it full size",
      onclick: (e) => { if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return; e.preventDefault(); e.stopPropagation(); showPicture(src, caption); } },
      h("img", { class: "help-img" + (name.startsWith("phone") ? " narrow" : ""), src, alt: caption, loading: "lazy" })),
    h("figcaption", { class: "muted small" }, caption));
}

// A picture full size, over everything (Close, Escape or a press beside it closes it).
function showPicture(src, caption) {
  const close = () => back.remove();
  const back = h("div", { class: "modal-backdrop picture-view", onclick: (e) => { if (e.target === back || e.target.classList.contains("picture-scroll")) close(); } },
    h("figure", { class: "picture-box", role: "dialog", "aria-modal": "true", "aria-label": caption },
      h("div", { class: "picture-scroll" }, h("img", { src, alt: caption })),
      h("figcaption", { class: "row" }, h("span", { class: "grow" }, caption),
        h("a", { class: "btn small ghost", href: src, target: "_blank", rel: "noopener noreferrer" }, "Open in a new tab ↗"),
        h("button", { type: "button", class: "btn small", onclick: close }, "Close"))));
  document.body.append(back);
}

const HELP = [
  ["navigation", "Finding your way", () => [
    h("p", {}, "Help at the top of every page, or F1, opens the help for that page beside it. Contents shows any other part of the manual."),
    h("p", {}, "Help and User manual in the menu open over your page. Close Help or Escape takes you back, with what you typed still there."),
    h("p", {}, "Craft Conductor settings are grouped into Appearance, Sounds & notifications, Sign-in & security, Connections, and About & updates. A small red dot on Craft Conductor settings and About & updates means a Craft Conductor update is waiting: press Check for Craft Conductor updates to install it (Later only stops the message from appearing by itself until Craft Conductor restarts)."),
    h("p", {}, "To remove Craft Conductor from this computer, use ", h("strong", {}, "Uninstall Craft Conductor…"),
      " under About & updates (in a browser on this computer), or ", h("code", {}, "craft-conductor uninstall"),
      ". It shows what goes first. Your servers, backups, exports and games stay unless you tick them. Without the backup lock key, the locked parts of backups won't open."),
    screenshot("craft-conductor-settings", "Craft Conductor settings: pick a section on the left."),
    h("p", {}, "Update readiness uses green for releases, yellow for early builds, red for missing builds and gray when compatibility could not be checked. Check Minecraft … prepares an update for the selected version, even when Settings says to stay on the current version; Check now follows that setting. A Minecraft upgrade waits for unverified local files. World-generation mods bring their required mods; if one only has an early build, adding it asks you first. A web map you added (BlueMap or Dynmap) counts like any other mod, and Add BlueMap / Add Dynmap on the World page only appear for a map that has a build for the server's Minecraft."),
    h("p", {}, "Bedrock setup checks both Geyser and Floodgate, and offers compatible early builds with a confirmation when releases are unavailable.")]],
  ["start", "Getting started", () => [
    h("p", {}, "Craft Conductor keeps your Minecraft servers running and up to date by themselves. Make a server under ", h("strong", {}, "New server"),
      ": pick the server type (Fabric, NeoForge, Forge, Quilt, Paper or plain Minecraft), the Minecraft version and your mods, then press ",
      h("strong", {}, "Create my server"), ". Craft Conductor downloads Java, Minecraft, the mod loader and the mods, and checks that the server starts. " +
      "The server is made on the Minecraft version you pick: if a mod, or a mod it needs, has no build for it on Modrinth or CurseForge, Craft Conductor says so and you decide what to change."),
    screenshot("new-server", "New server: start from a ready-made choice, or pick each step yourself."),
    h("p", {}, "Press ", h("strong", {}, "Start"), " when you want to play. In Minecraft, choose Multiplayer → Add Server and use this computer's address."),
    screenshot("dashboard", "A running server's Dashboard: how busy it is, who's on, and the live console."),
    h("p", {}, "The Dashboard's Connected Players card lists who's on. Press a player for more actions. Under the list, Whitelist picks who may join and Broadcast messages everyone."),
    h("p", {}, "On Paper, Purpur, Fabric, Quilt, NeoForge and Forge servers, ", h("strong", {}, "Show players' ping…"), " on the card adds each player's ping: Craft Conductor puts its own small helper on the server at the next restart, and players install nothing."),
    h("p", {}, "Something not working? Press ", h("strong", {}, "🩺 Check my setup"), " on the server's Dashboard: it checks the usual causes ",
      "(Java, memory, disk space, the port, the firewall) and says what to do. ", h("strong", {}, "Test from the internet"), " there checks friends outside your home can connect."),
    screenshot("check-my-setup", "Check my setup: each check with what to do, and a button where Craft Conductor can fix it."),
    h("p", {}, "To play on this computer too, press ", h("strong", {}, "Play on this computer"), " on the server's Dashboard: Craft Conductor sets up Minecraft here ",
      "with the server's mods (it says first whether this computer has the memory for both)."),
    h("p", {}, "Closing this browser tab doesn't stop Craft Conductor: servers keep running and jobs carry on. Open Craft Conductor again from its icon to come back; ",
      h("strong", {}, "Quit"), " (bottom left) stops everything."),
    h("p", {}, "Servers, backups and exports each have a folder: Craft Conductor asks once where, after you choose your password. To keep them somewhere else later (another drive, say), use ",
      h("strong", {}, "Craft Conductor settings → Folders"), ": ", h("strong", {}, "Change…"), " moves what's there, each file copied and checked before the old one is deleted. ",
      h("strong", {}, "Import a server…"), " on the Servers page lists the exports in the exports folder.")]],
  ["friends", "Letting friends join", () => [
    h("p", {}, "On a server's ", h("strong", {}, "Friends"), " page, turn on the friends' download and send the link. Their copy of Craft Conductor sets up ",
      "the right Minecraft version and mods in their launcher, and adds your server to their list."),
    screenshot("friends", "The Friends page: a link for friends on your Wi-Fi, and one for everyone else."),
    screenshot("invite-page", "What your friend sees when they open the link."),
    screenshot("friend-setup", "Your friend's Craft Conductor sets up their launchers, and can ask you to let them in."),
    h("p", {}, "Friends who aren't on your Wi-Fi: pick how they join under ", h("strong", {}, "Friends outside your home"), " at the top of the Friends page. ",
      h("strong", {}, "playit.gg"), " (chosen at first) needs nothing opened on your router: the page walks you through getting its program, which is downloaded only when you press its button and checked before it opens. ",
      h("strong", {}, "Open a port on my router"), " says the risks first, then picks the port to forward. Either way the whitelist is on, and turning it off asks every time."),
    h("p", {}, "Links are shared, so anyone with one can use it: each stops working by itself after the time you pick (3 days unless you change it, a week at most), and ",
      h("strong", {}, "Stop these links"), " or ", h("strong", {}, "New links"), " stops it sooner. Friends who already set up keep playing; they need a new link to update."),
    h("p", {}, "Friends' mods are on the Mods page, in one list with the server's: each mod says where it goes (",
      h("strong", {}, "Server"), ", ", h("strong", {}, "Players"), " or ", h("strong", {}, "Both"), "), and one click changes it. Mods that run only on players' computers go to Players by themselves."),
    h("p", {}, "With Geyser enabled, Post to Discord also offers Bedrock internet and local links with the server address, port and joining instructions."),
    h("p", {}, "Friends outside your home also need the router set up (below).")]],
  ["router", "Router setup (port forwarding)", () => [routerHelp()]],
  ["mods", "Mods and updates", () => [
    h("p", {}, "Every mod you add is kept up to date. A new Minecraft version is only installed once every mod supports it; ",
      "the ", h("strong", {}, "Updates"), " tab says what it's waiting for (", h("strong", {}, "Show why"), ")."),
    screenshot("mods", "The Mods page: the mods you chose, and what's installed."),
    screenshot("update-readiness", "Show why: each mod in green (ready), yellow (only a beta build) or red (not yet)."),
    h("p", {}, "Before installing, use ", h("strong", {}, "🧪 Test these mods"), " to check that a set of mods works together."),
    h("p", {}, "Craft Conductor also looks inside the mod files after every change, the way the mod loader does before Minecraft starts, on the server and on players' computers. " +
      "A mod that wouldn't start makes ", h("strong", {}, "Manage Mods"), " glow: its row says what's wrong and offers a version that works. ",
      h("strong", {}, "Change version"), " on any mod lists its builds (release ones always, beta and alpha ones when you ask) and holds it at the one you pick; updates then leave it there. " +
      "Until the mods check out, a new server isn't created, an update isn't installed and friends' invites wait."),
    screenshot("mod-versions", "A players' mod that wouldn't start: the version that works, and Change version."),
    h("p", {}, h("strong", {}, "Modpacks"), " come from Modrinth or CurseForge (pick the source in the mod browser). The server runs the pack's own files and its build of the mod loader, so players on the pack can join. A CurseForge pack's mods that its official server pack leaves out only run on players' computers, so they go in your friends' download instead of on the server; without a server pack, Modrinth says which ones. " +
      "When the pack has a new version, ", h("strong", {}, "Updates → Look for a new version of the pack"), " shows what changes and ", h("strong", {}, "Update the pack"), " moves the server to it, with a backup first."),
    h("p", {}, h("strong", {}, "Make a modpack…"), " on the Mods page turns the server's mods into a file players open in their launcher: a Modrinth .mrpack or a CurseForge .zip. " +
      "It only links to the mod sites (no mod files, no config files), and names each mod it can't include, with why."),
    h("p", {}, "Mods that only run on players' computers stay off the server when Craft Conductor can tell (Modrinth says so, or another mod's file needs them only there), and go in your friends' download. " +
      "One that stops the server anyway moves to ", h("strong", {}, "Players"), " by itself, and the Dashboard says so. In ", h("strong", {}, "Manage Mods"),
      ", each mod's tag (", h("strong", {}, "Server"), ", ", h("strong", {}, "Players"), ", ", h("strong", {}, "Both"), ") changes where it goes."),
    h("p", {}, "Some CurseForge authors don't let other apps download their mods. A panel then slides open on the right with a ", h("strong", {}, "Download ↗"),
      " link for each: download the files from CurseForge and drag them onto ", h("strong", {}, "Drag mods that were downloaded here"),
      " at the bottom. Each file is checked against CurseForge's checksum. A new server's setup waits for them and carries on by itself."),
    h("p", {}, "Or just download them: while it waits, Craft Conductor finds them in this computer's Downloads folder by itself. Saved somewhere else? ",
      h("strong", {}, "Choose the folder…"), " opens a folder browser: ", h("strong", {}, "Always look here"), " or ", h("strong", {}, "Just this time"),
      ". Craft Conductor looks only for the files it's waiting for, copies them (they stay where they are) and checks each one against CurseForge's checksum.")]],
  ["crash", "When something goes wrong", () => [
    h("p", {}, "If a server won't start or crashes, Craft Conductor says which mod it suspects and writes a report. The message shows where it is ",
      "(in the server's ", h("code", {}, ".craft-conductor/logs"), " folder), and Minecraft's own log is in the server's ", h("code", {}, "logs/latest.log"), "."),
    screenshot("dashboard-problem", "A server that didn't start: what went wrong in plain words, with the fix Craft Conductor can make."),
    h("p", {}, "Every update makes a backup first and rolls back by itself if the new version doesn't start. Backups are on the ", h("strong", {}, "Backups"), " tab."),
    h("p", {}, "To keep a copy of the backups in Google Drive, Dropbox, OneDrive or S3-style storage, connect it once in ",
      h("strong", {}, "Craft Conductor settings → Folders → Cloud backups"), ", then tick ", h("strong", {}, "Also copy to"), " in each server's Backup settings. Signing in works from a phone too."),
    screenshot("backups", "Backups: each one checked, with what changed since the one before.")]],
  ["headless", "Running Craft Conductor on another computer", () => [
    h("p", {}, "Craft Conductor can run on a spare Linux computer or a Raspberry Pi (64-bit) with no screen, and you manage it from here in the browser. " +
      "The easy way: ", h("a", { href: "#new", onclick: (e) => { e.preventDefault(); openSshInstall(); } }, "New server → Headless install"),
      " opens SSH in a terminal and installs Craft Conductor there. Or, from your own computer (PowerShell on Windows, Terminal on a Mac or Linux), run one command, using that computer's user and address:"),
    screenshot("ssh-install", "New server → Headless install: its address and a user name, then Connect with SSH."),
    h("pre", { class: "log" }, 'ssh minecraft@192.168.1.50 "curl -fsSL https://raw.githubusercontent.com/silverWRX03/craft-conductor/main/packaging/install.sh | sh"'),
    h("p", {}, "It installs Craft Conductor there, starts it at boot, and prints the address to open and a one-time password. ",
      h("a", { href: "https://github.com/silverWRX03/craft-conductor/blob/main/docs/headless.md", target: "_blank", rel: "noopener noreferrer" }, "Step-by-step guide ↗"),
      " · ", h("a", { href: "https://github.com/silverWRX03/craft-conductor/blob/main/docs/docker.md", target: "_blank", rel: "noopener noreferrer" }, "Docker ↗"))]],
  ["remote", "Using Craft Conductor from your phone", () => [
    h("p", {}, "The hamburger menu at the top left opens navigation. Light / Dark and Classic / Modern are in Craft Conductor settings → Appearance → Look: Modern at first, and each person's own choice of Classic or Modern is remembered in this browser, apart from Light / Dark. The Dashboard shows CPU, RAM, server-volume Disk usage, Players and Performance in five cards, above the boxed Live console."),
    screenshot("phone", "The Dashboard on a phone."),
    h("p", {}, "Open ", h("button", { type: "button", class: "link-btn", onclick: openRemoteAccess }, "Remote access & phones"),
      ": set a strong password, allow other devices, and pair your phone by scanning a QR code (it works once, for five minutes). Until then, only this computer can open the control panel. Away from home (step 3): Tailscale keeps it private to your own devices and the people you share this computer with; Cloudflare's quick tunnel puts it on the internet for 4 hours. Both are free. Never forward the control panel's port on your router."),
    screenshot("remote-access", "Remote access & phones: a strong password, then pair your phone.")]],
  ["people", "Letting other people help", () => [
    h("p", {}, "Open ", h("button", { type: "button", class: "link-btn", onclick: () => isOwner() ? openPeople() : toast("Only the owner of this Craft Conductor can invite people.", true) }, "People"),
      " (Craft Conductor settings → Sign-in & security) and press Invite someone. Each person gets a one-time link, chooses their own username and password, and only sees the servers you give them. Pick a role for each server (Viewer, Moderator, Operator or Manager), or tick what they may do under Customize permissions. Risky permissions, like console commands, mods or restoring backups, are never in a role: you tick them on purpose."),
    h("p", {}, "Removing someone, or making them a new sign-in link, signs them out everywhere at once. Their phones are paired in Remote access & phones, and can do only what they can."),
    screenshot("people", "People: what each person may do on each server.")]],
  ["keyboard", "Keyboard, screen readers and display", () => [
    h("p", {}, "Everything works with the keyboard: Tab moves, Enter or Space presses, Escape closes a window. The first Tab reaches ",
      h("strong", {}, "Skip to main content"), ". Screen readers read out messages as they appear. Missed one? The bell at the top right keeps the last 100: Enter opens it, Escape closes it."),
    h("p", {}, h("strong", {}, "Look"), " (Light / Dark and Classic / Modern), bigger text, ", h("strong", {}, "High contrast"), " and ", h("strong", {}, "Less motion"), " are under ",
      h("a", { href: "#craft-conductor" }, "Craft Conductor settings"), " → Appearance."),
    screenshot("display", "Appearance: Look, language, size, contrast and motion.")]],
];

// The user manual (manual.md, part of Craft Conductor): the same text as on GitHub, shown here with a
// table of contents. Sections link within the page; printing gives a paper copy.
const MANUAL_ON_GITHUB = "https://github.com/silverWRX03/craft-conductor/wiki/Craft-Conductor-Manual";  // (the same manual, a page a section, with pictures)
// The pictures under each heading ("See this screen"): [picture, caption]. The wiki shows the same ones
// (IMAGES in packaging/wiki.py; test_wiki.py keeps the two lists the same).
const MANUAL_PICTURES = {
  "Getting started": [["sign-in", "Signing in the first time"], ["choose-password", "Choosing your own password"],
    ["choose-folders", "Then, once: where to keep your servers, backups and exports"]],
  "The guided setup": [["guided-setup", "The guided setup: New server one step at a time"]],
  "Creating a server": [["new-server", "New server"], ["mod-browser", "The mod browser"],
    ["map-preview", "World generation & map preview: a clean map, points of interest hidden"],
    ["manual-downloads", "Mods to download by hand: a link for each, and the box to drop them on"],
    ["folder-browser", "Saved somewhere else? Choose the folder… opens a folder browser"]],
  "On another computer (Linux, over SSH)": [["ssh-install", "Install on a Linux computer or rented server (SSH)"]],
  "Messages": [["question", "A question waits in the middle of the screen"], ["bell", "The bell: messages you may have missed, newest first"]],
  "Your servers": [["servers", "Your servers, and a modded single-player game"], ["import-list", "Import a server…: the exports in the exports folder"]],
  "Dashboard": [["dashboard", "The Dashboard of a running server"],
    ["dashboard-problem", "A server that didn't start: what went wrong, and the fix"]],
  "Connected Players": [["connected-players", "Connected Players: a row's actions open, and the Whitelist panel"]],
  "Performance": [["performance", "Performance, with the last hour's graph"]],
  "Check my setup": [["check-my-setup", "Check my setup"]],
  "Console": [["console", "The Live console on the Dashboard"]],
  "Players": [["players", "The Players page"], ["player-activity", "Player activity"]],
  "Mods": [["mods", "Installed mods"], ["mod-versions", "A players' mod that wouldn't start: the version that works, and Change version"]],
  "Updates": [["updates", "The Updates page, waiting for two mods"], ["update-readiness", "Show why: each mod, ready or not"]],
  "Schedule": [["schedule", "Running hours on a weekly timeline, and the maintenance tasks"]],
  "Backups": [["backups", "Backups, each checked, with what changed since the one before"]],
  "Java": [["java", "Java versions"]],
  "Settings": [["settings", "A server's settings"], ["web-map", "World tools and the web map"]],
  "Friends: playing with friends": [["friends-outside", "Friends outside your home: playit.gg, step by step"], ["friends", "Invite links on the Friends page"],
    ["discord-invite", "Posting Java and Bedrock invites to Discord"]],
  "For friends: joining a server": [["invite-page", "The invite page your friend opens"],
    ["friend-setup", "Craft Conductor setting up Minecraft on your friend's computer"]],
  "Remote access and phones": [["remote-access", "Remote access & phones"], ["phone", "On a phone"]],
  "People and what they may do": [["people", "People: what each person may do on each server"],
    ["person-edit", "Editing what someone may do: a role for each server, and Customize permissions"]],
  "Craft Conductor settings": [["craft-conductor-settings", "Craft Conductor settings: Connections"],
    ["display", "Appearance: Look, language, size, contrast and motion"],
    ["folders", "Folders: where files are kept, and where mods downloaded by hand are looked for"],
    ["update-available", "A Craft Conductor update is available"], ["update-dots", "About & updates: the red dots, and the update waiting"],
    ["updating", "Updating Craft Conductor, with the step it's on"], ["update-restarting", "Restarting Craft Conductor while the control panel is away"],
    ["update-failed", "An update that didn't work"], ["update-launch", "Another browser is offered the new version"]],
  "Removing Craft Conductor": [["uninstall", "Uninstall Craft Conductor: what happens to each part, and what goes too"]],
  "Troubleshooting": [["help", "Help, with its contents on the left"]],
};
views.manual = (target = $("#main")) => {
  const body = h("div", { class: "card manual" }, h("p", { class: "empty" }, "Loading the manual…"));
  const toc = h("nav", { class: "help-toc card" }, h("strong", {}, "Contents"));
  fill(target,
    h("div", { class: "row mb" }, h("h1", { class: "view-title grow" }, "User manual"),
      h("button", { class: "btn small", onclick: () => window.print() }, ccText("🖨 Print", "print")),
      h("a", { class: "btn small ghost", href: MANUAL_ON_GITHUB, target: "_blank", rel: "noopener noreferrer" }, "On the wiki, with pictures ↗")),
    toc, h("div", { class: "mt" }, body));
  fetch("/manual.md", { credentials: "same-origin" }).then((r) => r.ok ? r.text() : Promise.reject(new Error(r.statusText)))
    .then((md) => {
      const rich = richText(md, "markdown");
      rich.querySelector("h1") && rich.querySelector("h1").remove();  // the page has its own title
      const heads = [...rich.querySelectorAll("h2, h3")];
      heads.forEach((el, i) => { el.id = `manual-${i}`; });
      for (const heading of heads) {
        const pictures = MANUAL_PICTURES[heading.textContent.trim()];
        if (pictures) heading.after(h("details", { class: "manual-pictures" }, h("summary", {}, "See this screen"),
          pictures.map(([name, caption]) => screenshot(name, caption))));
      }
      fill(toc, h("strong", {}, "Contents"), h("ul", {}, heads.map((el) => h("li", { class: el.tagName === "H3" ? "sub" : null },
        h("a", { href: "#manual", onclick: (e) => { e.preventDefault(); el.scrollIntoView({ behavior: "smooth" }); } }, el.textContent)))));
      fill(body, rich);
      const jump = manualJump && heads.find((el) => el.tagName === "H2" && el.textContent.trim() === manualJump);
      manualJump = null;
      if (jump) jump.scrollIntoView();  // (from the help drawer's Open the full manual)
    })
    .catch((e) => fill(body, h("div", { class: "notice bad" }, `Couldn't load the manual (${e.message}). It's also on `,
      h("a", { href: MANUAL_ON_GITHUB, target: "_blank", rel: "noopener noreferrer" }, "GitHub ↗"), ".")));
  return {};
};

views.help = (target = $("#main")) => {
  fill(target, h("h1", { class: "view-title" }, "Help"),
    hubInfo && hubInfo.guide ? h("div", { class: "card mb row" }, h("div", { class: "grow" }, h("strong", {}, ccText("🧭 Guided setup", "compass", { inline: true })),
      h("div", { class: "muted small" }, "New server one step at a time, then how friends join.")),
      h("button", { class: "btn primary", onclick: startGuide }, "Guide me")) : null,
    h("div", { class: "notice mb" }, ccText("📖 Everything Craft Conductor does, step by step: ", "book", { inline: true }), h("a", { href: "#manual" }, h("strong", {}, "the user manual")), ". ",
      "Something wrong? ", h("a", { href: "https://github.com/silverWRX03/craft-conductor/issues/new/choose", target: "_blank", rel: "noopener noreferrer" }, "Report a bug ↗"),
      " · ", h("a", { href: "https://github.com/silverWRX03/craft-conductor/blob/main/CHANGELOG.md", target: "_blank", rel: "noopener noreferrer" }, "What's new ↗")),
    h("nav", { class: "help-toc card" }, h("strong", {}, "Contents"),
      h("ul", {}, HELP.map(([id, title]) => h("li", {}, h("a", { href: "#help", onclick: (e) => { e.preventDefault(); $(`#help-${id}`).scrollIntoView({ behavior: "smooth" }); } }, title))))),
    HELP.map(([id, title, body]) => h("section", { class: "card mt help-section", id: `help-${id}` }, h("h3", {}, title), body())));
  return {};
};

// ------------------------------------------------------------ remote access
// Using Craft Conductor from other devices: a strong password (never a PIN), then phones paired by
// scanning a QR code. A paired phone gets its own key and only the everyday controls.
function strongPassword(p) {
  return p.length >= 12 && /[A-Z]/.test(p) && /[a-z]/.test(p) && /[^A-Za-z0-9\s]/.test(p);
}
function passwordChecklist(input) {
  const rules = [["12 or more characters", (p) => p.length >= 12], ["an uppercase letter", (p) => /[A-Z]/.test(p)],
    ["a lowercase letter", (p) => /[a-z]/.test(p)], ["a special character (like ! ? # %)", (p) => /[^A-Za-z0-9\s]/.test(p)]];
  const list = h("ul", { class: "checklist small" });
  const update = () => fill(list, rules.map(([text, ok]) => h("li", { class: ok(input.value) ? "ok-text" : "muted" }, (ok(input.value) ? "✓ " : "• ") + text)));
  input.addEventListener("input", update);
  update();
  return list;
}
// A server on another computer: a Linux PC without a screen on this network, or a rented VPS, set up over SSH.
function sshInstallCard() {
  const draft = setupState.ssh || (setupState.ssh = { host: "", user: "", port: 22, rented: false, rentedTouched: false });
  const host = h("input", { value: draft.host, placeholder: "192.168.1.50", autocomplete: "off", spellcheck: "false", "aria-label": "Address" });
  const user = h("input", { value: draft.user, placeholder: "minecraft", autocomplete: "off", spellcheck: "false", "aria-label": "User name" });
  const port = h("input", { type: "number", value: draft.port, min: 1, max: 65535, class: "narrow", "aria-label": "SSH port" });
  const out = h("div", { class: "mt" });
  // A rented server (a VPS) is on the internet: its control panel stays private, reached through SSH.
  const rented = h("input", { type: "checkbox", checked: draft.rented });
  rented.addEventListener("change", () => { draft.rentedTouched = true; draft.rented = rented.checked; });
  const homeNetwork = (v) => /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.|127\.|169\.254\.|fd|fe80)/i.test(v) || !v.includes(".") || /\.(local|lan|home|internal)\.?$/i.test(v);
  host.addEventListener("input", () => {
    draft.host = host.value;
    if (!draft.rentedTouched) { rented.checked = !!host.value.trim() && !homeNetwork(host.value.trim()); draft.rented = rented.checked; }
  });
  user.addEventListener("input", () => { draft.user = user.value; });
  port.addEventListener("input", () => { draft.port = Number(port.value) || 22; });
  const body = () => ({ host: host.value.trim(), user: user.value.trim(), port: Number(port.value), rented: rented.checked });
  const openPanel = async (r) => {
    if (hubInfo && hubInfo.local) {
      const t = await api("/api/hub/remote-install/open", { method: "POST", body: { ...body(), tunnel: true } }).catch((e) => { toast(e.message, true); return null; });
      if (t) toast("An SSH window opened: sign in there, keep it open, then open the control panel.");
    }
  };
  const after = (r, opened) => r.rented ? fill(out,
    opened ? h("div", { class: "notice ok" }, h("strong", {}, "A terminal window opened. "),
      "Type the server's password there when asked (the first time, answer ", h("code", {}, "yes"), " to trust it). It installs Craft Conductor and shows a one-time password.") : null,
    h("p", { class: "small mt-s" }, opened ? "The command it runs:" : "Run this in a terminal on this computer (PowerShell on Windows):"),
    h("pre", { class: "log" }, r.command),
    h("div", { class: "notice mt-s" }, h("strong", {}, "A rented server's control panel stays private. "),
      "It isn't open to the internet: you reach it through SSH, an encrypted tunnel to this computer. Press ", h("strong", {}, "Open an SSH tunnel"),
      " (keep that window open while you use it), then ", h("strong", {}, "Open its control panel"), "."),
    h("div", { class: "row mt-s" },
      hubInfo && hubInfo.local ? h("button", { class: "btn small", onclick: () => openPanel(r) }, ccText("🔐 Open an SSH tunnel", "lock")) : null,
      h("a", { class: "btn small primary", href: r.panel, target: "_blank", rel: "noopener noreferrer" }, "Open its control panel ↗"),
      h("button", { class: "btn small ghost", onclick: () => navigator.clipboard.writeText(r.tunnel_command).then(() => toast("Tunnel command copied")) }, "Copy the tunnel command")),
    h("pre", { class: "log small" }, r.tunnel_command),
    h("p", { class: "muted small" }, "On the server, let players in through its firewall (and in your provider's firewall, if it has one): ",
      h("code", {}, "sudo ufw allow OpenSSH && sudo ufw allow 25565/tcp && sudo ufw allow 8766/tcp && sudo ufw enable"),
      ". Friends join at the server's own address. More in the rented servers guide."))
    : fill(out,
    opened ? h("div", { class: "notice ok" }, h("strong", {}, "A terminal window opened. "),
      "Type that computer's password there when asked (the first time, answer ", h("code", {}, "yes"),
      " to trust it). When it finishes it shows the control panel's address and a one-time password.") : null,
    h("p", { class: "small mt-s" }, opened ? "The command it runs:" : "Run this in a terminal on this computer (PowerShell on Windows):"),
    h("pre", { class: "log" }, r.command),
    h("div", { class: "row mt-s" },
      h("button", { class: "btn small", onclick: () => navigator.clipboard.writeText(r.command).then(() => toast("Command copied")) }, "Copy command"),
      h("a", { class: "btn small primary", href: r.panel, target: "_blank", rel: "noopener noreferrer" }, "Open its control panel ↗")),
    h("p", { class: "muted small" }, "Sign in there with the one-time password from the terminal; it asks you to choose your own. " +
      "Keep that address: that computer's servers are managed from its own control panel."));
  const openBtn = h("button", { class: "btn primary", type: "submit" }, ccText("🔐 Connect with SSH", "lock"));
  const submit = async (e) => {
    e.preventDefault();
    openBtn.disabled = true;
    const local = hubInfo && hubInfo.local;
    try {
      const r = await api(local ? "/api/hub/remote-install/open" : "/api/hub/remote-install", { method: "POST", body: body() });
      after(r, local);
    } catch (err) {
      if (!(err instanceof Unauthorized)) {
        // No terminal could be opened: still show the command to run by hand.
        const r = await api("/api/hub/remote-install", { method: "POST", body: body() }).catch(() => null);
        if (r) { toast(err.message, true); after(r, false); } else fill(out, h("div", { class: "notice bad" }, err.message));
      }
    }
    openBtn.disabled = false;
  };
  return h("section", { class: "card", id: "ssh-install", "aria-labelledby": "ssh-title" },
    h("h3", { id: "ssh-title" }, "Install on a Linux computer or rented server (SSH)",
      infoTip("Craft Conductor opens a terminal that installs it over SSH. You type your password into SSH, never into Craft Conductor. Use a normal user, not root (sudo adduser minecraft makes one).")),
    h("p", { class: "muted small" }, "Install Craft Conductor on a spare Linux PC, Raspberry Pi (64-bit), or VPS over SSH."),
    h("form", { onsubmit: submit },
      h("div", { class: "grid" },
        h("label", {}, "Address or hostname", host, h("span", { class: "muted small" }, "From your router or hostname -I")),
        h("label", {}, "Username", user, h("span", { class: "muted small" }, "Non-root Linux user")),
        h("label", {}, "SSH port", port)),
      h("label", { class: "row mt-s" }, rented, h("span", {}, "Rented VPS (keep control panel private behind SSH tunnel)")),
      h("div", { class: "row mt" }, openBtn)),
    out,
    h("p", { class: "muted small mt" }, "More in ",
      h("a", { href: "https://github.com/silverWRX03/craft-conductor/blob/main/docs/headless.md", target: "_blank", rel: "noopener noreferrer" }, "the headless guide ↗"), "."));
}
function openSshInstall() {
  setupState.setupTab = "headless";
  const btn = $("#main .setup-tab[data-tab=\"headless\"]");
  if (btn) {
    btn.click();
    const inp = $("#ssh-install input");
    if (inp) inp.focus();
    return;
  }
  location.hash = "#new";
}

function openRemoteAccess({ setup = currentName === "new" || currentName === "setup", onDone = null, doneLabel = "Continue" } = {}) {
  if ($("#remote")) return;
  const body = h("div", {});
  let timer = null;
  const close = () => { clearInterval(timer); $("#remote").remove(); };
  document.body.append(h("div", { class: "modal-backdrop", id: "remote", role: "dialog", "aria-modal": "true", "aria-labelledby": "remote-title" },
    h("div", { class: "modal remote" },
      h("div", { class: "row modal-head" }, h("h2", { id: "remote-title", class: "grow" }, "Remote access & phones"), h("button", { class: "btn ghost small", onclick: close }, "Close")),
      body)));
  const step = (n, title, ...kids) => h("section", { class: "remote-step" }, h("h3", {}, `${n}. ${title}`), ...kids);
  const load = async () => {
    const r = await api("/api/hub/remote").catch((e) => { fill(body, h("div", { class: "notice bad" }, e.message)); return null; });
    if (!r) return;
    if (!r.available) { fill(body, h("p", {}, "Remote access is part of Craft Conductor's server list. Start Craft Conductor by double-clicking it (or `craft-conductor start`).")); return; }
    if (setup && r.configured) setupState.remoteAfterCreate = true;
    // 1. a strong password
    let pw;
    if (r.strong) pw = h("p", { class: "ok-text" }, "✓ Your password is strong enough for remote access.");
    else {
      const p1 = h("input", { type: "password", autocomplete: "new-password", "aria-label": "New password" });
      const p2 = h("input", { type: "password", autocomplete: "new-password", "aria-label": "Repeat it" });
      const save = h("button", { class: "btn primary", onclick: async () => {
        if (!strongPassword(p1.value)) { toast(`The password needs ${r.rules}.`, true); return; }
        if (p1.value !== p2.value) { toast("The two passwords don't match", true); return; }
        const ok = await act(() => api("/api/auth/change", { method: "POST", body: { mode: "password", secret: p1.value } }), "Password changed");
        if (ok) load();
      } }, "Set password");
      pw = [h("p", { class: "small" }, r.mode === "pin" ? "PINs can't be used for remote access: they're too easy to guess. Choose a password:"
          : "Choose a strong password (PINs aren't allowed for remote access):"),
        h("div", { class: "grid" }, h("label", {}, "New password", p1), h("label", {}, "Repeat it", p2)), passwordChecklist(p1),
        h("div", { class: "row" }, save)];
    }
    // 2. other devices
    const toggle = h("input", { type: "checkbox", checked: r.configured, disabled: !r.strong && !r.configured, onchange: async (e) => {
      const ok = await act(() => api("/api/hub/network", { method: "POST", body: { enabled: e.target.checked } }));
      if (ok) {
        if (setup) {
          setupState.remoteAfterCreate = e.target.checked || ok.restart_needed;
          if (setupFollowup && setupFollowup.id === server && setupFollowup.phase === "creating")
            saveSetupFollowup({ ...setupFollowup, remote: setupState.remoteAfterCreate });
        }
        toast(setup && ok.restart_needed ? "Saved. Finish creating your server; phone setup comes next. Your work stays here." : "Saved");
      }
      load();
    } });
    const restartNote = r.configured !== r.running_on_network ? h("div", { class: "notice small mt-s" },
      setup ? "Finish creating your server first. Craft Conductor will apply remote access automatically, then return here for phone setup before Friends. Your setup and servers stay open."
        : ["Apply this change without closing Craft Conductor. Your servers and work stay open. ",
          h("button", { class: "btn small", onclick: async () => { await act(() => api("/api/hub/network/apply", { method: "POST" })); load(); } }, "Apply remote access")]) : null;
    // 3. away from home: Tailscale, or Cloudflare's quick tunnel for a few hours
    const away = [outsideChooser(r.strong, load)];  // (Use Tailscale changes the pairing addresses below too, #213)
    // HTTPS (optional)
    const cert = h("input", { value: r.tls_cert || "", placeholder: "Certificate file (.crt / .pem)", "aria-label": "Certificate file" });
    const key = h("input", { value: r.tls_key || "", placeholder: "Key file (.key / .pem)", "aria-label": "Key file" });
    const https = h("details", { class: "mt-s" }, h("summary", {}, `HTTPS (encryption) ${r.tls ? "· on" : "· optional"}`),
      h("p", { class: "small muted" }, "Tailscale already encrypts everything between your devices. To also serve the panel over HTTPS, " +
        "give Craft Conductor a certificate: with Tailscale, run `tailscale cert <this computer's name>` and enter the two files it makes."),
      h("div", { class: "grid" }, cert, key),
      h("div", { class: "row mt-s" }, h("button", { class: "btn", onclick: () => act(() => api("/api/hub/remote/tls", { method: "POST", body: { cert: cert.value, key: key.value } }),
        "Saved. Close and reopen Craft Conductor to switch to HTTPS.").then(load) }, "Save")));
    // 4. pair a phone
    const pairBox = h("div", { class: "pair-box" });
    const addr = h("select", { "aria-label": "Address the phone uses" }, r.addresses.map((a) => h("option", { value: a.host, "data-kind": a.kind }, a.label)));
    // Phones only install the app (and get notifications) from a secure address: say so for the others.
    const addrNote = h("div", { class: "small muted" });
    const hasSecure = r.addresses.some((a) => a.kind === "tailscale-https");
    const useTailscale = async () => {
      const res = await api("/api/hub/phone/tailscale", { method: "POST", body: { on: true } }).catch((e) => { toast(e.message, true); return null; });
      if (!res) return;
      if (res.ok) { toast("The secure Tailscale address is ready"); load(); return; }
      if (!res.enable_url) { toast(res.message, true); return; }
      fill(addrNote, "Tailscale needs HTTPS switched on for your account first (one click): ",
        h("a", { href: res.enable_url, target: "_blank", rel: "noopener noreferrer" }, "switch it on ↗"), ", then press the button again.", " ",
        h("button", { class: "btn small", onclick: useTailscale }, "Set up the secure Tailscale address"));
    };
    const noteAddr = () => {
      const secure = (addr.selectedOptions[0] || {}).dataset && addr.selectedOptions[0].dataset.kind === "tailscale-https";
      addrNote.className = secure ? "small ok-text" : "notice warn small";
      fill(addrNote, secure ? t("A secure address: the phone can install Craft Conductor as an app, with notifications.")
        : [t("At this address it opens in the phone's browser, not as an app. For an app with notifications, pair with the secure Tailscale address."), " ",
          hasSecure ? null : h("button", { class: "btn small", onclick: useTailscale }, "Set up the secure Tailscale address")]);
    };
    addr.addEventListener("change", noteAddr);
    noteAddr();
    const signedUp = r.people.filter((p) => p.signed_up);
    const role = h("select", { "aria-label": "Whose phone" }, signedUp.map((p) => h("option", { value: p.id }, p.name)));
    const pair = h("button", { class: "btn primary", disabled: !r.strong || !r.running_on_network || !r.addresses.length || !signedUp.length, onclick: async () => {
      const p = await api("/api/hub/devices/pair", { method: "POST", body: { host: addr.value, user: role.value } }).catch((e) => { toast(e.message, true); return null; });
      if (!p) return;
      let left = p.expires_in;
      const clock = h("span", { class: "muted small" });
      const tick = () => { left -= 1; clock.textContent = left > 0 ? `This code works once, for ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} more.` : "This code has expired; make a new one."; if (left <= 0) { clearInterval(timer); pairBox.querySelector("img").classList.add("expired"); } };
      clearInterval(timer);
      timer = setInterval(tick, 1000);
      tick();
      fill(pairBox, h("img", { class: "qr", alt: "QR code for pairing a phone", src: "data:image/svg+xml;base64," + btoa(p.qr) }),
        h("p", { class: "small" }, p.secure ? "Scan it with the phone's camera and open the link. Once paired, it offers to install the app."
          : "Scan it with the phone's camera and open the link. The phone is paired, and Craft Conductor opens in its browser."),
        h("p", { class: "small" }, "Or, on the phone's sign-in page, choose ", h("strong", {}, "Pair with a code"), " and type ", h("code", { class: "pair-code" }, p.code), "."),
        clock,
        h("div", { class: "row mt-s" }, h("button", { class: "btn small ghost", onclick: async () => {
          if (!(await act(() => api("/api/hub/devices/cancel-pairing", { method: "POST", body: {} }), "Pairing code cancelled"))) return;
          clearInterval(timer);
          fill(pairBox, h("p", { class: "small muted" }, "The code was cancelled: it no longer works."));
        } }, "Cancel this code")));
    } }, "Show a pairing QR code");
    const devices = r.devices.length ? h("ul", { class: "list" }, r.devices.map((d) => h("li", {},
      h("div", { class: "grow" }, h("strong", {}, d.name), " ", h("span", { class: "tag" }, (r.people.find((p) => p.id === d.user_id) || {}).name || "?"),
        h("div", { class: "muted small" }, `paired ${new Date(d.created * 1000).toLocaleDateString()} · last used ${ago(d.last_seen)}${d.last_ip ? " from " + d.last_ip : ""}`)),
      h("button", { class: "btn small danger", onclick: async () => (await ask(`Sign out ${d.name}? It will need to be paired again.`, { ok: "Sign out", danger: true })) &&
        act(() => api("/api/hub/devices/remove", { method: "POST", body: { id: d.id } }), `${d.name} signed out`).then(load) }, "Sign out"))))
      : h("p", { class: "empty" }, "No phones paired yet.");
    fill(body,
      step(1, "A strong password", pw),
      step(2, "Let other devices connect", h("label", { class: "row check-row" }, toggle, h("span", {}, "Allow access from phones and other computers")),
        !r.strong ? h("p", { class: "small muted" }, "Set a strong password first.") : null, restartNote),
      step(3, "Away from home", ...away, https),
      step(4, "People, and their phones",
        h("p", { class: "small" }, "Invite helpers with their own login and per-server permissions. Paired phones match their permissions."),
        h("div", { class: "row" }, h("button", { class: "btn", onclick: () => { close(); openPeople(); } }, "People…")),
        !signedUp.length ? h("p", { class: "small muted" }, "To pair a phone, invite its owner first (People), and let them use their link.") : null,
        r.addresses.length ? [h("div", { class: "row" }, addr, role, pair), addrNote] : h("p", { class: "small muted" }, "No network address found for this computer."),
        !r.running_on_network ? h("p", { class: "small muted" }, "Pairing works once remote access has been applied.") : null,
        pairBox),
      step(5, "Paired phones", devices,
        r.devices.length ? h("p", { class: "muted small" }, "Phones from before phones belonged to a person no longer sign in: pair them again for a person.") : null,
        r.devices.length > 1 ? h("button", { class: "btn ghost small", onclick: async () => (await ask("Sign out every paired phone?", { ok: "Sign out all", danger: true })) &&
          act(() => api("/api/hub/devices/remove", { method: "POST", body: { id: "all" } }), "All phones signed out").then(load) }, "Sign out all") : null),
      onDone ? h("button", { class: "btn primary mt", disabled: r.configured !== r.running_on_network,
        onclick: () => { close(); onDone(); } }, doneLabel) : null);
  };
  load();
}
// The page a phone opens from the QR code (or Pair with a code on the sign-in page): name it, and
// it's paired; then it offers the app. An iPhone's Home Screen app doesn't share Safari's sign-in,
// so on an iPhone the app is added first and paired there by typing the code.
const IOS = /iPhone|iPad|iPod/.test(navigator.userAgent);
function standaloneApp() { return !!(window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) || navigator.standalone === true; }
function secureAddress() { return window.isSecureContext && "serviceWorker" in navigator; }
function pairingScreen(...children) {
  $("#app").classList.add("hidden");
  $("#login").classList.add("hidden");
  if ($("#pairing")) $("#pairing").remove();
  document.body.append(h("div", { class: "login", id: "pairing" }, h("div", { class: "login-card" },
    h("div", { class: "brand big" }, h("span", { class: "logo" }), "Craft Conductor"), ...children)));
}
function showPairing(code, inBrowser = false) {
  if (code && IOS && secureAddress() && !standaloneApp() && !inBrowser) {
    pairingScreen(h("h2", {}, "Get the app first"),
      h("ol", { class: "steps" },
        h("li", {}, "Press Share (the square with an arrow), then Add to Home Screen."),
        h("li", {}, "Open Craft Conductor from your Home Screen."),
        h("li", {}, "Choose Pair with a code, and type:")),
      h("p", { class: "pair-code" }, code),
      h("p", { class: "muted small" }, "The code works once, for five minutes. The Home Screen app doesn't share Safari's sign-in, so it's paired there."),
      h("button", { class: "btn ghost", onclick: () => showPairing(code, true) }, "Just use it in Safari"));
    return;
  }
  const typed = code ? null : h("input", { autocomplete: "one-time-code", autocapitalize: "characters", spellcheck: "false", maxlength: 20,
    placeholder: "ABCD-EFGH-JKLM", "aria-label": "Pairing code" });
  const name = h("input", { value: deviceName(), maxlength: 40, "aria-label": "Name for this phone" });
  const go = h("button", { class: "btn primary", onclick: async () => {
    go.disabled = true;
    try {
      await api("/api/pair", { method: "POST", body: { code: code || typed.value, name: name.value } });
      history.replaceState(null, "", location.pathname);
      toast("Paired. This phone now signs in by itself.");
      if (standaloneApp()) start(); else showGetApp();
    } catch (e) { toast(e.message, true); go.disabled = false; }
  } }, "Pair this phone");
  pairingScreen(h("p", {}, "Pair this phone with your Minecraft server manager?"),
    typed ? h("label", {}, "The code shown on the computer (Craft Conductor settings → Connections → Remote access & phones)", typed) : null,
    h("label", {}, "Name it (so you can tell phones apart)", name), go,
    typed ? h("button", { class: "btn ghost", onclick: () => { $("#pairing").remove(); showLogin(); } }, "Back") : null,
    h("p", { class: "muted small" }, "Only pair your own phone. You can sign it out any time in Craft Conductor settings on the computer."));
  (typed || name).focus();
}
// Right after pairing in the browser: put Craft Conductor on the home screen, as an app.
function showGetApp(installed = false) {
  const later = h("button", { class: "btn ghost", onclick: () => start() }, "Continue in the browser");
  if (!secureAddress()) {
    pairingScreen(h("h2", {}, "Paired ✓"),
      h("div", { class: "notice warn small" }, h("strong", {}, "This address opens Craft Conductor in the browser, not as an app."), " ",
        t("Phones only install the app from a secure address. On the computer: Craft Conductor settings → Connections → Phone app → Use Tailscale for the phone app. Then pair again.")),
      h("button", { class: "btn primary", onclick: () => start() }, "Continue"));
    return;
  }
  const how = installed ? h("div", { class: "notice ok small" }, "Installed. Open Craft Conductor from your home screen.")
    : installPrompt ? h("button", { class: "btn primary", onclick: async () => {
        const p = installPrompt;
        installPrompt = null;
        p.prompt();
        const choice = await p.userChoice.catch(() => null);
        showGetApp(!!choice && choice.outcome === "accepted");
      } }, "Install the app")
      : IOS ? h("p", {}, "Press Share, then Add to Home Screen. The app signs in separately: make a pairing code on the computer and choose Pair with a code.")
        : [h("p", {}, "In the browser's menu (⋮), choose Install app or Add to Home screen."),
          h("p", { class: "muted small" }, "Don't see it? The QR code may have opened inside the camera app: open this page in Chrome (or your usual browser) first.")];
  pairingScreen(h("h2", {}, "Paired ✓"), h("p", {}, "Now put Craft Conductor on your home screen: it opens like an app, and can tell you when a server needs you."),
    how, later);
  $("#pairing").dataset.getApp = "1";
}

// ------------------------------------------------------------------ people (access.py, users.py)
// The owner invites people to the control panel: each gets their own sign-in, and on each server
// they're given, a preset (Viewer, Moderator, Operator, Manager) or permissions ticked one by one.
// The server checks every request; the page only leaves out what they couldn't use.

// The invite link someone was sent: who it's for, then their username and password.
async function showInvite(token) {
  let info = null, problem = "";
  try { info = await api("/api/invite", { method: "POST", body: { token } }); } catch (e) { problem = e.message; }
  if (!info) {
    pairingScreen(h("h2", {}, "This invite link doesn't work"), h("p", {}, problem),
      h("p", { class: "muted small" }, "Ask whoever sent it for a new one. Each link works once, for a day."),
      h("button", { class: "btn", onclick: () => { history.replaceState(null, "", location.pathname); $("#pairing").remove(); showLogin(); } }, "Go to the sign-in page"));
    return;
  }
  const user = h("input", { value: info.username || "", readonly: !!info.username, autocomplete: "username", autocapitalize: "none",
    spellcheck: "false", maxlength: 32, "aria-label": "Username" });
  const p1 = h("input", { type: "password", autocomplete: "new-password", "aria-label": "Password" });
  const p2 = h("input", { type: "password", autocomplete: "new-password", "aria-label": "Repeat it" });
  const error = h("p", { class: "error", role: "alert" });
  const go = h("button", { class: "btn primary", onclick: async () => {
    error.textContent = "";
    if (!strongPassword(p1.value)) { error.textContent = t("The password needs at least 12 characters, with an uppercase letter, a lowercase letter and a special character."); return; }
    if (p1.value !== p2.value) { error.textContent = t("The two passwords don't match"); return; }
    go.disabled = true;
    try {
      await api("/api/invite/accept", { method: "POST", body: { token, username: user.value.trim(), password: p1.value } });
      history.replaceState(null, "", location.pathname);
      try { localStorage.setItem(USERNAME_KEY, "1"); } catch (_) {}
      toast("Welcome! You're signed in.");
      start();
    } catch (e) { error.textContent = e.message; go.disabled = false; }
  } }, info.username ? "Set my new password" : "Create my sign-in");
  pairingScreen(h("h2", {}, t("Welcome, {name}").replace("{name}", info.name)),
    h("p", {}, info.username ? t("Choose a new password for your Craft Conductor sign-in.")
      : t("You've been invited to help with a Minecraft server. Choose a username and a password: you'll sign in with them from now on.")),
    h("label", {}, "Username", user, info.username ? null : h("span", { class: "muted small" }, "3 to 32 letters, digits, dots, dashes or underscores.")),
    h("label", {}, "Password", pwField(p1)), passwordChecklist(p1), h("label", {}, "Repeat it", pwField(p2)),
    error, go,
    h("p", { class: "muted small" }, "This link works once. What you can do on each server was chosen by the owner; ask them if you need more."));
  (info.username ? p1 : user).focus();
}

// Labels and presets, from GET /api/hub/users (access.catalog).
function capLabel(catalog, id) {
  for (const g of catalog.groups) for (const c of g.caps) if (c.id === id) return c;
  return { id, label: id, risk: null };
}
function presetOf(catalog, caps) {
  const p = catalog.presets.find((x) => x.caps.length === caps.size && x.caps.every((c) => caps.has(c)));
  return p ? p.id : "custom";
}
function withImplied(catalog, caps) {
  const out = new Set(caps);
  if (out.size) out.add("status.view");
  for (const [a, b] of Object.entries(catalog.implies || {})) if (out.has(a)) out.add(b);
  return out;
}
// "Manager", or "Viewer, and: Type console commands", or the permissions themselves: a short line.
function accessSummary(catalog, caps) {
  const preset = presetOf(catalog, caps);
  if (preset !== "custom") return catalog.presets.find((p) => p.id === preset).name;
  const base = [...catalog.presets].reverse().find((p) => p.caps.every((c) => caps.has(c)));
  const extra = [...caps].filter((c) => !base || !base.caps.includes(c)).map((c) => capLabel(catalog, c).label);
  return (base ? t(base.name) + (extra.length ? ", " + t("and:") + " " : "") : "") + extra.map((x) => t(x)).join("; ");
}
function risky(catalog, caps) { return [...caps].map((c) => capLabel(catalog, c)).filter((c) => c.risk); }

// One server's row in the invite and edit forms: whether they get it, a preset, the summary, and
// "Customize permissions" (grouped checkboxes; the risky ones say why when ticked).
function grantRow(catalog, srv, start, onChange) {
  const st = { on: start.size > 0, caps: new Set(start.size ? start : catalog.presets.find((p) => p.id === catalog.default).caps) };
  const include = h("input", { type: "checkbox", checked: st.on, "aria-label": t("Give access to {name}").replace("{name}", srv.name) });
  const role = h("select", { "aria-label": t("Role on {name}").replace("{name}", srv.name) },
    catalog.presets.map((p) => h("option", { value: p.id }, p.name)), h("option", { value: "custom" }, "Custom"));
  const summary = h("p", { class: "muted small grant-summary", role: "status" });
  const warnings = h("div", {});
  const boxes = new Map();
  const groups = catalog.groups.map((g) => h("fieldset", { class: "cap-group" }, h("legend", {}, g.name),
    g.caps.map((c) => {
      const box = h("input", { type: "checkbox", disabled: c.id === "status.view" });
      box.addEventListener("change", () => {
        if (box.checked) st.caps.add(c.id); else st.caps.delete(c.id);
        st.caps = withImplied(catalog, st.caps);
        draw();
      });
      boxes.set(c.id, box);
      return h("label", { class: "check-row cap" + (c.risk ? " risky" : "") }, box, h("span", {}, c.label, c.risk ? h("span", { class: "tag warn" }, "risky") : null));
    })));
  const custom = h("details", { class: "customize" }, h("summary", {}, "Customize permissions"), ...groups);
  const draw = () => {
    role.value = presetOf(catalog, st.caps);
    for (const [id, box] of boxes) box.checked = st.caps.has(id);
    role.disabled = custom.disabled = !st.on;
    custom.classList.toggle("hidden", !st.on);
    const p = catalog.presets.find((x) => x.id === role.value);
    summary.textContent = !st.on ? t("No access to this server (they won't see it).") : p ? t(p.summary) : t("Custom:") + " " + accessSummary(catalog, st.caps);
    fill(warnings, st.on ? risky(catalog, st.caps).map((c) => h("div", { class: "notice warn small" }, h("strong", {}, t(c.label) + ": "), t(c.risk))) : null);
    onChange();
  };
  include.addEventListener("change", () => { st.on = include.checked; draw(); });
  role.addEventListener("change", () => {
    const p = catalog.presets.find((x) => x.id === role.value);
    if (p) st.caps = new Set(p.caps); else custom.open = true;
    draw();
  });
  const el = h("div", { class: "grant-row" },
    h("div", { class: "row" }, h("label", { class: "check-row grow" }, include, h("strong", {}, srv.name)), role),
    summary, warnings, custom);
  draw();
  return { el, value: () => (st.on ? [...st.caps].sort() : null) };
}

// The invite form (person: null) or the edit form.
function editPerson(r, person, done) {
  if ($("#person")) return;
  const catalog = r.catalog;
  const name = h("input", { value: person ? person.name : "", maxlength: 40, "aria-label": "Their name" });
  const rows = r.servers.map((s) => ({ s, row: grantRow(catalog, s, new Set(person ? person.grants[s.id] || [] : r.servers.length === 1 ? catalog.presets.find((p) => p.id === catalog.default).caps : []), () => {}) }));
  const addr = r.addresses.length ? h("select", { "aria-label": "The address in the link" },
    r.addresses.map((a) => h("option", { value: a.host, "data-kind": a.kind }, a.label || a.host))) : null;
  const close = () => $("#person").remove();
  const save = h("button", { class: "btn primary", onclick: async () => {
    const grants = {};
    for (const { s, row } of rows) { const v = row.value(); if (v) grants[s.id] = v; }
    if (!Object.keys(grants).length && !person) { toast("Pick at least one server for them.", true); return; }
    const risks = [...new Set(Object.values(grants).flatMap((caps) => risky(catalog, new Set(caps)).map((c) => t(c.label))))];
    if (risks.length && !(await ask(t("Give {name} these risky permissions? {list}").replace("{name}", name.value.trim() || t("them")).replace("{list}", risks.join("; ")),
      { ok: "Give them", danger: true }))) return;
    save.disabled = true;
    try {
      if (person) {
        await api("/api/hub/users/update", { method: "POST", body: { id: person.id, name: name.value, grants } });
        toast(t("Saved: it counts at once"));
        close(); done();
        return;
      }
      const res = await api("/api/hub/users/invite", { method: "POST", body: { name: name.value, grants, host: addr ? addr.value : "" } });
      close(); done();
      showLink(name.value.trim(), res, false);
    } catch (e) { toast(e.message, true); save.disabled = false; }
  } }, person ? "Save" : "Make the invite link");
  document.body.append(h("div", { class: "modal-backdrop", id: "person", role: "dialog", "aria-modal": "true", "aria-labelledby": "person-title" },
    h("div", { class: "modal person" },
      h("div", { class: "row modal-head" }, h("h2", { id: "person-title", class: "grow" }, person ? t("Edit {name}").replace("{name}", person.name) : t("Invite someone")),
        h("button", { class: "btn ghost small", onclick: close }, "Close")),
      h("label", {}, "Their name (shown to you, and in the activity)", name),
      h("h3", {}, "Servers, and what they may do there"),
      h("p", { class: "muted small" }, "Unchecked servers stay hidden. Risky permissions are opt-in under Customize permissions."),
      rows.map((x) => x.row.el),
      person ? null : addr ? h("label", {}, "The address in the link (one they can reach)", addr)
        : h("p", { class: "small muted" }, "No network address found for this computer."),
      person ? null : h("p", { class: "muted small" }, t("Link works once for {hours} hours. Helpers cannot change Craft Conductor settings.").replace("{hours}", r.invite_hours)),
      h("div", { class: "row" }, save, h("button", { class: "btn ghost", onclick: close }, "Cancel")))));
  name.focus();
}

// A one-time link (an invite, or a new sign-in link): the QR code, the link to copy, how long it works.
function showLink(who, res, again) {
  const input = h("input", { readonly: true, value: res.url, class: "mono", "aria-label": "The link" });
  const close = () => $("#person-link").remove();
  document.body.append(h("div", { class: "modal-backdrop", id: "person-link", role: "dialog", "aria-modal": "true", "aria-labelledby": "person-link-title" },
    h("div", { class: "modal compact" },
      h("h2", { id: "person-link-title" }, again ? t("New sign-in link for {name}").replace("{name}", who) : t("Invite link for {name}").replace("{name}", who)),
      h("img", { class: "qr", alt: "QR code of the link", src: "data:image/svg+xml;base64," + btoa(res.qr) }),
      h("div", { class: "row" }, input, h("button", { class: "btn", onclick: async () => {
        try { await navigator.clipboard.writeText(res.url); toast("Link copied"); } catch (_) { input.select(); toast("Select the link and copy it", true); }
      } }, "Copy")),
      h("p", { class: "small" }, t("Send it to {name} only (not in a group chat): it works once, for {hours} hours, and whoever opens it first chooses the sign-in.")
        .replace("{name}", who).replace("{hours}", Math.round(res.expires_in / 3600))),
      again ? h("p", { class: "small muted" }, "Their old password, fingerprint sign-ins and paired phones stopped working just now.") : null,
      h("button", { class: "btn primary", onclick: close }, "Close"))));  // (Escape closes it too)
  input.select();
}

// Craft Conductor settings → Sign-in & security → People: everyone invited, and what they may do.
function openPeople() {
  if ($("#people")) return;
  const body = h("div", {});
  const close = () => $("#people").remove();
  document.body.append(h("div", { class: "modal-backdrop", id: "people", role: "dialog", "aria-modal": "true", "aria-labelledby": "people-title" },
    h("div", { class: "modal remote" },
      h("div", { class: "row modal-head" }, h("h2", { id: "people-title", class: "grow" }, "People"), h("button", { class: "btn ghost small", onclick: close }, "Close")),
      body)));
  const load = async () => {
    const r = await api("/api/hub/users").catch((e) => { fill(body, h("div", { class: "notice bad" }, e.message)); return null; });
    if (!r) return;
    if (!r.available) { fill(body, h("p", {}, "Inviting people is part of Craft Conductor's server list. Start Craft Conductor by double-clicking it (or `craft-conductor start`).")); return; }
    const names = Object.fromEntries(r.servers.map((s) => [s.id, s.name]));
    const addr = r.addresses.length ? h("select", { "aria-label": "The address in new links" },
      r.addresses.map((a) => h("option", { value: a.host }, a.label || a.host))) : null;
    const phones = (id) => r.devices.filter((d) => d.user_id === id);
    const strong = hubInfo && hubInfo.auth && hubInfo.auth.strong;
    fill(body,
      h("p", { class: "muted small" }, "Helpers sign in with their own account and see only the servers and permissions you grant."),
      !strong ? h("div", { class: "notice warn small" }, "First set a strong password for yourself (Remote access & phones, step 1): people sign in from other devices.") : null,
      h("div", { class: "row" }, h("button", { class: "btn primary", disabled: !strong || !r.addresses.length, onclick: () => editPerson(r, null, load) }, "Invite someone"),
        addr ? h("span", { class: "muted small grow" }, "Links use: ", addr) : null),
      r.people.length ? h("ul", { class: "list people" }, r.people.map((p) => h("li", {},
        h("div", { class: "grow" },
          h("strong", {}, p.name), " ", p.username ? h("span", { class: "muted small" }, `(${p.username})`)
            : h("span", { class: "tag warn" }, p.invite_expires ? t("invite not used yet") : t("invite expired")),
          h("div", { class: "small" }, Object.keys(p.grants).length ? Object.entries(p.grants).map(([sid, caps]) =>
            `${names[sid] || sid}: ${accessSummary(r.catalog, new Set(caps))}`).join(" · ") : t("No servers")),
          risky(r.catalog, new Set(Object.values(p.grants).flat())).length
            ? h("div", { class: "small warn-text" }, "⚠ " + t("Has risky permissions:") + " " + [...new Set(Object.values(p.grants).flatMap((c) => risky(r.catalog, new Set(c)).map((x) => t(x.label))))].join("; ")) : null,
          h("div", { class: "muted small" }, p.invite_expires ? t("The link works until {time}.").replace("{time}", fmtTime(p.invite_expires)) : "",
            phones(p.id).length ? " " + t("Phones: {list}").replace("{list}", phones(p.id).map((d) => d.name).join(", ")) : "")),
        h("div", { class: "row" },
          h("button", { class: "btn small", onclick: () => editPerson(r, p, load) }, "Edit"),
          h("button", { class: "btn small ghost", disabled: !addr, onclick: async () => {
            if (!(await ask(t("Make a new sign-in link for {name}? Their password, fingerprint sign-ins and paired phones stop working now, until they use the link.").replace("{name}", p.name), { ok: "Make a new link" }))) return;
            const res = await act(() => api("/api/hub/users/new-link", { method: "POST", body: { id: p.id, host: addr.value } }));
            if (res) { showLink(p.name, res, true); load(); }
          } }, "New sign-in link"),
          p.invite_expires && !p.username ? h("button", { class: "btn small ghost", onclick: () => act(() => api("/api/hub/users/cancel-link", { method: "POST", body: { id: p.id } }), "The link no longer works").then(load) }, "Cancel the link") : null,
          h("button", { class: "btn small danger", onclick: async () => (await ask(t("Remove {name}? They're signed out everywhere at once (their phones too).").replace("{name}", p.name), { ok: "Remove", danger: true })) &&
            act(() => api("/api/hub/users/remove", { method: "POST", body: { id: p.id } }), t("{name} removed").replace("{name}", p.name)).then(load) }, "Remove")))))
        : h("p", { class: "empty" }, "Nobody invited yet."),
      h("p", { class: "muted small" }, "Their phones: pair one for a person in Remote access & phones."));
  };
  load();
}

// Craft Conductor settings for an invited person: their own sign-in (and their phones).
function accountCard() {
  const box = h("div", { class: "mb" });
  const render = (a) => {
    if (!a || a.owner) { fill(box); return; }
    const cur = h("input", { type: "password", autocomplete: "current-password", "aria-label": "Current password" });
    const p1 = h("input", { type: "password", autocomplete: "new-password", "aria-label": "New password" });
    const p2 = h("input", { type: "password", autocomplete: "new-password", "aria-label": "Repeat it" });
    const change = h("button", { class: "btn primary", onclick: async () => {
      if (!strongPassword(p1.value)) { toast(`The password needs ${a.rules}.`, true); return; }
      if (p1.value !== p2.value) { toast("The two passwords don't match", true); return; }
      const ok = await act(() => api("/api/account/password", { method: "POST", body: { current: cur.value, new: p1.value } }), "Password changed; your other sign-ins were signed out");
      if (ok) { cur.value = p1.value = p2.value = ""; }
    } }, "Change password");
    const addKey = async () => {
      try {
        const o = await api("/api/account/passkeys/options", { method: "POST", body: {} });
        const cred = await navigator.credentials.create({ publicKey: { ...o, challenge: b64uBytes(o.challenge),
          user: { ...o.user, id: b64uBytes(o.user.id) }, excludeCredentials: o.excludeCredentials.map((c) => ({ type: c.type, id: b64uBytes(c.id) })) } });
        const done = await api("/api/account/passkeys/add", { method: "POST", body: { name: deviceName(),
          client_data: b64uOf(cred.response.clientDataJSON), attestation: b64uOf(cred.response.attestationObject) } });
        toast("Fingerprint or face sign-in added on this device");
        render({ ...a, passkeys: done.passkeys });
      } catch (err) {
        if (err.name === "InvalidStateError") toast("This device already has one for Craft Conductor.", true);
        else if (err.name !== "NotAllowedError") toast(err.message, true);
      }
    };
    fill(box, card("Your account",
      h("p", {}, h("strong", {}, a.name), " ", h("span", { class: "muted" }, `(${a.username})`)),
      h("p", { class: "muted small" }, "The owner of this Craft Conductor invited you and chose what you may do on each server. Ask them if you need more, or if you forget your password (they can send you a new sign-in link)."),
      h("h4", {}, "Change your password"),
      h("div", { class: "grid" }, h("label", {}, "Current password", pwField(cur)), h("label", {}, "New password", pwField(p1)), h("label", {}, "Repeat it", pwField(p2))),
      passwordChecklist(p1), h("div", { class: "row" }, change),
      h("h4", {}, "Fingerprint or face sign-in"),
      a.passkeys.length ? h("ul", { class: "list" }, a.passkeys.map((k) => h("li", {},
        h("span", { class: "grow" }, k.name, h("span", { class: "muted small" }, ` · ${k.rp_id}`)),
        h("button", { class: "btn small ghost", onclick: async () => {
          const res = await act(() => api("/api/account/passkeys/remove", { method: "POST", body: { id: k.id } }), "Removed");
          if (res) render({ ...a, passkeys: res.passkeys });
        } }, "Remove")))) : null,
      passkeysWork() ? h("button", { class: "btn", onclick: addKey }, "Add fingerprint or face sign-in on this device")
        : h("p", { class: "muted small" }, "This page isn't on a secure address, so this browser can't use fingerprint or face sign-in here."),
      a.devices.length ? [h("h4", {}, "Your paired phones"), h("ul", { class: "list" }, a.devices.map((d) => h("li", {}, d.name,
        h("span", { class: "muted small" }, ` · ${t("last used")} ${ago(d.last_seen)}`))))] : null));
  };
  api("/api/account").then(render).catch(() => render(null));
  return box;
}

// ------------------------------------------------------------------ Discord
// Posting the invite to a channel, through the user's own bot (a webhook only reaches one
// channel). The first time, it walks through making the bot and adding it to a server.
function openDiscord(links) {
  if ($("#discord")) return;
  const body = h("div", {});
  const close = () => $("#discord").remove();
  document.body.append(h("div", { class: "modal-backdrop", id: "discord", role: "dialog", "aria-modal": "true", "aria-labelledby": "discord-title" },
    h("div", { class: "modal discord" },
      h("div", { class: "row" }, h("h2", { id: "discord-title", class: "grow" }, "Post the invite to Discord"),
        h("button", { class: "btn ghost small", onclick: close }, "Close")),
      body)));
  const ext = (href, text) => h("a", { href, target: "_blank", rel: "noopener noreferrer" }, text);

  const askToken = (info) => {
    const input = h("input", { type: "password", autocomplete: "off", placeholder: "Paste the bot token", "aria-label": "Bot token", class: "grow" });
    const save = h("button", { class: "btn primary", onclick: async () => {
      save.disabled = true;
      try {
        const r = await api("/api/hub/discord", { method: "POST", body: { token: input.value } });
        toast(`Connected as ${r.bot.name}`);
        load();
      } catch (e) { if (!(e instanceof Unauthorized)) toast(e.message, true); save.disabled = false; }
    } }, "Connect");
    fill(body,
      h("p", {}, "Craft Conductor posts through a Discord bot that belongs to you. Setting one up takes a couple of minutes, once:"),
      h("ol", { class: "steps" },
        h("li", {}, "Open the ", ext(info.portal, "Discord Developer Portal ↗"), " and press ", h("strong", {}, "New Application"), ". Name it (e.g. “Minecraft server”)."),
        h("li", {}, "Open the ", h("strong", {}, "Bot"), " tab, press ", h("strong", {}, "Reset Token"), ", then ", h("strong", {}, "Copy"), "."),
        h("li", {}, "Paste the token here. Craft Conductor checks it with Discord and keeps it in Craft Conductor settings; it never leaves this computer otherwise.")),
      h("div", { class: "row" }, input, save),
      h("p", { class: "muted small" }, "The bot only needs to see channels and send messages. Craft Conductor never reads messages, and its posts can't ping @everyone."));
    input.focus();
  };

  const pick = async (info) => {
    let guilds;
    try { guilds = (await api("/api/hub/discord/guilds")).guilds; }
    catch (e) { fill(body, h("div", { class: "notice bad" }, e.message), h("button", { class: "btn mt-s", onclick: () => askToken(info) }, "Use another bot token")); return; }
    const addBot = h("p", { class: "small" }, ext(info.invite_url, `Add ${info.bot.name} to a Discord server ↗`),
      " (you need “Manage Server” there), then ", h("button", { class: "link-btn", onclick: load }, "refresh the list"), ".");
    if (!guilds.length) {
      fill(body, h("div", { class: "notice" }, h("strong", {}, `${info.bot.name} isn't in any Discord server yet. `), "Add it to the one you want to post in:"), addBot);
      return;
    }
    const guildSel = h("select", { "aria-label": "Discord server" }, guilds.map((g) => h("option", { value: g.id }, g.name)));
    const chanSel = h("select", { "aria-label": "Channel" });
    const loadChannels = async () => {
      fill(chanSel, h("option", { value: "" }, "Loading…"));
      const r = await api(`/api/hub/discord/channels?guild=${guildSel.value}`).catch((e) => { toast(e.message, true); return null; });
      const chans = r ? r.channels : [];
      fill(chanSel, chans.length ? chans.map((c) => h("option", { value: c.id }, (c.category ? `${c.category} / ` : "") + "#" + c.name + (c.kind === "announcements" ? " (announcements)" : "")))
        : h("option", { value: "" }, "No text channels the bot can see"));
      if (chans.some((c) => c.id === info.channel)) chanSel.value = info.channel;
    };
    guildSel.addEventListener("change", loadChannels);
    if (guilds.some((g) => g.id === info.guild)) guildSel.value = info.guild;
    const name = (hubInfo && hubInfo.servers && (hubInfo.servers.find((x) => x.id === server) || {}).name) || "our Minecraft server";
    const message = h("textarea", { rows: 3, maxlength: 1800, "aria-label": "Message" },
      `${name} is up! Open the link, run the download, and it sets up Minecraft with everything you need to join.`);
    const useInternet = h("input", { type: "checkbox", checked: !!links.internet, disabled: !links.internet });
    const useLocal = h("input", { type: "checkbox", checked: !links.internet && !!links.local, disabled: !links.local });
    const bedrockEnabled = "bedrock_local" in links;
    if (bedrockEnabled) message.value = `${name} is up! Open the link for your Minecraft edition to join.`;
    const useBedrockInternet = h("input", { type: "checkbox", disabled: !links.bedrock_internet });
    const useBedrockLocal = h("input", { type: "checkbox", disabled: !links.bedrock_local });
    const post = h("button", { class: "btn primary", onclick: async () => {
      const chosen = [useInternet.checked ? "internet" : null, useLocal.checked ? "local" : null,
        useBedrockInternet.checked ? "bedrock_internet" : null, useBedrockLocal.checked ? "bedrock_local" : null].filter(Boolean);
      if (!chanSel.value) { toast("Pick a channel", true); return; }
      if (!chosen.length) { toast("Pick at least one link to post", true); return; }
      post.disabled = true;
      try {
        await api("/api/client/discord", { method: "POST", body: { guild: guildSel.value, channel: chanSel.value, message: message.value, links: chosen } });
        toast(`Posted to #${chanSel.selectedOptions[0].textContent.split("#").pop().replace(/ \(.*$/, "")}`);
        close();
      } catch (e) { if (!(e instanceof Unauthorized)) toast(e.message, true); post.disabled = false; }
    } }, "Post");
    fill(body,
      h("div", { class: "grid" }, h("label", {}, "Discord server", guildSel), h("label", {}, "Channel", chanSel)),
      h("label", { class: "mt-s" }, "Message", message),
      h("div", { class: "mt-s" },
        h("label", { class: "row check-row" }, useInternet, h("span", {}, "Internet link", links.internet ? "" : " (use your public IP on the Friends page first)")),
        h("label", { class: "row check-row mt-s" }, useLocal, h("span", {}, "Local link (only works on this computer's network)")),
        bedrockEnabled ? [
          h("label", { class: "row check-row mt-s" }, useBedrockInternet, h("span", {}, "Bedrock internet link", links.bedrock_internet ? "" : " (use your public IP on the Friends page first)")),
          h("label", { class: "row check-row mt-s" }, useBedrockLocal, h("span", {}, "Bedrock local link (only works on this computer's network)")),
          h("p", { class: "muted small" }, "Bedrock links show the address and Geyser port. Install Geyser before players join; internet players need the Bedrock ports forwarded on your router (the Friends page lists them).")
        ] : null),
      h("div", { class: "row mt" }, post, h("span", { class: "muted small grow" }, `Posting as ${info.bot.name}.`)),
      addBot);
    loadChannels();
  };

  const load = async () => {
    fill(body, h("p", { class: "muted" }, "Loading…"));
    const info = await api("/api/hub/discord").catch((e) => { fill(body, h("div", { class: "notice bad" }, e.message)); return null; });
    if (!info) return;
    if (info.set) pick(info); else askToken(info);
  };
  load();
}

// ------------------------------------------------------------ try before you buy
// "Test these mods": an instant check (builds for this version, declared conflicts), then,
// where a server can be started, a test boot in a throwaway server; if that fails, an
// offer to find the culprits by adding the mods back a group at a time.
//   opts.quick()      -> Promise of /check's result
//   opts.trial        -> body for POST /api/hub/trial (without bisect), or null (friends: no boot)
//   opts.keepWorking  -> called with the report, to drop the mods that don't work
function testButton(opts) {
  return h("button", { type: "button", class: "btn", onclick: () => openTester(opts) }, ccText("🧪 Test these mods", "flask"));
}
function openTester(opts) {
  if ($("#tester")) { $("#tester").classList.remove("hidden"); return; }
  const body = h("div", {});
  let poll = null, running = null, quickResult = null;
  const clock = (sec) => `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
  // What it's doing right now: in the dialog, and in a toast that stays while the dialog is hidden.
  const stepText = h("span", { class: "grow" }, "Starting…");
  const bar = h("div", { class: "bar" }, h("span", { class: "bar-fill" }));
  const toastText = h("span", { class: "small" }, "Starting…");
  const toastBar = h("div", { class: "bar" }, h("span", { class: "bar-fill" }));
  const setStep = (text, fraction = null) => {
    stepText.textContent = toastText.textContent = text;
    for (const b of [bar, toastBar]) {
      b.classList.toggle("indeterminate", fraction === null);
      b.firstChild.style.width = fraction === null ? "" : `${Math.round(fraction * 100)}%`;
    }
  };
  const hide = () => $("#tester").classList.add("hidden");
  const show = () => $("#tester").classList.remove("hidden");
  const close = async () => {
    if (running && !(await ask("Stop the test?", { ok: "Stop", danger: true }))) return;
    if (running) api("/api/hub/trial/cancel", { method: "POST", body: { id: running } }).catch(() => {});
    clearInterval(poll);
    $("#tester").remove();
    closeToast("tester-toast");
  };
  const finished = (text) => {
    bellNote("Mod test finished", { more: text, sid: null });
    closeToast("tester-toast");
    if (!$("#tester") || !$("#tester").classList.contains("hidden")) return;
    stickyToast("tester-toast", [h("strong", {}, "Mod test finished"), h("span", { class: "small" }, text),
      h("div", { class: "row mt-s" }, h("button", { class: "btn small primary", onclick: () => { closeToast("tester-toast"); show(); } }, "See the results"),
        h("button", { class: "btn small ghost", onclick: close }, "Close"))]);
  };
  const box = h("div", { class: "modal tester" },
    h("div", { class: "row" }, h("h2", { id: "tester-title", class: "grow" }, "Test these mods"),
      h("button", { class: "btn ghost small", title: "The test keeps going; its progress stays in a message at the top", onclick: hide }, "Keep working"),
      h("button", { class: "btn ghost small", onclick: close }, "Close")),
    h("div", { class: "tester-step" }, h("div", { class: "row" }, h("span", { class: "spinner" }), stepText,
      h("span", { class: "muted small tester-time" })), bar),
    body);
  document.body.append(h("div", { class: "modal-backdrop", id: "tester", role: "dialog", "aria-modal": "true", "aria-labelledby": "tester-title" }, box));
  guardLeave(box, () => !!running);  // the report is shown only here
  const stepBox = box.querySelector(".tester-step");
  const idle = () => stepBox.classList.add("hidden");
  const busy = () => stepBox.classList.remove("hidden");
  stickyToast("tester-toast", [h("strong", {}, "Testing mods"),
    h("span", { class: "small" }, "This can take a long time: looking the mods up takes seconds, but a test boot takes a few minutes, and finding which mods break it can take much longer. You can keep using Craft Conductor meanwhile."),
    toastText, toastBar,
    h("div", { class: "row mt-s" }, h("button", { class: "btn small", onclick: show }, "Show"),
      h("button", { class: "btn small ghost", onclick: hide }, "Hide the dialog"))], { blocking: false });

  const issues = (r) => [
    ...r.conflicts.map((c) => h("li", {}, h("strong", {}, c.mods.join(" + ")), h("div", { class: "small muted" }, c.reason))),
    ...r.problems.map((p) => h("li", {}, h("strong", {}, p.mod), h("div", { class: "small muted" }, p.reason)))];

  const runTrial = async (bisect) => {
    const log = h("pre", { class: "log" });
    busy();
    setStep(bisect ? "Finding which mods don't work together…" : "Test boot: installing the mods in a throwaway server and starting it…");
    fill(body, log, h("p", { class: "muted small" }, "Your servers aren't touched. The test server is deleted afterwards."));
    if (!$("#tester-toast")) stickyToast("tester-toast", [h("strong", {}, "Testing mods"), toastText, toastBar,
      h("div", { class: "row mt-s" }, h("button", { class: "btn small", onclick: show }, "Show"))], { blocking: false });
    let r;
    try { r = await api("/api/hub/trial", { method: "POST", body: { ...opts.trial, bisect } }); }
    catch (e) { idle(); fill(body, h("div", { class: "notice bad" }, e.message)); finished(e.message); return; }
    running = r.id;
    let seen = 0;
    poll = setInterval(oneAtATime(async () => {
      const t = await api(`/api/hub/trial?id=${running}&since=${seen}`).catch(() => null);
      if (!t) return;
      seen = t.next;
      log.textContent += t.log.map((x) => x + "\n").join("");
      log.scrollTop = log.scrollHeight;
      box.querySelector(".tester-time").textContent = clock(t.elapsed);
      const last = t.log.filter((x) => x.startsWith("Test ")).pop();
      if (last) setStep(last + (bisect ? ` (${t.tests} test${t.tests === 1 ? "" : "s"} so far)` : ""));
      if (t.state === "running") return;
      clearInterval(poll);
      running = null;
      idle();
      report(t, log.textContent);
      const res = t.result || {};
      finished(t.state === "cancelled" ? "The test was stopped." : res.ok ? "✓ The server started with these mods."
        : res.bisected ? `${(res.outliers || []).length} mod(s) don't work.` : "✗ The server didn't start.");
    }), 1500);
  };

  const report = (t, logText) => {
    const res = t.result || {};
    const details = h("details", { class: "mt-s" }, h("summary", {}, "What was tested"), h("pre", { class: "log" }, logText));
    if (t.state === "cancelled") { fill(body, h("div", { class: "notice" }, "The test was stopped."), details); return; }
    if (res.ok) {
      fill(body, h("div", { class: "notice ok" }, h("strong", {}, "✓ It works. "),
        `The server started with ${res.working.length ? "all these mods" : "these settings"}` + (res.minecraft ? ` on Minecraft ${res.minecraft}.` : ".")), details);
      return;
    }
    const diag = res.diagnosis && res.diagnosis.summary;
    if (!res.bisected) {
      fill(body,
        h("div", { class: "notice bad" }, h("strong", {}, "✗ The server didn't start. "), diag || res.reason),
        h("p", {}, "Craft Conductor can find which mods are the problem: it starts test servers with the mods added back a group at a time, splitting any group that fails, until it knows which mods work together."),
        dismissible("test-takes-a-while", h("div", { class: "notice warn" }, "This can take a while: each test starts a server (usually 1 to 3 minutes each), and a long mod list can need a dozen tests or more.")),
        h("div", { class: "row mt-s" },
          h("button", { class: "btn primary", onclick: () => runTrial(true) }, "Find the culprits"),
          h("button", { class: "btn ghost", onclick: close }, "Not now")),
        details);
      return;
    }
    fill(body,
      res.outliers.length ? h("div", { class: "notice warn" }, h("strong", {}, `${res.working.length} of ${res.working.length + res.outliers.length} mods work together. `),
        "These don't:") : h("div", { class: "notice bad" }, res.reason),
      res.outliers.length ? h("ul", { class: "list" }, res.outliers.map((o) => h("li", {},
        h("div", { class: "grow" }, h("strong", {}, o.id), h("div", { class: "small muted" }, o.reason))))) : null,
      res.working.length ? h("div", { class: "mt-s" }, h("strong", {}, "Working together: "), res.working.join(", ")) : null,
      quickResult && (quickResult.conflicts.length || quickResult.problems.length) ? h("div", { class: "mt-s" },
        h("strong", {}, "Known problems (from the mods' own information):"), h("ul", { class: "list" }, issues(quickResult))) : null,
      opts.keepWorking && res.outliers.length ? h("div", { class: "row mt" },
        h("button", { class: "btn primary", onclick: async () => { await opts.keepWorking(res); clearInterval(poll); $("#tester").remove(); } },
          `Remove the ${res.outliers.length === 1 ? "mod that doesn't work" : `${res.outliers.length} mods that don't work`}`),
        h("button", { class: "btn ghost", onclick: close }, "Keep them for now")) : null,
      details);
  };

  // The quick check runs in the background too, so it can say which mod it's looking at.
  const quick = async () => {
    const [path, payload] = opts.check;
    setStep("Looking the mods up on Modrinth…");
    const started = await api(path, { method: "POST", body: { ...payload, background: true } });
    for (;;) {
      await new Promise((ok) => setTimeout(ok, 500));
      if (!$("#tester")) throw new Error("closed");
      const j = await api(`/api/hub/mods/check?id=${started.id}`);
      box.querySelector(".tester-time").textContent = clock(j.elapsed);
      if (j.total) setStep(`Checked ${j.current} (${j.done} of ${j.total})`, j.done / j.total);
      if (j.state === "done") return j.result;
      if (j.state === "failed") throw new Error(j.error || "the check failed");
    }
  };

  (async () => {
    let r;
    try { r = await quick(); } catch (e) { idle(); fill(body, h("div", { class: "notice bad" }, e.message)); finished(e.message); return; }
    idle();
    quickResult = r;
    const found = issues(r);
    fill(body,
      found.length ? [h("div", { class: "notice warn" }, h("strong", {}, "Found problems before starting anything:")), h("ul", { class: "list" }, found)]
        : h("div", { class: "notice ok" }, h("strong", {}, "✓ No known problems. "),
          `${r.mods.length} mod(s) have builds for ${r.minecraft ? `Minecraft ${r.minecraft}` : "this Minecraft"}, and none say they conflict with another.`),
      opts.trial ? [
        h("p", { class: "mt" }, "To be sure, Craft Conductor can start a throwaway server with these mods and see if Minecraft loads. It takes a few minutes; your servers aren't touched."),
        h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => runTrial(false) }, "Start a test boot"))]
        : h("p", { class: "muted small mt" }, "These mods run on players' computers, and a game can't be started here to try them, so this checks versions and known conflicts. " +
          "The server's own mods can be test-booted on its Mods page."));
    const summary = found.length ? `Found ${found.length} problem(s).` : "✓ No known problems.";
    if (opts.trial) setStep(`${summary} Next: a test boot, which takes a few minutes.`, 1);  // the toast stays till you're done
    else finished(summary);
  })();
}

// ------------------------------------------------------------- code editor
// A config file editor with IDE-style colours: a transparent <textarea> typed into over a
// highlighted copy of the same text. Each language is a list of [sticky regex, token class]
// tried in order at every position; anything unmatched is plain text.
const STR = /"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'/y;
const NUM = /[+-]?(?:0x[0-9a-fA-F_]+|\d[\d_]*(?:\.\d[\d_]*)?(?:[eE][+-]?\d+)?[dDfFlLbBsS]?)(?![\w.])/y;
const HIGHLIGHT = {
  toml: [[/#.*/y, "c"], [/^[ \t]*\[\[?[^\]\n]*\]\]?/my, "h"], [/"""[\s\S]*?"""|'''[\s\S]*?'''/y, "s"], [STR, "s"],
    [/(?:true|false)(?![\w-])/y, "b"], [NUM, "n"], [/[A-Za-z0-9_.-]+(?=[ \t]*=)/y, "k"], [/[=,{}[\]]/y, "p"]],
  json: [[/\/\/.*|\/\*[\s\S]*?\*\//y, "c"], [/"(?:\\.|[^"\\\n])*"(?=\s*:)/y, "k"], [STR, "s"],
    [/(?:true|false|null)(?!\w)/y, "b"], [NUM, "n"], [/[A-Za-z_$][\w$]*(?=\s*:)/y, "k"], [/[{}[\],:]/y, "p"]],
  snbt: [[STR, "s"], [/[A-Za-z_][\w.+-]*(?=\s*:)/y, "k"], [/(?:true|false)(?!\w)/y, "b"], [NUM, "n"], [/[{}[\],:;]/y, "p"]],
  yaml: [[/#.*/y, "c"], [/^---|^\.\.\./my, "h"], [/^[ \t]*(?:- +)?[^\s#:'"][^:#\n]*?(?=:(?:\s|$))/my, "k"],
    [STR, "s"], [/(?:true|false|yes|no|on|off|null|~)(?![\w-])/iy, "b"], [NUM, "n"], [/[:\-|>[\]{},&*!]/y, "p"]],
  properties: [[/^[ \t]*[#!].*/my, "c"], [/^[ \t]*[^=:\s#!][^=:\n]*?(?=[ \t]*[=:])/my, "k"], [/(?:true|false)(?![\w-])/y, "b"],
    [NUM, "n"], [/[=:]/y, "p"]],
  ini: [[/^[ \t]*[;#].*/my, "c"], [/^[ \t]*\[[^\]\n]*\]/my, "h"], [/^[ \t]*[^=\s;#[][^=\n]*?(?=[ \t]*=)/my, "k"], [STR, "s"],
    [/(?:true|false)(?![\w-])/iy, "b"], [NUM, "n"], [/=/y, "p"]],
  // Forge's old .cfg: "B:name=true", "S:name=text", lists in < >, blocks in { }
  cfg: [[/#.*/y, "c"], [/^[ \t]*[\w. -]+(?=[ \t]*\{)/my, "h"], [/[BISD]:/y, "t"], [/"[^"\n]*"(?=[ \t]*[=<])|[\w.-]+(?=[ \t]*[=<])/y, "k"],
    [STR, "s"], [/(?:true|false)(?![\w-])/y, "b"], [NUM, "n"], [/[=<>{}]/y, "p"]],
  text: [[/^[ \t]*#.*/my, "c"]],
};
function highlight(text, lang) {
  const rules = HIGHLIGHT[lang] || HIGHLIGHT.text;
  const out = [];
  let i = 0, plain = "";
  const flush = () => { if (plain) { out.push(plain); plain = ""; } };
  while (i < text.length) {
    let hit = null;
    for (const [re, cls] of rules) {
      re.lastIndex = i;
      const m = re.exec(text);
      if (m && m[0].length) { hit = [m[0], cls]; break; }
    }
    if (hit) { flush(); out.push(h("span", { class: "tk-" + hit[1] }, hit[0])); i += hit[0].length; continue; }
    // plain text: a whole word at once (a word can't start a token midway), else one character
    const word = /[A-Za-z_]\w*/y;
    word.lastIndex = i;
    const w = /[A-Za-z_]/.test(text[i]) ? word.exec(text) : null;
    const take = w ? w[0] : text[i];
    plain += take;
    i += take.length;
  }
  flush();
  return out;
}

function codeEditor(text, lang, onChange) {
  const pre = h("pre", { class: "code-hl", "aria-hidden": "true" });
  const gutter = h("div", { class: "code-gutter", "aria-hidden": "true" });
  const input = h("textarea", { class: "code-input", spellcheck: "false", autocapitalize: "off", autocomplete: "off", wrap: "off", "aria-label": "File contents",
    "data-keys": "own", "aria-description": t("Tab indents. To leave the editor with the keyboard, press Escape, then Tab.") });
  input.value = text;
  let lines = 0, frame = 0;
  const sync = () => { pre.scrollTop = input.scrollTop; pre.scrollLeft = input.scrollLeft; gutter.scrollTop = input.scrollTop; };
  const paint = () => {
    frame = 0;
    fill(pre, highlight(input.value, lang), "\n");  // the extra line keeps the last one visible
    const n = input.value.split("\n").length;
    if (n !== lines) { lines = n; gutter.textContent = Array.from({ length: n }, (_, k) => k + 1).join("\n") + "\n"; }
    sync();
  };
  input.addEventListener("input", () => { if (!frame) frame = requestAnimationFrame(paint); onChange(); });
  input.addEventListener("scroll", sync);
  input.addEventListener("blur", () => { delete input.dataset.leaving; });
  input.addEventListener("keydown", (e) => {
    if (e.defaultPrevented) return;  // (the window took the Tab that left the editor round to its first button)
    if (e.key === "Escape") { input.dataset.leaving = ""; return; }  // (then Tab leaves, as in other code editors)
    if (e.key === "Tab" && "leaving" in input.dataset) return;
    delete input.dataset.leaving;
    if (e.key === "Tab" && !e.ctrlKey && !e.metaKey && !e.altKey) {  // indent instead of leaving the editor
      e.preventDefault();
      input.setRangeText("  ", input.selectionStart, input.selectionEnd, "end");
      input.dispatchEvent(new Event("input"));
    }
  });
  paint();
  const el = h("div", { class: "code-editor" }, gutter, h("div", { class: "code-wrap" }, pre, input));
  return { el, input, get value() { return input.value; }, set value(v) { input.value = v; paint(); } };
}

// The config files of one mod (or all of them), in a big dialog: a file list and the editor.
function openConfigEditor(title, files, first) {
  if ($("#config-editor")) return;
  let current = null;   // { path, text, modified, format }
  let editor = null;
  let dirty = false;
  const list = h("ul", { class: "cfg-files" });
  const pane = h("div", { class: "cfg-pane" }, h("p", { class: "empty" }, "Pick a file."));
  const status = h("span", { class: "muted small grow" });
  const saveBtn = h("button", { class: "btn primary small", disabled: true }, "Save");
  const revertBtn = h("button", { class: "btn small", disabled: true }, "Revert");
  const keys = (e) => {
    if (!$("#config-editor")) { document.removeEventListener("keydown", keys); return; }  // (closed some other way)
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); save(); }
    if (e.key === "Escape" && !(e.target.dataset && e.target.dataset.keys === "own")) close();  // (in the editor, Escape readies Tab to leave it)
  };
  const close = async () => {
    if (dirty && !(await ask("Close without saving your changes?", { ok: "Close without saving", danger: true }))) return;
    const m = $("#config-editor"); if (m) m.remove();
    document.removeEventListener("keydown", keys);
  };
  const checkJson = () => {
    if (!current || !current.path.endsWith(".json")) return "";
    try { JSON.parse(editor.value); return ""; } catch (e) { return `JSON problem: ${e.message}`; }
  };
  const showPos = () => {
    if (!editor) return;
    const upto = editor.input.value.slice(0, editor.input.selectionStart).split("\n");
    const problem = checkJson();
    status.className = "small grow " + (problem ? "bad-text" : "muted");
    status.textContent = problem || `Line ${upto.length}, column ${upto[upto.length - 1].length + 1} · ${current.format.toUpperCase()}` +
      (dirty ? " · unsaved changes" : "");
  };
  const renderList = () => fill(list, files.map((path) => h("li", {},
    h("button", { type: "button", class: current && current.path === path ? "active" : null, title: path, onclick: () => load(path) },
      path, current && current.path === path && dirty ? " •" : ""))));
  const setDirty = (v) => { dirty = v; saveBtn.disabled = !v; revertBtn.disabled = !v; renderList(); };
  const load = async (path) => {
    if (dirty && !(await ask("Switch files without saving your changes?", { ok: "Switch", danger: true }))) return;
    const f = await api(`/api/configs/file?path=${encodeURIComponent(path)}`).catch((e) => { toast(e.message, true); return null; });
    if (!f) return;
    current = f;
    editor = codeEditor(f.text, f.format, () => { setDirty(editor.value !== current.text); showPos(); });
    editor.input.addEventListener("keyup", showPos);
    editor.input.addEventListener("click", showPos);
    fill(pane, editor.el);
    setDirty(false);
    showPos();
    editor.input.focus();
  };
  const save = async () => {
    if (!current || !dirty) return;
    const problem = checkJson();
    if (problem && !(await ask(`${problem}\n\nSave anyway?`, { ok: "Save anyway", danger: true }))) return;
    try {
      const r = await api("/api/configs/file", { method: "POST", body: { path: current.path, text: editor.value, modified: current.modified } });
      current = { ...current, text: editor.value, modified: r.modified };
      setDirty(false);
      showPos();
      toast(r.running ? "Saved. Restart the server for it to take effect (some mods reload their config by themselves)." : "Saved.");
    } catch (e) { if (!(e instanceof Unauthorized)) toast(e.message, true); }
  };
  saveBtn.addEventListener("click", save);
  revertBtn.addEventListener("click", async () => { if (current && await ask("Undo your unsaved changes?", { ok: "Undo", danger: true })) { editor.value = current.text; setDirty(false); showPos(); } });
  renderList();
  const box = h("div", { class: "modal editor-modal" },
    h("div", { class: "row" }, h("h2", { id: "config-editor-title", class: "grow" }, title), folderBtn("config", "Config folder"),
      h("button", { class: "btn ghost small", onclick: close }, "Close")),
    h("div", { class: "cfg-body" + (files.length > 1 ? "" : " single") }, files.length > 1 ? list : null, pane),
    h("div", { class: "row mt-s" }, status, revertBtn, saveBtn));
  document.body.append(h("div", { class: "modal-backdrop", id: "config-editor", role: "dialog", "aria-modal": "true", "aria-labelledby": "config-editor-title" }, box));
  guardLeave(box, () => dirty);
  document.addEventListener("keydown", keys);
  if (first || files.length) load(first || files[0]);
}

// ------------------------------------------------------------- pick a world
// An existing world: a .zip uploaded from here, or a singleplayer world on the server's
// computer (Minecraft Launcher, Prism, Modrinth App, CurseForge). Calls onPick with
// { world, name, version } where `world` is what the API takes.
function pickWorld(onPick) {
  if ($("#pick-world")) return;
  const close = () => { const m = $("#pick-world"); if (m) m.remove(); };
  const list = h("div", {}, h("p", { class: "muted" }, "Looking for worlds…"));
  const note = h("p", { class: "muted small" });
  const picker = h("input", { type: "file", accept: ".zip", class: "hidden" });
  const choose = (w) => { close(); onPick(w); };
  picker.addEventListener("change", async () => {
    const f = picker.files[0];
    picker.value = "";
    if (!f) return;
    try {
      const r = await upload(`/api/hub/stage?filename=${encodeURIComponent(f.name.replace(/[^A-Za-z0-9 ()\[\]+_.,'-]/g, "_"))}`, f,
        (done) => { note.textContent = `Uploading ${f.name}: ${Math.round(done * 100)}%`; });
      choose({ world: r.id, name: f.name.replace(/\.zip$/i, ""), version: r.world ? r.world.version : null, mods: r.world ? r.world.mods || [] : [] });
    } catch (e) { if (!(e instanceof Unauthorized)) { note.textContent = ""; toast(e.message, true); } }
  });
  const box = h("div", { class: "modal" },
    h("h2", { id: "pick-world-title" }, "Choose a world"),
    h("h3", {}, "Upload a world"),
    h("p", { class: "muted small" }, "A .zip of a world folder (the folder with level.dat in it). On Windows: right-click the folder → Send to → Compressed (zipped) folder."),
    h("div", { class: "row" }, h("button", { class: "btn", type: "button", onclick: () => picker.click() }, "Upload a .zip…"), picker), note,
    h("h3", { class: "mt" }, "Worlds on ", hubInfo && hubInfo.local ? "this computer" : "the server's computer"),
    list,
    h("div", { class: "row mt" }, h("button", { class: "btn ghost", type: "button", onclick: close }, "Cancel")));
  document.body.append(h("div", { class: "modal-backdrop", id: "pick-world", role: "dialog", "aria-modal": "true", "aria-labelledby": "pick-world-title" }, box));
  api("/api/hub/saves").then((r) => {
    fill(list, r.worlds.length ? h("ul", { class: "list worlds" }, r.worlds.map((w) => h("li", {},
      w.icon ? h("img", { src: w.icon, alt: "" }) : h("div", { class: "noicon" }),
      h("div", { class: "grow" }, h("strong", {}, w.name), w.hardcore ? h("span", { class: "tag bad" }, "hardcore") : null,
        h("div", { class: "small muted" }, [w.launcher, w.version ? `Minecraft ${w.version}` : null, `played ${fmtTime(w.played)}`].filter(Boolean).join(" · "))),
      h("button", { class: "btn small primary", type: "button", onclick: () => choose({ world: "save:" + w.id, name: w.name, version: w.version, mods: w.mods || [] }) }, "Use"))))
      : h("p", { class: "empty" }, "No singleplayer worlds found. Upload one as a .zip instead."));
  }).catch((e) => fill(list, h("p", { class: "empty" }, e.message)));
}

// ------------------------------------------------------------ delete a server
// After a server is deleted: its Windows Firewall rule(s), made by Craft Conductor for its port, can go too (Windows
// asks for permission once). Keep leaves them.
async function offerRemoveFirewallRules(what, rules) {
  const listed = rules.map((x) => x.name).join("\n");
  const some = rules.length === 1 ? "this rule" : "these rules";
  const question = what
    ? `Remove the Windows Firewall ${rules.length === 1 ? "rule" : "rules"} for ${what}?\n\nCraft Conductor made ${some} to let friends reach port ${rules[0].port}, and nothing here uses that port any more:\n${listed}\n\nWindows asks for permission once.`
    : `Remove ${rules.length === 1 ? "this Windows Firewall rule" : `all ${rules.length} Windows Firewall rules`} that Craft Conductor made?\n\n${listed}\n\nServers that are still here will need Check my setup → Let them through Windows Firewall again for friends to reach them. Windows asks for permission once.`;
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
      h("strong", {}, one ? "It has a rule in Windows Firewall: " : `It has ${rules.length} rules in Windows Firewall: `),
      rules.map((x) => x.name).join(", "), ". ",
      `After it's deleted you'll be asked whether to remove ${one ? "that rule" : "them"} too.`));
  });
  const render = (error) => {
    const typed = h("input", { autocomplete: "off", placeholder: s.name });
    const go = async (e) => {
      e.preventDefault();
      if (everything && typed.value.trim() !== s.name) return render(`Type the server's name, ${s.name}, to delete everything.`);
      try {
        const rules = await lookup;
        const r = await api("/api/hub/delete", { method: "POST", body: { id: s.id, delete_files: everything } });
        close();
        toast(`${s.name}: ${r.message}`);
        if (after) after();
        if (rules.length) offerRemoveFirewallRules(s.name, rules);
      } catch (err) { if (!(err instanceof Unauthorized)) render(err.message); }
    };
    const choice = (value, title, desc) => h("button", { type: "button", class: "choice" + (everything === value ? " selected" : "") + (value ? " danger" : ""),
      onclick: () => { everything = value; render(); } }, h("strong", {}, title), h("span", { class: "small muted" }, desc));
    fill(box,
      h("h2", { id: "delete-title" }, `Delete ${s.name}?`),
      s.state === "running" || s.state === "starting" ? h("div", { class: "notice warn" }, "Stop the server first.") : null,
      h("p", {}, "Would you also like to delete its world, mods and everything else that belongs to it?"),
      firewallNote,
      h("div", { class: "choices" },
        choice(false, "Keep the files", `Take it off the list; the world and mods stay in ${s.folder}.`),
        choice(true, "Delete everything", "The world, mods, backups and settings are erased. This can't be undone.")),
      h("form", { class: "mt", onsubmit: go },
        everything ? h("label", {}, `Type ${s.name} to confirm`, typed) : null,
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
    if (action === "stop" && !(await confirmStop(s.players, s.name))) return;
    if (action === "start" && !(await memoryOkToStart(s.id, s.name))) return;
    const keep = action === "start" ? await startChoice(s.id) : {};  // (outside the Schedule's hours: how long to keep it on)
    if (!keep) return;
    busy.add(s.id);
    await act(() => api(`/api/servers/${s.id}/server/${action}`, { method: "POST", body: keep }),
      action === "start" ? `Starting ${s.name}…` : `Stopping ${s.name}…`);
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
    const label = (s) => s.state === "unavailable" ? "unavailable" : s.setup_pending ? "not set up" : s.state;
    // (rebuilt only when something shown here changed: see refill)
    refill(list, JSON.stringify([!!hb.single, !!hb.local, [...busy], hb.servers.map((s) => [s.id, s.name, s.state, s.setup_pending, s.problem,
      s.minecraft, s.loader, s.players, s.max_players, s.port, !!s.update, s.job && s.job.name, s.folder, s.join_requests || 0, s.icon || null])]),
      hb.servers.map((s) => h("div", { class: "card server-card" },
        h("div", { class: "row" },
          s.icon ? h("img", { class: "server-icon small", src: `/api/servers/${encodeURIComponent(s.id)}/server-icon?v=${s.icon}`, alt: "", width: 32, height: 32 }) : null,
          h("span", { class: "pill " + (s.setup_pending ? "pending" : s.state) }, label(s)),
          h("strong", { class: "grow server-name" }, s.name),
          s.join_requests ? h("a", { href: `#s/${s.id}/players`, class: "row", "aria-label": `${s.name}: see who asks to be let in` }, joinDot(s.join_requests)) : null),
        s.problem && s.state !== "unavailable"  // (a mistake typed into its craft-conductor.toml: it still runs on its earlier settings, #283)
          ? h("div", { class: "notice warn small", role: "status" }, s.problem) : null,
        h("div", { class: "muted" }, (s.state === "unavailable" && s.problem) || (s.minecraft ? `Minecraft ${s.minecraft} · ${s.loader}` : `${s.loader} · not installed yet`)),
        s.state === "unavailable" || s.setup_pending ? null
          : h("div", { class: "muted small" }, `${s.players} / ${s.max_players} players` + (s.port ? ` · port ${s.port}` : ""), s.update ? " · update ready" : ""),
        s.job ? h("div", { class: "row small" }, h("span", { class: "spinner" }), `${s.job.name}…`) : null,
        s.state === "unavailable" ? (isOwner() ? h("div", { class: "row mt-s" },
          ((b) => { if (b) { b.setAttribute("data-fkey", `${s.id}:folder`); b.setAttribute("aria-label", `${s.name}'s folder`); if (s.folder) b.title = s.folder; } return b; })(folderBtn("server", "Folder", s.id))) : null)
          : h("div", { class: "row mt-s wrap" },
          s.setup_pending ? (can("runtime.configure", s.id) ? h("a", { class: "btn primary", href: `#s/${s.id}/setup`, "data-fkey": `${s.id}:power` }, s.job ? "See progress" : "Finish setup")
            : s.job && can("mods.manage", s.id) ? h("a", { class: "btn primary", href: `#s/${s.id}/setup`, "data-fkey": `${s.id}:power` }, "See progress") : null)
            : !can("server.power", s.id) ? null
            : s.state === "stopped"
              // (each button names its server for a screen reader: "Start Alpha", not "Start" again and again, #217)
              ? h("button", { class: "btn primary", disabled: !!s.job || busy.has(s.id), "data-act": "start", "data-sid": s.id, "data-fkey": `${s.id}:power`, "aria-label": `Start ${s.name}` }, "Start")
              : h("button", { class: "btn danger", disabled: busy.has(s.id), "data-act": "stop", "data-sid": s.id, "data-fkey": `${s.id}:power`, "aria-label": `Stop ${s.name}` }, "Stop"),
          s.setup_pending ? null : h("a", { class: "btn", href: `#s/${s.id}/dashboard`, "data-fkey": `${s.id}:open`, "aria-label": `Open ${s.name}` }, "Open"),
          isOwner() ? ((b) => { if (b) { b.setAttribute("data-fkey", `${s.id}:folder`); b.setAttribute("aria-label", `${s.name}'s folder`); if (s.folder) b.title = s.folder; } return b; })(folderBtn("server", "Folder", s.id)) : null,
          !hb.single && !s.job && can("server.delete", s.id) ? h("button", { class: "btn ghost", "data-act": "delete", "data-sid": s.id, "data-fkey": `${s.id}:delete`, "aria-label": `Delete ${s.name}` }, "Delete") : null))),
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
        (done) => { importNote.textContent = `Uploading ${f.name}: ${Math.round(done * 100)}%`; });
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
      if (missing.length) toast(`Exports leave secrets out. Enter them again: ${missing.join("; ")}.`, false, 15000);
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
        : h("div", { class: "notice ok small" }, `Up to date: Minecraft ${r.minecraft} and every mod are the newest that work together.`));
    };
    const install = async () => {
      const r = await api("/api/hub/singleplayer/install", { method: "POST", body: { id: g.id } }).catch((e) => { toast(e.message, true); return null; });
      if (r) toast("A new tab opens: pick your launcher there. (No tab? Allow pop-ups, or use the address it shows.)");
    };
    return h("div", { class: "card server-card" },
      h("div", { class: "row" }, h("span", { class: "pill " + (inst ? "running" : "pending") }, inst ? "installed" : "not installed"),
        h("strong", { class: "grow server-name" }, g.name)),
      h("div", { class: "muted" }, `${(SP_LOADERS.find(([v]) => v === g.loader) || [, g.loader])[1]} · Minecraft ${inst ? inst.minecraft : g.minecraft === "latest" ? t("newest the mods support") : g.minecraft} · ${g.mods.length} mod(s)`),
      inst ? h("div", { class: "muted small" }, t("In:") + " " + (g.launchers || []).map((x) => LAUNCHER[x] || x).join(", ") + ` · ${ago(inst.at)}`) : null,
      h("div", { class: "row mt-s" },
        h("button", { class: "btn primary", onclick: check }, inst ? "Check for updates" : "Install…"),
        h("button", { class: "btn", onclick: () => openSpEditor(g, load) }, "Edit"),
        h("button", { class: "btn ghost", onclick: async () => {
          if (!(await ask(`Forget "${g.name}"? Craft Conductor stops keeping it up to date. The game and its worlds stay in your launcher; delete them there if you want them gone.`, { ok: "Forget it", danger: true }))) return;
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
      toast(version ? `Version ${label} picked: the game gets it (save to keep it), and updates leave it there.` : "It follows the newest build again (save to keep it).");
      resolved = null; renderPicked(); schedulePreview();
      return true;
    } } : null;
  const spHeld = (m) => pins.has(m.project) ? (pins.get(m.project).version === m.version_id ? m.version : "a picked version") : null;
  const checkGame = async (body) => {
    spCheck = { running: true };
    refreshModManager("singleplayer-mods");
    try {
      const result = await runFileCheck("singleplayer", "/api/hub/singleplayer/filecheck", body, (j) => {
        if (spCheck && spCheck.running) { spCheck.progress = j.total ? `${j.done} of ${j.total}` : ""; refreshModManager("singleplayer-mods"); }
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
        resolved.skipped.map((x) => h("div", { class: "small" }, `${x.name}: ${x.reason}`))) : null,
    ],
    onChange: () => renderPicked(),
  });
  const renderPicked = () => {
    const items = singleItems();
    fill(picked, modSummary(items, {
      noun: "mods", manage: "Manage Mods", open: openSingleMods,
      alert: fileCheckBad(spCheck) ? "Minecraft wouldn't start with these mods: open Manage Mods to fix it" : "",
      extra: previewError ? h("div", { class: "small warn-text" }, "Compatibility preview needs attention.") :
        resolved && chosen.size ? h("div", { class: "muted small" }, `Resolved for Minecraft ${resolved.minecraft} with ${resolved.loader} ${resolved.loader_version}.`) : null,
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
      h("div", { class: "info grow" }, h("div", { class: "name" }, m.name, " ", channelTag(m.channel)), h("div", { class: "desc" }, m.summary)),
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
    } catch (err) { if (!(err instanceof Unauthorized)) error.textContent = err.message; }
  };
  openSidePane(h("form", { class: "browse sp-editor", onsubmit: save },
    h("div", { class: "browse-left" },
      h("div", { class: "browse-filters" },
        h("div", { class: "row" }, h("strong", { class: "grow" }, game ? `Edit ${game.name}` : "New single-player game"),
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
      if (prefs.crash && s.crashed_at && s.crashed_at !== before.crashed_at) say(`${s.name} stopped unexpectedly`, "Craft Conductor restarts it if it can. Open Craft Conductor to see why.", id);
      if (prefs.update && s.update && !before.update) say(`Update ready for ${s.name}`, "Open Craft Conductor's Updates page to see it.", id);
      if (prefs.join && s.players > before.players) say(`Someone joined ${s.name}`, `${s.players} online now.`, id);
      if (prefs.request && (s.join_requests || 0) > (before.join_requests || 0)) say(`A friend asks to join ${s.name}`, "Allow them on the Players page.", id);
      const j = s.last_job, bj = before.last_job;
      if (prefs.job && j && j.ok === false && (!bj || bj.finished !== j.finished)) say(`${s.name}: ${j.name} failed`, j.message || "", id);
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
const confirmUpnp = () => ask(`Open the ports on your router?\n\n${UPNP_WARNING}\n\n${REACH_TEXT.router}`, { ok: "Open the ports", danger: true });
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
      h("span", { class: "muted" }, ` · ${p.label}`), p.ok ? null : h("span", { class: "bad-text" }, ` · ${p.error}`)));
    fill(box, h("h3", {}, "Router", infoTip("Asks your router to open the game and download ports, and closes them again when off. No UPnP? Forward them by hand (Help → Router setup) or use playit.gg.")),
      h("label", { class: "row check-row" }, on, h("span", {}, "Automatic port forwarding (UPnP)")),
      busy ? h("p", { class: "small" }, busy) : null,
      !busy && opened ? h("div", { class: "notice warn", role: "status" }, h("strong", {}, "Your server is open to the internet. "), risk) : null,
      !busy && st.enabled && !opened ? h("p", { class: "muted small", role: "status" }, "Nothing is open on your router now. If it works, " +
        risk[0].toLowerCase() + risk.slice(1)) : null,
      !busy && st.enabled && st.error ? h("div", { class: "notice warn" }, h("strong", {}, "It didn't work: "), st.error, ".") : null,
      !busy && st.enabled && !st.error && st.router ? h("p", { class: "small ok-text" },
        `${st.router}${st.external_ip ? ` (internet address ${st.external_ip})` : ""}`) : null,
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
      h("p", { class: "muted small" }, n ? `${n} hidden warning${n === 1 ? "" : "s"} in this browser.`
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
  if (w.role) role.append(h("option", { value: w.role }, "The role you picked before"));
  role.value = w.role || "";
  const roleRow = h("div", { class: "row mt-s" + (mode.value === "allow" ? "" : " hidden") }, h("span", { class: "small" }, "Only members with this role:"), guild, role);
  mode.addEventListener("change", () => roleRow.classList.toggle("hidden", mode.value !== "allow"));
  guild.addEventListener("change", async () => {
    fill(role, h("option", { value: "" }, "Anyone in the Discord server"));
    if (!guild.value) return;
    const x = await api(`/api/hub/discord/roles?guild=${encodeURIComponent(guild.value)}`).catch((e) => { toast(e.message, true); return null; });
    if (x) role.append(...x.roles.map((y) => h("option", { value: y.id }, `@${y.name}`)));
  });
  api("/api/hub/discord/guilds").then((g) => guild.append(...g.guilds.map((x) => h("option", { value: x.id }, x.name)))).catch(() => {});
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
      t(DISCORD_STATE[st.state] || st.state), st.state === "connected" ? ` (${st.guilds} ${t("Discord server(s)")})` : "", st.error && st.state !== "connected" ? ` · ${st.error}` : "") : null,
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
    if (c) channel.append(...c.channels.map((x) => h("option", { value: x.id }, `#${x.name}`)));
  };
  guild.addEventListener("change", loadChannels);
  api("/api/hub/discord/guilds").then((g) => { guild.append(...g.guilds.map((x) => h("option", { value: x.id }, x.name))); }).catch(() => {});
  const set = (id) => act(() => api("/api/hub/discord/status", { method: "POST", body: { channel: id } }),
    id ? "The status message is posted there and kept up to date" : "Status message stopped").then(after);
  return h("div", { class: "mt" }, h("h4", {}, "Live status message"),
    h("p", { class: "muted small" }, "One message in a channel that always shows whether each server is online, who's playing and its Minecraft version. Craft Conductor edits it as things change, and says when Craft Conductor is closed."),
    r.status_channel ? h("div", { class: "row" }, h("span", { class: "grow small ok-text" }, "✓ On, in a channel you picked."),
      h("button", { class: "btn small ghost", onclick: () => set("") }, "Stop"))
      : h("div", { class: "row" }, guild, channel, h("button", { class: "btn small", onclick: () => channel.value ? set(channel.value) : toast("Pick a channel.", true) }, "Keep a status message there")));
}

// Craft Conductor itself: sign-in, network access, and what Craft Conductor is.
// ------------------------------------------------------------- the phone app
// Craft Conductor on a phone's home screen (an installable web app), with notifications when it's
// closed (push.py). Phones need a secure address for both: Tailscale gives one in a click.
let installPrompt = null;  // (Chrome and Edge offer "Install app" through this event)
window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault(); installPrompt = e;
  const b = $("#phone-banner");  // (it can come after the phone banner was drawn: show its Install button)
  if (b) { b.remove(); phoneBanner(); }
  if ($("#pairing") && $("#pairing").dataset.getApp) showGetApp();
});
function registerWorker() {
  if (window.isSecureContext && "serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => null);
}
function b64uBytes(text) {
  const s = atob(text.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - text.length % 4) % 4));
  return Uint8Array.from(s, (c) => c.charCodeAt(0));
}
const PUSH_OK = () => window.isSecureContext && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
// This device's notifications for whoever is signed in, with this Craft Conductor's key: a subscription the
// browser kept from an earlier install (another key) is made again (#309).
async function pushSubscribe(reg) {
  const key = b64uBytes((await api("/api/hub/phone")).public_key);
  let sub = await reg.pushManager.getSubscription();
  const had = sub && sub.options && sub.options.applicationServerKey ? new Uint8Array(sub.options.applicationServerKey) : null;
  if (sub && had && (had.length !== key.length || had.some((b, i) => b !== key[i]))) { await sub.unsubscribe(); sub = null; }
  if (!sub) {
    sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key }).catch(async (e) => {
      const old = await reg.pushManager.getSubscription();  // (another key the browser didn't name: start again)
      if (!old) throw e;
      await old.unsubscribe();
      return reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
    });
  }
  const j = sub.toJSON();
  return api("/api/hub/phone/subscribe", { method: "POST", body: { endpoint: j.endpoint, keys: j.keys, name: deviceName() } });
}
// After signing in: notifications allowed on this device go to the person signed in now. Craft Conductor not
// knowing this device (a fresh install, #309), or it being the person's before (#313), is put right by
// itself. True when this device gets notifications.
let pushSynced = null;  // (once per sign-in: start() begins it, the phone banner waits for the same one)
function pushSync(fresh = false) {
  if (fresh || !pushSynced) pushSynced = pushSyncNow().catch(() => false);
  return pushSynced;
}
async function pushSyncNow() {
  if (!PUSH_OK() || Notification.permission !== "granted") return false;
  const reg = await navigator.serviceWorker.getRegistration().catch(() => null);
  const sub = reg && await reg.pushManager.getSubscription().catch(() => null);
  if (!sub) return false;
  const prefs = await api("/api/hub/phone/prefs", { method: "POST", body: { endpoint: sub.endpoint } }).catch(() => null);
  if (prefs && prefs.yours) return true;
  return !!(await pushSubscribe(reg).catch(() => null));
}
// Signing out: this device stops getting the signed-out person's notifications (the browser keeps its
// permission, so the next person to sign in gets them, #313).
async function pushForget() {
  if (!PUSH_OK()) return;
  const reg = await navigator.serviceWorker.getRegistration().catch(() => null);
  const sub = reg && await reg.pushManager.getSubscription().catch(() => null);
  if (sub) await api("/api/hub/phone/unsubscribe", { method: "POST", body: { endpoint: sub.endpoint } }).catch(() => null);
}
function deviceName() {
  const ua = navigator.userAgent;
  return /iPhone/.test(ua) ? "iPhone" : /iPad/.test(ua) ? "iPad" : /Android/.test(ua) ? (/Mobile/.test(ua) ? "Android phone" : "Android tablet")
    : /Windows/.test(ua) ? "Windows computer" : /Mac/.test(ua) ? "Mac" : /Linux/.test(ua) ? "Linux computer" : "A device";
}
// On a phone, a line at the top says how to get the app: why it's a browser tab on a plain address
// (phones only install web apps from a secure one), Install the app on a secure one, then
// notifications once it's installed. Paired phones can't open Craft Conductor settings, so this is
// how they get there. "Not now" hides it for two weeks.
const PHONE = /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent);
const PHONE_BANNER_KEY = "craft-conductor-phone-banner";
async function phoneBanner() {
  if (!PHONE || $("#phone-banner")) return;
  const standalone = window.matchMedia && window.matchMedia("(display-mode: standalone)").matches;
  const secure = window.isSecureContext && "serviceWorker" in navigator;
  const pushOk = secure && "PushManager" in window && "Notification" in window;
  let subscribed = false;
  if (standalone && pushOk) {
    subscribed = await pushSync();
    if (subscribed) return;
  }
  if (standalone && !pushOk) return;  // (an older phone that can't get notifications from web apps)
  const kind = !secure ? "plain" : standalone ? "notify" : "install";
  try { if (Number(localStorage.getItem(`${PHONE_BANNER_KEY}-${kind}`) || 0) > Date.now()) return; } catch (_) { /* private mode */ }
  const later = () => {
    try { localStorage.setItem(`${PHONE_BANNER_KEY}-${kind}`, String(Date.now() + 14 * 86400e3)); } catch (_) { /* private mode */ }
    box.remove();
  };
  const iOS = /iPhone|iPad|iPod/.test(navigator.userAgent);
  const box = h("div", { class: "notice phone-banner small", id: "phone-banner", role: "region", "aria-label": "Phone app" });
  const openSettings = () => {
    const close = () => { const m = $("#phone-dialog"); if (m) m.remove(); };
    document.body.append(h("div", { class: "modal-backdrop", id: "phone-dialog", role: "dialog", "aria-modal": "true", "aria-labelledby": "phone-dialog-title" },
      h("div", { class: "modal compact" }, h("div", { class: "row" }, h("h2", { id: "phone-dialog-title", class: "grow" }, "Phone app"),
        h("button", { class: "btn ghost small", onclick: close }, "Close")), phoneCard({ deviceOnly: true }))));
  };
  let secureUrl = null;
  if (kind === "plain") {
    const info = await api("/api/hub/phone?tailscale=1").catch(() => null);
    secureUrl = info && info.secure_url;
  }
  const notNow = h("button", { class: "btn small ghost", onclick: later }, "Not now");
  if (kind === "plain") fill(box, h("strong", {}, "This is Craft Conductor in your browser, not the app yet."), " ",
    t("Phones only install it as an app (with notifications, even when it's closed) from a secure address."), " ",
    secureUrl ? h("span", {}, t("Open the secure address with Tailscale on:"), " ", h("a", { href: secureUrl }, secureUrl))
      : t("On the computer: Craft Conductor settings → Connections → Phone app → Use Tailscale for the phone app. Then open the https://….ts.net address it shows."),
    h("div", { class: "row mt-s" }, notNow));
  else if (kind === "install") fill(box, h("strong", {}, "Put Craft Conductor on your home screen."), " ",
    iOS ? t("Press Share, then Add to Home Screen, and open it from there. It signs in separately: with your password, or Pair with a code.")
      : installPrompt ? t("It opens like an app, and can tell you when a server needs you.")
        : t("In the browser's menu (⋮), choose Install app or Add to Home screen."),
    h("div", { class: "row mt-s" },
      installPrompt ? h("button", { class: "btn small primary", onclick: async () => { installPrompt.prompt(); installPrompt = null; box.remove(); } }, "Install the app") : null,
      h("button", { class: "btn small", onclick: openSettings }, "Notifications"), notNow));
  else fill(box, h("strong", {}, "Get a notification when a server needs you."), " ",
    t("A crash, a friend asking to join, an update held back: even when the app is closed."),
    h("div", { class: "row mt-s" }, h("button", { class: "btn small primary", onclick: openSettings }, "Turn on notifications"), notNow));
  $("#stage").before(box);
}
// ----------------------------------------------- the control panel from outside your home
// Two free ways, for the control panel (HTTPS), not the game (each server's Friends page has that):
// Tailscale keeps it private, for your own devices and the people you share this computer with;
// Cloudflare's quick tunnel puts it on the internet for a few hours. Requests through either never
// count as "on this computer" (tunnels.py), and both need a strong password.
const OUTSIDE_TEXT = {
  tailscale: "Private to your devices (and shared users). Free for up to 6 people, end-to-end encrypted.",
  cloudflare: "Temporary public URL for a few hours. Free, no account needed.",
  never: "Don't forward the control panel's port or point playit.gg at it: anyone on the internet could reach it.",
};
// `changed`: after Use Tailscale or Stop, the dialog around it reloads (its pairing addresses change too).
function outsideChooser(strong, changed = null) {
  const box = h("div", { class: "outside" });
  let ts = null, cf = null, funnelAllowed = false, pick = null, polls = 0, pollTimer = null, endTimer = null;
  const out = h("div", { class: "mt-s" });
  const load = async () => {
    const [p, c] = await Promise.all([api("/api/hub/phone?tailscale=1").catch(() => null), api("/api/hub/cloudflare").catch(() => null)]);
    ts = p && p.tailscale;
    funnelAllowed = !!(p && p.funnel_allowed);
    cf = c;
    if (pick === null) pick = cf && cf.running ? "cloudflare" : "tailscale";
    render();
    clearTimeout(pollTimer);
    // (while cloudflared downloads, or the tunnel opens: a few times, then it stops asking)
    if (cf && (cf.download.state === "downloading" || cf.starting) && polls++ < 150 && box.isConnected) pollTimer = setTimeout(load, 2000);
    // (and once more just after the tunnel's end: it closes by itself then, and this says so, #323)
    clearTimeout(endTimer);
    if (cf && cf.running && cf.ends && box.isConnected) endTimer = setTimeout(() => { if (box.isConnected) load(); }, Math.max(0, cf.ends * 1000 - Date.now()) + 5000);
  };
  const tailscaleUse = async (funnel) => {
    if (funnel && !(await ask("Put the control panel on the internet with Tailscale Funnel?\n\nAnyone who finds the address can reach the sign-in page, and Tailscale can't tell your own devices from strangers there.", { ok: "Put it on the internet", danger: true, safe: true }))) return;
    const r = await api("/api/hub/phone/tailscale", { method: "POST", body: { on: true, funnel } }).catch((e) => { toast(e.message, true); return null; });
    if (!r) return;
    if (!r.ok) {
      fill(out, h("div", { class: "notice warn small" }, r.message,
        r.enable_url ? h("div", {}, "Tailscale needs this switched on for your account first (one click): ",
          h("a", { href: r.enable_url, target: "_blank", rel: "noopener noreferrer" }, "switch it on ↗"), ", then press the button again.") : null));
      return;
    }
    toast(funnel ? "The control panel is on the internet at " + r.url : "Ready: your devices can open " + r.url);
    (changed || load)();
  };
  const tailscaleStop = async () => { await act(() => api("/api/hub/phone/tailscale", { method: "POST", body: { on: false } }), "Stopped"); (changed || load)(); };
  const tailscalePart = () => {
    const recheck = h("button", { class: "link-btn", onclick: load }, "check again");
    if (!ts) return h("p", { class: "small muted" }, "Couldn't ask Tailscale.");
    if (!ts.installed) return h("ol", { class: "steps small" },
      h("li", {}, "Install ", h("a", { href: "https://tailscale.com/download", target: "_blank", rel: "noopener noreferrer" }, "Tailscale ↗"), " on this computer and on your phone (free for personal use)."),
      h("li", {}, "Sign in to the same account on both."),
      h("li", {}, "Then ", recheck, "."));
    if (!ts.running || !ts.name) return h("p", { class: "small" }, "Tailscale is installed but isn't signed in and connected on this computer. Open it and sign in, then ", recheck, ".");
    const people = h("details", { class: "small mt-s" }, h("summary", {}, "Let the people you invited in, too"),
      h("p", {}, "They need Tailscale on their phone or computer as well, with a free account of their own. Two ways:"),
      h("ol", {},
        h("li", {}, h("strong", {}, "Share just this computer (simplest): "), "in Tailscale's admin console, open Machines, find this computer, press Share… and send them the link. They reach this computer and nothing else of yours."),
        h("li", {}, h("strong", {}, "Invite them to your Tailscale network: "), "admin console → Users → Invite users. They count toward the free plan's 6 people, and can reach your other devices too unless you limit it there.")),
      h("p", {}, "Either way they open ", h("code", {}, `https://${ts.name}`), ", sign in with their own username and password, and can do only what you gave them (People)."));
    if (ts.serving) return h("div", {},
      h("div", { class: `notice ${ts.funnel ? "warn" : "ok"} small` }, ts.funnel ? "On the internet for anyone (Funnel): " : "Ready. On your devices (with Tailscale on), open ",
        h("a", { href: `https://${ts.name}/`, target: "_blank", rel: "noopener noreferrer" }, h("strong", {}, `https://${ts.name}`))),
      h("div", { class: "row mt-s wrap" },
        ts.funnel ? h("button", { class: "btn small", onclick: () => tailscaleUse(false) }, "Back to only my devices")
          : funnelAllowed ? h("button", { class: "btn small danger", onclick: () => tailscaleUse(true) }, "Put it on the internet too (Funnel)") : null,
        h("button", { class: "btn small ghost", onclick: tailscaleStop }, "Stop using Tailscale for this")),
      people, out);
    return h("div", {},
      h("p", { class: "small" }, `Tailscale is on (${ts.name}). Craft Conductor can give this computer a secure address there.`),
      h("div", { class: "row wrap" }, h("button", { class: "btn primary small", disabled: !strong, onclick: () => tailscaleUse(false) }, "Use Tailscale"),
        funnelAllowed ? h("button", { class: "btn small danger", disabled: !strong, onclick: () => tailscaleUse(true) }, "Use it with Funnel (on the internet)") : null),
      people, out);
  };
  const cfDownload = async () => {
    const r = await api("/api/hub/cloudflare/download", { method: "POST", body: {} }).catch((e) => { toast(e.message, true); return null; });
    if (r) { polls = 0; load(); }
  };
  const cfStart = async () => {
    if (!(await ask(`Open the control panel to the internet for ${cf.hours} hours?` + "\n\n" + cf.downsides.map((d) => "• " + t(d)).join("\n"),
      { ok: "Open it", danger: true, safe: true }))) return;
    fill(out, h("p", { class: "small muted" }, "Opening… (Cloudflare can take half a minute)"));
    const r = await api("/api/hub/cloudflare/start", { method: "POST", body: {} }).catch((e) => { toast(e.message, true); return null; });
    fill(out);
    if (r && r.address) toast("The control panel is on the internet at " + r.address);
    polls = 0;
    load();
  };
  const cfStop = async () => { await act(() => api("/api/hub/cloudflare/stop", { method: "POST", body: {} }), "The control panel is off the internet again"); load(); };
  const cloudflarePart = () => {
    if (!cf) return h("p", { class: "small muted" }, "Couldn't load this.");
    const about = h("p", { class: "small muted" }, "cloudflared is Cloudflare's program. Craft Conductor downloads it from Cloudflare's GitHub page only when you press the button, checks it (its checksum, and on Windows Cloudflare's signature), and runs it as its own program while the tunnel is open. It's stopped after ",
      String(cf.hours), " hours, when you press Stop, or when Craft Conductor closes. ",
      h("a", { href: cf.about, target: "_blank", rel: "noopener noreferrer" }, "About quick tunnels ↗"), " · ",
      h("a", { href: cf.terms, target: "_blank", rel: "noopener noreferrer" }, "Cloudflare's terms ↗"));
    const downsides = h("ul", { class: "small" }, cf.downsides.map((d) => h("li", {}, t(d))));
    let action;
    const dl = cf.download || {};
    if (cf.running) {
      const ends = new Date(cf.ends * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
      action = cf.address ? h("div", {},
        h("div", { class: "notice warn small" }, "On the internet until ", ends, ": ",
          h("a", { href: cf.address, target: "_blank", rel: "noopener noreferrer" }, h("strong", {}, cf.address))),
        h("div", { class: "row mt-s" }, h("button", { class: "btn small ghost", onclick: () => navigator.clipboard.writeText(cf.address).then(() => toast("Copied")) }, "Copy"),
          h("button", { class: "btn small danger", onclick: cfStop }, "Stop now")))
        : h("p", { class: "small muted" }, "Opening…");
    } else if (!cf.installed && cf.mac) {
      action = h("p", { class: "small" }, "On a Mac, install cloudflared with Homebrew (", h("code", {}, "brew install cloudflared"), "), then ", h("button", { class: "link-btn", onclick: load }, "check again"), ".");
    } else if (!cf.installed) {
      action = dl.state === "downloading"
        ? h("p", { class: "small muted" }, "Downloading cloudflared… ", dl.size ? `${Math.round(100 * dl.got / dl.size)}%` : fmtBytes(dl.got || 0))
        : h("div", {}, dl.state === "error" ? h("div", { class: "notice bad small" }, dl.error) : null,
          h("button", { class: "btn small", onclick: cfDownload }, "Download cloudflared"));
    } else {
      const closed = cf.closed ? new Date(cf.closed * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
      action = h("div", {}, cf.error ? h("div", { class: "notice bad small" }, cf.error) : null,
        closed ? h("div", { class: "notice small", role: "status" }, `Closed at ${closed} after ${cf.hours} hours: the control panel is off the internet again.`) : null,
        h("button", { class: "btn primary small", disabled: !strong, onclick: cfStart }, `Open to the internet for ${cf.hours} hours`));
    }
    return h("div", {}, h("p", { class: "small" }, "Downsides:"), downsides, about, action, out);
  };
  const render = () => {
    // (the same kind of chooser as Friends outside your home: one button each, the one picked pressed)
    const choice = (id, title, tag) => h("button", { type: "button", class: "choice" + (pick === id ? " selected" : ""),
      "aria-pressed": String(pick === id), "data-outside": id, onclick: () => { pick = id; fill(out); render(); } },
      h("strong", {}, title, tag ? [" ", h("span", { class: "tag" }, tag)] : null), h("span", { class: "small muted" }, OUTSIDE_TEXT[id]));
    fill(box,
      h("p", { class: "small" }, "Home Wi-Fi connects directly. Away from home, pick a free option (control panel only):"),
      h("div", { class: "choices", role: "group", "aria-label": "Reach the control panel from outside" },
        choice("tailscale", "Tailscale", "recommended"), choice("cloudflare", "Cloudflare quick tunnel, for a few hours")),
      !strong ? h("div", { class: "notice warn small" }, "First set a strong password (step 1): anyone using these signs in from another device.") : null,
      pick === "tailscale" ? tailscalePart() : cloudflarePart(),
      h("div", { class: "notice warn small mt-s" }, h("strong", {}, "Never: "), t(OUTSIDE_TEXT.never)));
  };
  fill(box, h("p", { class: "muted small" }, "Loading…"));
  load();
  return box;
}

// ------------------------------------------- safety rules you may switch off (Advanced)
// Also `[web] accept_risks` in craft-conductor.toml. Switching one off asks first, only works at this
// computer, and shows an alert to dismiss, once; while any is off the top of the page says so.
function risksAlert(text) {
  const id = "risks-alert";
  closeToast(id);
  playSound("problem");
  stickyToast(id, [h("strong", {}, "A safety rule is switched off now"),
    h("p", { class: "small" }, "While they're off, Craft Conductor is less protected:"),
    h("ul", { class: "small" }, h("li", {}, t(text))),
    h("p", { class: "small muted" }, "Switch them back on in Craft Conductor settings → Advanced."),
    h("div", { class: "row mt-s" }, h("button", { class: "btn small primary", onclick: () => closeToast(id) }, "I understand"))]);
}
function risksCard() {
  const body = h("div", {}, h("p", { class: "muted small" }, "Loading…"));
  const el = card(["Safety rules", infoTip("Power users can also configure [web] accept_risks in craft-conductor.toml. Tunnel requests and download verification cannot be bypassed.")], body);
  const load = async () => {
    const r = await api("/api/hub/risks").catch((e) => { fill(body, h("div", { class: "notice bad small" }, e.message)); return null; });
    if (!r) return;
    const row = (x) => h("li", {}, h("label", { class: "row check-row grow" },
      h("input", { type: "checkbox", checked: x.on, disabled: x.in_file, onchange: async (e) => {
        const on = e.target.checked;
        if (on && !(await ask(t("Switch this safety rule off?") + "\n\n" + t(x.text) + ".", { ok: "Switch it off", danger: true, safe: true }))) { e.target.checked = false; return; }
        const done = await act(() => api("/api/hub/risks", { method: "POST", body: { name: x.name, on } }));
        if (done && on) risksAlert(x.text);
        load();
      } }),
      h("span", {}, t(x.text), x.in_file ? h("span", { class: "muted small" }, " (set in craft-conductor.toml)") : null)));
    fill(body,
      h("p", { class: "small" }, "Only override these if you understand the risk. Enabling requires local access."),
      h("ul", { class: "list" }, r.risks.map(row)));
  };
  load();
  return el;
}

function phoneCard({ deviceOnly = false, title = null } = {}) {  // deviceOnly: just this device (Notifications, the phone banner's window)
  const body = h("div", {}, h("p", { class: "muted small" }, "Loading…"));
  const el = card(deviceOnly ? title : "Phone app", body);
  const secure = window.isSecureContext && "serviceWorker" in navigator;
  const pushOk = secure && "PushManager" in window && "Notification" in window;
  const standalone = window.matchMedia && window.matchMedia("(display-mode: standalone)").matches;
  const iOS = /iPhone|iPad/.test(navigator.userAgent);
  let info = null, mine = null, prefs = null, ts = null;
  const tsOut = h("div", { class: "mt-s" });
  const subscription = async () => {
    if (!pushOk) return null;
    const reg = await navigator.serviceWorker.getRegistration();
    return reg ? reg.pushManager.getSubscription() : null;
  };
  const load = async (checkTailscale = false) => {
    info = await api(`/api/hub/phone${checkTailscale ? "?tailscale=1" : ""}`).catch(() => null);
    if (info && info.tailscale) ts = info.tailscale;
    await pushSync();  // (this device turned on again for whoever is signed in, when it was someone else's: first)
    mine = await subscription().catch(() => null);
    prefs = mine ? await api("/api/hub/phone/prefs", { method: "POST", body: { endpoint: mine.endpoint } }).catch(() => null) : null;
    if (mine && !(prefs && prefs.yours)) { mine = null; prefs = null; }  // (not this Craft Conductor's, or someone else's: off, #309 #313)
    render();
  };
  const choices = () => {  // what this device hears about
    if (!mine || !prefs) return null;
    const save = async () => {
      const kinds = Object.keys(prefs.all).filter((k) => boxes[k].checked);
      const r = await api("/api/hub/phone/prefs", { method: "POST", body: { endpoint: mine.endpoint, kinds } }).catch((e) => { toast(e.message, true); return null; });
      if (r) { prefs = r; toast("Saved"); }
    };
    const boxes = {};
    return h("fieldset", { class: "mt-s choices" }, h("legend", { class: "small" }, "Notify this device about"),
      Object.entries(prefs.all).map(([k, label]) => h("label", { class: "rule small" },
        boxes[k] = h("input", { type: "checkbox", checked: prefs.kinds.includes(k), onchange: save }), " ", label)));
  };
  const enable = async () => {
    const perm = await Notification.requestPermission();
    if (perm !== "granted") { toast("Notifications are blocked for this site: allow them in the browser's settings, then try again.", true); return; }
    const reg = await navigator.serviceWorker.register("/sw.js");
    await navigator.serviceWorker.ready;
    const r = await pushSubscribe(reg).catch((e) => { toast(e.message, true); return null; });
    if (r) {
      toast("Notifications are on for this device");
      const banner = $("#phone-banner");  // (its "Turn on notifications" is done: it goes, #312)
      if (banner) banner.remove();
    }
    load();
  };
  const disable = async () => {
    const sub = await subscription();
    if (sub) {
      await api("/api/hub/phone/unsubscribe", { method: "POST", body: { endpoint: sub.endpoint } }).catch(() => null);
      await sub.unsubscribe().catch(() => null);
    }
    toast("Notifications are off for this device");
    load();
  };
  const test = async () => {
    const sub = await subscription();
    if (!sub) return;
    const r = await api("/api/hub/phone/test", { method: "POST", body: { endpoint: sub.endpoint } }).catch((e) => { toast(e.message, true); return null; });
    if (r) toast(r.ok ? "Sent: it should appear in a moment" : `It didn't go through: ${(r.results[0] || {}).error || "the push service said no"}`, !r.ok);
  };
  const useTailscale = async () => {
    const r = await api("/api/hub/phone/tailscale", { method: "POST", body: { on: true } }).catch((e) => { toast(e.message, true); return null; });
    if (!r) return;
    if (!r.ok) {
      fill(tsOut, h("div", { class: "notice warn small" }, r.message,
        r.enable_url ? h("div", {}, "Tailscale needs HTTPS switched on for your account first (one click): ",
          h("a", { href: r.enable_url, target: "_blank", rel: "noopener noreferrer" }, "switch it on ↗"), ", then press the button again.") : null));
      return;
    }
    toast("Done: your phone can open " + r.url);
    load(true);
  };
  const stopTailscale = async () => {
    await act(() => api("/api/hub/phone/tailscale", { method: "POST", body: { on: false } }), "Stopped");
    load(true);
  };
  const tailscaleBox = () => {
    if (!ts) return h("button", { class: "btn small", onclick: () => load(true) }, "Check for Tailscale");
    if (!ts.installed) return h("p", { class: "small" }, "Tailscale isn't on this computer. It's free for personal use: install it here and on your phone from ",
      h("a", { href: "https://tailscale.com/download", target: "_blank", rel: "noopener noreferrer" }, "tailscale.com/download ↗"),
      ", sign in to the same account on both, then ", h("button", { class: "link-btn", onclick: () => load(true) }, "check again"), ".");
    if (!ts.running || !ts.name) return h("p", { class: "small" }, "Tailscale is installed but isn't signed in and connected on this computer. Open it and sign in, then ",
      h("button", { class: "link-btn", onclick: () => load(true) }, "check again"), ".");
    if (ts.serving) return h("div", {},
      h("div", { class: "notice ok small" }, "Ready. On your phone (with Tailscale on), open ",
        h("a", { href: `https://${ts.name}/`, target: "_blank", rel: "noopener noreferrer" }, h("strong", {}, `https://${ts.name}`)),
        ". Sign in with your password, or pair the phone under Remote access & phones and pick the \"Tailscale, secure\" address."),
      h("button", { class: "btn small ghost mt-s", onclick: stopTailscale }, "Stop using Tailscale for this"));
    return h("div", {},
      h("p", { class: "small" }, `Tailscale is on (${ts.name}). Craft Conductor can use it to give this computer a secure address that only your own devices can reach.`),
      h("button", { class: "btn primary small", onclick: useTailscale }, "Use Tailscale for the phone app"), tsOut);
  };
  const render = () => {
    if (!info) { fill(body, h("p", { class: "muted small" }, "Couldn't load the phone app settings.")); return; }
    const here = !secure
      ? h("div", { class: "notice small" }, "This page isn't on a secure address, so this device can't install the app or get notifications here. Open Craft Conductor on your phone at a secure address (see below), and turn them on there.")
      : !pushOk
        ? h("div", { class: "notice small" }, iOS && !standalone
          ? "On iPhone and iPad, first add Craft Conductor to the Home Screen: press Share, then Add to Home Screen. Open it from there, and turn notifications on here."
          : "This browser can't get notifications from web apps.")
        : h("div", {},  // (the words above the buttons: beside them, a phone squeezes them to a sliver, #117)
          mine ? [h("p", { class: "ok-text small" }, "✓ Notifications are on for this device."),
            h("div", { class: "row wrap" }, h("button", { class: "btn small", onclick: test }, "Send a test"),
              h("button", { class: "btn small ghost", onclick: disable }, "Turn off"))]
            : [h("p", { class: "small" }, "Get alerts for crashes, join requests, blocked updates, and lag."),
              h("div", { class: "row wrap" }, h("button", { class: "btn primary small", onclick: enable }, "Turn on notifications here"))]);
    fill(body,
      h("p", { class: "muted small" }, deviceOnly ? "Alerts for crashes, join requests, blocked updates and lag, even when Craft Conductor is closed."
        : "Install as a phone app with push notifications."),
      // (turned on in one place, Sounds & notifications → Notifications, #332)
      deviceOnly ? [here, choices()] : h("p", { class: "small" }, t("To get notifications on a phone, turn them on in the app itself: Craft Conductor settings → Sounds & notifications → Notifications.")),
      installPrompt && !standalone ? h("button", { class: "btn small mt-s", onclick: () => { installPrompt.prompt(); installPrompt = null; render(); } }, "Install the app") : null,
      info.devices.length && !deviceOnly ? h("div", { class: "mt-s" }, h("h4", {}, "Devices with notifications on"),
        h("ul", { class: "list" }, info.devices.map((d) => h("li", {}, h("span", { class: "grow" }, d.name, h("span", { class: "muted small" }, ` · since ${fmtTime(d.created)}`)),
          h("button", { class: "btn small ghost", onclick: async () => { await act(() => api("/api/hub/phone/remove", { method: "POST", body: { id: d.id } }), "Removed"); load(); } }, "Remove"))))) : null,
      deviceOnly ? null : [h("h4", { class: "mt" }, "Secure address (HTTPS)"),
      h("p", { class: "muted small" }, "Required for phone install and notifications. Tailscale is the easiest free option."),
      info.strong ? tailscaleBox() : h("div", { class: "notice warn small" }, "First set a strong password above: the phone signs in from another device."),
      h("details", { class: "mt-s small" }, h("summary", {}, "Put it on your phone"),
        h("ol", {},
          h("li", {}, "On the phone, open the secure address (with Tailscale on)."),
          h("li", {}, "iPhone or iPad: in Safari press Share → Add to Home Screen, then open Craft Conductor from the Home Screen. Android: in Chrome press ⋮ → Install app (or Add to Home screen)."),
          h("li", {}, "In the app, go to Craft Conductor settings → Sounds & notifications → Turn on notifications here."))),
      h("details", { class: "small" }, h("summary", {}, "Other ways to get a secure address"),
        h("p", {}, "Cloudflare's quick tunnel gives one for a few hours (Remote access & phones → Away from home), but its address changes every time, so an installed app stops working. Your own domain with a reverse proxy (Caddy, nginx) that has a real certificate works too: add its host name to [web] allowed_hosts, and keep a strong password, since that address is on the internet."))]);
  };
  load();
  return el;
}

// The section Craft Conductor settings opens on, once (a link elsewhere sets it: "→ Folders").
let preferencesSection = "";
views["craft-conductor"] = () => {
  if (!isOwner()) {
    const sections = [
      ["Your account", "Username, password, and passkeys.", accountCard()],
      ["Appearance", "Theme, style, language, and display.", lookCard(), languageCard(), displayCard()],
      ["Sounds & notifications", "Sounds, browser alerts, and warnings.", soundsCard(), notificationsCard()],
    ];
    fill($("#main"), h("h1", { class: "view-title" }, "Craft Conductor settings"),
      ...sections.map(([title, description, ...cards]) => h("section", { class: "preferences-panel" },
        h("h3", {}, title), h("p", { class: "muted" }, description), ...cards.filter(Boolean))));
    return {};
  }
  const security = h("div", { class: "mb" });
  const network = h("div", { class: "mb" });
  const sharing = h("div", { class: "mb", id: "sharing" });
  let sharingDrawn = false;
  const renderSharing = (hb) => {
    if (!hb || hb.single || !hb.share) { fill(sharing); return; }
    if (sharingDrawn) return;  // don't wipe what's being typed on every refresh
    sharingDrawn = true;
    const s = hb.share;
    const address = h("input", { value: s.address, placeholder: s.lan_ip ? `automatic (${s.lan_ip} on your network)` : "automatic" });
    const port = h("input", { type: "number", min: 1024, max: 65535, value: s.port });
    fill(sharing, card("Sharing with friends",
      h("p", { class: "muted small" }, "Settings for friend invite downloads."),
      h("div", { class: "grid" },
        h("label", {}, "Your public address (host name or IP)", address,
          h("span", { class: "muted small" }, "Leave empty to use the address from the invite link.")),
        h("label", {}, "Download port", port, h("span", { class: "muted small" }, "Forward this TCP port on your router (only open while a link is active)."))),
      h("div", { class: "row mt-s" }, h("button", { class: "btn primary", onclick: async () => {
        const r = await act(() => api("/api/hub/share", { method: "POST", body: { address: address.value.trim(), port: Number(port.value) } }), "Saved");
        if (r && r.share.error) toast(r.share.error, true);
      } }, "Save"),
      h("span", { class: "muted small" }, s.running ? `Sharing is on (port ${s.port}).` : s.error || "Sharing is off: no server has a friend download switched on.")),
      h("h3", { class: "mt-l" }, "Friends outside your home"),
      h("p", { class: "muted small" }, "Remote play method per server."),
      (hb.servers || []).filter((sv) => !sv.setup_pending).map((sv) => h("details", { class: "mt-s reach-server" },
        h("summary", {}, sv.name), reachCard(sv.id, { compact: true }))),
      routerBox()));
  };
  const renderSecurity = (hb) => {
    const a = (hb && hb.auth) || {};
    const label = { password: "Password", pin: "PIN" }[a.mode] || "…";
    fill(security, card("Sign-in",
      h("div", { class: "row" },
        h("span", { class: "grow" }, a.managed ? "Password set in craft-conductor.toml ([web] password)" : a.default ? "Default password (PASSWORD) — please change it" : label),
        a.managed ? null : h("button", { class: "btn", onclick: () => showSecurity(false) }, "Change"))));
    if (!hb || hb.single) { fill(network); return; }
    fill(network, card("Remote access & phones",
      h("p", { class: "muted small" }, hb.network_access
        ? "Remote devices and paired phones can connect."
        : "Local only. Enable to manage from a phone or another PC."),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: openRemoteAccess }, ccText("🔒 Remote access & phones…", "lock"))),
      h("p", { class: "muted small" }, `Servers folder: ${hb.home}`)));
  };
  // Windows: take every rule Craft Conductor made out of Windows Firewall (before deleting Craft Conductor, say).
  const firewallCard = h("div", { class: "mb" });
  if (hubInfo && hubInfo.local) api("/api/hub/firewall-rules?available=1").then((r) => {
    if (!r.available) return;
    const remove = async () => {
      const found = await act(() => api("/api/hub/firewall-rules?all=1"));
      if (!found) return;
      if (!found.rules.length) { toast("Craft Conductor has no rules in Windows Firewall"); return; }
      await offerRemoveFirewallRules(null, found.rules);
    };
    fill(firewallCard, card("Windows Firewall",
      h("p", { class: "muted small" }, "Remove firewall rules added for server and download ports."),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: remove }, "Remove firewall rules…"))));
  }).catch(() => null);
  const about = h("div", { class: "mt" });
  // Where the update stands, from the same place as the dots and the prompt (hubInfo.self_update).
  const updateStatus = h("div", { class: "mt-s", id: "about-update" });
  const renderUpdateStatus = () => {
    const u = hubInfo && hubInfo.self_update;
    const busy = !!(u && u.in_progress) || !!updateWatch;
    fill(updateStatus, u
      ? h("div", { class: "row" },
        updateDot(),
        h("span", { class: "grow" }, `Craft Conductor ${u.version}${u.prerelease ? " (beta)" : ""} is available (you have ${u.current}). `,
          u.url ? h("a", { href: u.url, target: "_blank", rel: "noopener noreferrer" }, "What's new ↗") : null,
          u.can_install ? null : h("span", { class: "muted" }, ` ${u.reason}`)),
        u.can_install ? h("button", { class: "btn primary small", disabled: busy, onclick: () => startSelfUpdate(u) }, busy ? "Updating…" : "Update now") : null)
      : h("p", { class: "muted small" }, "No newer version is known. Check to look again."),
      u && u.failure && !busy ? h("p", { class: "small bad-text" }, `The last update attempt failed: ${u.failure.message}`) : null);
  };
  const loadAbout = async () => {
    const [n, lic] = await Promise.all([api("/api/notice").catch(() => null), api("/api/licenses").catch(() => null)]);
    if (!n || !lic) return;
    const s = hubInfo || {};
    const row = (x) => h("tr", {}, h("td", {}, x.name), h("td", {}, x.license), h("td", { class: "muted" }, x.use),
      h("td", {}, h("a", { href: x.url, target: "_blank", rel: "noopener noreferrer" }, "↗")));
    const table = (title, rows) => [h("h3", { class: "mt-l" }, title), h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Name"), h("th", {}, "License"), h("th", {}, "Used for"), h("th", {}))),
      h("tbody", {}, rows.map(row)))];
    fill(about,
      card("About Craft Conductor",
        h("dl", { class: "kv" },
          h("dt", {}, "Version"), h("dd", {}, s.version || ""),
          h("dt", {}, "License"), h("dd", {}, h("a", { href: lic.project.url, target: "_blank", rel: "noopener noreferrer" }, lic.project.license))),
        updateStatus,
        h("div", { class: "row mt-s" },
          h("button", { class: "btn", onclick: async () => {
            const r = await act(() => api("/api/self-update/check", { method: "POST", body: {} }), "Checking for a new Craft Conductor version…");
            if (!r) return;
            updateDots();
            renderUpdateStatus();
            // (the person asked: offer the update again even after Later)
            if (r.self_update) offerSelfUpdate(r.self_update, true); else toast(r.message, /^couldn't/.test(r.message));
          } }, "Check for Craft Conductor updates", updateDot()), s.single ? null : folderBtn("home", "Craft Conductor folder", null, "btn")),
        updateChannelPicker(s.update_channel)),
      h("div", { class: "mt" }, card("What Craft Conductor does and doesn't do",
        h("ul", { class: "notice-points" }, n.points.map((p) => h("li", {}, p))))),
      h("div", { class: "mt" }, card("Open-source licenses",
        h("p", { class: "muted" }, "Craft Conductor has no third-party runtime dependencies, and the web UI uses no third-party code or images: its one third-party file is its font, Roboto (SIL Open Font License), which comes with it. Software it downloads for you is never bundled or redistributed by Craft Conductor."),
        table("Used by Craft Conductor", lic.runtime),
        table("Bundled into the downloadable executables", lic.bundled),
        table("Used only for development", lic.development),
        table("Downloaded for you", lic.downloaded),
        h("h3", { class: "mt-l" }, "Online services"),
        h("ul", { class: "list" }, lic.services.map((x) => h("li", {}, h("span", { class: "grow" }, x.name),
          x.url.startsWith("http") ? h("a", { href: x.url, target: "_blank", rel: "noopener noreferrer" }, "terms ↗") : h("span", { class: "muted small" }, x.url)))))),
    );
  };
  // CurseForge's API key (for CurseForge mods and searching CurseForge)
  const cf = h("div", { class: "mb" });
  const renderCf = async () => {
    if (hubInfo && hubInfo.single) return;
    const r = await api("/api/hub/curseforge").catch(() => null);
    if (!r) return;
    const input = h("input", { type: "password", placeholder: r.own ? "•••••••• (saved)" : "Paste your CurseForge API key", autocomplete: "off", "aria-label": "CurseForge API key" });
    const saveKey = (key, msg) => act(() => api("/api/hub/curseforge", { method: "POST", body: { key } }), msg).then(renderCf);
    fill(cf, card("CurseForge",
      h("p", { class: "muted small" }, "Required for CurseForge search and mods (Modrinth needs no key). ",
        h("a", { href: "https://console.curseforge.com/", target: "_blank", rel: "noopener noreferrer" }, "Get a free key ↗")),
      h("div", { class: "row" }, input,
        h("button", { class: "btn primary", onclick: () => input.value.trim() && saveKey(input.value, "CurseForge key saved") }, r.own ? "Replace key" : "Save key"),
        r.own ? h("button", { class: "btn ghost", onclick: async () => (await ask("Remove the CurseForge key?", { ok: "Remove", danger: true })) && saveKey("", "CurseForge key removed") }, "Remove") : null),
      r.own ? h("p", { class: "small ok-text" }, "✓ Your own key is saved.")
        : r.builtin ? h("p", { class: "small ok-text" }, "✓ This version of Craft Conductor has CurseForge built in. You only need your own key if CurseForge starts refusing requests.")
        : null));
  };
  renderCf();
  // The Discord bot that posts invites (set up from a server's Friends page)
  const dc = h("div", { class: "mb" });
  const renderDc = async () => {
    if (hubInfo && hubInfo.single) return;
    const r = await api("/api/hub/discord").catch(() => null);
    if (!r) return;
    fill(dc, card("Discord",
      h("p", { class: "muted small" }, "Post invite links to Discord, and let players ask to join with /whitelist."),
      r.set ? h("div", { class: "row" }, h("span", { class: "grow small ok-text" }, `✓ Connected as ${r.bot ? r.bot.name : "your bot"}.`),
        r.invite_url ? h("a", { class: "btn small", href: r.invite_url, target: "_blank", rel: "noopener noreferrer" }, "Add it to another Discord server ↗") : null,
        h("button", { class: "btn ghost small", onclick: async () => (await ask("Disconnect the Discord bot? (It stays in your Discord servers until you remove it there.)", { ok: "Disconnect", danger: true })) &&
          act(() => api("/api/hub/discord", { method: "POST", body: { token: "" } }), "Discord bot disconnected").then(renderDc) }, "Disconnect"))
        : h("p", { class: "small" }, "Not set up. Use “Post to Discord” on a server's Friends page to connect a bot."),
      r.set ? discordStatusPicker(r, renderDc) : null,
      r.set && r.whitelist ? discordWhitelistBox(r, renderDc) : null));
  };
  renderDc();
  const phone = hubInfo && !hubInfo.single ? phoneCard() : null;
  const owner = !(hubInfo && hubInfo.role && hubInfo.role !== "owner");
  // Removing Craft Conductor: the owner's, in a browser on this computer (the server checks both, and the password).
  const uninstallCard = owner && hubInfo && hubInfo.local && !hubInfo.single ? h("div", { class: "mb" }, card(["Removing Craft Conductor",
      infoTip("Removes the program, its settings and its changes to this computer and your router. Servers, backups, exports and games stay unless you tick them. You see everything first.")],
    h("div", { class: "row" }, h("button", { class: "btn danger", onclick: openUninstall }, "Uninstall Craft Conductor…")))) : null;
  const sections = [
    ["Appearance", "Theme, style, language, and display.", lookCard(), languageCard(), displayCard()],
    ["Sounds & notifications", "Sounds, browser alerts, and warnings.", soundsCard(), notificationsCard(), warningsCard()],
    ["Sign-in & security", "Password, passkeys, and invited helpers.", security, owner ? passkeyCard() : null,
      owner && hubInfo && !hubInfo.single ? card("People", h("p", { class: "muted small" }, "Invite helpers with their own login and per-server permissions."),
        h("button", { class: "btn", onclick: openPeople }, "People…")) : null],
    ["Connections", "Remote access, phones, and integrations.", network, phone, sharing, cf, dc,
      owner && hubInfo && !hubInfo.single ? conflictsCard() : null],
    ...(owner ? [["Folders", "Storage locations and watched folders.", locationsCard(), cloudCard(), handFoldersCard()]] : []),
    ["About & updates", "Version, updates, and licenses.", about, firewallCard, uninstallCard],
    ...(owner && hubInfo && !hubInfo.single ? [["Advanced", "Optional safety rule overrides.", risksCard()]] : []),
  ];
  const first = Math.max(0, sections.findIndex(([title]) => title === preferencesSection));
  preferencesSection = "";
  const panels = sections.map(([title, description, ...cards], i) => h("section", {
    id: `preferences-${i}`, class: "preferences-panel" + (i !== first ? " hidden" : ""), "aria-labelledby": `preferences-button-${i}`,
  }, h("h3", {}, title), h("p", { class: "muted" }, description), ...cards.filter(Boolean)));
  const buttons = sections.map(([title], i) => h("button", { type: "button", id: `preferences-button-${i}`,
    class: "btn preferences-button", "aria-controls": `preferences-${i}`, "aria-pressed": String(i === first), onclick: () => {
      panels.forEach((panel, n) => panel.classList.toggle("hidden", n !== i));
      buttons.forEach((button, n) => button.setAttribute("aria-pressed", String(n === i)));
    } }, title, title === "About & updates" ? updateDot() : null));
  fill($("#main"), h("h1", { class: "view-title" }, "Craft Conductor settings"),
    h("div", { class: "preferences-layout" }, h("nav", { class: "preferences-nav", "aria-label": "Settings sections" }, buttons),
      h("div", { class: "preferences-content" }, panels)));
  renderSecurity(hubInfo);
  renderSharing(hubInfo);
  loadAbout();
  renderUpdateStatus();
  return { onHub: (hb) => { renderSecurity(hb); renderSharing(hb); renderUpdateStatus(); } };
};

// ------------------------------------------------------------------- Uninstall Craft Conductor… (roadmap 38)
// Craft Conductor settings → About & updates. The plan (uninstall.py's: what goes, what stays, what's left
// for you) with every box off; Delete my servers and worlds asks again, naming how many; Uninstall, with the
// password typed again, shows each step and then the report, which stays on the page after Craft Conductor
// has closed. The request carries only the tick boxes: every path comes from Craft Conductor itself.
const UNINSTALL_BOXES = [["servers", "Delete my servers and worlds"], ["backups", "Delete my backups"],
  ["exports", "Delete my exports"], ["games", "Delete the games it set up in launchers"], ["keep_lockbox_key", "Keep the backup lock key"]];
const UNINSTALL_MARK = { working: "› ", done: "✓ ", failed: "⚠ ", left: "✗ ", kept: "– " };
const howMany = (n, one, many) => (n === 1 ? t(one) : t(many)).replace("{n}", n);

function openUninstall() {
  if ($("#uninstall")) return;
  const ticks = Object.fromEntries(UNINSTALL_BOXES.map(([key]) => [key, false]));
  let plan = null, error = "", busy = false, stopPlayers = false;
  const pin = !!(hubInfo && hubInfo.auth && hubInfo.auth.mode === "pin");
  const box = h("div", { class: "modal uninstall" });
  const close = () => { const m = $("#uninstall"); if (m) m.remove(); };
  const password = h("input", { type: "password", id: "uninstall-password", autocomplete: "current-password", inputmode: pin ? "numeric" : null });
  password.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); start(); } });
  const load = async () => {
    const q = UNINSTALL_BOXES.filter(([key]) => ticks[key]).map(([key]) => `${key}=1`).join("&");
    try { plan = await api("/api/hub/uninstall" + (q ? `?${q}` : "")); error = ""; } catch (e) {
      if (e instanceof Unauthorized) { close(); return; }
      error = e.message;
    }
    render();
  };
  const tick = async (key, input) => {
    if (key === "servers" && input.checked && plan && plan.servers) {
      const yes = await ask(t("Delete {servers} and {worlds} for good?")
        .replace("{servers}", howMany(plan.servers, "1 server", "{n} servers")).replace("{worlds}", howMany(plan.worlds, "1 world", "{n} worlds"))
        + "\n\n" + t("That's {names}, with their worlds and everything Craft Conductor put in their folders. Their backups stay unless you tick Delete my backups too.").replace("{names}", plan.server_ids.join(", ")),
      { ok: "Delete them", cancel: "Keep them", danger: true, safe: true });
      if (!yes) { input.checked = false; return; }
    }
    ticks[key] = input.checked;
    await load();
  };
  const start = async () => {
    if (busy || !plan) return;
    if (!password.value) { error = pin ? "Type your PIN again" : "Type your password again"; render(); password.focus(); return; }
    busy = true;
    render();
    let started = null;
    try {
      started = await api("/api/hub/uninstall", { method: "POST", body: { ...ticks, stop_players: stopPlayers, password: password.value } });
    } catch (e) {
      busy = false;
      if (e instanceof Unauthorized) { close(); return; }
      if (e.confirm === "players") await load();  // (someone joined: the list says who, and the box to stop them anyway)
      error = e.message;
      render();
      return;
    }
    uninstallProgress(box, started.id);
  };
  // Each part in three groups, by what happens to it (kept, as uninstall.py says; "listed…" for what it can't
  // remove; the rest removes, deletes or switches off): one line each, the details and folders behind its ⓘ.
  const fate = (p) => p.kept ? "kept" : p.action.startsWith("listed") ? "listed" : "removed";
  const details = (p) => infoTip(p.action,
    p.paths.length ? h("span", { class: "uninstall-paths" }, p.paths.map((x) => h("code", {}, x)),
      p.more ? h("span", { class: "muted" }, t("…and {n} more").replace("{n}", p.more)) : null) : null);
  const part = (p) => h("li", {}, h("strong", {}, p.label), " ", details(p));
  const todo = (p) => p.manual ? h("li", {}, p.manual)  // (it names the part itself: "Remove the program: …")
    : h("li", {}, h("strong", {}, p.label), ": ", p.action.replace(/^listed( for you)?: /, ""));
  const render = () => {
    if (!plan) {
      fill(box, h("h2", { id: "uninstall-title" }, "Uninstall Craft Conductor"),
        error ? h("p", { class: "bad-text", role: "alert" }, error) : h("p", { class: "muted" }, "Looking at what Craft Conductor added to this computer…"),
        h("div", { class: "row mt-s" }, h("button", { class: "btn ghost", onclick: close }, "Cancel")));
      return;
    }
    const absent = [...new Set(plan.parts.filter((p) => !p.present).map((p) => t(p.label)))];
    const here = plan.parts.filter((p) => p.present);
    const kept = here.filter((p) => fate(p) === "kept"), listed = here.filter((p) => fate(p) === "listed");
    const players = plan.running.filter((s) => s.players);
    const boxes = UNINSTALL_BOXES.map(([key, label]) => {
      const input = h("input", { type: "checkbox", checked: ticks[key], disabled: busy });
      input.addEventListener("change", () => tick(key, input));
      return h("label", { class: "row check-row small" }, input, h("span", {}, label));
    });
    const stop = h("input", { type: "checkbox", checked: stopPlayers, disabled: busy });
    stop.addEventListener("change", () => { stopPlayers = stop.checked; });
    fill(box,
      h("h2", { id: "uninstall-title" }, "Uninstall Craft Conductor"),
      h("p", {}, "This removes the program, its settings and its changes to this computer and your router. Nothing is removed until you press Uninstall."),
      plan.running.length ? h("div", { class: "notice warn" },
        h("p", { class: "small" }, "First, the running servers are stopped cleanly (players on them are told in game and given a minute):"),
        h("ul", { class: "small" }, plan.running.map((s) => h("li", {}, s.name, s.players ? ` (${howMany(s.players, "1 player on", "{n} players on")})` : ""))),
        players.length ? h("label", { class: "row check-row small" }, stop, h("span", {}, "Stop them anyway: the players are told in game and given a minute")) : null) : null,
      h("h3", {}, "Removed", absent.length ? infoTip(t("Not here, nothing to do: ") + absent.join(", ")) : null),
      h("ul", { class: "uninstall-plan small" }, here.filter((p) => fate(p) === "removed").map(part)),
      kept.length ? [h("h3", {}, "Kept, unless you tick it below"),
        h("ul", { class: "uninstall-plan small" }, kept.map(part))] : null,
      listed.length ? [h("h3", {}, "For you to do"),
        h("ul", { class: "uninstall-plan small" }, listed.map(todo))] : null,
      h("h3", {}, "What goes too"),
      h("div", { class: "uninstall-boxes" }, boxes),
      plan.lockbox_warning ? h("p", { class: "small warn-text" }, "Without the backup lock key, the locked parts of your backups (passwords, keys, IP bans, logs) won't open. The rest still restores. To keep the key, tick Keep the backup lock key.") : null,
      h("label", { for: "uninstall-password", class: "mt" }, pin ? "Type your PIN again" : "Type your password again"), password,
      error ? h("p", { class: "bad-text", role: "alert" }, error) : null,
      h("div", { class: "row mt-s" },
        h("button", { class: "btn danger", disabled: busy, onclick: start }, busy ? "Uninstalling…" : "Uninstall"),
        h("button", { class: "btn ghost", disabled: busy, onclick: close }, "Cancel")));
  };
  document.body.append(h("div", { class: "modal-backdrop", id: "uninstall", role: "dialog", "aria-modal": "true", "aria-labelledby": "uninstall-title" }, box));
  render();
  load();
}

// Uninstall pressed: from here on the page asks Craft Conductor only how it's going (uninstalling), and
// keeps what it was told: the report is drawn from the last answer, never asked for again.
function uninstallProgress(box, id) {
  uninstalling = true;
  clearTimers();
  hideGuide();
  const steps = h("ul", { class: "update-steps uninstall-steps small", role: "status", "aria-live": "polite" });
  const drawSteps = (list) => fill(steps, (list || []).map((s) => h("li", { class: s.status }, UNINSTALL_MARK[s.status] || "· ", t(s.label))));
  fill(box, h("h2", { id: "uninstall-title" }, "Uninstalling Craft Conductor…"),
    h("progress", { "aria-label": "Uninstalling Craft Conductor" }), steps,
    h("p", { class: "small muted" }, "Keep this page open: the report shows here when it's done, and stays after Craft Conductor has closed."));
  let misses = 0;
  const tick = async () => {
    let d = null;
    try {
      const res = await fetch(`/api/hub/uninstall/progress?id=${encodeURIComponent(id)}`,
        { credentials: "same-origin", cache: "no-store", headers: { "X-CRAFT-CONDUCTOR": "1" } });
      if (res.ok) d = await res.json();
    } catch (_) { /* not answering */ }
    if (!d) {
      if (++misses >= 10) {
        fill(box, h("h2", { id: "uninstall-title" }, "Craft Conductor closed before this page got the report"),
          h("p", {}, "If anything was left for you to do, the report is in your Downloads folder: Craft Conductor uninstall report.txt."), steps);
        return;
      }
      setTimeout(tick, 1000);
      return;
    }
    misses = 0;
    drawSteps(d.steps);
    if (d.state === "running") { setTimeout(tick, 1000); return; }
    uninstallReport(box, d, steps);
  };
  tick();
}

function uninstallReport(box, d, steps) {
  const r = d.report;
  if (!r) {
    fill(box, h("h2", { id: "uninstall-title" }, "The uninstall stopped"), h("p", { class: "bad-text" }, d.error), steps);
    return;
  }
  const section = (title, items) => items.length ? [h("h3", {}, title), h("ul", { class: "uninstall-report small" }, items.map((x) => h("li", {}, x)))] : [];
  fill(box,
    h("h2", { id: "uninstall-title" }, r.failed.length ? "Craft Conductor has been removed, but not everything could be" : "Craft Conductor has been removed from this computer"),
    h("p", { class: "small muted" }, "Craft Conductor closes now. This report stays here: close the page when you're done with it."),
    steps,
    ...section("Removed", r.removed), ...section("Kept", r.kept), ...section("Couldn't be removed", r.failed),
    ...section("Left for you to do", r.manual),
    r.removed.length ? null : h("p", {}, "Nothing was removed."),
    r.saved ? h("p", { class: "small" }, t("This report is saved in {path}").replace("{path}", r.saved))
      : r.save_error ? h("p", { class: "small bad-text" }, r.save_error) : null);
}

// ------------------------------------------------------------------- setup
// Kept outside the view so choices survive re-renders and a failed attempt.
// The setup form's choices. One form at a time: `target` is what it's filling in ("new", or a
// server's id), and it starts fresh when that changes, so a new server never inherits the
// choices of the last one set up.
const freshSetup = () => ({ target: null, setupTab: "quick", presetName: null, friends: true, reach: "playit", loader: null, minecraft: "latest", mods: new Map(), motd: "A Minecraft server",
  properties: null, advancedOpen: false, max_players: 20, difficulty: "normal", gamemode: "survival", port: 25565, portChosen: false, portTyped: false, memory_gb: null,
  network_access: null, accept_eula: false, submitted: false, prefilled: false, modpack: null, localMods: [], world: null, showBetas: false,
  aikar: false, clientMods: new Map(), clientMeta: new Map(), clientLocal: [], companionsSeen: new Set(),  // friends' download: slug -> name; staged files
  hand: [], handKey: "", handError: "", handCheck: null, handGot: new Map(),  // mods to download by hand: the files; filename -> staging id
  handPlaces: null, handOnce: null, handClicked: new Set(), handWrong: new Map(), handTold: new Set(), handAsk: false, handBusy: null, handShown: "",  // ...found where they were saved
  pins: new Map(), fileCheck: null, fileCheckFor: "" });  // held versions (the mod's own key -> {version, number, minecraft}); the file check
const setupState = freshSetup();
function resetSetup() {
  const keep = { friendsFor: setupState.friendsFor, remoteAfterCreate: setupState.remoteAfterCreate };
  for (const k of Object.keys(setupState)) delete setupState[k];
  Object.assign(setupState, freshSetup(), keep);
}

// A mod picked in setup brings the mods it needs along (marked "needed by ..."). Entries:
// key -> { name, required, explicit (picked by you), by: Set(keys of mods that need it), bad }.
// Removing a mod removes the dependencies nothing else needs; removing a dependency removes
// the mods that need it (after asking).
const setupModKey = (m) => (m.source === "curseforge" ? `curseforge:${m.id}` : m.slug || m.id);
function setupChanged() { if (setupState.onChange) setupState.onChange(); setupScheduleCheck(); }
const earlyChannels = () => Object.fromEntries([...setupState.mods].filter(([, m]) => m.channel).map(([k, m]) => [k, m.channel]));
// The mods picked to use as their datapack build (in the world, not the mods folder).
const setupDatapacks = () => [...setupState.mods].filter(([, m]) => m.explicit && m.datapack).map(([k]) => k);
// A world from a newer Minecraft than the server's (#233): its version, or null. Releases only (26.2, 1.21.1).
function setupWorldNewer() {
  const st = setupState, world = st.world && st.world.version, server = setupModVersion();
  const key = (v) => /^\d{1,3}(\.\d{1,3}){1,2}$/.test(v || "") ? v.split(".").map(Number) : null;
  const a = key(world), b = key(server);
  if (!a || !b) return null;
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) > (b[i] || 0) ? world : null;
  }
  return null;
}
function setupModVersion() {
  const st = setupState;
  return st.minecraft === "latest" ? (st.newest || "") : st.minecraft;
}
// The mods a world to import was played with (its level.dat's data packs, world.py) that this server won't
// have: none at all on a server type without mods, else those not among the mods chosen (#234).
function setupWorldModsMissing(hasMods) {
  const st = setupState;
  const worldMods = (st.world && st.world.mods) || [];
  if (!worldMods.length) return [];
  if (!hasMods) return worldMods;
  const plain = (x) => String(x || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  const have = new Set();
  for (const [key, m] of st.mods) {
    for (const x of [key.replace(/^curseforge:/, ""), m.name, m.slug]) if (x) have.add(plain(x));
  }
  if (have.has("fabricapi")) have.add("fabric");  // (Fabric API's own data is named "fabric")
  // (a mod's parts are named after it: Fabric API's "fabric-convention-tags-v2")
  return worldMods.filter((x) => !have.has(plain(x)) && ![...have].some((h) => h.length >= 4 && plain(x).startsWith(h)));
}
const LOADER_LABELS = { fabric: "Fabric", neoforge: "NeoForge", forge: "Forge", quilt: "Quilt", paper: "Paper", purpur: "Purpur", vanilla: "Vanilla" };
const setupLoaderLabel = () => LOADER_LABELS[setupState.loader] || setupState.loader || "";
// Mods with only alpha/beta builds for this version: shown on request, added after a warning.
const EARLY_WARNING = "Early builds (alpha and beta) are unfinished: they can crash the server, break other mods " +
  "or damage your world. Back up before you rely on them.";
const channelTag = (c) => (c && c !== "release" ? h("span", { class: "tag warn", title: EARLY_WARNING }, `${c} only`) : null);
// The mod browser's Add selected mods, for a server: the ones skipped because what they need only has
// early builds are asked about once, then added with that channel (#133).
async function addManyEarly(target, mods, r) {
  const early = r.skipped.filter((x) => x.early);
  if (!early.length || !(await ask(`${early.map((x) => x.reason).join(". ")}.\n\n${EARLY_WARNING}\n\n` +
    `Add ${early.length === 1 ? "it" : "them"} anyway?`, { id: "early-builds", ok: "Add anyway" }))) return r;
  const again = mods.map((m) => [m, early.find((x) => x.name === (m.name || m.id))]).filter(([, x]) => x)
    .map(([m, x]) => ({ ...m, channel: x.early }));
  const more = await api(`/api/servers/${encodeURIComponent(target)}/mods/add-many`, { method: "POST", body: { mods: again } })
    .catch((e) => { toast(e.message, true); return null; });
  if (!more) return r;
  return { ...r, ...more, added: [...r.added, ...more.added], skipped: [...r.skipped.filter((x) => !x.early), ...more.skipped],
    for_players: [...(r.for_players || []), ...(more.for_players || [])] };
}
async function confirmEarly(mods) {
  const early = mods.filter((m) => m.channel && m.channel !== "release");
  return !early.length || ask(`${early.map((m) => m.name).join(", ")} ${early.length === 1 ? "only has" : "only have"} ` +
    `alpha or beta builds for this Minecraft version.\n\n${EARLY_WARNING}\n\nAdd ${early.length === 1 ? "it" : "them"} anyway?`, { id: "early-builds", ok: "Add anyway" });
}
async function setupAddMod(key, name, channel = null, quiet = false) {
  const st = setupState;
  const e = st.mods.get(key);
  if (e) {
    e.explicit = true;
    if (channel && channel !== "release") e.channel = channel;
    if (channel) e.resolvedChannel = channel;
  } else st.mods.set(key, { name, required: true, explicit: true, by: new Set(), bad: "",
    channel: channel && channel !== "release" ? channel : null, resolvedChannel: channel || null });
  setupChanged();
  return setupCheckMod(key, quiet);
}
// A mod picked for friends that runs on both sides is also one of the server's mods: the toast
// (here and on the Friends page) says so, and what came along with it.
const alsoOnServerMessage = (name, needs) =>
  `${name} also runs on the server, so it was added there too` + (needs && needs.length ? `, with ${needs.join(", ")}` : "");
function announceAlsoOnServer(r) {
  for (const x of r.also_on_server || []) toast(alsoOnServerMessage(x.name, x.deps));
  for (const x of r.server_skipped || []) toast(`${x.name} runs on the server too, but couldn't be added there: ${x.reason}`, true);
}
// And the other way: a mod picked for the server (mod browser, World step) that runs on both sides
// goes in friends' mods too, with the mods it needs that also run on both sides. It's added even
// while the friends' download is off, so it's there when that's switched on.
const alsoForFriendsMessage = (name, needs, off) =>
  `${name} also runs on players' computers, so it was added to your friends' mods too` +
  (needs && needs.length ? `, with ${needs.join(", ")}` : "") + (off ? " (the friends' download is off)" : "");
function announceForPlayers(r) {
  for (const x of r.for_players || []) toast(alsoForFriendsMessage(x.name, x.deps, !r.friends_on));
}
function setupAlsoForFriends(key) {
  const st = setupState;
  const e = st.mods.get(key);
  if (!e || !e.explicit || e.environment !== "both" || key.startsWith("curseforge:") || !st.loader || runsPlugins(st.loader)) return;
  const put = (k, name, projectKey, channel) => {
    if (st.clientMods.has(k)) return false;
    st.clientMods.set(k, name);
    st.clientMeta.set(k, { channel, environment: "both", projectKey });
    return true;
  };
  const picked = put(key, e.name, e.projectKey, e.channel);
  const needs = (e.bothDeps || []).filter((d) => put(d.slug || d.id, d.name, `modrinth:${d.id}`, null)).map((d) => d.name);
  if (picked || needs.length) toast(alsoForFriendsMessage(e.name, needs, !st.friends));
}
// Mods from the mod browser's "Add selected": each checked (as it always is), then into friends'
// mods too when it runs on both sides.
function setupAddFromBrowser(mods) {
  const st = setupState;
  const players = mods.filter((m) => m.environment === "client" && m.source === "modrinth" && st.loader && !runsPlugins(st.loader));
  for (const m of players) {
    const key = m.slug || m.id;
    st.clientMods.set(key, m.name);
    st.clientMeta.set(key, { channel: m.channel, environment: "client" });
    st.friends = true;
  }
  if (players.length) { toast(`${listNames(players.map((m) => m.name))}: ${t("Players")}. ${t("Only players' computers run it: it's in friends' download.")}`); setupChanged(); }
  return Promise.all(mods.filter((m) => !players.includes(m)).map(async (m) => {
    const key = setupModKey(m);
    await setupAddMod(key, m.name, m.channel);
    setupAlsoForFriends(key);
  }));
}
// Taking a mod off the server (with the mods only it needed): any of them in friends' mods too are
// asked about, in one question.
async function setupRemoveServerMod(key) {
  const st = setupState;
  const before = [...st.mods.keys()];
  await setupRemoveMod(key);
  const gone = before.filter((k) => !st.mods.has(k) && st.clientMods.has(k));
  if (!gone.length) return;
  const names = gone.map((k) => st.clientMods.get(k));
  const them = gone.length === 1 ? "it" : "them";
  if (!(await ask(`${listNames(names)} ${gone.length === 1 ? "is" : "are"} also in your friends' mods. Remove ${them} from their download too?\n\nCancel keeps ${them} for friends.`,
    { ok: "Remove from friends' mods" }))) return;
  for (const k of gone) { st.clientMods.delete(k); st.clientMeta.delete(k); }
  toast(`${listNames(names)} removed from your friends' mods`);
  setupChanged();
}
const listNames = (names) => names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
// Everything already on the new server or in friends' mods, for the mod browser to leave out.
function setupAddedKeys() {
  const st = setupState;
  const out = new Set();
  const add = (source, id) => { if (id) out.add(`${source}:${id}`); };
  const addKey = (k) => { if (k.includes(":")) out.add(k); else { add("modrinth", k); add("hangar", k); } };
  for (const [k, m] of st.mods) {
    addKey(k);
    if (m.projectKey) out.add(m.projectKey);
    if (m.from) { add(m.from.source, m.from.id); add(m.from.source, m.from.slug); }
  }
  for (const meta of st.clientMeta.values()) if (meta.projectKey) out.add(meta.projectKey);
  for (const k of [...st.clientMods.keys(), ...setupCompanions().keys()]) addKey(k);
  const pack = st.modpack;
  if (pack && Array.isArray(pack.mods)) {
    const removed = pack.removed instanceof Set ? pack.removed : new Set();
    for (const m of pack.mods) if (!removed.has(m.path)) { add(m.source, m.project_id); add(m.source, m.slug); }
  }
  return out;
}
const setupHasServerMod = (key) => { const e = setupState.mods.get(key); return !!(e && e.explicit); };
async function setupAddAlsoOnServer(key, name, channel) {
  const added = await setupAddMod(key, name, channel, true);  // (quietly: the one toast says what came along)
  setupAnnounceCompanions();
  return (added || []).map((d) => d.name);
}
async function setupCheckMod(key, quiet = false) {
  const st = setupState;
  const e = st.mods.get(key);
  if (!e || !st.loader) return;
  const v = setupModVersion();
  const url = `/api/hub/mods/requires?id=${encodeURIComponent(key)}&loader=${encodeURIComponent(st.loader)}` +
    (v ? `&version=${encodeURIComponent(v)}` : "") + (e.datapack ? "&datapack=1" : "");
  let r = await api(url + (e.channel ? `&channel=${e.channel}` : "")).catch((err) => {
    e.bad = `Couldn't check required mods: ${err.message}`; setupChanged(); return null;
  });
  if (!r || st.mods.get(key) !== e) return;
  if (!r.compatible && !quiet) {
    for (const channel of ["beta", "alpha"].filter((c) => c !== e.channel)) {
      const candidate = await api(url + `&channel=${channel}`).catch(() => null);
      if (st.mods.get(key) !== e || setupModVersion() !== v) return;
      if (!candidate || !candidate.compatible) continue;
      const needed = candidate.deps.filter((d) => d.channel && d.channel !== "release");
      if (await confirmEarly(needed.length ? needed : [{ name: e.name, channel }])) {
        e.channel = channel; r = candidate;
      }
      break;
    }
  }
  e.name = r.project.name;
  e.projectKey = r.project.id ? `${key.startsWith("curseforge:") ? "curseforge" : "modrinth"}:${r.project.id}` : null;
  e.resolvedChannel = r.channel || null;
  e.bad = r.compatible ? "" : r.reason;
  // What's missing for this Minecraft version and server type (which are left as they are), and
  // the versions that appear to work instead: only offered, never switched to by itself.
  e.conflict = r.compatible || !r.minecraft || !(r.chain && r.chain.length) ? null : { minecraft: r.minecraft, loader: r.loader,
    chain: r.chain, checked: r.checked || [], suggestions: r.suggestions || [],
    builds: r.builds || [], datapack: !!r.datapack };  // (the other server types with a build, and a datapack build)
  e.from = r.from || null;  // (no build where it was picked: the same mod from the other site)
  e.where = `${r.loader} ${r.minecraft || ""}`.trim();
  e.needs = r.deps.map((d) => d.name);  // (what it needs here: "What changed" compares them)
  // Where it runs, and the mods it needs that run on both sides: what goes in friends' mods with it.
  e.environment = r.project.environment || "";
  e.bothDeps = r.deps.filter((d) => d.source !== "curseforge" && d.environment === "both" && d.id);
  e.companions = r.companions || [];  // what players need on their computers for it
  if (!quiet) setupAnnounceCompanions();
  const added = [];
  for (const d of r.deps) {
    const dk = d.source === "curseforge" ? `curseforge:${d.id}` : d.slug || d.id;
    if (!st.mods.has(dk)) {
      st.mods.set(dk, { name: d.name, required: e.required, explicit: false, by: new Set(), bad: "",
        channel: e.channel, resolvedChannel: d.channel || null });
      added.push(d);
    }
    const dep = st.mods.get(dk);
    dep.by.add(key);
    dep.projectKey = d.id ? `${d.source || "modrinth"}:${d.id}` : dep.projectKey || null;
    dep.resolvedChannel = d.channel || null;
    dep.bad = d.compatible ? "" : `No compatible release for Minecraft ${v}` + (d.checked && d.checked.length ? ` on ${d.checked.join(" or ")}` : "");
    if (!dep.explicit) dep.channel = d.channel && d.channel !== "release" ? d.channel : e.channel;
  }
  if (added.length && !quiet) {
    toast(`Added ${added.map((d) => d.name).join(", ")} because ${added.length === 1 ? "it's" : "they're"} needed by ` +
      [...new Set(added.map((d) => d.needed_by))].join(" and ") + ".");
  }
  setupChanged();
  return added;
}
// Mods the picked server mods need on players' computers: they go in the friends' download
// by themselves. Each one is announced once.
function setupCompanions() {
  const out = new Map();
  for (const m of setupState.mods.values()) for (const c of m.companions || []) {
    const k = c.slug || c.id;
    if (!out.has(k) && !setupState.mods.has(k)) out.set(k, { name: c.name, needed_by: c.needed_by, channel: c.channel || null });
  }
  return out;
}
// `loaded`: the pack's preview, when the mod browser already read it.
async function loadSetupModpack(pack, loaded = null) {
  const st = setupState;
  if (!pack || pack.loading || Array.isArray(pack.mods)) return;
  pack.loading = true;
  pack.error = "";
  if (st.rerender && !loaded) st.rerender();
  const r = loaded || await api(`/api/hub/modpack/preview?version=${encodeURIComponent(pack.version_id)}`).catch((e) => {
    if (st.modpack === pack) { pack.error = e.message; pack.loading = false; if (st.rerender) st.rerender(); }
    return null;
  });
  if (!r || st.modpack !== pack) return;
  pack.mods = r.mods || [];
  pack.pack_count = r.count || pack.mods.length;
  pack.client_only = r.client_only || 0;
  pack.removed = pack.removed instanceof Set ? pack.removed : new Set(pack.removed || []);
  // A failed setup opened again: the pack's mods removed by hand then (remembered by their mod key) stay removed (#395).
  if (Array.isArray(pack.removedKeys)) {
    const keys = new Set(pack.removedKeys);
    for (const m of pack.mods) if (m.path && m.project_id && keys.has(`${m.source === "curseforge" ? "curseforge" : "modrinth"}:${m.project_id}`)) pack.removed.add(m.path);
    delete pack.removedKeys;
  }
  // A CurseForge pack's mods that its server pack leaves out are for players: they go in the
  // friends' download (and leave it again with the pack).
  pack.friendKeys = [];
  for (const m of pack.mods.filter((x) => x.for_friends)) {
    const key = `curseforge:${m.project_id}`;
    if (st.clientMods.has(key)) continue;
    st.clientMods.set(key, m.name);
    st.clientMeta.set(key, { fromPack: pack.name });
    pack.friendKeys.push(key);
  }
  if (pack.friendKeys.length) {
    st.friends = true;
    toast(`${pack.friendKeys.length} of ${pack.name}'s mods are only for players: they're in your friends' download`);
  }
  pack.loading = false;
  if (st.rerender) st.rerender();
}
// Mods whose authors don't let other apps download them (CurseForge's terms): found as soon as a
// modpack or mods are chosen, so each can be downloaded from its CurseForge page and loaded here
// before the server is created (handdownload.py). `hand` is null while it's being checked.
function setupHandQuery() {
  const st = setupState;
  const pack = st.modpack && /^curseforge:/.test(st.modpack.version_id || "") && Array.isArray(st.modpack.mods) ? st.modpack : null;
  const removed = pack && pack.removed instanceof Set ? pack.removed : new Set();
  const packHas = pack && pack.mods.some((m) => m.manual && m.included_on_server !== false && !removed.has(m.path));
  const mods = [...st.mods.entries()].filter(([k]) => k.startsWith("curseforge:"))
    .map(([k, m]) => ({ id: k.slice("curseforge:".length), channel: m.channel || null }));
  if (!packHas && !mods.length) return null;
  return { loader: st.loader, minecraft: pack ? pack.minecraft || st.minecraft : setupModVersion(), mods,
    modpack_version: packHas ? pack.version_id : "", modpack_exclude: packHas ? [...removed] : [] };
}
const setupHandMissing = () => (setupState.hand || []).filter((m) => !setupState.handGot.has(m.filename));
function setupHandCheck(again = false) {
  const st = setupState;
  const body = setupHandQuery();
  const key = body ? JSON.stringify(body) : "";
  if (key === st.handKey) return;
  st.handKey = key;
  st.handError = "";
  if (!body) { st.hand = []; st.handCheck = null; return; }
  st.hand = null;
  st.handCheck = api("/api/hub/manual/needed", { method: "POST", body }).then((r) => {
    if (st.handKey !== key) return;
    st.hand = r.mods || [];
    const left = setupHandMissing().length;
    if (left && !again) toast(`${left} mod(s) must be downloaded from CurseForge by hand: see Manage Mods`);
    if (left) setupHandLook();  // (maybe they're in Downloads already)
  }).catch((e) => {
    if (st.handKey !== key || e instanceof Unauthorized) return;
    st.hand = [];
    st.handError = e.message;
  }).finally(() => { if (st.handKey === key && st.onHand) st.onHand(); });
}
// While the page waits for them, Craft Conductor looks for them where the browser saved them
// (every 5 s, and at once when the page is seen again, as after downloading one on CurseForge's
// page): each one found is loaded as if it had been dropped here. `chosen`: a folder was just picked.
function setupHandLook(chosen = false) {
  const st = setupState;
  if (st.handBusy) return chosen ? st.handBusy.then(() => setupHandLook(true)) : st.handBusy;
  const missing = setupHandMissing().map((m) => m.filename);
  if (!missing.length || st.submitted || !isOwner()) return Promise.resolve(null);
  st.handBusy = api("/api/hub/manual/look", { method: "POST", body: { filenames: missing, ...(st.handOnce ? { folder: st.handOnce } : {}) } }).then((r) => {
    for (const x of r.found) { st.handGot.set(x.filename, x.id); st.handWrong.delete(x.filename); }
    // Craft Conductor was restarted since it said which files to download (#243): it's asked again, once.
    if ((r.unknown || []).length && st.handAgain !== st.handKey) { st.handAgain = st.handKey; st.handKey = null; setupHandCheck(true); }
    for (const w of r.wrong) st.handWrong.set(w.filename, w.where);
    handWrongToasts(r.wrong, st.handTold);
    handFoundToast(r.found, setupHandMissing().length);
    st.handPlaces = { downloads: r.downloads, folders: r.folders };
    st.handAsk = setupHandMissing().some((m) => st.handClicked.has(m.filename));
    const shown = JSON.stringify([st.handPlaces, st.handAsk, [...st.handWrong]]);
    if ((r.found.length || shown !== st.handShown) && st.onHand) st.onHand();  // (the warnings go once they're in)
    st.handShown = shown;
    return r;
  }).catch((e) => { if (chosen && !(e instanceof Unauthorized)) toast(e.message, true); return null; })
    .finally(() => { st.handBusy = null; });
  return st.handBusy;
}
function setupChooseHandFolder() {
  const st = setupState;
  chooseHandFolder(st.handPlaces, {
    once: (path) => { st.handOnce = path; setupHandLook(true).then((r) => handNoneIn(path, r)); },
    always: (path, places) => { st.handPlaces = places; setupHandLook(true).then((r) => handNoneIn(path, r)); } });
}
// "Load downloaded mods": a file picker that opens on the Downloads folder (where the browser has
// one that can), each file checked against CurseForge's checksum as it's loaded.
async function setupLoadHand(files = null) {
  const st = setupState;
  if (!files && window.showOpenFilePicker) {
    try {
      const picked = await window.showOpenFilePicker({ startIn: "downloads", multiple: true,
        types: [{ description: "Minecraft mods (.jar)", accept: { "application/java-archive": [".jar"] } }] });
      files = await Promise.all(picked.map((x) => x.getFile()));
    } catch (e) {
      if (e.name === "AbortError") return;  // (closed without choosing)
    }
  }
  if (!files) {
    files = await new Promise((done) => {
      const input = h("input", { type: "file", accept: ".jar", multiple: true, class: "hidden" });
      input.addEventListener("change", () => { done([...input.files]); input.remove(); });
      input.addEventListener("cancel", () => { done([]); input.remove(); });
      document.body.append(input);
      input.click();
    });
  }
  for (const f of files) {
    if (!/\.jar$/i.test(f.name)) { toast(`${f.name} isn't a mod (.jar) file`, true); continue; }
    try {
      const r = await api(`/api/hub/manual/stage?filename=${encodeURIComponent(f.name)}`, { method: "POST", raw: f });
      st.handGot.set(r.filename, r.id);
      toast(`${r.name} is in`);
    } catch (e) { if (!(e instanceof Unauthorized)) toast(e.message, true); }
  }
  if (st.onHand) st.onHand();
}
// Choose another modpack (or none): the old one's mods for players leave the friends' download.
// As CLIENT_ONLY in explain.py: a mod that reached for parts of Minecraft only players' computers have.
const CLIENT_ONLY_CRASH = /invalid dist DEDICATED_SERVER|in environment type SERVER|(?:NoClassDefFoundError|ClassNotFoundException|Attempted to load class)[^\n]*net[/.]minecraft[/.]client[/.]|\bclient[- ]?(?:side[- ]?)?only mod\b|only (?:works|runs) on (?:the )?client/i;
// Setup's test start failed on a mod that only runs on players' computers: the mod on this page it
// names (one of the modpack's, or one you picked), so it can be moved to players' mods or left out.
function setupPlayersOnlyMod(message) {
  const st = setupState, text = String(message || "");
  if (!CLIENT_ONLY_CRASH.test(text)) return null;
  const named = (/this mod is the problem: ([^\n]+?) \(it /i.exec(text) || [])[1] || "";
  const ids = [...text.matchAll(/ModID: ([\w.-]+)|\(([\w.-]+)\) has failed to load/gi)].map((m) => (m[1] || m[2]).toLowerCase());
  const norm = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  const fits = (name, slug) => (!!slug && ids.includes(String(slug).toLowerCase()))
    || (norm(name).length >= 3 && norm(named).startsWith(norm(name)));
  if (st.modpack && Array.isArray(st.modpack.mods)) {
    const m = st.modpack.mods.find((x) => x.included_on_server !== false && fits(x.name, x.slug));
    if (m) return { name: m.name, pack: m, key: m.source === "curseforge" ? `curseforge:${m.project_id}` : (m.slug || m.project_id) };
  }
  for (const [key, m] of st.mods) if (m.explicit && fits(m.name, key.replace(/^(modrinth|curseforge):/, ""))) return { name: m.name || key, key };
  return null;
}
function setupChoosePack(pack) {
  const st = setupState;
  for (const key of (st.modpack && st.modpack.friendKeys) || []) { st.clientMods.delete(key); st.clientMeta.delete(key); }
  st.modpack = pack;
  if (pack) { st.setupTab = "custom"; st.presetName = null; }
}
function setupServerModItems() {
  const st = setupState;
  const items = [];
  const directAliases = new Set();
  for (const [key] of st.mods) {
    directAliases.add(key.replace(/^curseforge:/, ""));
    directAliases.add(key.replace(/^modrinth:/, ""));
  }
  if (st.modpack && Array.isArray(st.modpack.mods)) {
    const removed = st.modpack.removed instanceof Set ? st.modpack.removed : new Set();
    for (const m of st.modpack.mods) {
      // If the same project was also explicitly picked, craft-conductor.toml already owns it;
      // modpack.apply deliberately doesn't add it twice.
      if (m.project_id && (directAliases.has(m.project_id) || (m.slug && directAliases.has(m.slug)))) continue;
      const onServer = m.included_on_server !== false;
      items.push({
        key: `pack:${m.path}`, name: m.name, version: m.version, minecraft: m.minecraft, loader: m.loaders,
        source: m.source, channel: m.channel, origin: st.modpack.name + " modpack", removed: removed.has(m.path),
        versions: onServer && m.project_id ? setupVersions(`pack:${m.path}`, `${m.source}:${m.project_id}`, m.source) : null,
        held: m.project_id ? setupHeld(`${m.source}:${m.project_id}`) : null,
        problems: m.project_id ? problemsFor(st.fileCheck && st.fileCheck.result, `${m.source}:${m.project_id}`, "server") : [],
        excludedFromCount: !onServer, side: { value: onServer ? "both" : "players", guessed: onServer && m.source === "curseforge" },
        tags: [...(m.manual ? ["manual download"] : [])],
        detail: onServer ? "" : m.side_from === "modrinth"
          ? "No server pack, and Modrinth says it runs only on players' computers: it goes in friends' download, not on the server."
          : m.for_friends
          ? "The pack's server pack leaves it out, so it goes in your friends' download instead of on the server."
          : "This modpack marks it client-only, so Craft Conductor already leaves it off the server.",
        // (no question: removing ten pack mods took ten pop-ups; an Undo bar shows instead, see undoToast)
        undoNote: "The modpack stays selected, but leaving out one of its mods can change gameplay or break other pack mods. Craft Conductor still checks the final set before creating the server.",
        remove: onServer ? async () => { removed.add(m.path); st.modpack.removed = removed; return true; } : null,
        restore: onServer ? async () => { removed.delete(m.path); st.modpack.removed = removed; return true; } : null,
      });
    }
  }
  for (const m of st.localMods) items.push({
    key: `local:${m.id}`, name: m.name, source: "local", origin: "selected by you", tags: ["local file"], side: { value: "server" },
    remove: async () => { st.localMods = st.localMods.filter((x) => x !== m); return true; },
  });
  for (const [key, m] of st.mods) {
    const needers = [...m.by].map((k) => (st.mods.get(k) || {}).name).filter(Boolean);
    items.push({
      key, name: m.name, source: key.startsWith("curseforge:") ? "curseforge" : "modrinth",
      channel: m.resolvedChannel || "release", minecraft: setupModVersion(), loader: st.loader,
      dependency: !m.explicit, neededBy: needers.join(", "), origin: m.explicit ? "selected by you" : "",
      warning: m.bad && !(m.explicit && m.conflict) ? m.bad : "",
      tags: [m.datapack ? "datapack" : null, m.from ? `from ${m.from.site}` : null].filter(Boolean),
      side: m.datapack ? null : { value: m.environment === "server" ? "server" : "both", guessed: !m.environment && key.startsWith("curseforge:") },
      versions: m.datapack ? null : setupVersions(key, m.projectKey, key.startsWith("curseforge:") ? "curseforge" : "modrinth"),
      held: setupHeld(m.projectKey), problems: problemsFor(st.fileCheck && st.fileCheck.result, m.projectKey, "server"),
      detail: m.datapack ? "Its datapack build, in the world's datapacks folder: the world is made with it."
        : m.from ? `${m.from.picked} has no build for ${m.where}, so it comes from ${m.from.site}.` : "",
      content: () => m.explicit && m.bad && m.conflict ? setupConflict(key, m) : null,
      controls: m.explicit ? () => h("label", { class: "row small", title: "Required mods hold back Minecraft upgrades until they support the new version." },
        h("input", { type: "checkbox", checked: m.required, onchange: (e) => { m.required = e.target.checked; } }), "required") : null,
      remove: async () => { const before = st.mods.has(key); await setupRemoveServerMod(key); return before && !st.mods.has(key); },
    });
  }
  return items;
}
// One mod list: the server's mods and the ones only players get, each with where it goes.
function setupAllModItems() {
  const st = setupState;
  if (!st.loader || runsPlugins(st.loader)) return setupServerModItems().map((m) => ({ ...m, side: null }));  // (plugins: the server only)
  return [...setupServerModItems(), ...setupFriendModItems().filter((m) => !st.mods.has(m.key))];
}
function setupFriendModItems() {
  const st = setupState;
  const items = [];
  for (const [key, name] of st.clientMods) {
    const meta = st.clientMeta.get(key) || {};
    items.push({
      key, name, source: key.startsWith("curseforge:") ? "curseforge" : "modrinth", channel: meta.channel || "release",
      minecraft: setupModVersion(), loader: st.loader,
      origin: meta.fromPack ? `${meta.fromPack} modpack` : "selected by you", side: { value: st.mods.has(key) ? "both" : "players" },
      warning: meta.bad || "",
      versions: setupVersions(key, meta.projectKey, key.startsWith("curseforge:") ? "curseforge" : "modrinth"),
      held: setupHeld(meta.projectKey), problems: problemsFor(st.fileCheck && st.fileCheck.result, meta.projectKey, "client"),
      remove: async () => {
        st.clientMods.delete(key); st.clientMeta.delete(key);
        // (and then about the mods only it needed that are in friends' mods too)
        if (setupHasServerMod(key) && await ask(`${name} is also one of the server's mods. Remove it from the server too?\n\nCancel keeps it on the server.`, { ok: "Remove from the server" })) await setupRemoveServerMod(key);
        return true;
      },
    });
  }
  for (const m of st.clientLocal) items.push({
    key: `local:${m.id}`, name: m.name, source: "local", origin: "selected by you", tags: ["local file"], side: { value: "players" },
    remove: async () => { st.clientLocal = st.clientLocal.filter((x) => x !== m); return true; },
  });
  for (const [key, c] of setupCompanions()) items.push({
    key: `dependency:${key}`, name: c.name, source: "modrinth", dependency: true, neededBy: c.needed_by, side: { value: "players" },
    channel: c.channel || "release", minecraft: setupModVersion(), loader: st.loader,
    versions: c.id ? setupVersions(`dependency:${key}`, `modrinth:${c.id}`, "modrinth") : null,
    held: c.id ? setupHeld(`modrinth:${c.id}`) : null,
    problems: c.id ? problemsFor(st.fileCheck && st.fileCheck.result, `modrinth:${c.id}`, "client") : [],
  });
  return items;
}

function setupAnnounceCompanions() {
  const st = setupState;
  if (!st.friends) return;
  const byMod = new Map();
  for (const [k, c] of setupCompanions()) {
    if (st.companionsSeen.has(k)) continue;
    st.companionsSeen.add(k);
    byMod.set(c.needed_by, [...(byMod.get(c.needed_by) || []), c.name]);
  }
  for (const [by, names] of byMod) toast(`Added ${names.join(", ")} to your friends' download, because ${by} needs ${names.length === 1 ? "it" : "them"} on players' computers.`);
}
async function setupRemoveMod(key) {
  const st = setupState;
  const e = st.mods.get(key);
  if (!e) return;
  const needers = [...e.by].filter((k) => st.mods.has(k));
  if (needers.length && !(await ask(`${e.name} is needed by ${needers.map((k) => st.mods.get(k).name).join(", ")}. ` +
    `Remove ${needers.length === 1 ? "that" : "those"} too?`, { id: "remove-needed-mods", ok: "Remove them" }))) return;
  const stays = new Map();  // dependency name -> the mods that still need it
  const drop = (k) => {
    const x = st.mods.get(k);
    if (!x) return;
    st.mods.delete(k);
    stays.delete(x.name);
    for (const n of x.by) drop(n);  // what needs it goes with it
    for (const [ok, o] of [...st.mods]) {
      if (!o.by.delete(k)) continue;
      if (!o.explicit && o.by.size === 0) drop(ok);  // nothing needs it any more
      else if (!o.explicit) stays.set(o.name, [...o.by].map((b) => (st.mods.get(b) || {}).name).filter(Boolean));
    }
  };
  drop(key);
  for (const [name, needers] of stays) {
    if (needers.length) toast(`${name} stays: ${needers.join(" and ")} ${needers.length === 1 ? "needs" : "need"} it too.`);
  }
  setupChanged();
}
// "Newest release" for the server type picked: the version a new server is made on (the mods are
// checked against it, and never change it).
async function setupFindNewest(loader, then) {
  const st = setupState;
  st.newestFor = loader;
  const r = await api(`/api/hub/setup/newest?loader=${encodeURIComponent(loader)}`).catch(() => null);
  if (!r || st.loader !== loader || r.minecraft === st.newest) return;
  st.newest = r.minecraft;
  if (st.minecraft === "latest") setupRecheckMods();
  then();
}
// A picked mod that can't be used on the chosen Minecraft version and server type: what it needs,
// where Craft Conductor looked, and what you can do. Changing the version is only ever your choice.
function setupConflict(key, m) {
  const st = setupState;
  const c = m.conflict;
  const versions = st.modpack ? [] : c.suggestions;  // (a modpack decides its own version)
  const useVersion = async (v) => {
    if (!(await ask(`Change the new server's Minecraft version from ${c.minecraft} to ${v}?\n\nYour other mods are checked again for Minecraft ${v}.`, { ok: "Change Minecraft version" }))) return;
    st.minecraft = v;
    setupRecheckMods();
    if (st.rerender) st.rerender();
  };
  const chooseVersion = () => {
    closeModManager(true);  // (this notice is in Manage Mods, over the page the version is on)
    const select = document.getElementById("setup-version");
    if (select) { select.scrollIntoView({ block: "center" }); select.focus(); }
  };
  // The mod itself has no build here: which server types have one, and its datapack build (no mods needed).
  const own = c.chain.length === 1;
  const loaders = own && !st.modpack ? c.builds.filter((l) => LOADER_LABELS[l]) : [];
  const useLoader = async (l) => {
    if (!(await ask(`Change the new server's type from ${c.loader} to ${LOADER_LABELS[l]}?\n\nYour mods are checked again for ${LOADER_LABELS[l]}.`, { ok: `Use ${LOADER_LABELS[l]}` }))) return;
    st.loader = l;
    setupRecheckMods(true);
    if (st.rerender) st.rerender();
  };
  const useDatapack = async () => {
    m.datapack = true;
    await setupCheckMod(key, true);
    const unneeded = (m.neededBefore || []).filter((d) => !(m.needs || []).includes(d));  // (e.g. Lithostitched, on Fabric)
    st.modChanges = [...(st.modChanges || []).filter((x) => !x.includes(`${m.name} has no build for`)),
      `${m.name} uses its datapack build on ${c.loader}, in the world's datapacks folder` + (unneeded.length ? `: it doesn't need ${unneeded.join(" or ")}.` : ".")];
    setupChanged();
  };
  const exists = [loaders.length ? `It has ${loaders.map((l) => LOADER_LABELS[l]).join(" and ")} builds for Minecraft ${c.minecraft}` : "",
    own && c.datapack ? `${loaders.length ? "and" : "It has"} a datapack build, which works on any server type and needs no other mods` : ""].filter(Boolean).join(" ");
  return h("div", { class: "notice warn mt-s", role: "status" },
    h("strong", {}, !own ? "Dependency unavailable" : `No ${c.loader} build for Minecraft ${c.minecraft}`),
    own ? null : h("div", { class: "small" }, m.bad),  // (the heading says it for the mod itself)
    exists ? h("div", { class: "small" }, exists + ".") : null,
    h("div", { class: "small" }, "Craft Conductor will not change your server type or Minecraft version automatically."),
    versions.length ? h("div", { class: "small" }, `${own ? `On ${c.loader}, it` : "It"} appears to work on Minecraft ${versions.join(", ")}.`) : null,
    h("div", { class: "row mt-s" },
      loaders.map((l) => h("button", { type: "button", class: "btn small", onclick: () => useLoader(l) }, `Use ${LOADER_LABELS[l]}`)),
      own && c.datapack ? h("button", { type: "button", class: "btn small primary", onclick: useDatapack }, `Stay on ${c.loader}: use its datapack`) : null,
      versions.map((v) => h("button", { type: "button", class: "btn small", onclick: () => useVersion(v) }, `Use Minecraft ${v}`)),
      st.modpack ? null : h("button", { type: "button", class: "btn small", onclick: chooseVersion }, "Choose another Minecraft version"),
      // (as the row's own Remove: asks about the ones also in friends' mods, #147)
      h("button", { type: "button", class: "btn small danger", onclick: () => setupRemoveServerMod(key) }, `Remove ${m.name}`)));
}
// The Minecraft version or server type changed (`loaderChanged`: the server type): dependencies and
// compatibility may differ. Once every mod is checked again, Manage Mods says what changed (the
// mods that came or went, and why) and the mod managers that need you are pointed out.
function setupRecheckMods(loaderChanged = false, point = true) {
  const st = setupState;
  // (a recheck still on its way, e.g. the server type's newest Minecraft just found: compared from before that one)
  const before = st.recheckBefore = st.recheckBefore || new Map([...st.mods].filter(([, e]) => e.explicit).map(([k, e]) => [k, e.needs || []]));
  for (const [k, e] of [...st.mods]) {
    if (!e.explicit) st.mods.delete(k);
    else {
      e.by.clear();
      if (loaderChanged) e.datapack = false;  // (a datapack build was picked for the other server type)
      if ((before.get(k) || []).length) e.neededBefore = before.get(k);  // (for "it doesn't need …" with its datapack)
    }
  }
  const gen = st.recheckGen = (st.recheckGen || 0) + 1;
  Promise.all([...st.mods.keys()].map((k) => setupCheckMod(k, true)).concat(setupCheckFriendMods())).then(() => {
    if (gen !== st.recheckGen) return;  // (changed again meanwhile)
    st.recheckBefore = null;
    st.modChanges = setupModChanges(before);
    setupChanged();
    if (st.rerender) st.rerender();  // (the players' mods card too)
    if (point) setupAttention({ changed: true });
  });
}
// "What changed" in Manage Mods: for each mod picked, the mods it brought that it no longer needs,
// and the new ones it needs, here (e.g. "Lithostitched was removed: Terralith doesn't need it on Forge 1.21.11").
function setupModChanges(before) {
  const out = [];
  for (const [k, was] of before) {
    const e = setupState.mods.get(k);
    if (!e) continue;
    const now = e.needs || [];
    const how = e.datapack ? `${e.name}'s datapack doesn't need it`
      : e.bad && !now.length ? `${e.name} has no build for ${e.where}, so nothing needs it now`
        : `${e.name} doesn't need it on ${e.where}`;
    for (const d of was.filter((x) => !now.includes(x))) out.push(`${d} was removed: ${how}.`);
    for (const d of now.filter((x) => !was.includes(x))) out.push(`${d} was added: ${e.name} needs it on ${e.where}.`);
  }
  return out;
}
// A mod picked for players: whether it has a build for this server type and Minecraft version (checked
// again when either changes; a modpack's own mods for players come with the pack and aren't).
function setupCheckFriendMods() {
  const st = setupState;
  const v = setupModVersion();
  return Promise.all([...st.clientMods.keys()].filter((k) => !(st.clientMeta.get(k) || {}).fromPack).map(async (key) => {
    const meta = st.clientMeta.get(key) || {};
    st.clientMeta.set(key, meta);
    const r = await api(`/api/hub/mods/requires?id=${encodeURIComponent(key)}&loader=${encodeURIComponent(st.loader)}` +
      (v ? `&version=${encodeURIComponent(v)}` : "") + (meta.channel && meta.channel !== "release" ? `&channel=${meta.channel}` : "")).catch(() => null);
    if (r && st.clientMods.has(key)) {
      meta.bad = r.compatible ? "" : r.reason;
      meta.projectKey = r.project && r.project.id ? `${key.startsWith("curseforge:") ? "curseforge" : "modrinth"}:${r.project.id}` : null;
    }
  }));
}
// The mod managers that need you, and why ("" when nothing does): a mod that can't be used as it is
// (no build for this server type and version, or what it needs has none), a mod to download by
// hand; for players, one of their mods with no build. Its button glows while it does.
function setupServerAttention() {
  const st = setupState;
  const bad = [...st.mods.values()].filter((m) => m.bad).length, hand = setupHandMissing().length;
  return [bad ? `${bad} mod(s) can't be used as they are` : "", hand ? `${hand} mod(s) must be downloaded from CurseForge` : "",
    fileCheckBad(st.fileCheck, "server") ? "the server wouldn't start with these mods" : "",
    setupFriendsAttention()].filter(Boolean).join("; ");  // (one mod list: the players' mods are in it too)
}
function setupFriendsAttention() {
  const st = setupState;
  const bad = [...st.clientMods.keys()].filter((k) => (st.clientMeta.get(k) || {}).bad).length;
  return [bad ? `${bad} of the players' mods can't be used as they are` : "",
    fileCheckBad(st.fileCheck, "client") ? "players' Minecraft wouldn't start with these mods" : ""].filter(Boolean).join("; ");
}
// After a change of server type or version (`changed`), or when Manage Mods is closed: the page
// scrolls to the mod manager that needs you, the server's first, then the players'.
// Change version on the setup page: held versions are kept here (by the mod's own key) and go in
// the new server's settings. `projectKey` is the mod's own key ("modrinth:<id>"), once looked up.
function setupVersions(rowKey, projectKey, source) {
  const st = setupState;
  if (source !== "modrinth" && source !== "curseforge") return null;
  let own = projectKey;
  const pin = own ? st.pins.get(own) : null;
  const lookup = projectKey || (source === "curseforge" || rowKey.startsWith("curseforge:") ? rowKey : `modrinth:${rowKey}`);
  return {
    key: projectKey, held: pin ? pin.version : projectKey ? null : undefined,
    cacheKey: `${lookup}|${st.loader}|${setupModVersion() || ""}`,
    load: async () => {
      const d = await api(`/api/hub/mods/versions?key=${encodeURIComponent(lookup)}&loader=${encodeURIComponent(st.loader)}` +
        (setupModVersion() ? `&minecraft=${encodeURIComponent(setupModVersion())}` : ""));
      own = d.key;
      const held = st.pins.get(d.key);
      return { ...d, held: held ? held.version : null };
    },
    apply: async (version, label) => {
      if (!own) return false;
      if (version) st.pins.set(own, { version, number: label, minecraft: setupModVersion() || "" });
      else st.pins.delete(own);
      toast(version ? `Version ${label} picked: the server is made with it, and updates leave it there.` : "It follows the newest build again.");
      setupChanged();
      return true;
    },
  };
}
const setupHeld = (projectKey) => { const p = projectKey && setupState.pins.get(projectKey); return p ? p.number || "a picked version" : null; };
const setupPins = () => Object.fromEntries([...setupState.pins].map(([k, p]) => [k, { version: p.version, minecraft: p.minecraft || "" }]));

// Will the new server's mods start, and players' (the mod loader's own check, on the files): checked
// again a moment after each change. Create my server waits for it; when something's wrong, the mod
// manager that has it glows and the page goes there.
// Creating a server, step by step (Daemon.run_setup's job.progress): what each step is called, and
// how far along it is for the steps list and the progress bar.
const SETUP_STEP_TEXT = {
  pack: "Downloading the modpack", plan: "Choosing the mods' files", manual: "Waiting for mods you download by hand",
  java: "Getting Java", mods: "Downloading the mods", runtime: "Downloading the Minecraft server",
  boot: "Starting the server once to check it works",
};
function setupSteps(progress) {
  const p = progress || {};
  const steps = (Array.isArray(p.steps) ? p.steps : []).filter((s) => SETUP_STEP_TEXT[s]);
  const at = steps.indexOf(p.step);
  const items = steps.map((key, i) => ({ key, text: t(SETUP_STEP_TEXT[key]),
    state: at < 0 || i > at ? "later" : i < at ? "done" : "now" }));
  const counted = at >= 0 && p.total > 0;
  const part = counted ? Math.min(1, Math.max(0, (Number(p.done) || 0) / p.total)) : 0;
  return {
    items,
    value: steps.length && at >= 0 ? (at + part) / steps.length : 0,
    label: at < 0 ? "" : items[at].text + (counted ? ": " + t("{0} of {1}").replace("{0}", Number(p.done) || 0).replace("{1}", p.total) : ""),
  };
}
function drawSetupSteps(box, progress) {
  const s = setupSteps(progress);
  refill(box, JSON.stringify(s), s.items.length ? [
    h("progress", { class: "setup-bar", max: "1", value: String(s.value), "aria-valuetext": s.label, "aria-label": t("Creating your server") }),
    h("p", { class: "small", role: "status" }, s.label),
    h("ol", { class: "setup-steps" }, s.items.map((x) => h("li", { class: x.state, ...(x.state === "now" ? { "aria-current": "step" } : {}) },
      h("span", { class: "step-mark" }, x.state === "done" ? "✓" : ""), x.text))),
  ] : null);
}

function setupCheckBody() {
  const st = setupState;
  const body = { loader: st.loader, minecraft: st.minecraft, friends: !!st.friends,
    mods: [...st.mods].filter(([, m]) => m.explicit && m.required).map(([k]) => k),
    optional_mods: [...st.mods].filter(([, m]) => m.explicit && !m.required).map(([k]) => k),
    client_mods: st.friends ? [...st.clientMods.keys()] : [],
    mod_channels: Object.fromEntries([...st.mods].filter(([, m]) => m.explicit && m.channel).map(([k, m]) => [k, m.channel])),
    datapacks: setupDatapacks(), pins: setupPins() };
  if (st.modpack) {
    body.modpack_version = st.modpack.version_id;
    body.modpack_exclude = [...(st.modpack.removed instanceof Set ? st.modpack.removed : [])];
  }
  return body;
}
let setupCheckTimer = null;
function setupScheduleCheck() {
  clearTimeout(setupCheckTimer);
  setupCheckTimer = setTimeout(setupFileCheck, 900);
}
async function setupFileCheck() {
  const st = setupState;
  const body = setupCheckBody();
  const moddable = st.loader && st.loader !== "vanilla" && !runsPlugins(st.loader);
  if (!moddable || (!body.mods.length && !body.optional_mods.length && !body.client_mods.length && !body.modpack_version)) {
    if (st.fileCheck) { st.fileCheck = null; st.fileCheckFor = ""; setupCheckShown(); }
    return;
  }
  const sig = JSON.stringify(body);
  if (sig === st.fileCheckFor) return;  // (each set of choices is checked once)
  st.fileCheckFor = sig;
  st.fileCheck = { running: true };
  setupCheckShown();
  let found;
  try {
    const result = await runFileCheck("setup", "/api/hub/mods/filecheck", body, (j) => {
      if (st.fileCheck && st.fileCheck.running) {
        st.fileCheck.progress = j.total ? `${j.done} of ${j.total}` : "";
        refreshModManager("setup-server-mods"); refreshModManager("setup-friend-mods");
      }
    });
    if (result === null || st.fileCheckFor !== sig) return;
    found = { result };
  } catch (e) {
    if (st.fileCheckFor !== sig) return;
    found = { error: e.message };
  }
  st.fileCheck = found;
  setupCheckShown();
  if (fileCheckBad(found)) setupAttention({ changed: true });
}
function setupCheckShown() {
  const st = setupState;
  const players = fileCheckBad(st.fileCheck, "client");
  if (players !== !!st.playersShownBad && st.rerender) {  // (the friends' card, and its button, are drawn with the form)
    st.playersShownBad = players;
    st.rerender();
  } else if (st.renderCreate) st.renderCreate();
  if (st.onChange) st.onChange();
  refreshModManager("setup-server-mods");
}
function setupAttention({ changed = false } = {}) {
  const which = changed && setupServerAttention() ? "setup-manage-mods" : null;
  if (!which) return;
  requestAnimationFrame(() => {
    const b = document.getElementById(which);
    if (b && !browserOpen && !modManagerOpen) b.scrollIntoView({ block: "center", behavior: lessMotion() ? "auto" : "smooth" });
  });
}

// A failed job's message, with where its details were written (and a button to open that folder).
function failureText(message, sid) {
  const [what, where] = String(message || "").split("\nThe details are in ");
  if (!where) return what;
  return h("span", {}, what, h("div", { class: "small mt-s" }, "The details are in ", h("code", { class: "path" }, where),
    hubInfo && hubInfo.local && sid ? [" ", h("button", { type: "button", class: "link-btn", onclick: () =>
      api(`/api/servers/${sid}/open`, { method: "POST", body: { what: "reports" } }).catch((e) => toast(e.message, true)) }, "Open the folder")] : null));
}

// Aikar's flags: tuned garbage collection so big heaps don't cause lag spikes. Offered when a
// server gets more than 16 GB.
const AIKAR_ABOVE_GB = 16;
const memoryGb = (text) => { const m = /^(\d+)([MG])$/i.exec(String(text || "").trim()); return m ? Number(m[1]) / (m[2].toUpperCase() === "M" ? 1024 : 1) : 0; };
function offerAikar(gb, accept, decline = () => {}) {
  closeToast("aikar-offer");
  if (skippedWarnings().includes("aikar")) { decline(); return; }  // "No thanks, don't ask again"
  const again = h("input", { type: "checkbox" });
  stickyToast("aikar-offer", [
    h("strong", {}, `${gb} GB: use Aikar's flags?`),
    h("span", { class: "small" }, "With this much memory, Java's default garbage collection can pause the server for long enough to cause lag spikes. " +
      "Aikar's flags are widely used settings that keep those pauses short. Recommended."),
    h("div", { class: "row mt-s" },
      h("button", { class: "btn small primary", onclick: () => { closeToast("aikar-offer"); accept(); } }, "Use them"),
      h("button", { class: "btn small ghost", onclick: () => { if (again.checked) skipWarning("aikar"); closeToast("aikar-offer"); decline(); } }, "No thanks"),
      h("a", { class: "small", href: "https://docs.papermc.io/paper/aikars-flags", target: "_blank", rel: "noopener noreferrer" }, "What are they? ↗")),
    h("label", { class: "row small mt-s dont-ask" }, again, "Don't ask me again (No thanks)")]);
}

// A new server is ready: its dashboard, or the friends' invite when it was made with friends.
const SETUP_FOLLOWUP_KEY = "craft-conductor-setup-followup";
let setupFollowup = (() => { try { return JSON.parse(sessionStorage.getItem(SETUP_FOLLOWUP_KEY)) || null; } catch (_) { return null; } })();
function saveSetupFollowup(value) {
  setupFollowup = value;
  try { if (value) sessionStorage.setItem(SETUP_FOLLOWUP_KEY, JSON.stringify(value)); else sessionStorage.removeItem(SETUP_FOLLOWUP_KEY); } catch (_) { /* private mode */ }
}
let finishingSetup = false;
async function setupFinished() {
  if (!location.hash.endsWith("/setup")) return;  // already on its way (status and job-done both call this)
  if (finishingSetup) return;
  if (setupFollowup && setupFollowup.id === server && setupFollowup.remote) {
    finishingSetup = true;
    saveSetupFollowup({ ...setupFollowup, phase: "phones" });
    await act(() => api("/api/hub/network/apply", { method: "POST" }));
    location.hash = link("dashboard");
    resumeSetupFollowup();
    finishingSetup = false;
    return;
  }
  if (setupFollowup && setupFollowup.id === server) {
    setupState.friendsFor = setupFollowup.friends ? server : null;
    saveSetupFollowup(null);
  }
  if (setupState.friendsFor !== server) { location.hash = link("dashboard"); return; }  // the job's toast says it's ready
  setupState.friendsFor = null;
  toast("Your server is ready. Here's your friends' invite.");
  location.hash = link("friends");
}
function resumeSetupFollowup() {
  const next = setupFollowup;
  if (!next || next.phase !== "phones" || next.id !== server || PHONE) return;
  openRemoteAccess({ setup: false, doneLabel: next.friends ? "Continue to Friends" : "Finish setup", onDone: () => {
    saveSetupFollowup(null);
    setupState.remoteAfterCreate = false;
    setupState.friendsFor = null;
    location.hash = `#s/${next.id}/${next.friends ? "friends" : "dashboard"}`;
  } });
}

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

  // The test start blamed a mod that only runs on players' computers: offer what the Dashboard does,
  // here, where the choices can still change (the modpack's mod is left off the server).
  const playersOnlyFix = (error) => {
    if (st.playersOnlyDone) return h("div", { class: "small mt-s ok-text" }, `✓ ${st.playersOnlyDone} Press Create my server to try again.`);
    const c = setupPlayersOnlyMod(error);
    if (!c) return null;
    const apply = (toPlayers) => {
      if (c.pack) {
        const removed = st.modpack.removed instanceof Set ? st.modpack.removed : new Set();
        removed.add(c.pack.path);
        st.modpack.removed = removed;
      } else {
        st.mods.delete(c.key);
      }
      if (toPlayers) { st.clientMods.set(c.key, c.name); st.friends = true; }
      st.playersOnlyDone = toPlayers ? `${c.name} goes in players' mods instead of on the server.` : `${c.name} is left out.`;
      setupChanged();
      renderForm(error);
    };
    return h("div", { class: "mt-s" },
      h("p", { class: "small" }, `${c.name} only runs on players' computers, so the server can't start with it. ` +
        "Move it to players' mods (it goes in your friends' download instead), or leave it out, then try again."),
      h("div", { class: "row" },
        h("button", { type: "button", class: "btn small primary", onclick: () => apply(true) }, `Move ${c.name} to players' mods`),
        h("button", { type: "button", class: "btn small", onclick: () => apply(false) }, `Leave ${c.name} out`)));
  };

  // A choice redraws the form: keyboard focus stays where it was (the same field, or the server type that was
  // picked, as after a Quick start card), not back at the top of the page.
  let earlyError;  // (a failed setup's message that came before the page's choices had loaded, #396)
  const renderForm = (error) => {
    if (!opts) { earlyError = error; return; }  // (drawn once they're loaded)
    const was = document.activeElement;
    const inside = !!was && was !== main && main.contains(was);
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
      || main.querySelector(".choice.selected");
    if (again) again.focus();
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
      h("div", { class: "row mt-s" }, h("button", { type: "button", class: "btn", onclick: () => { st.presetName = null; guideGo("type"); } }, "Custom setup →")));
    // Quick start, Custom setup, and Headless install tabs (for a new server; existing-server retries open straight in Custom setup).
    if (isNew && st.loader && !st.presetName && st.setupTab === "quick") st.setupTab = "custom";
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
    }, h("strong", {}, l.label), h("span", { class: "small muted" }, l.description))));
    const intro = [
      h("h1", { class: "view-title" }, isNew ? "Create a new server" : "Set up your server"),
      setupTabs,
      error ? h("div", { class: "notice bad" }, h("strong", {}, "Setup didn't finish: "), failureText(error, server),
        playersOnlyFix(error) || h("div", { class: "small mt-s" }, "Change your choices below and try again.")) : null,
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
    if (!st.loader) {  // one step at a time: Quick start shows presets; Custom setup starts at Server type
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
      st.showBetas && betas.length ? h("optgroup", { label: "Beta versions (for testing)" }, betas.map((v) => h("option", { value: v }, `Minecraft ${v} (beta)`))) : null,
      h("optgroup", { label: "Releases" }, opts.versions.map((v) => h("option", { value: v }, `Minecraft ${v}`))));
    const isBeta = betas.includes(st.minecraft);
    const betaToggle = betas.length ? h("label", { class: "row mt-s" },
      h("input", { type: "checkbox", checked: !!st.showBetas || isBeta, onchange: (e) => {
        st.showBetas = e.target.checked;
        if (!st.showBetas && betas.includes(st.minecraft)) st.minecraft = "latest";
        renderForm();
      } }),
      h("span", {}, "Show beta versions (snapshots and pre-releases of the next Minecraft)")) : null;
    const betaNote = isBeta ? h("div", { class: "notice warn mt-s" }, h("strong", {}, `Minecraft ${st.minecraft} is a beta. `),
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
        `Couldn't check which mods must be downloaded by hand (${st.handError}). If some must, setup asks for them while it creates the server.`) : null;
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
              h("div", { class: "mod-manager-name" }, h("strong", {}, m.name),
                h("span", { class: "tag" + (got ? "" : wrong ? " bad" : " warn") }, got ? "✓ loaded" : wrong ? "wrong file" : "not downloaded yet")),
              h("div", { class: "muted small" }, [m.version, m.filename].filter(Boolean).join(" · ")),
              wrong ? h("div", { class: "small bad-text" }, `The file in ${handWhere(st.handWrong.get(m.filename))} is another one ` +
                "(another version, or a download that went wrong): download it again from its link.") : null),
            got ? null : h("a", { class: "btn small primary", href: m.url, target: "_blank", rel: "noopener noreferrer",
              onclick: () => st.handClicked.add(m.filename) }, "Download from CurseForge ↗"));
        })),
        left && here && isOwner() ? handPlaces(st.handPlaces, (places) => { st.handPlaces = places; st.onHand(); }) : null,
        h("div", { class: "row mt-s" }, h("button", { type: "button", class: "btn" + (left ? " primary" : ""), onclick: () => setupLoadHand() }, "Load downloaded mods"),
          left && here && isOwner() ? h("button", { type: "button", class: "btn", onclick: setupChooseHandFolder }, "Choose the folder…") : null,
          h("span", { class: "muted small" }, left ? `${left} still to load.` : "")));
      section.addEventListener("dragover", (e) => { e.preventDefault(); section.classList.add("over"); });
      section.addEventListener("dragleave", () => section.classList.remove("over"));
      section.addEventListener("drop", (e) => { e.preventDefault(); section.classList.remove("over"); setupLoadHand([...e.dataTransfer.files]); });
      return section;
    };
    const openSetupMods = () => {
      openModManager({
        title: runsPlugins(st.loader) ? "Manage Plugins" : "Manage Mods",
        description: st.modpack
          ? `Everything this setup will add, including ${st.modpack.name}. Dependencies are marked separately.`
          : "Everything this setup will add. Dependencies are marked separately.",
        owner: "setup-server-mods",
        getItems: setupAllModItems,
        getHeader: () => [
          (st.modChanges || []).length ? h("details", { class: "notice mb", "aria-label": "What changed" },
            h("summary", {}, h("strong", {}, `What changed for ${setupLoaderLabel()} ${setupModVersion()}`.trim() + ` (${st.modChanges.length})`)),
            h("ul", { class: "small mt-s" }, st.modChanges.map((x) => h("li", {}, x)))) : null,
          st.modpack && st.modpack.error ? h("div", { class: "notice warn mb" }, `Couldn't read the modpack's mod list: ${st.modpack.error}`) : null,
          fileCheckNotice(st.fileCheck, "server", "The server wouldn't start with these mods:"),
          st.fileCheck && st.fileCheck.result && fileCheckBad(st.fileCheck, "client") ? fileCheckNotice(st.fileCheck, "client", "Players' Minecraft wouldn't start with these mods:") : null,
          handSection()],
        onChange: () => { renderSelected(); renderPackSummary(); },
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
          .catch((e) => { toast(`${f.name}: ${e.message}`, true); return null; });
        if (r) st.localMods.push({ id: r.id, name: f.name });
      }
      picker.value = "";
      renderSelected();
      refreshModManager("setup-server-mods");
    });
    const sources = h("div", { class: "source-buttons" },
      h("button", { type: "button", class: "btn", onclick: () => picker.click() }, ccText("📁 Local files", "folder", { head: true }),
        h("span", { class: "small muted" }, ".jar files on this computer")),
      h("button", { type: "button", class: "btn", onclick: () => openBrowser({ type: "mod", target: "setup", loader: st.loader, version: setupModVersion() }) },
        ccText(plugins ? "🔎 Download plugins" : "🔎 Download mods", "search", { head: true }), h("span", { class: "small muted" }, plugins ? "Browse Modrinth and Hangar" : "Browse Modrinth and CurseForge")),
      plugins ? null : h("button", { type: "button", class: "btn", onclick: () => openBrowser({ type: "modpack", target: "setup", loader: st.modpack ? "" : st.loader }) },
        ccText("📦 Modpacks", "box", { head: true }), h("span", { class: "small muted" }, "A ready-made pack of mods")),
      picker);
    const packSummary = h("div");
    const renderPackSummary = () => {
      if (!st.modpack) { fill(packSummary); return; }
      const removed = st.modpack.removed instanceof Set ? st.modpack.removed.size : 0;
      const active = Array.isArray(st.modpack.mods) ? Math.max(0, (st.modpack.pack_count || 0) - removed) : null;
      fill(packSummary,
        h("div", { class: "grow" }, h("strong", {}, st.modpack.name), " ", h("span", { class: "tag" }, st.modpack.version || ""),
          h("div", { class: "small muted" },
            st.modpack.loading ? "Reading the modpack's included mods…"
              : st.modpack.error ? "The modpack is selected, but its included mod list could not be read yet."
                : active === null ? `Minecraft ${st.minecraft}, ${loaderLabel}`
                  : `Adds ${active} mods${removed ? ` · ${removed} manually removed` : ""} · Minecraft ${st.minecraft} · ${loaderLabel}`),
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
      h("div", { class: "row mt-s" }, testButton({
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
        `${g} GB${g === opts.memory_gb ? " (suggested)" : ""}${ram && g > ram ? " (more than this computer has)" : ""}`)));
    mem.value = String(st.memory_gb);

    // The Minecraft port, checked as you type: other servers here, Craft Conductor itself, other programs.
    const portField = () => {
      const note = h("span", { class: "muted small" }, "25565 is Minecraft's usual port. Friends type the address as host:port when it's not 25565.");
      const input = h("input", { type: "number", min: 1024, max: 65535, value: st.port });
      let timer;
      const check = async () => {
        const port = Number(input.value);
        if (!Number.isInteger(port) || port < 1024 || port > 65535) { note.className = "small bad-text"; note.textContent = t("Pick a number between 1024 and 65535."); return; }
        if (opts.network_option) return;  // `craft-conductor run`: a single server, nothing to compare with
        const r = await api(`/api/hub/port?port=${port}${isNew ? "" : "&exclude=" + encodeURIComponent(server)}`).catch(() => null);
        if (!r || Number(input.value) !== port) return;
        if (r.used_by) { note.className = "small bad-text"; note.textContent = `Already used by ${r.used_by}. Try ${r.suggestion}.`; }
        else if (r["craft-conductor"]) { note.className = "small bad-text"; note.textContent = `craft-conductor itself uses this port. Try ${r.suggestion}.`; }
        else if (r.busy) { note.className = "small warn-text"; note.textContent = `Another program on this computer is using port ${port}; the server won't start until it's free. Try ${r.suggestion}.`; }
        else { note.className = "small ok-text"; note.textContent = `Port ${port} is free.` + (port === 25565 ? "" : " Friends connect with your address followed by :" + port + "."); }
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
    const worldCard = card(hasMods ? "4. World" : "3. World",
      h("div", { class: "choices two" },
        h("button", { type: "button", class: "choice" + (st.world ? "" : " selected"), onclick: () => { st.world = null; renderForm(); } },
          h("strong", {}, "New world"), h("span", { class: "small muted" }, "Minecraft makes a fresh world the first time the server starts.")),
        h("button", { type: "button", class: "choice" + (st.world ? " selected" : ""), onclick: () => pickWorld((w) => { st.world = w; renderForm(); }) },
          h("strong", {}, "Import a world"), h("span", { class: "small muted" }, "Bring a singleplayer world or a world .zip, from any version of Minecraft Java."))),
      st.world ? h("div", { class: "notice mt-s" }, h("strong", {}, st.world.name),
        st.world.version ? h("span", { class: "muted" }, ` · last played on Minecraft ${st.world.version}`) : null,
        h("div", { class: "small muted" }, "Minecraft upgrades an older world when the server first starts; a world can't go back to an older version, " +
          "and blocks from mods the server doesn't have are lost."),
        (() => {  // (a newer world than the server: asked before it's brought in, #233)
          const newer = setupWorldNewer();
          if (!newer) return null;
          const canUse = (opts.versions || []).includes(newer);
          return h("div", { class: "notice warn mt-s", role: "note" },
            h("strong", {}, `This world was last played on Minecraft ${newer}, newer than this server's ${setupModVersion()}. `),
            `Opening it in an older version can lose what ${newer} added (blocks, items, whole chunks).`,
            st.world.olderOk ? h("div", { class: "small mt-s" }, "✓ You chose to import it anyway.") :
              h("div", { class: "row mt-s wrap" },
                canUse ? h("button", { type: "button", class: "btn small", onclick: () => { st.minecraft = newer; setupRecheckMods(); renderForm(); } }, `Use Minecraft ${newer}`) : null,
                h("button", { type: "button", class: "btn small", onclick: () => pickWorld((w) => { st.world = w; renderForm(); }) }, "Choose another world"),
                h("button", { type: "button", class: "btn small danger", onclick: () => { st.world.olderOk = true; renderForm(); } }, "Import anyway")));
        })(),
        (() => {  // (played with mods this server won't have: their blocks and items are lost, #234)
          const gone = setupWorldModsMissing(hasMods);
          if (!gone.length) return null;
          return h("div", { class: "notice warn mt-s", role: "note" },
            h("strong", {}, `This world was played with mods: ${listNames(gone.slice(0, 12))}${gone.length > 12 ? ` and ${gone.length - 12} more` : ""}. `),
            "Their blocks and items are lost on a server without them. Add them on the Mods card (where they're for this server type and version), or choose another world.",
            st.world.modsOk ? h("div", { class: "small mt-s" }, "✓ You chose to use it anyway.") :
              h("div", { class: "row mt-s wrap" },
                h("button", { type: "button", class: "btn small", onclick: () => pickWorld((w) => { st.world = w; renderForm(); }) }, "Choose another world"),
                h("button", { type: "button", class: "btn small", onclick: () => { st.world.modsOk = true; renderForm(); } }, "Use it anyway")));
        })(),
        h("div", { class: "row mt-s" }, h("button", { type: "button", class: "btn small", onclick: () => pickWorld((w) => { st.world = w; renderForm(); }) }, "Choose another"),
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
          h("button", { type: "button", class: "btn", onclick: () => openWorldPanel() }, ccText("🗺️ World generation & map preview", "map", { head: true }),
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
      if (bad.length && !(await ask(`${bad.map((m) => `${m.name}: ${m.bad}`).join("\n")}\n\nCraft Conductor won't change your Minecraft version to make ${bad.length === 1 ? "it" : "them"} work: ` +
        "a required mod that can't be used stops the server from being made (you're told why), and an optional one is left out.\n\nCreate the server anyway?", { ok: "Create anyway" }))) return;
      if (setupWorldNewer() && !st.world.olderOk) {
        toast(`The world is from Minecraft ${setupWorldNewer()}, newer than this server: choose what to do on the World card first.`, true);
        return;
      }
      const mods = [...st.mods].filter(([, m]) => m.explicit && m.required).map(([slug]) => slug);
      const optional = [...st.mods].filter(([, m]) => m.explicit && !m.required).map(([slug]) => slug);
      const sent = st.sent || { ids: new Set(), local: [], client: [], world: "" };  // (what a first try put in the server)
      const body = { loader: st.loader, minecraft: st.minecraft, mods, optional_mods: optional, memory_gb: st.memory_gb,
        aikar_flags: !!st.aikar && st.memory_gb > AIKAR_ABOVE_GB,
        motd: st.motd, max_players: st.max_players, difficulty: st.difficulty, gamemode: st.gamemode, port: st.port,
        network_access: st.network_access, accept_eula: true, properties: changedProps(st.properties, propDefaults),
        // (trying again after a failed first start: the files sent then are in the server already. Only what was
        // added since is sent, and what was taken off the form since is taken out of the server: #235)
        friends: !!st.friends, local_mods: st.localMods.filter((m) => !sent.ids.has(m.id)).map((m) => m.id),
        world: st.world && (!st.filesSent || st.world.world !== sent.world) ? st.world.world : "",
        world_older_ok: !!(st.world && st.world.olderOk),
        ...(isNew ? { reach: st.reach, ...(st.reach !== "home" && st.ownerName ? { owner_name: st.ownerName } : {}) } : {}),
        client_mods: st.friends ? [...st.clientMods.keys()] : [],
        client_local: st.friends ? st.clientLocal.filter((m) => !sent.ids.has(m.id)).map((m) => m.id) : [],
        manual_files: (st.hand || []).filter((m) => st.handGot.has(m.filename)).map((m) => st.handGot.get(m.filename)).filter((id) => !sent.ids.has(id)),
        mod_channels: Object.fromEntries([...st.mods].filter(([, m]) => m.explicit && m.channel).map(([k, m]) => [k, m.channel])), datapacks: setupDatapacks(),
        pins: setupPins() };
      if (isNew && st.reach !== "home") {  // (reachable from the internet: the whitelist is sent either way, and off only when still wanted)
        if (st.ownerName && !NAME_OK.test(st.ownerName)) { toast("Your Minecraft name is 1 to 16 letters, numbers or _.", true); return; }
        body.properties["white-list"] = st.properties["white-list"];
        if (st.properties["white-list"] === "false") {
          if (!(await ask(`Make the server with the whitelist off?\n\n${REACH_TEXT.whitelist}`, { ok: "Make it with the whitelist off", cancel: "Keep it on", danger: true, safe: true }))) {
            st.properties["white-list"] = "true";
            renderForm();
            return;
          }
          body.whitelist_off_ok = true;
        }
      }
      if (st.modpack) {
        body.modpack_version = st.modpack.version_id;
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
      if (isNew) {
        const r = await act(() => api("/api/hub/create", { method: "POST", body }));
        if (r) {
          if (guideOn() && !hubInfo.guide.made) guideAct("made");  // (the guide goes on with the Friends page's hints)
          setupState.friendsFor = body.friends || body.client_mods.length || body.client_local.length ? r.id : null;
          saveSetupFollowup({ id: r.id, friends: !!setupState.friendsFor, remote: !!st.remoteAfterCreate, phase: "creating" });
          // The choices stay with the new server's setup page: if its first start fails, the form still
          // has the modpack, name, port and the rest for trying again (it was rebuilt from
          // craft-conductor.toml, which doesn't have them). The files sent are in the server already.
          Object.assign(st, { target: r.id, prefilled: true, submitted: true, filesSent: true, sent: nowSent, playersOnlyDone: null });
          location.hash = `#s/${r.id}/setup`;
        }
        return;
      }
      const r = await act(() => api("/api/setup", { method: "POST", body }));
      if (r) {
        saveSetupFollowup({ id: server, friends: !!body.friends, remote: !!st.remoteAfterCreate, phase: "creating" });
        st.submitted = true;
        st.sent = nowSent;
        st.filesSent = true;  // (a retry takes out what's been taken off the form since, as for a new server)
        renderProgress();
      }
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
      propsEditor(opts.properties_schema.filter((p) => !WORLD_CARD_PROPS.includes(p.key)), st.properties));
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
      h("p", { class: "muted small" }, `Your server will be created in ${opts.server_dir}`),
      createBox));

    const versionCard = card(["2. Minecraft version", infoTip("\"Newest release\" moves up once every mod supports the next version. A version you pick stays (mods still update). Mods never change it.")], field("Version", version,
          st.minecraft === "latest" && st.newest ? `Newest release: Minecraft ${st.newest}. Upgrades when all mods support the next version.` : null),
          betaToggle, betaNote);
    const settingsCard = card(modsCard ? "5. Settings" : "4. Settings",
          h("div", { class: "grid" },
            field("Server name (shown in the server list)", inp("motd", { maxlength: 59 })),
            field("Max players", inp("max_players", { type: "number", min: 1, max: 1000 })),
            field("Difficulty", sel("difficulty", opts.difficulties)),
            field("Game mode", sel("gamemode", opts.gamemodes)),
            field("Memory", mem, [ram ? (st.memory_gb > ram - 2 ? `This computer has ${ram} GB. Leave some for Windows and other programs, or the server may crash.` : `This computer has ${ram} GB.`) : "",
              st.aikar && st.memory_gb > AIKAR_ABOVE_GB ? " Aikar's flags: on (smoother garbage collection)." : ""].join("") || null),
            portField()),
          opts.network_option ? h("label", { class: "row mt" }, lan, h("span", {}, "Let other devices on my network (like my phone) open this control panel")) : null,
          opts.network_option ? null : h("div", { class: "row mt" },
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

  const renderProgress = () => {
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
        h("span", { class: "grow" }, `Waiting for ${wait.length} mod(s) to be downloaded by hand.`),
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
      if (s.job && s.job.name === "set up server") { st.submitted = true; renderProgress(); } else { st.submitted = false; waitForOwner(); }
      return;
    }
    opts = await api(isNew ? "/api/hub/setup" : "/api/setup").catch((e) => { toast(e.message, true); return null; });
    if (!opts) return;
    if (!st.prefilled && opts.current) {  // an existing craft-conductor.toml: start from its choices
      st.prefilled = true;
      const c = opts.current;
      if (opts.loaders.some((l) => l.name === c.loader)) st.loader = c.loader;
      st.minecraft = c.minecraft;
      for (const m of c.mods) st.mods.set(m.slug, { name: m.slug, required: m.required, explicit: true, by: new Set(), bad: "" });
      if (c.memory_gb) st.memory_gb = c.memory_gb;
      // A failed setup opened again (#359): its name, its pack, and your own files already in the server
      // (as a retry in the same visit has them: removing one from the form takes it out of the server).
      if (c.motd) st.motd = c.motd;
      const here = (name) => ({ id: `here:${name}`, name });
      st.localMods = (c.local || []).map(here);
      st.clientLocal = (c.client_local || []).map(here);
      if (st.localMods.length || st.clientLocal.length) {
        st.sent = { ids: new Set([...st.localMods, ...st.clientLocal].map((m) => m.id)), local: st.localMods.map((m) => m.name),
          client: st.clientLocal.map((m) => m.name), world: "" };
        st.filesSent = true;
      }
      if (c.modpack) {
        const { removed: removedKeys, ...rest } = c.modpack;
        const pack = { ...rest, removedKeys: removedKeys || [], version: "", icon: null, minecraft: c.minecraft, loader: c.loader };
        setupChoosePack(pack);
        loadSetupModpack(pack);
      }
    }
    st.newest = opts.versions[0] || "";  // (until the newest for the server type picked is known)
    st.newestFor = null;
    if (st.mods.size) setupRecheckMods(false, false);  // names, dependencies and compatibility (the page isn't scrolled)
    propDefaults = Object.fromEntries(opts.properties_schema.map((p) => [p.key, p.default]));
    if (!st.properties) st.properties = { ...propDefaults };
    if (st.memory_gb === null) st.memory_gb = opts.memory_gb;
    if (isNew && opts.port && !st.portChosen) st.port = opts.port;  // a port no other server here uses (one typed in stays, #195)
    if (st.network_access === null) st.network_access = opts.network_access;
    if (opts.versions_error) toast(opts.versions_error, true);
    const s = status || (server ? await api("/api/status").catch(() => ({})) : {});
    if (s.job && s.job.name === "set up server") { st.submitted = true; renderProgress(); } else { st.submitted = false; renderForm(earlyError); }
  })();

  $("#main").replaceChildren(main);
  return {
    refresh: () => { if (opts && !st.submitted) renderForm(); },
    // (someone without the form: setup started while they had this page open, so show its progress)
    onStatus: (s) => { if (formless && !st.submitted && s.job && s.job.name === "set up server") { st.submitted = true; renderProgress(); } },
    onJobDone: () => {
      const last = status && status.last_job;
      if (!last || last.name !== "set up server") return;
      if (modManagerOpen && modManagerOpen.owner === "manual-downloads") closeModManager(true);
      if (last.ok) setupFinished();
      else if (formless) { st.submitted = false; clearTimers(); every(2000, refreshStatus); waitForOwner(last.message); }
      else { st.submitted = false; st.playersOnlyDone = null; clearTimers(); every(2000, refreshStatus); renderForm(last.message); }
    },
  };
};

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
      h("div", { class: "nav-server" }, me ? me.name : server),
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
async function start() {
  await loadLanguage("/");  // (i18n.js: the chosen language's words, before anything is drawn)
  setupBell();
  setupHelpButton();
  if (openLinkPage()) return;
  if ($("#pairing")) $("#pairing").remove();
  try { hubInfo = await api("/api/hub"); } catch (_) { return; }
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
