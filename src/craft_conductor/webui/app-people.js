"use strict";
// The control panel: people, Discord, try before you buy, the code editor, picking a world. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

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
    } catch (e) { error.textContent = t(e.message); go.disabled = false; }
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
    catalog.presets.map((p) => h("option", { value: p.id }, t(p.name))), h("option", { value: "custom" }, "Custom"));
  const summary = h("p", { class: "muted small grant-summary", role: "status" });
  const warnings = h("div", {});
  const boxes = new Map();
  const groups = catalog.groups.map((g) => h("fieldset", { class: "cap-group" }, h("legend", {}, t(g.name)),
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
    h("div", { class: "row" }, h("label", { class: "check-row grow" }, include, h("strong", { translate: "no" }, srv.name)), role),
    summary, warnings, custom);
  draw();
  return { el, value: () => (st.on ? [...st.caps].sort() : null) };
}

// The invite form (person: null) or the edit form.
function editPerson(r, person, done) {
  if ($("#person")) return;
  const catalog = r.catalog;
  const name = h("input", { value: person ? person.name : "", maxlength: 40, "aria-label": "Their name" });
  // (theirs that aren't on the list now, their folder being away: by their id, so that they can be taken away here, #713)
  const away = person ? Object.keys(person.grants).filter((id) => !r.servers.some((s) => s.id === id)).map((id) => ({ id, name: id })) : [];
  const rows = [...r.servers, ...away].map((s) => ({ s, row: grantRow(catalog, s, new Set(person ? person.grants[s.id] || [] : r.servers.length === 1 ? catalog.presets.find((p) => p.id === catalog.default).caps : []), () => {}) }));
  const addr = r.addresses.length ? h("select", { "aria-label": "The address in the link" },
    r.addresses.map((a) => h("option", { value: a.host, "data-kind": a.kind }, a.label || a.host))) : null;
  const close = () => $("#person").remove();
  const save = h("button", { class: "btn primary", onclick: async () => {
    const grants = {};
    for (const { s, row } of rows) { const v = row.value(); if (v || away.includes(s)) grants[s.id] = v || []; }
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
          h("strong", { translate: "no" }, p.name), " ", p.username ? h("span", { class: "muted small" }, `(${p.username})`)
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
      if (!strongPassword(p1.value)) { toast(tf("The password needs {a}.", { a: a.rules }), true); return; }
      if (p1.value !== p2.value) { toast("The two passwords don't match", true); return; }
      const ok = await act(() => api("/api/account/password", { method: "POST", body: { current: cur.value, new: p1.value } }), "Password changed; your other sign-ins were signed out");
      if (ok) { cur.value = p1.value = p2.value = ""; pushSync(true); }  // (this device is still signed in: its notifications go on)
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
      h("p", {}, h("strong", { translate: "no" }, a.name), " ", h("span", { class: "muted" }, `(${a.username})`)),
      h("p", { class: "muted small" }, "The owner of this Craft Conductor invited you and chose what you may do on each server. Ask them if you need more, or if you forget your password (they can send you a new sign-in link)."),
      h("h4", {}, "Change your password"),
      h("div", { class: "grid" }, h("label", {}, "Current password", pwField(cur)), h("label", {}, "New password", pwField(p1)), h("label", {}, "Repeat it", pwField(p2))),
      passwordChecklist(p1), h("div", { class: "row" }, change),
      h("h4", {}, "Fingerprint or face sign-in"),
      a.passkeys.length ? h("ul", { class: "list" }, a.passkeys.map((k) => h("li", {},
        h("span", { class: "grow", translate: "no" }, k.name, h("span", { class: "muted small" }, ` · ${k.rp_id}`)),
        h("button", { class: "btn small ghost", onclick: async () => {
          const res = await act(() => api("/api/account/passkeys/remove", { method: "POST", body: { id: k.id } }), "Removed");
          if (res) render({ ...a, passkeys: res.passkeys });
        } }, "Remove")))) : null,
      passkeysWork() ? h("button", { class: "btn", onclick: addKey }, "Add fingerprint or face sign-in on this device")
        : h("p", { class: "muted small" }, "This page isn't on a secure address, so this browser can't use fingerprint or face sign-in here."),
      a.devices.length ? [h("h4", {}, "Your paired phones"), h("ul", { class: "list" }, a.devices.map((d) => h("li", { translate: "no" }, d.name,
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
    const empty = h("p", { class: "error", role: "alert" });
    const save = h("button", { class: "btn primary", onclick: async () => {
      empty.textContent = input.value.trim() ? "" : t("Paste the bot token first.");  // (sent empty, it removes the saved bot: #762)
      if (empty.textContent) { input.focus(); return; }
      save.disabled = true;
      try {
        const r = await api("/api/hub/discord", { method: "POST", body: { token: input.value } });
        toast(tf("Connected as {a}", { a: r.bot.name }));
        load();
      } catch (e) { if (!(e instanceof Unauthorized)) toast(e.message, true); save.disabled = false; }
    } }, "Connect");
    fill(body,
      h("p", {}, "Craft Conductor posts through a Discord bot that belongs to you. Setting one up takes a couple of minutes, once:"),
      h("ol", { class: "steps" },
        h("li", {}, "Open the ", ext(info.portal, "Discord Developer Portal ↗"), " and press ", h("strong", {}, "New Application"), ". Name it (e.g. “Minecraft server”)."),
        h("li", {}, "Open the ", h("strong", {}, "Bot"), " tab, press ", h("strong", {}, "Reset Token"), ", then ", h("strong", {}, "Copy"), "."),
        h("li", {}, "Paste the token here. Craft Conductor checks it with Discord and keeps it in Craft Conductor settings; it never leaves this computer otherwise.")),
      h("div", { class: "row" }, input, save), empty,
      h("p", { class: "muted small" }, "The bot only needs to see channels and send messages. Craft Conductor never reads messages, and its posts can't ping @everyone."));
    input.focus();
  };

  const pick = async (info) => {
    let guilds;
    try { guilds = (await api("/api/hub/discord/guilds")).guilds; }
    catch (e) { fill(body, h("div", { class: "notice bad" }, e.message), h("button", { class: "btn mt-s", onclick: () => askToken(info) }, "Use another bot token")); return; }
    const addBot = h("p", { class: "small" }, ext(info.invite_url, tf("Add {bot} to a Discord server ↗", { bot: info.bot.name })),
      " (you need “Manage Server” there), then ", h("button", { class: "link-btn", onclick: load }, "refresh the list"), ".");
    if (!guilds.length) {
      fill(body, h("div", { class: "notice" }, h("strong", {}, tf("{name} isn't in any Discord server yet. ", { name: info.bot.name })), "Add it to the one you want to post in:"), addBot);
      return;
    }
    const guildSel = h("select", { "aria-label": "Discord server" }, guilds.map((g) => h("option", { value: g.id, translate: "no" }, g.name)));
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
    const name = (hubInfo && hubInfo.servers && (hubInfo.servers.find((x) => x.id === server) || {}).name) || t("our Minecraft server");  // (a value tf() puts in as it is: translated here)
    const message = h("textarea", { rows: 3, maxlength: 1800, "aria-label": "Message" },
      tf("{name} is up! Open the link, run the download, and it sets up Minecraft with everything you need to join.", { name }));
    const useInternet = h("input", { type: "checkbox", checked: !!links.internet, disabled: !links.internet });
    const useLocal = h("input", { type: "checkbox", checked: !links.internet && !!links.local, disabled: !links.local });
    const bedrockEnabled = "bedrock_local" in links;
    if (bedrockEnabled) message.value = tf("{name} is up! Open the link for your Minecraft edition to join.", { name });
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
        toast(tf("Posted to #{channel}", { channel: chanSel.selectedOptions[0].textContent.split("#").pop().replace(/ \(.*$/, "") }));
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
      h("div", { class: "row mt" }, post, h("span", { class: "muted small grow" }, tf("Posting as {name}.", { name: info.bot.name }))),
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
  const boots = opts.trial && isOwner();  // (a test boot is the owner's; the quick check is for whoever sees the mods)
  const clock = (sec) => `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
  // What it's doing right now: in the dialog, and in a toast that stays while the dialog is hidden.
  const stepText = h("span", { class: "grow" }, "Starting…");
  const bar = h("div", { class: "bar" }, h("span", { class: "bar-fill" }));
  const toastText = h("span", { class: "small" }, "Starting…");
  const toastBar = h("div", { class: "bar" }, h("span", { class: "bar-fill" }));
  const setStep = (text, fraction = null) => {
    stepText.textContent = toastText.textContent = t(text);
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
    ...r.conflicts.map((c) => h("li", {}, h("strong", { translate: "no" }, c.mods.join(" + ")), h("div", { class: "small muted" }, c.reason))),
    ...r.problems.map((p) => h("li", {}, h("strong", { translate: "no" }, p.mod), h("div", { class: "small muted" }, p.reason)))];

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
      const job = await api(`/api/hub/trial?id=${running}&since=${seen}`).catch(() => null);  // (not t: that's the translator)
      if (!job) return;
      seen = job.next;
      log.textContent += job.log.map((x) => t(x) + "\n").join("");
      log.scrollTop = log.scrollHeight;
      box.querySelector(".tester-time").textContent = clock(job.elapsed);
      const last = job.log.filter((x) => x.startsWith("Test ")).pop();
      if (last) setStep(t(last) + (bisect ? " " + tf(job.tests === 1 ? "({n} test so far)" : "({n} tests so far)", { n: job.tests }) : ""));
      if (job.state === "running") return;
      clearInterval(poll);
      running = null;
      idle();
      report(job, log.textContent);
      const res = job.result || {};
      finished(job.state === "cancelled" ? "The test was stopped." : res.ok ? "✓ The server started with these mods."
        : res.bisected ? tf("{n} mod(s) don't work.", { n: (res.outliers || []).length }) : "✗ The server didn't start.");
    }), 1500);
  };

  const report = (trial, logText) => {  // (not t: that's the translator)
    const res = trial.result || {};
    const details = h("details", { class: "mt-s" }, h("summary", {}, "What was tested"), h("pre", { class: "log" }, logText));
    if (trial.state === "cancelled") { fill(body, h("div", { class: "notice" }, "The test was stopped."), details); return; }
    if (res.ok) {
      fill(body, h("div", { class: "notice ok" }, h("strong", {}, "✓ It works. "),
        !res.minecraft ? t(res.working.length ? "The server started with all these mods." : "The server started with these settings.")
          : res.working.length ? tf("The server started with all these mods on Minecraft {minecraft}.", { minecraft: res.minecraft })
            : tf("The server started with these settings on Minecraft {minecraft}.", { minecraft: res.minecraft })), details);
      return;
    }
    const diag = res.diagnosis && res.diagnosis.summary;
    if (!res.bisected) {
      fill(body,
        h("div", { class: "notice bad pre-line" }, h("strong", {}, "✗ The server didn't start. "), diag || res.reason),
        h("p", {}, "Craft Conductor can find which mods are the problem: it starts test servers with the mods added back a group at a time, splitting any group that fails, until it knows which mods work together."),
        dismissible("test-takes-a-while", h("div", { class: "notice warn" }, "This can take a while: each test starts a server (usually 1 to 3 minutes each), and a long mod list can need a dozen tests or more.")),
        h("div", { class: "row mt-s" },
          h("button", { class: "btn primary", onclick: () => runTrial(true) }, "Find the culprits"),
          h("button", { class: "btn ghost", onclick: close }, "Not now")),
        details);
      return;
    }
    fill(body,
      res.outliers.length ? h("div", { class: "notice warn" }, h("strong", {}, tf("{working} of {total} mods work together. ", { working: res.working.length, total: res.working.length + res.outliers.length })),
        "These don't:") : h("div", { class: "notice bad pre-line" }, res.reason),
      res.outliers.length ? h("ul", { class: "list" }, res.outliers.map((o) => h("li", {},
        h("div", { class: "grow" }, h("strong", { translate: "no" }, o.id), h("div", { class: "small muted pre-line" }, o.reason))))) : null,
      res.working.length ? h("div", { class: "mt-s" }, h("strong", {}, "Working together: "), res.working.join(", ")) : null,
      quickResult && (quickResult.conflicts.length || quickResult.problems.length) ? h("div", { class: "mt-s" },
        h("strong", {}, "Known problems (from the mods' own information):"), h("ul", { class: "list" }, issues(quickResult))) : null,
      opts.keepWorking && res.outliers.length ? h("div", { class: "row mt" },
        h("button", { class: "btn primary", onclick: async () => { await opts.keepWorking(res); clearInterval(poll); $("#tester").remove(); } },
          (res.outliers.length === 1 ? t("Remove the mod that doesn't work") : tf("Remove the {n} mods that don't work", { n: res.outliers.length }))),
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
      if (j.total) setStep(tf("Checked {name} ({done} of {total})", { name: j.current, done: j.done, total: j.total }), j.done / j.total);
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
          r.minecraft ? tf("{n} mod(s) have builds for Minecraft {version}, and none say they conflict with another.", { n: r.mods.length, version: r.minecraft })
          : tf("{n} mod(s) have builds for this Minecraft, and none say they conflict with another.", { n: r.mods.length })),
      boots ? [
        h("p", { class: "mt" }, "To be sure, Craft Conductor can start a throwaway server with these mods and see if Minecraft loads. It takes a few minutes; your servers aren't touched."),
        h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => runTrial(false) }, "Start a test boot"))]
        : opts.trial ? null : h("p", { class: "muted small mt" }, "These mods run on players' computers, and a game can't be started here to try them, so this checks versions and known conflicts. " +
          "The server's own mods can be test-booted on its Mods page."));
    const summary = found.length ? tf("Found {n} problem(s).", { n: found.length }) : t("✓ No known problems.");
    if (boots) setStep(summary + " " + t("Next: a test boot, which takes a few minutes."), 1);  // the toast stays till you're done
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

// JSON as the server takes it for a config file (configs.check_json): comments and a comma after the last item are fine (#775).
function parseConfigJson(text) {
  try { return JSON.parse(text); } catch (e) { /* (looked at again without them) */ }
  const blank = (part) => part.replace(/[^\n]/g, " ");
  return JSON.parse(text
    .replace(/"(?:[^"\\]+|\\[^])*"?|\/\/[^\n]*|\/\*[^]*?(\*\/|$)/g, (part, end) => part[0] === '"' || end === "" ? part : blank(part))
    .replace(/"(?:[^"\\]+|\\[^])*"?|([[{,:]\s*)?,(?=\s*[}\]])/g, (part, before) => part[0] === '"' || before ? part : blank(part)));
}

// The config files of one mod (or all of them), in a big dialog: a file list and the editor.
function openConfigEditor(title, files, first) {
  if ($("#config-editor")) return;
  let current = null;   // { path, text, modified, format }
  let editor = null;
  let dirty = false;
  const writes = can("files.write");  // (else: to read only)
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
    try { parseConfigJson(editor.value); return ""; } catch (e) { return tf("JSON problem: {error}", { error: e.message }); }
  };
  const showPos = () => {
    if (!editor) return;
    const upto = editor.input.value.slice(0, editor.input.selectionStart).split("\n");
    const problem = checkJson();
    status.className = "small grow " + (problem ? "bad-text" : "muted");
    status.textContent = problem || tf("Line {line}, column {column}", { line: upto.length, column: upto[upto.length - 1].length + 1 }) + ` · ${current.format.toUpperCase()}` +
      (dirty ? " · " + t("unsaved changes") : "");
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
    editor.input.readOnly = !writes;
    editor.input.addEventListener("keyup", showPos);
    editor.input.addEventListener("click", showPos);
    fill(pane, editor.el);
    setDirty(false);
    showPos();
    editor.input.focus();
  };
  const save = async () => {
    if (!current || !dirty) return;
    try {  // (a .json with a mistake in it is refused, and the answer says where)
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
    h("div", { class: "row mt-s" }, status, writes ? [revertBtn, saveBtn] : null));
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
        (done) => { note.textContent = tf("Uploading {name}: {pct}%", { name: f.name, pct: Math.round(done * 100) }); });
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
      h("div", { class: "grow" }, h("strong", { translate: "no" }, w.name), w.hardcore ? h("span", { class: "tag bad" }, "hardcore") : null,
        h("div", { class: "small muted" }, [w.launcher, w.version ? `Minecraft ${w.version}` : null, tf("played {time}", { time: fmtTime(w.played) })].filter(Boolean).join(" · "))),
      h("button", { class: "btn small primary", type: "button", onclick: () => choose({ world: "save:" + w.id, name: w.name, version: w.version, mods: w.mods || [] }) }, "Use"))))
      : h("p", { class: "empty" }, "No singleplayer worlds found. Upload one as a .zip instead."));
  }).catch((e) => fill(list, h("p", { class: "empty" }, e.message)));
}
