"use strict";
// The control panel: the Friends page, mod management shared by pages. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

// ------------------------------------------------------------------ friends
// A download friends run to set up their Minecraft for this server (mods and all).
// Bedrock players (phones, tablets, Windows, consoles) join a Java server through Geyser, with
// Floodgate so they don't need a Java account. Both are mods (or plugins on Paper) from Modrinth.
function bedrockCard() {
  const box = h("div");
  const manages = can("mods.manage");
  const load = async () => {
    const r = can("mods.view") ? await api("/api/bedrock").catch(() => null) : null;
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
        if (can("updates.apply") && await ask(t("Geyser and Floodgate are added. Install them now?") + "\n\n" + tf("The server updates its mods for Minecraft {minecraft} and restarts (players get the countdown first). Otherwise they're installed with the next update.", { minecraft: r.minecraft }), { ok: "Install now" })) {
          await act(() => api("/api/updates/apply", { method: "POST", body: { target: r.minecraft } }), "Installing Geyser and Floodgate…");
        } else toast("Added: they're installed with the next update.");
      } catch (e) { if (!(e instanceof Unauthorized)) toast(e.message, true); }
      turnOn.disabled = false;
      load();
    } }, "Let Bedrock players join");
    const on = r.geyser && r.floodgate;
    if (!on && !manages) { fill(box); return; }  // (there'd be only a button they can't use)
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
  const label = (n) => n === 1 ? "1 day" : n === 3 ? "3 days (a weekend)" : tf("{n} days", { n });
  const sel = h("select", { "aria-label": "How long invite links work", onchange: async () => {
    const r = await act(() => api("/api/client", { method: "POST", body: { link_days: Number(sel.value) } }),
      tf("The links work for {a} from now", { a: label(Number(sel.value)) }));
    if (r) done(r); else sel.value = String(d.link_days);
  } }, (d.link_day_choices || [1, 3, 7]).map((n) => h("option", { value: String(n) }, label(n))));
  sel.value = String(d.link_days);
  const el = h("div", { class: "mt-s" },
    h("label", { class: "row" }, h("span", {}, "Links work for", infoTip("Anyone with a link can use it until it stops, so a link posted in a Discord channel works for everyone there. " +
        "A link works for a week at most: while no link works, the download port is closed. " +
        "Changing this starts the time again from now; it also applies to new links. Friends who already set up keep playing after a link stops, but need a new link to update their game.")), sel));
  if (!can("mods.manage")) notYours(sel);
  return el;
}

