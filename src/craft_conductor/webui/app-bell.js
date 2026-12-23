"use strict";
// The control panel: the bell and sounds. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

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
// What's under a message's first lines: the rest of it, not all of it again (#557). Compared in the page's language
// (a message is translated line by line, so the lines shown are the first ones of the whole); something else than
// the rest of the message (a phone notification's text) is shown whole.
function bellRest(text, more) {
  const head = t(String(text)), all = t(String(more));
  const cut = head.endsWith("…") ? head.slice(0, -1) : head;
  if (!cut || !all.startsWith(cut)) return all;
  const rest = all.slice(cut.length);
  return cut !== head ? "…" + rest : rest.replace(/^\r?\n/, "");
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
        ((rest) => rest ? h("p", { class: "small bell-more", translate: "no" }, rest) : null)(i.more ? bellRest(i.text, i.more) : ""),  // (in the language already)
        h("p", { class: "small muted" }, h("time", { datetime: new Date(i.time * 1000).toISOString() }, bellWhen(i.time)),
          " · ", i.name ? h("span", { translate: "no" }, String(i.name)) : t("Craft Conductor"),  // (a name, as it is: #551)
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
      if (asked && !isOwner()) bellNote(tf("A friend asks to join {name}: allow them on the Players page.", { name: s.name }), { sid: id, from: "server" });
    }
    if (chime) playSound("chime");
  }
  chimeSeen = now;
}
// How many friends are waiting to be let in (Players in the sidebar, the server's card): answered, it goes (#239).
function joinDot(n) {
  const words = tf(n === 1 ? "{n} friend asks to be let in" : "{n} friends ask to be let in", { n });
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
function ago(when) {
  const s = Date.now() / 1000 - when;
  return s < 60 ? t("just now") : s < 3600 ? tf("{n} min ago", { n: Math.floor(s / 60) }) : s < 86400 ? tf("{n} h ago", { n: Math.floor(s / 3600) }) : fmtTime(when);
}
// Like el.replaceChildren(), but skips null/false (which would otherwise render as "null").
function fill(el, ...children) {
  el.replaceChildren(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false)
    .map((c) => (typeof c === "string" ? t(c) : c)));  // (text, translated as h() does: #539)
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
