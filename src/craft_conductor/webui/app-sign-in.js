"use strict";
// The control panel: the page's state, signing in, fingerprint and face sign-in, the first-run notice, sign-in settings. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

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
  updates: ["updates.check", "updates.apply"], mods: ["mods.view", "files.read"], friends: ["friends.share"],
  backups: ["backups.make", "backups.delete", "server.export"], java: ["runtime.configure"], schedule: ["settings.safe"],
  settings: ["settings.safe", "runtime.configure", "updates.apply", "server.delete", "server.export"],
  setup: ["runtime.configure", "mods.manage"] };  // (Manage mods: the hand-download box while setup waits, #334)
function canView(view, sid = server) { return isOwner() || canAny(VIEW_NEEDS[view] || [], sid); }
// What each setting, server.properties setting and fix of a problem needs: all of these. As in access.py
// (tests/test_rights.py compares the two). One that isn't here is the owner's; for PROPERTY_NEEDS: settings.safe.
const SETTING_NEEDS = {
  "memory": ["runtime.configure"], "aikar_flags": ["runtime.configure"], "find_lag": ["runtime.configure"],
  "cpu_cores": ["runtime.configure"], "priority": ["runtime.configure"], "player_ping": ["mods.manage"],
  "restart_on_crash": ["server.power"], "strategy": ["updates.apply"], "mod_channel": ["updates.apply"], "auto_upgrade": ["updates.apply"],
  "check_interval": ["settings.safe"], "warn_minutes": ["settings.safe"], "wait_for_empty": ["settings.safe"],
  "rehearse": ["settings.safe"], "verify_boot": ["settings.safe"], "backups_keep": ["backups.delete"],
  "schedule_restart": ["settings.safe", "server.power"], "restart_when_empty": ["settings.safe", "server.power"],
  "schedule_backup": ["settings.safe", "backups.make"], "hours_backup_first": ["settings.safe", "backups.make"],
  "hours_on": ["settings.safe", "server.power"], "hours": ["settings.safe", "server.power"],
  "hours_wait_for_players": ["settings.safe", "server.power"], "hours_wait_minutes": ["settings.safe", "server.power"]
};
const PROPERTY_NEEDS = {
  "online-mode": ["owner"], "enforce-secure-profile": ["owner"], "level-name": ["settings.safe", "backups.restore"],
  "op-permission-level": ["settings.safe", "players.op"], "enable-command-block": ["settings.safe", "players.op"]
};
const PROBLEM_NEEDS = {
  "dismiss": "server.power", "end-left": "server.power", "end-left-now": "server.power",
  "memory-up": "runtime.configure", "java-auto": "runtime.configure", "add-mod": "mods.manage", "remove-mod": "mods.manage",
  "disable-jar": "mods.manage", "players-only": "mods.manage", "jar-to-players": "mods.manage", "ping-off": "mods.manage"
};
const maySet = (key) => (SETTING_NEEDS[key] || ["owner"]).every((c) => can(c));
const maySetProperty = (key) => (PROPERTY_NEEDS[key] || ["settings.safe"]).every((c) => can(c));
const mayFix = (kind) => kind === "backups" ? canView("backups") : can(PROBLEM_NEEDS[kind] || "owner");  // (that one is only a link)
// A control that someone sees but may not use is greyed out, and says why (as Apply update does).
const NOT_YOURS = "Changing this is the owner's (or someone they gave it to)";
function notYours(...controls) {
  for (const el of controls.flat()) {
    if (!el) continue;
    el.disabled = true;
    el.title = t(NOT_YOURS);
    (el.closest("label") || el).classList.add("not-yours");
  }
}
const ownersPick = () => isOwner() ? {} : { disabled: true, title: t("Only the owner can pick a world or upload files here") };  // (on a server's setup page)
const ownersInSetup = () => isOwner() ? {} : { disabled: true, title: t("Only the owner can do this while a server is set up") };
const greyNote = () => h("p", { class: "muted small" }, "What's greyed out here is the owner's to change (or someone they gave it to).");
const USERNAME_KEY = "craft-conductor-sign-in-with-username";
let lastJobSeen = null;
let jobsSeen = new Map();     // server id -> when the last of its jobs this page knows of ended (tellFailedJobs)
let jobsAsked = new Set();    // servers started or stopped from their card here, until what came of it is known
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
  server = null; status = null; lastJobSeen = null; jobsSeen = new Map(); jobsAsked = new Set();  // (signed out: no server is being looked at, its calls aren't the sign-in page's)
  hideGuide();
  bellSignedOut();
  styleSignedOut();
  closeHelpDrawer({ refocus: false });
  $("#app").classList.add("hidden");
  $("#login").classList.remove("hidden");
  const asked = getAgain("/api/auth").then((r) => r.data, () => null);  // (null: offline)
  const soon = await Promise.race([asked, new Promise((then) => setTimeout(then, 15000))]);
  drawLogin(soon);
  if (soon === undefined && await asked) drawLogin(await asked, true);  // (later than that: what it adds)
}
// The sign-in page, with what Craft Conductor said about it (/api/auth), or nothing.
// (`again`: it's there already, and someone may be in the middle of it: the cursor stays where it is)
function drawLogin(a, again = false) {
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
    } catch (err) { $("#login-error").textContent = t(err.message); }
  } }, "Reset it to PASSWORD");
  fill($("#login-hint"), ...(  // (fill(): its text translated, #539)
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
  const showNamed = (on, look = true) => {
    named = on;
    try { if (on) localStorage.setItem(USERNAME_KEY, "1"); else localStorage.removeItem(USERNAME_KEY); } catch (_) {}
    $("#login-user-row").classList.toggle("hidden", !on);
    $("#login-label").textContent = t(on ? "Password" : pin ? "PIN" : "Password");
    toggleName.textContent = t(on ? "I'm the owner (no username)" : "Invited? Sign in with your username");
    if (look) (on ? $("#login-username") : input).focus();
  };
  const toggleName = h("button", { type: "button", class: "link-btn" });
  toggleName.addEventListener("click", () => showNamed(!named));
  const onToggle = again && box.contains(document.activeElement);
  fill(box, a && a.passkeys && passkeysWork() ? h("button", { type: "button", class: "btn", onclick: signInWithPasskey }, "Sign in with fingerprint or face") : null,
    toggleName,
    a && !a.local ? h("button", { type: "button", class: "btn ghost", onclick: () => showPairing("") }, "Pair with a code") : null);
  showNamed(named, !again && !(document.activeElement === input && input.value));  // (not away from a password that's being typed)
  if (onToggle) toggleName.focus();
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
    $("#login-error").textContent = err.name === "NotAllowedError" ? t("Cancelled, or this device has no passkey for Craft Conductor.") : t(err.message);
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
        h("span", { class: "grow", translate: "no" }, k.name, h("span", { class: "muted small" }, ` · ${k.rp_id} · ${k.last_used ? t("last used {time}").replace("{time}", () => fmtTime(k.last_used)) : t("added {time}").replace("{time}", () => fmtTime(k.created))}`)),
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
  } catch (err) { $("#login-error").textContent = t(err.message); }
});

