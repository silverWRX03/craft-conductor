"use strict";
// The control panel: the phone app, the control panel from outside your home, safety rules, Craft Conductor's settings. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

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
// browser kept from an earlier install (another key) is made again (#309), and so is one whose push service
// closed its address for good (Craft Conductor remembers those), once (#581). ``auto``: nobody pressed the button, so
// a device that was turned off or removed stays off (#605).
async function pushSubscribe(reg, auto = false) {
  const key = b64uBytes((await api("/api/hub/phone")).public_key);
  const make = () => reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
  const handIn = () => {
    const j = sub.toJSON(), was = (pushWas() || {}).endpoint;
    return api("/api/hub/phone/subscribe", { method: "POST", body: { endpoint: j.endpoint, keys: j.keys, name: deviceName(), auto, was } });
  };
  let sub = await reg.pushManager.getSubscription();
  const had = sub && sub.options && sub.options.applicationServerKey ? new Uint8Array(sub.options.applicationServerKey) : null;
  if (sub && had && (had.length !== key.length || had.some((b, i) => b !== key[i]))) { await sub.unsubscribe(); sub = null; }
  if (!sub) {
    sub = await make().catch(async (e) => {
      const old = await reg.pushManager.getSubscription();  // (another key the browser didn't name: start again)
      if (!old) throw e;
      await old.unsubscribe();
      return make();
    });
  }
  let r = await handIn();
  if (r.device && r.device.gone) {
    pushWas({ endpoint: sub.endpoint, on: true });
    await sub.unsubscribe();
    sub = await make();
    r = await handIn();
    if (r.device && r.device.gone) throw new Error(t("This browser keeps using a push address that has stopped working. Remove the app from this device, install it again, then turn notifications on."));
  }
  pushWas(null);
  return r;
}
// The address this device had, when it was dropped: handed in with its next one, so what was chosen here comes along
// (#606). ``on``: its push service had closed it, so the page goes on trying to make a new one.
const PUSH_WAS_KEY = "craft-conductor-push-was";
let pushWasHere = null;  // (for as long as the page is open, when the browser keeps nothing)
function pushWas(now) {
  if (now === undefined) {
    try { return JSON.parse(localStorage.getItem(PUSH_WAS_KEY)) || pushWasHere; } catch (_) { return pushWasHere; }
  }
  pushWasHere = now;
  try { if (now) localStorage.setItem(PUSH_WAS_KEY, JSON.stringify(now)); else localStorage.removeItem(PUSH_WAS_KEY); } catch (_) { /* private mode */ }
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
  if (!sub && !(pushWas() || {}).on) return false;
  const prefs = sub && await api("/api/hub/phone/prefs", { method: "POST", body: { endpoint: sub.endpoint } }).catch(() => null);
  if (prefs && prefs.yours) {
    pushWas(null);  // (taken over by this address: the answer that said so may have been lost)
    return true;
  }
  const r = await pushSubscribe(reg, true).catch(() => null);
  return !!r && !(r.device && r.device.off);
}
// Signing out: this device stops getting the signed-out person's notifications (the browser keeps its
// permission, so the next person to sign in gets them, #313).
async function pushForget() {
  if (!PUSH_OK()) return;
  const reg = await navigator.serviceWorker.getRegistration().catch(() => null);
  const sub = reg && await reg.pushManager.getSubscription().catch(() => null);
  if (sub) await api("/api/hub/phone/unsubscribe", { method: "POST", body: { endpoint: sub.endpoint, signing_out: true } }).catch(() => null);
}
function deviceName() {
  const ua = navigator.userAgent;
  return /iPhone/.test(ua) ? "iPhone" : IPAD ? "iPad" : /Android/.test(ua) ? (/Mobile/.test(ua) ? "Android phone" : "Android tablet")
    : /Windows/.test(ua) ? "Windows computer" : /Mac/.test(ua) ? "Mac" : /Linux/.test(ua) ? "Linux computer" : "A device";
}
// On a phone, a line at the top says how to get the app: why it's a browser tab on a plain address
// (phones only install web apps from a secure one), Install the app on a secure one, then
// notifications once it's installed. Paired phones can't open Craft Conductor settings, so this is
// how they get there. "Not now" hides it for two weeks.
const PHONE = IOS || /Android|Mobile/i.test(navigator.userAgent);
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
    IOS ? t("Press Share, then Add to Home Screen, and open it from there. It signs in separately: with your password, or Pair with a code.")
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
// `kept` belongs to that dialog: the option picked stays picked when it reloads.
function outsideChooser(strong, changed = null, kept = {}) {
  const box = h("div", { class: "outside" });
  let ts = null, cf = null, funnelAllowed = false, polls = 0, pollTimer = null, watchTimer = null;
  const out = h("div", { class: "mt-s" });
  const load = async () => {
    const [p, c] = await Promise.all([api("/api/hub/phone?tailscale=1").catch(() => null), api("/api/hub/cloudflare").catch(() => null)]);
    ts = p && p.tailscale;
    funnelAllowed = !!(p && p.funnel_allowed);
    cf = c;
    if (!kept.pick) kept.pick = cf && cf.running ? "cloudflare" : "tailscale";
    render();
    clearTimeout(pollTimer);
    // (while cloudflared downloads, or the tunnel opens: a few times, then it stops asking)
    if (cf && (cf.download.state === "downloading" || cf.starting) && polls++ < 150 && box.isConnected) pollTimer = setTimeout(load, 2000);
    clearTimeout(watchTimer);
    if (cf && cf.running && !cf.starting && box.isConnected) watchTimer = setTimeout(watch, 8000);
  };
  // (while it's open: it closes by itself at its end, #323, or before, and its address doesn't work any more then, #823)
  const watch = async () => {
    const now = await api("/api/hub/cloudflare").catch(() => null);
    if (!box.isConnected) return;
    if (now && !(now.running && cf && now.address === cf.address)) load();
    else watchTimer = setTimeout(watch, 8000);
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
    toast(funnel ? tf("The control panel is on the internet at {url}", { url: r.url }) : tf("Ready: your devices can open {url}", { url: r.url }));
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
      h("p", {}, "Either way they open ", h("code", { translate: "no" }, `https://${ts.name}`), ", sign in with their own username and password, and can do only what you gave them (People)."));
    if (ts.serving) return h("div", {},
      h("div", { class: `notice ${ts.funnel ? "warn" : "ok"} small` }, ts.funnel ? "On the internet for anyone (Funnel): " : "Ready. On your devices (with Tailscale on), open ",
        h("a", { href: `https://${ts.name}/`, target: "_blank", rel: "noopener noreferrer" }, h("strong", { translate: "no" }, `https://${ts.name}`))),
      h("div", { class: "row mt-s wrap" },
        ts.funnel ? h("button", { class: "btn small", onclick: () => tailscaleUse(false) }, "Back to only my devices")
          : funnelAllowed ? h("button", { class: "btn small danger", onclick: () => tailscaleUse(true) }, "Put it on the internet too (Funnel)") : null,
        h("button", { class: "btn small ghost", onclick: tailscaleStop }, "Stop using Tailscale for this")),
      people, out);
    return h("div", {},
      h("p", { class: "small" }, tf("Tailscale is on ({a}). Craft Conductor can give this computer a secure address there.", { a: ts.name })),
      h("div", { class: "row wrap" }, h("button", { class: "btn primary small", disabled: !strong, onclick: () => tailscaleUse(false) }, "Use Tailscale"),
        funnelAllowed ? h("button", { class: "btn small danger", disabled: !strong, onclick: () => tailscaleUse(true) }, "Use it with Funnel (on the internet)") : null),
      people, out);
  };
  const cfDownload = async () => {
    const r = await api("/api/hub/cloudflare/download", { method: "POST", body: {} }).catch((e) => { toast(e.message, true); return null; });
    if (r) { polls = 0; load(); }
  };
  const cfStart = async () => {
    if (!(await ask(tf("Open the control panel to the internet for {hours} hours?", { hours: cf.hours }) + "\n\n" + cf.downsides.map((d) => "• " + t(d)).join("\n"),
      { ok: "Open it", danger: true, safe: true }))) return;
    fill(out, h("p", { class: "small muted" }, "Opening… (Cloudflare can take half a minute)"));
    const r = await api("/api/hub/cloudflare/start", { method: "POST", body: {} }).catch((e) => { toast(e.message, true); return null; });
    fill(out);
    if (r && r.address) toast(tf("The control panel is on the internet at {url}", { url: r.address }));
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
        h("p", { class: "small muted" }, "It can take a few minutes until this address works: Cloudflare is slow with new ones at busy times."),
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
        closed ? h("div", { class: "notice small", role: "status" }, tf("Closed at {a} after {b} hours: the control panel is off the internet again.", { a: closed, b: cf.hours })) : null,
        h("button", { class: "btn primary small", disabled: !strong, onclick: cfStart }, tf("Open to the internet for {a} hours", { a: cf.hours })));
    }
    return h("div", {}, h("p", { class: "small" }, "Downsides:"), downsides, about, action, out);
  };
  const render = () => {
    // (the same kind of chooser as Friends outside your home: one button each, the one picked pressed)
    const choice = (id, title, tag) => h("button", { type: "button", class: "choice" + (kept.pick === id ? " selected" : ""),
      "aria-pressed": String(kept.pick === id), "data-outside": id, onclick: () => { kept.pick = id; fill(out); render(); } },
      h("strong", {}, title, tag ? [" ", h("span", { class: "tag" }, tag)] : null), h("span", { class: "small muted" }, OUTSIDE_TEXT[id]));
    fill(box,
      h("p", { class: "small" }, "Home Wi-Fi connects directly. Away from home, pick a free option (control panel only):"),
      h("div", { class: "choices", role: "group", "aria-label": "Reach the control panel from outside" },
        choice("tailscale", "Tailscale", "recommended"), choice("cloudflare", "Cloudflare quick tunnel, for a few hours")),
      !strong ? h("div", { class: "notice warn small" }, "First set a strong password (step 1): anyone using these signs in from another device.") : null,
      kept.pick === "tailscale" ? tailscalePart() : cloudflarePart(),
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
      pushWas({ endpoint: sub.endpoint });
      await sub.unsubscribe().catch(() => null);
    }
    toast("Notifications are off for this device");
    load();
  };
  const test = async () => {
    const send = async () => {
      const sub = await subscription();
      if (!sub) return null;
      mine = sub;
      return api("/api/hub/phone/test", { method: "POST", body: { endpoint: sub.endpoint } });
    };
    const isGone = (x) => !!x && !x.ok && [404, 410].includes((x.results[0] || {}).status);
    let r = null, off = false, unknown = null;  // (off: Craft Conductor doesn't have this device any more)
    try {
      r = await send().catch((e) => { if (e.status !== 404) throw e; unknown = e; });
      off = !!unknown || isGone(r);
      if (off) {  // its push service closed its address for good (just now, or a while ago): a new one, and once more (#581)
        const again = await pushSubscribe(await navigator.serviceWorker.getRegistration(), true);
        if (again.device && again.device.off) throw unknown || new Error(t("notifications aren't on for this device"));  // (removed)
        r = await send();
        off = isGone(r);
      }
    } catch (e) { toast(e.message, true); r = null; off = off || e.status === 404; }
    if (r) toast(r.ok ? "Sent: it should appear in a moment"
      : tf("It didn't go through: {error}", { error: (r.results[0] || {}).error || t("the push service said no") }), !r.ok);
    if (off) load();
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
    toast(tf("Done: your phone can open {url}", { url: r.url }));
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
        h("a", { href: `https://${ts.name}/`, target: "_blank", rel: "noopener noreferrer" }, h("strong", { translate: "no" }, `https://${ts.name}`)),
        ". Sign in with your password, or pair the phone under Remote access & phones and pick the \"Tailscale, secure\" address."),
      h("button", { class: "btn small ghost mt-s", onclick: stopTailscale }, "Stop using Tailscale for this"));
    return h("div", {},
      h("p", { class: "small" }, tf("Tailscale is on ({a}). Craft Conductor can use it to give this computer a secure address that only your own devices can reach.", { a: ts.name })),
      h("button", { class: "btn primary small", onclick: useTailscale }, "Use Tailscale for the phone app"), tsOut);
  };
  const render = () => {
    if (!info) { fill(body, h("p", { class: "muted small" }, "Couldn't load the phone app settings.")); return; }
    const here = !secure
      ? h("div", { class: "notice small" }, "This page isn't on a secure address, so this device can't install the app or get notifications here. Open Craft Conductor on your phone at a secure address (see below), and turn them on there.")
      : !pushOk
        ? h("div", { class: "notice small" }, IOS && !standalone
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
        h("ul", { class: "list" }, info.devices.map((d) => h("li", {}, h("span", { class: "grow", translate: "no" }, d.name, h("span", { class: "muted small" }, tf(" · since {time}", { time: fmtTime(d.created) }))),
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
    const address = h("input", { value: s.address, placeholder: s.lan_ip ? tf("automatic ({ip} on your network)", { ip: s.lan_ip }) : "automatic" });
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
      h("span", { class: "muted small" }, s.running ? tf("Sharing is on (port {port}).", { port: s.port }) : s.error || "Sharing is off: no server has a friend download switched on.")),
      h("h3", { class: "mt-l" }, "Friends outside your home"),
      h("p", { class: "muted small" }, "Remote play method per server."),
      (hb.servers || []).filter((sv) => !sv.setup_pending).map((sv) => h("details", { class: "mt-s reach-server" },
        h("summary", { translate: "no" }, sv.name), reachCard(sv.id, { compact: true }))),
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
      h("p", { class: "muted small" }, tf("Servers folder: {path}", { path: hb.home }))));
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
        h("span", { class: "grow" }, tf(u.prerelease ? "Craft Conductor {version} (beta) is available (you have {current}). " : "Craft Conductor {version} is available (you have {current}). ", { version: u.version, current: u.current }),
          u.url ? h("a", { href: u.url, target: "_blank", rel: "noopener noreferrer" }, "What's new ↗") : null,
          u.can_install ? null : h("span", { class: "muted" }, " ", t(u.reason))),
        u.can_install ? h("button", { class: "btn primary small", disabled: busy, onclick: () => startSelfUpdate(u) }, busy ? "Updating…" : "Update now") : null)
      : h("p", { class: "muted small" }, "No newer version is known. Check to look again."),
      u && u.failure && !busy ? h("p", { class: "small bad-text" }, tf("The last update attempt failed: {a}", { a: t(u.failure.message) })) : null);
  };
  const loadAbout = async () => {
    const [n, lic] = await Promise.all([api("/api/notice").catch(() => null), api("/api/licenses").catch(() => null)]);
    if (!n || !lic) return;
    const s = hubInfo || {};
    const row = (x) => h("tr", {}, h("td", {}, t(x.name)), h("td", {}, x.license), h("td", { class: "muted" }, x.use),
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
        h("ul", { class: "list" }, lic.services.map((x) => h("li", {}, h("span", { class: "grow" }, t(x.name)),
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
      r.set ? h("div", { class: "row" }, h("span", { class: "grow small ok-text" }, (r.bot ? tf("✓ Connected as {a}.", { a: r.bot.name }) : t("✓ Connected as your bot."))),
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
