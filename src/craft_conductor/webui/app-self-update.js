"use strict";
// The control panel: updating Craft Conductor, the first-time guide, the status bar. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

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
  if (!document.getElementById("self-update")) bellNote(tf(u.prerelease ? "Craft Conductor {version} (beta) is available" : "Craft Conductor {version} is available", { version: u.version }), { sid: null, key: `self-update:${u.version}` });
  stickyToast("self-update", [
    h("strong", {}, tf(u.prerelease ? "Craft Conductor {version} (beta) is available" : "Craft Conductor {version} is available", { version: u.version })),
    h("div", { class: "small muted" }, tf("You have {current}. ", { current: u.current }), u.url ? h("a", { href: u.url, target: "_blank", rel: "noopener noreferrer" }, "What's new ↗") : null),
    blurb ? h("div", { class: "small mt-s" }, blurb) : null,
    u.can_install ? h("p", { class: "small" }, "Craft Conductor installs the update, stops your Minecraft servers cleanly (with a 1-minute warning if players are online) and restarts on the new version. This page reconnects by itself; you'll need to sign in again.") : null,
    u.can_install && leftStays() ? h("p", { class: "small" }, leftStays()) : null,
    u.can_install ? null : h("div", { class: "small" }, u.reason),
    u.failure ? h("div", { class: "small bad-text" }, tf("The last attempt failed: {message}", { message: t(u.failure.message) })) : null,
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
  } catch (e) { if (!(e instanceof Unauthorized) && !e.offline) toast(e.message, true); }  // (offline: Craft Conductor isn't answering, as when a restart failed)
  updateDots();
}

// Another browser or computer is updating Craft Conductor: say so (this page keeps working until the
// service restarts), and offer the new version when it's running (see noteServer).
function updateElsewhere(u) {
  const label = (UPDATE_STAGES.find(([k]) => k === u.stage) || UPDATE_STAGES[0])[1];
  const text = tf("Craft Conductor is being updated from another device ({stage}…). This page offers the new version when it's ready.", { stage: midSentence(t(label)) });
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
  osNotify(t("Craft Conductor has been updated"), t("Click to launch the new version."), "cc-updated", `cc-updated:${version}`);
  bellNote(tf("Craft Conductor has been updated to {version}", { version }), { sid: null, key: `self-updated:${version}` });
  stickyToast("self-updated", [
    h("strong", {}, tf("Craft Conductor has been updated to {version}", { version })),
    h("p", { class: "small" }, "Launch the new version to keep using Craft Conductor. This page reloads, and you may need to sign in again."),
    h("div", { class: "row mt-s" }, h("button", { class: "btn primary small", onclick: () => location.reload() }, "Launch the new version")),
  ]);
}
function updateFailedText(last) {
  return last.reverted ? tf("The update to Craft Conductor {to} didn't work, so Craft Conductor {from} is back.", { to: last.to, from: last.from })
    : tf("The update to Craft Conductor {to} didn't work.", { to: last.to });
}
function announceUpdateFailed(last) {
  toast(updateFailedText(last), true);
  osNotify(t("The Craft Conductor update didn't work"), updateFailedText(last), "cc-update-failed");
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
    h("p", { class: "small muted" }, (waitedSeconds > 20 ? tf("Your servers are stopped first, which can take a minute. This page reconnects by itself (waiting {s} s).", { s: waitedSeconds })
        : t("Your servers are stopped first, which can take a minute. This page reconnects by itself."))));
}

// The update didn't work. `log`: lines Craft Conductor kept (null: only what this page saw).
// `restart`: it was installed but the new copy didn't answer (so: Retry connection, not Try again).
function updateFailed(w, message, log, restart = false, reverted = false) {
  if (w.closed) return;
  clearTimeout(w.timer);
  w.view = "failed";
  stepNote(w, tf("Failed: {message}", { message }));
  const lines = log && log.length ? log : w.steps.map((x) => `${x.at.toLocaleTimeString()} ${x.text}`);
  const how = h("div", { class: "hidden small", id: "update-manual" },
    h("p", {}, "Close any Craft Conductor window that's still open, then start Craft Conductor again the way you usually do (the shortcut or program you opened it with, or ",
      h("code", {}, "craft-conductor start"), "). Then press Retry connection."));
  const logBox = h("pre", { class: "hidden update-log small", id: "update-log" }, lines.join("\n"));
  const toggle = (el) => el.classList.toggle("hidden");
  fill(w.box,
    h("h2", { id: "self-updating-title" }, restart ? "Craft Conductor could not restart after the update." : "The update didn't finish."),
    h("p", {}, message),
    restart ? null : h("p", { class: "small muted" }, tf(reverted ? "Craft Conductor {from} was put back and is still running. You can try again, or keep using it." : "Craft Conductor {from} is still running. You can try again, or keep using it.", { from: w.from })),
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
    updateFailed(w, tf("Craft Conductor started again, but it's still version {version}, not {expected}.", { version, expected: w.expected }), null, true);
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
    h("p", { role: "status" }, tf("Craft Conductor {from} is back. Opening it…", { from: last.from })));
  location.reload();
}

