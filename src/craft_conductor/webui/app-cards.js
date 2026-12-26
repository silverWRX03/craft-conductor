"use strict";
// The control panel: the pages (views) and the cards they share: the console, sharing, the server doctor. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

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
        // (as written: a player's chat that looks like the panel's text, "5 players", stays untranslated)
        document.createTextNode(stamp ? l.text.slice(stamp[0].length) : l.text)));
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
          st.checked ? h("div", { class: "muted small" }, tf("Checked {when}", { when: ago(st.checked) })) : null),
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
  return listNames([...byPort].map(([p, protos]) => tf("{protocols} port {port}", { protocols: listNames(protos), port: p })));
}
// The ports to forward and why opening one is risky, next to the port-forwarding choice.
function forwardDetails(port, bedrock, lanIp, bedrockPorts) {
  return [h("div", { class: "notice warn small mt-s", role: "note" }, "⚠ ", REACH_SHORT.router, infoTip(REACH_TEXT.router)),
    h("p", { class: "small mt-s" }, "Forward ", h("strong", {}, tf("TCP port {port}", { port })),
      bedrock ? [" (and ", h("strong", {}, bedrockPortsText(bedrockPorts, bedrock)), " for Bedrock players)"] : null,
      lanIp ? tf(" on your router to this computer ({ip}).", { ip: lanIp }) : t(" on your router to this computer."),
      infoTip(t(bedrock ? "Craft Conductor picked these ports: not Minecraft's usual 25565, which bots try first, and not one another server or Craft Conductor uses."
        : "Craft Conductor picked this port: not Minecraft's usual 25565, which bots try first, and not one another server or Craft Conductor uses.") + " " +
        t("Craft Conductor can ask your router to do it (Craft Conductor settings → Router), and let it through Windows Firewall (Check my setup). By hand: Help → Router setup.")))];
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
    const about = st.platform === "windows" ? infoTip("playit.gg's program is made by playit.gg's company, ", h("strong", {}, st.signer), ". ", "Craft Conductor downloads its installer from playit.gg's GitHub release, " +
        "checks it (the SHA-256 GitHub lists for it, and the company's signature) and only then opens it. It's a separate program: it keeps running by itself, also when Craft Conductor is closed.")
      : st.platform === "linux" ? infoTip("From playit.gg's own package repository, signed with playit.gg's key. It's a separate program that keeps running by itself. Other Linux: ",
        h("a", { href: st.download_page, target: "_blank", rel: "noopener noreferrer" }, "playit.gg/download ↗"), ".")
      : infoTip("It's a separate program that keeps running by itself.");
    const get = st.platform === "windows" ? [
      inst.state === "downloading" ? h("p", { class: "small" }, inst.size ? tf("Downloading… {n}%", { n: Math.round(100 * inst.got / inst.size) }) : "Downloading…")
        : inst.state === "opened" ? h("p", { class: "small ok-text" }, tf("playit.gg's installer {version} passed the checks and is open: follow its steps (Windows asks for permission).", { version: inst.version }))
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
        h("li", {}, h("strong", {}, "Add a tunnel. "), "On playit.gg, add a ", h("strong", {}, "Minecraft Java"), tf(" tunnel to this computer's port {port}", { port }),
          bedrock ? [", and a ", h("strong", {}, "Minecraft Bedrock"), tf(" tunnel to UDP port {bedrock}", { bedrock })] : null, ". ",
          h("strong", {}, "Never"), tf(" point a tunnel at the control panel's port ({port}): anyone on the internet could then reach it.", { port: location.port || (location.protocol === "https:" ? 443 : 80) })),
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
      if (way === "forward" && !(await ask(t("Open a port on your router?") + "\n\n" + (REACH_TEXT.router), { ok: "Pick a port", danger: true }))) return;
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
      r.way === "home" ? h("p", { class: "small mt-s" }, r.lan_ip
        ? tf("Friends outside your home can't join. Friends on your network use this computer's address ({address}).", { address: `${r.lan_ip}:${r.port}` })
        : t("Friends outside your home can't join. Friends on your network use this computer's address.")) : null,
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
  let timer = null, running = false, up = true, left = false, lastState = null, spark = null;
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
        !can("settings.safe") ? null : h("button", { class: "link-btn", onclick: () => api("/api/performance/lag/stop", { method: "POST" }).catch(() => null) }, "Stop")))
        : !can("settings.safe") ? null : h("button", { class: "btn", onclick: start, disabled: !up, "data-fkey": "find-lag",
            title: up ? "Watches the server for 30 seconds, then looks through the world, and says what's slowing it down." : left ? LEFT_RUNNING : "Start the server first" }, ccText("🐢 Why am I lagging?", "lag")),
      failed ? h("div", { class: "notice bad mt-s small" }, failed.error) : null,
      r && !job ? h("details", { class: "mt-s", open: Date.now() / 1000 - r.finished < 3600 },
        h("summary", {}, (r.automatic ? t("Looked by itself") : t("Last look")) + ` · ${ago(r.finished)}` + (r.tps ? ` · ${r.tps} TPS` : "")),
        h("p", { class: "small" }, t(r.summary)),
        r.findings.length ? findings(r) : null,
        r.note ? h("p", { class: "muted small" }, r.note) : null,
        // (more detail, for power users: a profile with the spark mod, on spark's website)
        spark && spark.on && (can("runtime.configure") || spark.url) ? h("div", { class: "row mt-s small" }, h("span", { class: "muted" }, "More detail:"),
          !can("runtime.configure") ? null : h("button", { class: "btn small", onclick: () => act(() => api("/api/performance/spark", { method: "POST", body: {} })).then((x) => x && toast(x.message)) }, "Profile 30 s with spark"),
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
  const setUp = (v, l) => { if (v !== up || l !== left) { up = v; left = l; if (lastState) render(lastState); } };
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
    if (!r.running) { say("—", r.left ? LEFT_RUNNING : "Start the server to see how well it keeps up."); fill(graph); return r; }
    const c = r.current;
    say(c ? `${c.tps.toFixed(1)} TPS` : "…", t(r.words) + (c && c.mspt !== null ? " · " + tf("{ms} ms per tick (under 50 keeps up)", { ms: c.mspt.toFixed(1) }) : ""), r.status);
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
      if (!(await ask(t("Remove the old Windows Firewall rules?") + "\n\n" + t(c.detail) + "\n\n"
        + t("Windows asks for permission once. If another Craft Conductor on this computer uses these ports, press Keep."),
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
      h("div", { class: "grow" }, h("strong", {}, c.title), c.detail.split("\n").map((x) => h("div", { class: "small" }, x)),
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
      (short ? "⚠ " : "") + t("Resource heavy: running both the game and the server takes a lot of memory (RAM) and CPU.") + " " +
        (i.system_gb ? tf("This computer has {system} GB: the server uses {server} GB, Minecraft about {game} GB, and the system and your other programs about 3 GB.",
          { system: i.system_gb, server: i.server_gb, game: i.game_gb }) + " " : "") +
        t(short ? "That's more than this computer has, so both the game and the server will lag, or crash. Give the server less memory (Settings), choose less for Minecraft, or play on another computer."
          : "If memory runs out, both the game and the server lag."),
      "Lag spikes: when players join or the server loads new terrain while you're in an intense moment, you may get severe frame drops in the game, or tick (TPS) lag on the server.",
      (heavy ? "⚠ " : "") + t("Heavy modpacks: a heavy modpack or a large public server (15+ players) strains a personal computer heavily and is generally not recommended.") + " " +
        tf(i.mods === 1 ? "This server has {n} mod and allows {players} players at once." : "This server has {n} mods and allows {players} players at once.", { n: i.mods, players: i.max_players }),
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
  const moderates = can("players.moderate"), makesOps = can("players.op");
  const viewer = !moderates && !makesOps;   // look only: the list, none of the buttons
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
    const CONFIRM = { kick: tf("Kick {name}?", { name }), ban: tf("Ban {name}? They won't be able to join until pardoned.", { name }),
      op: tf("Make {name} an operator? Operators can run any command, including /stop and /op.", { name }) };
    if (CONFIRM[action] && !(await ask(CONFIRM[action], { id: action === "kick" ? "kick" : null, ok: action === "op" ? "Make operator" : action === "kick" ? "Kick" : "Ban", danger: action !== "op" }))) return;
    const r = await act(() => api("/api/players/action", { method: "POST", body: { action, name } }));
    if (r) { toast(r.message); setTimeout(poll, 800); }
  };
  const message = async (name) => {
    const text = await askText(tf("Message to {name}:", { name }), { ok: "Send" });
    if (!text || !text.trim()) return;
    await act(() => api("/api/command", { method: "POST", body: { command: `tell ${name} ${text.trim().replace(/\s+/g, " ")}` } }), tf("Sent to {name}", { name }));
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
      const opBtn = makesOps ? h("button", { class: "btn small", onclick: () => run(row.op ? "deop" : "op", name) }) : null;
      const acts = h("div", { class: "row player-actions hidden", id, role: "group", "aria-label": t("Actions for {name}").replace("{name}", name),
        onkeydown: (e) => { if (e.key === "Escape") { e.stopPropagation(); open(name); main.focus(); } } },
      canMessage ? h("button", { class: "btn small", onclick: () => message(name) }, "Message") : null,
      opBtn,
      moderates ? h("button", { class: "btn small danger", onclick: () => run("ban", name) }, "Ban") : null,
      canView("players") ? h("a", { class: "btn small ghost", href: link("players") }, "More…") : null);
      const kick = !moderates ? null : h("button", { type: "button", class: "btn small", "aria-label": t("Kick {name}").replace("{name}", name),
        onclick: () => run("kick", name) }, "Kick");
      row.li = h("li", { class: "prow" }, h("div", { class: "prow-line" }, main, kick), acts);
      row.show = (on) => { main.setAttribute("aria-expanded", String(on)); acts.classList.toggle("hidden", !on); };
      if (opBtn) {
        row.setOp = (op) => { opBtn.textContent = t(op ? "Remove op" : "Make op"); };
        row.setOp(false);
      }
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
    const unseen = state === "still running";  // (left running by an earlier Craft Conductor, #609)
    count.textContent = unseen ? "—" : `${names.length} / ${max}`;
    empty.textContent = t(unseen ? "Players may still be on it, but they can't be seen here." : "Nobody online right now.");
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
  const foot = !moderates ? null : h("div", { class: "row mt-s player-foot" },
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
    bcText.title = state === "running" ? "" : t(state === "still running" ? LEFT_RUNNING : "Start the server first");
    sync();
  };
  const el = h("div", { class: "card players-card" }, h("h3", {}, "Connected Players ", count), live, empty, scroll, pingNote,
    pingSwitch,
    foot, foot ? [wlPanel, bcPanel] : null, mapLink);
  return { el, set, poll };
}