views.friends = () => {
  const body = h("div");
  let data = null, asked = 0, asking = 0;  // (asked again by itself, while "Sharing starts in a few seconds")
  const save = async (changes, message) => {
    const r = await act(() => api("/api/client", { method: "POST", body: changes }), message);
    if (r) { data = r; render(); announceAlsoOnServer(r); }
    if (r && changes.enabled === false) offerStaleShareRule();
    return r;
  };
  // Switched off: if nothing shares the download any more, the Windows Firewall rule Craft Conductor made for its port can go.
  const offerStaleShareRule = async () => {
    if (!(isOwner() && hubInfo && hubInfo.local)) return;
    const rules = await api("/api/hub/firewall-rules?share=1").then((x) => x.rules || []).catch(() => []);
    if (rules.length) offerRemoveFirewallRules("friends' downloads", rules);
  };
  const reload = async () => { const r = await api("/api/client").catch(() => null); if (r) { data = r; render(); } };
  // Will players' Minecraft start with what they get (filecheck.py): after every change to their mods.
  // Until it does, the invite links are held back (and links already sent are paused).
  let playersCheck = null, playersFor = "";
  const checkPlayers = async () => {
    const d = data || {};
    if (!d.enabled || !d.pack || !can("mods.view")) return;
    const sig = JSON.stringify([d.mods, d.held, (d.pack.mods || []).map((m) => m.project + "@" + m.version), d.local_mods]);
    if (sig === playersFor) return;  // (each set of mods is checked once: again after a change)
    playersFor = sig;
    playersCheck = { running: true };
    try {
      const result = await runFileCheck(`players:${server}`, "/api/mods/filecheck", {}, (j) => {
        playersCheck.progress = j.total ? tf("{done} of {total}", { done: j.done, total: j.total }) : "";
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
    for (const [by, names] of byMod) {
      toast(tf(names.length === 1 ? "Added {names} for players, because {by} needs it on their computers."
        : "Added {names} for players, because {by} needs them on their computers.", { names: names.join(", "), by }));
    }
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
    if (!d.enabled && !can("mods.manage")) {
      fill(body, card(null, h("p", {}, "This server has no invite links yet: they're made when the owner opens this page.")));
      return;
    }
    if (!d.enabled) { fill(body, h("p", { class: "muted" }, "Making friends' invite links…")); save({ enabled: true }, null); return; }
    const s = d.share || {};
    if (d.share && !s.running && !s.error && !d.expired && !asking && asked++ < 5) {
      asking = setTimeout(() => { asking = 0; if (body.isConnected) reload(); }, 3000);
    }
    const links = d.links || {};
    const linkRow = (label, hint, url) => {
      const input = h("input", { readonly: true, value: url, class: "grow mono", "aria-label": label });
      return h("div", { class: "invite" }, h("strong", {}, label), h("div", { class: "muted small" }, hint),
        h("div", { class: "row" }, input, h("button", { class: "btn primary", onclick: async () => {
          try { await navigator.clipboard.writeText(input.value); toast(tf("{label} copied", { label })); }
          catch (_) { input.select(); document.execCommand("copy"); toast(tf("{label} copied", { label })); }
        } }, "Copy")));
    };
    const findIp = h("button", { class: "btn", onclick: async () => {
      findIp.disabled = true;
      const r = await act(() => api("/api/hub/share/public-ip", { method: "POST", body: {} }));
      findIp.disabled = false;
      if (r) { toast(tf("Your public address is {a}", { a: r.ip })); data = await api("/api/client"); render(); }
    } }, links.internet ? "Refresh public IP" : ccText("🌐 Use my public IP", "globe"));
    const pack = d.pack;
    const undone = ((pack && pack.skipped) || []).filter((x) => x.undone), left = ((pack && pack.skipped) || []).filter((x) => !x.undone);
    // How much memory friends' Minecraft gets.
    const memory = h("select", { onchange: (e) => save({ memory_gb: Number(e.target.value) }, "Saved") },
      [2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 20, 24, 28, 32].map((g) => h("option", { value: String(g) }, `${g} GB`)));
    memory.value = String(d.memory_gb);
    fill(body,
      guideHint("help", "Help for this page", "Press Help at the top, or F1, to read about the page you're on. It opens beside the page."),
      card(["Invite links", infoTip("Send your friends a link by Discord, text, or email. They click it, press ", h("strong", {}, "Download"), " and run the file: Craft Conductor adds a ",
          h("strong", {}, (status && status.motd) || "Server"), " instance to their launcher (Minecraft Launcher, Prism Launcher, Modrinth App or CurseForge: they choose) with the right ",
          "Minecraft version, server type and mods, and puts this server in their multiplayer list. They sign in with their own Minecraft account as usual. Next time, the link opens their Craft Conductor directly. ",
          "🔒 Friends' Craft Conductor connects to this computer over HTTPS, and only to this computer: the invite carries its security fingerprint.")],
        playersBlocked() ? h("div", { class: "notice bad", role: "alert" },
          h("strong", {}, "Invite links paused: "),
          "players' Minecraft won't start with these mods yet. Fix the mods to resume links automatically.",
          !can("mods.manage") ? null : h("div", { class: "row mt-s" }, h("a", { class: "btn attention", href: `#s/${server}/mods` }, "Fix on the Mods page"))) :
        d.expired ? h("div", { class: "notice warn" }, h("strong", {}, "These links expired"),
          d.expires ? ` (${fmtTime(d.expires)}). ` : ". ",
          "Existing players can still connect; make new links for new installs or updates.") : [
          guideHint("invite", "Send to friends", "Copy a link and send it by Discord, text or email. It sets up their Minecraft with the right mods and adds your server."),
          links.local ? linkRow("Local link", tf("Same Wi-Fi or local network ({ip})", { ip: s.lan_ip }), links.local) : null,
          links.internet ? linkRow("Internet link", tf("Outside your network ({address})", { address: s.address }), links.internet)
            : !isOwner() ? null : h("div", { class: "invite" }, h("strong", {}, "Internet link"),
              h("div", { class: "muted small" }, "Click Use my public IP below for friends outside your network.")),
          h("p", { class: "small" }, d.expires ? ccLabel("🔒", "lock", tf("Expires {time}", { time: fmtTime(d.expires) }))
            : "Active until replaced or stopped.")],
        linkLifetime(d, (r) => { data = r; render(); }),
        playersBlocked() ? null : h("div", { class: "row mt-s" }, d.expired || !isOwner() ? null : findIp,  // (this computer's address, and Discord's bot: the owner's)
          isOwner() && !d.expired && (links.internet || links.local) ? h("button", { class: "btn", onclick: () => openDiscord(links) }, ccText("💬 Post to Discord", "chat")) : null,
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
              h("input", { readonly: true, value: l.split("#")[1].split("/")[0], class: "grow mono", "aria-label": t(label === "Local" ? "Local invite code" : "Internet invite code") })))) : null,
        (() => {
          const why = infoTip("For the internet link, friends' Craft Conductor downloads the setup from this computer: forward TCP port ", h("strong", {}, String(s.port)),
            " on your router to this computer (Craft Conductor settings → Router can do it, and takes it back once no link works). ",
            "The port is only open while a link works. How friends join the game itself is chosen under Friends outside your home, above. ",
            "Your public address can change; press the button again if friends can't connect. You can also type an address (e.g. a domain) under ",
            h("a", { href: "#craft-conductor" }, "Craft Conductor settings → Connections → Sharing with friends"), ".");
          return s.error ? h("div", { class: "notice bad mt-s" }, s.error, why)
            : h("p", { class: "muted small" }, d.expired ? "" : s.running ? tf("Sharing on port {port}.", { port: s.port }) : "Sharing starts in a few seconds.", why);
        })()),
      h("div", { class: "mt" }, card("What friends get",
        d.pack_error ? h("div", { class: "notice warn" }, d.pack_error)
          : !pack ? h("p", { class: "empty" }, "Install the server first; the mod summary appears once it's set up.")
          : [h("p", {}, pack.loader === "vanilla" ? tf("Minecraft {mc} with no mod loader, {gb} GB of memory.", { mc: pack.minecraft, gb: pack.memory_gb })
            : tf("Minecraft {mc} with {loader}, {gb} GB of memory.", { mc: pack.minecraft, loader: pack.loader + " " + pack.loader_version, gb: pack.memory_gb })),
             // One mod list: the mods are chosen (and their side) on the Mods page.
             d.loader === "vanilla" || runsPlugins(d.loader) ? null : (() => {
               const all = [...(pack.mods || []), ...(pack.manual || [])];
               const both = all.filter((m) => m.side === "both").length;
               return h("div", { class: "row wrap mt-s" },
                 h("span", { class: "grow" }, `${all.length} ${t("mods")}: ${both} ${t("Both")}, ${all.length - both} ${t("Players")}`,
                   infoTip("Both: the server's mods that players need too. Players: mods only friends' Minecraft gets (a minimap, shaders). Change either on the Mods page.")),
                 can("mods.manage") ? h("a", { class: "btn ghost small", href: `#s/${server}/mods` }, "Edit on Mods page →") : null);
             })(),
             friendProblems(pack, "mt-s"),
             pack.manual.length ? h("div", { class: "notice warn mt-s" }, tf("{n} mod(s) require a manual download. Open Manage Mods on the Mods page for details.", { n: pack.manual.length }),
               // Which ones, with where friends get them (the names say the site for a modpack's own, #590).
               h("ul", { class: "small" }, pack.manual.map((m) => h("li", {}, /^https:\/\//.test(m.url || "")
                 ? h("a", { href: m.url, target: "_blank", rel: "noopener noreferrer", translate: "no" }, m.name)
                 : h("span", { translate: "no" }, m.name))))) : null,
             left.length ? h("div", { class: "notice warn mt-s" }, tf("{n} mod(s) are currently left out. Open Manage Mods on the Mods page for details.", { n: left.length })) : null,
             // (picked for the server and friends at once, and the server didn't start with them: #594)
             undone.length ? h("div", { class: "notice warn mt-s" }, tf("Friends don't get these for now, because the update they came with was undone: {names}. They get them once the server runs them.", { names: undone.map((x) => x.name).join(", ") })) : null],
        h("label", { class: "mt" }, "Memory for friends' Minecraft", memory))),
    );
    if (!can("mods.manage")) notYours(memory);
    announceCompanions(d);
    checkPlayers();
  };
  fill($("#main"), h("h1", { class: "view-title" }, "Friends"), isOwner() ? reachCard(server) : null, h("div", { class: "mt" }, body),
    h("div", { class: "mt" }, bedrockCard()));
  // (the first time after a big modpack's setup, looking up all of the players' mods takes half a minute: #833)
  const waiting = setTimeout(() => { if (!data) fill(body, h("p", { class: "muted", role: "status" }, "Making friends' invite links…")); }, 700);
  api("/api/client").then((r) => { data = r; render(); }).catch((e) => {
    if (!data) fill(body);
    if (!(e instanceof Unauthorized)) toast(e.message, true);
  }).finally(() => clearTimeout(waiting));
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
    return h("div", { class: "mod-summary", "data-mod-summary": noun },
      h("div", { class: "mod-summary-stats" },
        h("div", { class: "side-counts" }, h("strong", {}, `${n.total} ${t(noun)}`),
          SIDES.map(([side, label]) => sides[side] ? h("span", { class: `side-count side-${side}` },
            h("span", { class: "side-dot", "aria-hidden": "true" }), `${sides[side]} ${t(label)}`) : null)),
        h("div", { class: "muted small" }, [`${n.dependencies} ${t("dependencies")}`, n.early ? `${n.early} ${t("Beta/Alpha")}` : null,
          n.removed ? `${n.removed} ${t("manually removed")}` : null].filter(Boolean).join(" · "))),
      extra,
      manageButton(manage, open, { alert, id }));
  }
  return h("div", { class: "mod-summary", "data-mod-summary": noun },
    h("div", { class: "mod-summary-stats" },
      h("div", {}, h("strong", {}, n.total), t(noun === "plugins" ? " plugins added" : " mods added")),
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
  if (!modManagerOpen || owner && modManagerOpen.owner !== owner) return;
  // (not under an open version list, or it would forget the version just picked: it's drawn again when the list closes, #863)
  if (!modManagerOpen.backdrop.querySelector(".version-picker")) modManagerOpen.render();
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
        m.version && !(m.versions && !m.removed) ? tf("Version {version}", { version: m.version }) : null,  // (else its button says it)
        source || null,
      ].filter(Boolean);
      const tags = [
        m.removed ? h("span", { class: "tag warn" }, "manually removed") : null,
        m.dependency ? h("span", { class: "tag" }, m.neededBy ? tf("dependency · needed by {neededBy}", { neededBy: m.neededBy }) : "dependency") : null,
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
            m.held ? h("span", { class: "tag warn", title: t("Updates leave it at this version until you pick Newest again (Change version).") }, tf("held at {held}", { held: m.held })) : null,
            meta.length ? h("span", { class: "muted small" }, meta.join(" · ")) : null),
          m.warning ? h("div", { class: "small bad-text mt-s" }, m.warning) : null,
          problems.map((x) => h("div", { class: "small bad-text mt-s", role: "status" }, "⛔ ", x.text)),
          fixes.length ? h("div", { class: "row wrap mt-s" }, fixes.map((f) =>
            h("button", { type: "button", class: "btn small primary", onclick: () => applied(f.version_id, f.version) }, f.text))) : null,
          m.detail ? h("div", { class: "muted small mt-s" }, m.detail) : null,
          m.content ? (typeof m.content === "function" ? m.content() : m.content) : null,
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
          if (!m.removed && m.undoNote && m.restore) undoToast(`${t("Removed {name}.").replace("{name}", m.name)} ${t(m.undoNote)}`, async () => {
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
        tf("{total} total · {dependencies} dependencies · {early} Beta/Alpha", { total: counts.total, dependencies: counts.dependencies, early: counts.early }) +
        (counts.removed ? " · " + tf("{n} manually removed", { n: counts.removed }) : "")),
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
  const box = h("div", { class: "version-picker mt-s", role: "group", "aria-label": tf("Versions of {name}", { name: m.name }) },
    h("div", { class: "row small" }, h("span", { class: "spinner" }), t("Loading versions…")));
  const shown = { beta: false, alpha: false };
  const CHANNEL = { release: "Release", beta: "Beta", alpha: "Alpha" };
  const day = (d) => d ? new Date(d).toLocaleDateString() : "";
  const draw = (data) => {
    const held = data.versions.find((v) => v.id === data.held);
    if (held && held.channel !== "release") shown[held.channel] = true;  // (what it's held at is always listed)
    const builds = data.versions.filter((v) => v.channel === "release" || shown[v.channel]);
    const select = h("select", { "aria-label": tf("Version of {name}", { name: m.name }) },
      h("option", { value: "" }, t("Newest (updates by itself)")),
      builds.map((v) => h("option", { value: v.id },
        `${v.number} · ${t(CHANNEL[v.channel] || v.channel)} · ${day(v.date)}` +
        (v.here ? "" : " · ⚠ " + tf("made for Minecraft {versions}", { versions: v.minecraft.slice(-3).join(", ") || "?" })) +
        (v.id === data.installed ? ` (${t("installed")})` : ""))));
    select.value = data.held && builds.some((v) => v.id === data.held) ? data.held : "";
    const note = h("div", { class: "small", role: "status" });
    const explain = () => {
      const v = data.versions.find((x) => x.id === select.value);
      note.className = "small" + (v && !v.here ? " bad-text" : " muted");
      note.textContent = !v ? t("Follows the newest build for this Minecraft version, as updates come.")
        : v.here ? tf("{name} {version} is made for Minecraft {minecraft}. Updates leave it at this version.", { name: m.name, version: v.number, minecraft: data.minecraft })
          : tf("{name} {version} is made for Minecraft {versions}, not {minecraft}: it may not start. The check says so before anything is installed.",
            { name: m.name, version: v.number, versions: v.minecraft.join(", "), minecraft: data.minecraft });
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
    check.progress ? tf("Checking that the mods start together… ({progress})", { progress: check.progress }) : t("Checking that the mods start together…"));
  if (check.error) return h("div", { class: "notice warn mb small" }, tf("Couldn't check that the mods start together: {error}", { error: t(check.error) }));
  const found = ((check.result && check.result.problems) || []).filter((p) => !side || p.side === side);
  return found.length ? h("div", { class: "notice bad mb", role: "alert" },
    h("strong", {}, what),
    h("ul", { class: "small" }, found.map((p) => h("li", {}, p.text))),
    h("div", { class: "small" }, "Use a version that's offered, pick one with Change version, or remove the mod.")) : null;
}
// Whether a finished check found problems on `side` (or either).
const fileCheckBad = (check, side = null) => !!(check && !check.running && check.result &&
  (check.result.problems || []).some((p) => !side || p.side === side));