// The new version is answering: this same tab goes to it (no new tab, no new history entry).
function finishUpdate(w) {
  w.closed = true;
  fill(w.box, h("h2", { id: "self-updating-title" }, "Craft Conductor is updated"), h("p", { role: "status" }, tf("Opening version {expected}…", { expected: w.expected })));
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
  else if (hb.version === m.to) toast(tf("Craft Conductor is updated to {version}", { version: hb.version }));
}

// Why a start, a stop or another job failed. A server's own pages say how each of its jobs ended (refreshStatus); the Home
// page says which server's failed, and why (#642): once, and only what ended while this page was open. One asked for on a
// server's card is said wherever the person is by then.
function tellFailedJobs(servers) {
  for (const s of servers) {
    if (s.id === server) continue;
    const j = s.last_job, ended = j ? j.finished : 0, seen = jobsSeen.get(s.id);
    if (seen === undefined) { jobsSeen.set(s.id, ended); continue; }
    if (ended <= seen) continue;  // (older: an answer that was overtaken by a newer one)
    jobsSeen.set(s.id, ended);
    const asked = jobsAsked.delete(s.id);
    if (!j.ok && (asked || currentName === "servers")) toast(`${s.name}: ${jobName(j.name)}: ${t(j.message)}`, true, 0, { sid: s.id });
  }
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
  tellFailedJobs(hb.servers);
  if (!server) {
    if (current && current.onHub) current.onHub(hb);
    return;
  }
  const want = server;
  const asked = performance.now();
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
  fill($("#server-title"), h("span", { class: "server-name-main", translate: "no" }, srvMain), h("span", { class: "server-name-sub" }, srvSub));
  const busy = !!s.job;
  $("#job").classList.toggle("hidden", !busy);
  $("#job-name").textContent = busy ? jobName(s.job.name) + "…" : "";
  $("#btn-start").disabled = busy || s.state !== "stopped" || s.setup_pending;
  // (a restart giving players their minute can be stopped, #205; so can one that wouldn't run, or an update starts it again, #840)
  $("#btn-stop").disabled = (busy && !s.job.can_stop) || s.state === "stopped" && !s.gave_up;
  $("#btn-restart").disabled = busy || s.state !== "running";
  const dot = $("#nav-update-dot");
  if (dot) dot.classList.toggle("hidden", !(s.update && !s.update.up_to_date && s.update.target));

  const opened = lastJobSeen === null;
  if (s.last_job && s.last_job.finished !== lastJobSeen) {
    // (just opened: only what ended since the Home page's last look, which hasn't been said)
    if (lastJobSeen !== null || s.last_job.finished > (jobsSeen.get(want) ?? Infinity)) toast(`${jobName(s.last_job.name)}: ${t(s.last_job.message)}`, !s.last_job.ok);
    lastJobSeen = s.last_job.finished;
    jobsSeen.set(want, lastJobSeen);
    jobsAsked.delete(want);
    if (current && current.onJobDone) current.onJobDone();
  } else if (lastJobSeen === null) {
    lastJobSeen = s.last_job ? s.last_job.finished : 0;
    if (!jobsSeen.has(want)) jobsSeen.set(want, lastJobSeen);
  }
  document.body.classList.toggle("setup-mode", !!s.setup_pending);
  if (s.setup_pending && currentName !== "setup") { location.hash = link("setup"); return; }
  if (!s.setup_pending && currentName === "setup" && !s.job) { setupFinished(); return; }
  if (opened && !s.setup_pending) tellPacksSettings(true);  // (who left the setup page before it was made)
  if (current && current.onStatus) current.onStatus(s, asked);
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
// When the number isn't known (the page has just loaded, or its Minecraft was left running: ``left``), it asks.
const LEFT_RUNNING = "Its Minecraft is still running from before";
const LEFT_PLAYERS = "Its Minecraft is still running from before, and players may still be on it.";
// Quitting, and an update of Craft Conductor, don't stop such a server: said there, with its name ("" when there's none).
function leftStays() {
  const left = ((hubInfo && hubInfo.servers) || []).filter((s) => s.state === "still running");
  return left.length ? tf("This doesn't stop {x}: its Minecraft is still running from before, and players may still be on it.", { x: left.map((s) => s.name).join(", ") }) : "";
}
async function confirmStop(players, name = null, left = false) {
  if (players === 0) return true;
  return ask((!name ? t("Stop the server? Players will be disconnected.")
    : typeof players === "number" ? tf("Stop {name}? {players} player(s) will be disconnected.", { name, players }) : tf("Stop {name}? Players will be disconnected.", { name }))
    + (left ? "\n\n" + t(LEFT_PLAYERS) : ""),
  { id: "stop-server", ok: "Stop" });
}
$("#btn-stop").addEventListener("click", pressOnce(async () => {
  const here = ((hubInfo && hubInfo.servers) || []).find((s) => s.id === server);
  if (await confirmStop(here ? here.players : undefined, null, !!here && here.state === "still running")) await act(() => api("/api/server/stop", { method: "POST" }));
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
