"use strict";
// The control panel: the Players page. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

views.players = () => {
  const body = h("div");
  const searchIn = h("input", { type: "search", placeholder: "Search players…", autocomplete: "off", "aria-label": t("Search players"), class: "grow" });
  const searchStatus = h("span", { class: "muted small" });
  const name = h("input", { placeholder: "Player name", autocomplete: "off", maxlength: 16, "aria-label": "Player name" });
  const reason = h("input", { placeholder: "Reason (optional, shown when kicked/banned)", maxlength: 200, "aria-label": "Reason (optional, shown when kicked/banned)" });
  let data = null;
  let expanded = null;  // `${where}:${name.toLowerCase()}` of the open player row

  const CONFIRM = {
    kick: (n) => tf("Kick {name}?", { name: n }), ban: (n) => tf("Ban {name}? They won't be able to join until pardoned.", { name: n }),
    "ban-ip": (n) => tf("Ban the IP address of {name}? Everyone on that connection will be blocked.", { name: n }),
    op: (n) => tf("Make {name} an operator? Operators can run any command, including /stop and /op.", { name: n }),
  };
  const run = async (action, target, why) => {
    if (CONFIRM[action] && !(await ask(CONFIRM[action](target), { id: action === "kick" ? "kick" : null, ok: action === "op" ? "Make operator" : action === "kick" ? "Kick" : "Ban", danger: action !== "op" }))) return;
    const r = await act(() => whitelistOffAsked((extra) => api("/api/players/action", { method: "POST", body: { action, name: target, reason: why || reason.value, ...extra } })));
    if (r) { toast(r.message); setTimeout(load, 800); }
  };
  // (data-fkey: where the focus goes when the list is rebuilt; Op and De-op, Ban and Pardon, are one place)
  const SLOT = { kick: "kick", op: "op", deop: "op", "whitelist-add": "wl", "whitelist-remove": "wl", ban: "ban", pardon: "ban", "ban-ip": "banip", "pardon-ip": "banip" };
  // (nothing can be changed while its Minecraft from before still runs, `left`: the notice says so, #609)
  const btn = (label, action, target, cls = "", where = "") => h("button", { class: `btn small ${cls}`, disabled: data.left, "data-act": "player", "data-action": action,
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
        !can("players.op") ? null : ops.has(k) ? btn("De-op", "deop", n, "", where) : btn("Op", "op", n, "", where),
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
    searchStatus.textContent = term ? tf("{n} matching", { n: totalMatches }) : "";

    refill(body, JSON.stringify([r, term, expanded]),   // (rebuilt when the lists, filter, or expanded row changed: see refill)
      r.left ? h("div", { class: "notice warn" }, "Its Minecraft is still running from before. Players may still be on it, but they can't be seen here, and nothing here can be changed until it has stopped.")
        : r.running ? null : h("div", { class: "notice" }, "The server is stopped. Changes are written to its player files and apply when it starts. Kicking needs the server running."),
      !r.online_mode ? dismissible("offline-mode", h("div", { class: "notice warn" }, "online-mode is off: anyone can join with any name, so bans and the whitelist only match names, not accounts.")) : null,
      h("div", { class: "grid mt" },
        r.left ? card(tf("Online now ({count})", { count: "—" }), h("p", { class: "empty" }, "Players may still be on it, but they can't be seen here."))
          : card(tf("Online now ({count})", { count: countLabel(online.length, r.online.length) }), playerList(online, r.running ? "Nobody online" : "Server is stopped", "online")),
        card(tf("Operators ({count})", { count: countLabel(opList.length, r.ops.length) }), opList.length ? h("ul", { class: "list" }, opList.map((o) => h("li", {},
          h("div", { class: "grow" }, h("strong", { translate: "no" }, o.name), h("span", { class: "tag" }, tf("level {level}", { level: o.level }))), can("players.op") ? btn("De-op", "deop", o.name, "", "ops") : null)))
          : h("p", { class: "empty" }, term ? "No matching players" : "No operators"))),
      h("div", { class: "grid mt" },
        card("Whitelist",
          h("div", { class: "row mb" },
            h("span", { class: "grow" }, "Whitelist is ", h("strong", {}, r.whitelist_enabled ? "on" : "off"),
              h("span", { class: "muted small" }, r.whitelist_enabled ? ": only listed players can join" : ": anyone can join")),
            h("button", { class: "btn small", disabled: r.left, "data-act": "whitelist", "data-fkey": "wl-toggle" }, r.whitelist_enabled ? "Turn off" : "Turn on")),
          wlList.length ? h("ul", { class: "list" }, wlList.map((w) => h("li", {}, h("div", { class: "grow", translate: "no" }, w.name), btn("Remove", "whitelist-remove", w.name, "", "wl"))))
            : h("p", { class: "empty" }, term ? "No matching players" : "Nobody whitelisted"),
          r.bedrock_prefix ? h("p", { class: "muted small mt-s" }, tf("Bedrock players: type {bedrock_prefix} and their Xbox gamertag (not a Java name) in Add or manage a player, then press Whitelist.", { bedrock_prefix: r.bedrock_prefix })) : null),
        card("Banned",
          banList.length || ipBanList.length ? h("ul", { class: "list" },
            banList.map((b) => h("li", {}, h("div", { class: "grow" }, h("strong", { translate: "no" }, b.name),
              h("div", { class: "muted small" }, [t(b.reason), b.created && tf("since {created}", { created: b.created })].filter(Boolean).join(" · "))), btn("Pardon", "pardon", b.name, "", "bans"))),
            ipBanList.map((b) => h("li", {}, h("div", { class: "grow" }, h("code", {}, b.ip),
              h("div", { class: "muted small" }, [t(b.reason), b.created && tf("since {created}", { created: b.created })].filter(Boolean).join(" · "))), btn("Pardon", "pardon-ip", b.ip, "", "bans"))))
            : h("p", { class: "empty" }, term ? "No matching players" : "Nobody banned"))),
      h("div", { class: "mt" }, card("Players who have joined before", playerList(known, "Nobody else has joined yet", "known"))),
    );
  };
  searchIn.addEventListener("input", renderLists);

  const load = async () => {
    const r = await api("/api/players").catch(() => null);
    if (!r) return;
    data = r;
    for (const card of [manage, requests.el, activity.el])  // (in the last two: what's refused then; Ignore and the period work)
      for (const b of card.querySelectorAll(card === manage ? "button" : "[data-refused-left]")) b.disabled = r.left;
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
            .filter(([, action]) => can("players.op") || !["op", "deop"].includes(action))
            .map(([label, action]) => h("button", { class: "btn", onclick: () => byName(action) }, label)),
          h("button", { class: "btn danger", onclick: () => byName("ban") }, "Ban"),
          h("button", { class: "btn danger", title: "Enter an IP address, or the name of an online player",
                        onclick: () => byName("ban-ip") }, "Ban IP")));
  const left = () => !!data && data.left;
  const requests = joinRequestsCard(() => load(), left);
  const activity = activityCard(left);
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
function activityCard(left) {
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
          : h("button", { class: "btn small", disabled: left(), "data-refused-left": "", onclick: () => act(() => api("/api/settings", { method: "POST", body: { schedule_restart: q.cron } }),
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
          h("td", { translate: "no" }, p.name, p.online ? h("span", { class: "tag ok" }, "online") : null),
          h("td", {}, fmtDuration(p.seconds)), h("td", {}, String(p.visits)), h("td", {}, p.online ? t("now") : ago(p.last_seen)))))));
  };
  load();
  return { el, load };
}