$("#logout").addEventListener("click", async () => {
  await pushForget();
  await api("/api/logout", { method: "POST" }).catch(() => {});
  bellSignedOut(true); showLogin();
});
// There's no command window to close, so Craft Conductor is quit from here.
$("#quit").addEventListener("click", async () => {
  const running = ((hubInfo && hubInfo.servers) || []).filter((s) => s.state === "running" || s.state === "starting");
  const left = leftStays();  // (from before: it's not stopped by this either, #609)
  if (!(await ask((running.length ? tf("Quit Craft Conductor? {x} will be stopped (players get disconnected).", { x: running.map((s) => s.name).join(", ") })
    : t("Quit Craft Conductor? Open it again from its icon when you want it back."))
    + (left ? "\n\n" + left : ""),
  { id: left ? "quit-left" : running.length ? "quit-running" : "quit", ok: "Quit" }))) return;
  try { await api("/api/hub/quit", { method: "POST", body: {} }); } catch (e) { if (!(e instanceof Unauthorized)) { toast(e.message, true); return; } }
  clearTimers();
  document.body.replaceChildren(h("div", { class: "login" }, h("div", { class: "login-card" },
    h("div", { class: "brand big" }, h("span", { class: "logo" }), "craft-conductor"),
    h("p", {}, t(running.length ? "Craft Conductor is shutting down and stopping your servers." : "Craft Conductor is shutting down.")),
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
    const extra = pin ? { inputmode: "numeric", maxlength: 8, autocomplete: "off" } : { autocomplete: "new-password" };
    const secret = h("input", { type: "password", ...extra });
    const again = h("input", { type: "password", ...extra });
    const save = async (e) => {
      e.preventDefault();
      if (secret.value !== again.value) return render(t(pin ? "The two PINs don't match." : "The two passwords don't match."));
      try {
        await api("/api/auth/change", { method: "POST", body: { mode, secret: secret.value } });
        close();
        toast(t(pin ? "Your new PIN is saved" : "Your new password is saved"));
        pushSync(true);  // (this device is still signed in: its notifications go on)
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
        h("div", { class: "grid" }, h("label", {}, t(pin ? "New PIN" : "New password"), pwField(secret)), h("label", {}, `Type it again`, pwField(again))),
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