// Friends asking to be let in (their Craft Conductor sends their Minecraft name with the invite).
function joinRequestsCard(after, left) {
  const answer = (name, allow) => act(() => api("/api/join-requests/answer", { method: "POST", body: { name, allow } }),
    allow ? tf("{name} can join now", { name }) : tf("Ignored {name}", { name })).then(() => { load(); after(); });
  const el = delegate(h("div"), { allow: (b) => answer(b.dataset.name, true), ignore: (b) => answer(b.dataset.name, false) });
  const load = async () => {
    const r = await api("/api/join-requests").catch(() => null);
    if (!r) return;
    if (!r.requests.length) { refill(el, "none"); return; }
    refill(el, JSON.stringify([r.whitelist_on, r.requests.map((x) => [x.name, ago(x.time)])]), h("div", { class: "card mb" }, h("h3", {}, "Asking to join"),
      h("p", { class: "muted small" }, r.whitelist_on ? "These friends used your invite and asked to be let in. Allow adds them to the whitelist."
        : "These friends asked to be let in. The whitelist is off, so anyone can join anyway; Allow adds them for when it's on."),
      h("ul", { class: "list" }, r.requests.map((x) => h("li", {},
        h("strong", { class: "grow", translate: "no" }, x.name, h("span", { class: "muted small" }, ` · ${ago(x.time)}`)),
        h("button", { class: "btn small primary", disabled: left(), "data-refused-left": "", "data-act": "allow", "data-name": x.name, "data-fkey": `req:${x.name}:allow` }, "Allow"),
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
        h("ul", { class: "list small" }, r.left_out.map((x) => h("li", {}, h("strong", { translate: "no" }, x.name), h("span", { class: "muted" }, " — ", t(x.why)))))] : null);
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
