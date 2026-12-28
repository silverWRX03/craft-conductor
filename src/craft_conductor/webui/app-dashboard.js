"use strict";
// The control panel: the Dashboard and Updates pages. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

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
      isOwner() && hubInfo && hubInfo.local ? play : null,
      r && r.running && (r.status === "bad" || r.status === "warn") ? slowTips() : null);
  };
  const loadPerf = async () => { const r = await perf.load(); if (r) lag.setUp(!!r.running, !!r.left); renderTools(); };
  const pc = playersCard(con);
  const lagBanner = h("div");
  const problemBox = h("div");
  let problemShown = "";
  let evSeq = 0;

  const gb = (n) => n < 1024 ** 3 ? Math.round(n / 1024 ** 2) + " MB" : (n / 1024 ** 3).toFixed(n >= 10 * 1024 ** 3 ? 0 : 1) + " GB";
  const renderMeters = (s) => {
    if (s.state === "still running") players.set(0, "—", "still running");  // (who's on can't be seen, #609)
    else players.set(s.max_players ? 100 * s.players.length / s.max_players : 0, `${s.players.length} / ${s.max_players}`, "Connected players");
    disk.set(s.disk && s.disk.total_bytes ? 100 * s.disk.used_bytes / s.disk.total_bytes : null,
      s.disk ? `${gb(s.disk.used_bytes)} / ${gb(s.disk.total_bytes)}` : "—",
      s.disk ? tf("used / total on this drive ({free} free)", { free: gb(s.disk.free_bytes) }) : "Disk usage unavailable");
    const r = s.resources;
    if (!r) {
      const idle = s.state === "starting" ? "starting…" : s.state === "still running" ? "still running" : "server stopped";
      cpu.set(0, "—", idle); mem.set(0, "—", idle);
      return;
    }
    cpu.set(r.cpu_percent, r.cpu_percent === null ? "…" : `${Math.round(r.cpu_percent)}%`,
      tf(r.cpus === 1 ? "of {n} CPU core" : "of {n} CPU cores", { n: r.cpus }));
    mem.set(100 * r.memory_bytes / r.memory_max_bytes, `${gb(r.memory_bytes)} / ${gb(r.memory_max_bytes)}`,
      t("used / allowed") + (r.system_memory_bytes ? " · " + tf("this computer has {size}", { size: gb(r.system_memory_bytes) }) : ""));
  };

  // What went wrong (a crash or a failed start), in plain words with the fixes Craft Conductor can do.
  const renderProblem = (p, s) => {
    const actions = p ? (p.actions || []).filter((a) => mayFix(a.kind)) : [];  // (only the fixes they may use, #729)
    // How the server is meanwhile, for a mod whose fate the person decides (#620).
    const meanwhile = !p || !p.note || p.fixed ? null : s.state === "running" && p.kind === "crash" ? "The server is running again, with all of its mods."
      : s.state === "stopped" && !s.job && actions.length ? "The server stays off until you choose." : null;
    // (Windows doesn't let go of a mod file of your own while Minecraft runs: said before it's pressed, #830)
    const inUse = (a) => s.state !== "stopped" && (a.kind === "jar-to-players" || a.kind === "disable-jar");
    const key = p ? JSON.stringify([p.time, p.title, p.fixed, meanwhile, actions.map((a) => [a.kind, inUse(a)])]) : "";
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
      const send = (extra) => api("/api/problem/fix", { method: "POST", body: { ...body, ...extra } });
      const r = await act(async () => {
        try { return await send(); }
        catch (e) {
          if (e.confirm !== "needed-by") throw e;  // (mods you picked need it, and would go too: asked first, as in Manage Mods)
          return (await ask(e.message, { ok: "Remove", danger: true })) ? send({ with_needers: true }) : null;
        }
      }, null);
      if (r) { toast(r.message); refreshStatus(); }
    };
    const fixButton = (a) => h("button", { class: "btn small primary", onclick: () => press(a) }, a.label);
    const whatToDo = () => [  // (what each button does, before it's pressed)
      meanwhile ? h("p", { class: "small" }, meanwhile) : null,
      actions.map((a) => h("div", { class: "row mt-s" }, fixButton(a), h("span", { class: "small grow" }, inUse(a) ? ["Stop the server first.", " "] : null, a.note))),
      actions.length ? h("p", { class: "small" }, p.note) : null];
    fill(problemBox, h("div", { class: "notice bad mt problem" },
      h("div", { class: "row" }, h("strong", { class: "grow" }, p.kind === "left" ? null : p.kind === "start" ? "The server didn't start: " : "The server crashed: ", p.title),
        h("span", { class: "muted small" }, ago(p.time))),
      h("p", { class: "small" }, p.words),
      p.update ? h("p", { class: "small" }, "Nothing was installed or updated before this start: ", p.update) : null,
      p.evidence ? h("details", { class: "small" }, h("summary", {}, "What Minecraft said"), h("pre", { class: "log", translate: "no" }, p.evidence)) : null,
      p.note && !p.fixed ? whatToDo() : null,
      p.fixed ? h("div", { class: "row mt-s" }, h("span", { class: "grow small ok-text pre-line" }, "✓ ", p.fixed),
        !can("server.power") ? null : h("button", { class: "btn primary small", onclick: async () => { const keep = await startChoice(server); if (keep) act(() => api("/api/server/start", { method: "POST", body: keep }), "Starting…").then(() => press({ kind: "dismiss" })); } }, "Start the server"))
        : h("div", { class: "row mt-s" }, p.note ? null : actions.map((a) => fixButton(a)),
          p.kind === "left" || !mayFix("dismiss") ? null : h("button", { class: "btn small ghost", onclick: () => press({ kind: "dismiss" }) }, "Dismiss"))));
  };

  const render = (s) => {
    renderProblem(s.problem, s);
    renderMeters(s);
    pc.set(s.players, s.max_players, s.state);
    const kv = (k, v) => h("div", { class: "kv-item" }, h("dt", {}, k), h("dd", {}, v));
    fill(statusBody,  // (the state: in the top bar)
      kv("Uptime", s.uptime ? fmtDuration(s.uptime) : "—"),
      kv("Minecraft", s.minecraft || "not installed"),
      kv("Loader", `${s.loader} ${s.loader_version || ""}`),
      kv("Java", s.java_major ? `Java ${s.java_major}` + (s.java_forced ? " " + tf("(forced {version})", { version: s.java_forced }) : "") : "—"),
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
    h("strong", {}, lag.due ? tf(lag.mods.length === 1 ? "Minecraft {version} came out {days} days ago, and a mod hasn't caught up" : "Minecraft {version} came out {days} days ago, and {n} mods haven't caught up", { version: lag.version, days: lag.days, n: lag.mods.length })
      : tf(lag.mods.length === 1 ? "Minecraft {version} is out; waiting for a mod to support it" : "Minecraft {version} is out; waiting for {n} mods to support it", { version: lag.version, n: lag.mods.length })),
    h("p", { class: "small" }, tf("The server stays on Minecraft {installed} until every mod supports {version}, so nothing breaks. ", { installed, version: lag.version }) +
      (lag.due ? t("You can wait longer, or remove these mods and update now:") : tf("Craft Conductor reminds you {days} days after the release if they still haven't. These are:", { days: lag.remind_days }))),
    h("ul", { class: "small" }, lag.mods.map((m) => h("li", {}, h("strong", { translate: "no" }, m.name), m.required ? h("span", { class: "tag" }, "required") : null,
      h("span", { class: "muted" }, " — ", m.reason)))),
    h("div", { class: "row" },
      removable.length ? h("button", { class: "btn " + (lag.due ? "danger" : "small"), disabled: !can("updates.apply"),
        title: can("updates.apply") ? null : t("Applying updates is the owner's (or someone they gave it to)"), onclick: async () => {
        const names = removable.map((m) => m.name).join(", ");
        if (!(await ask(tf("Remove {names} from this server and update to Minecraft {version}?", { names, version: lag.version }) + "\n\n" +
          t("Their blocks and items disappear from the world. A backup is made first, and the update rolls back if the new version fails to start. You can add the mods back later, once they support the new version."),
          { ok: "Remove and update", danger: true }))) return;
        act(() => api("/api/updates/remove-and-upgrade", { method: "POST", body: { version: lag.version, mods: removable.map((m) => m.config) } }),
          tf("Removing {n} mod(s) and updating…", { n: removable.length }));
      } }, tf(removable.length === 1 ? "Remove it and update to {version}" : "Remove them and update to {version}", { version: lag.version })) : null,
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
    fill(body, h("p", { class: "muted" }, tf("Checking each mod for Minecraft {version}…", { version: pick.value })));
    const r = await api(`/api/updates/readiness?version=${encodeURIComponent(pick.value)}`).catch((e) => { fill(body, h("div", { class: "notice bad" }, e.message)); return null; });
    if (!r || r.minecraft !== pick.value) return;
    const row = (state, name, detail, extra) => h("li", { class: "ready-row " + state }, h("span", { class: "dotc " + state, title: state }),
      h("div", { class: "grow" }, h("strong", {}, name), extra || null, h("div", { class: "muted small" }, detail)));
    const n = r.counts;
    const verdict = r.loader.state === "red" ? tf("{loader} doesn't support Minecraft {minecraft} yet, so nothing can move until it does.", { loader: r.loader.name, minecraft: r.minecraft })
      : n.red ? tf(n.red === 1 ? "{n} mod has no build for Minecraft {minecraft} yet." : "{n} mods have no build for Minecraft {minecraft} yet.", { n: n.red, minecraft: r.minecraft })
        : n.unknown || r.loader.state === "unknown" ? "Compatibility could not be confirmed for every file. Check local files on Mods and retry any failed lookups before upgrading."
        : n.yellow ? tf(n.yellow === 1 ? "Every mod has a build, but {n} only has alpha/beta builds. Craft Conductor waits for releases unless you allow early builds."
          : "Every mod has a build, but {n} only have alpha/beta builds. Craft Conductor waits for releases unless you allow early builds.", { n: n.yellow })
          : tf("Every installed mod has a release build for Minecraft {minecraft}. Check this version to prepare an update and verify required dependencies.", { minecraft: r.minecraft });
    fill(body,
      h("div", { class: "notice " + (r.loader.state === "red" || n.red ? "bad" : n.yellow || n.unknown || r.loader.state === "unknown" ? "warn" : "ok") }, verdict),
      r.strategy === "mods-only" ? h("p", { class: "muted small" }, "This server is set to stay on its current Minecraft version. Check now only checks mod updates for that version. You can check this version explicitly below, or change Minecraft version in Settings.") : null,
      h("button", { class: "btn", onclick: async () => {
        const result = await act(() => api("/api/updates/check", { method: "POST", body: { target: r.minecraft } }), "Checking selected version…");
        if (result) closeBrowser();
      } }, tf("Check Minecraft {minecraft}", { minecraft: r.minecraft })),
      h("ul", { class: "list mt-s" },
        row(r.loader.state, tf("{loader} (server type)", { loader: r.loader.name[0].toUpperCase() + r.loader.name.slice(1) }),
          r.loader.state === "green" ? tf("ready ({version})", { version: r.loader.version }) : r.loader.state === "red"
            ? tf("no {loader} build for Minecraft {minecraft} yet", { loader: r.loader.name, minecraft: r.minecraft }) : "couldn't check it right now"),
        r.mods.map((m) => row(m.state, m.name,
          { green: t("has a release build"), yellow: tf("only {channel} builds so far", { channel: m.channel }), red: tf("no build for Minecraft {minecraft} yet", { minecraft: r.minecraft }),
            unknown: t("can't tell (your own file, or the lookup failed)") }[m.state] +
            " · " + (m.installed === false ? t("added, installed with the next update") : tf("installed {version}", { version: m.version })),
          [m.needed_by ? h("span", { class: "tag" }, tf("needed by {names}", { names: m.needed_by })) : null, m.required ? null : h("span", { class: "tag" }, "optional")]))),
      r.mods.length ? null : h("p", { class: "empty" }, "No mods installed."));
  };
  pick.addEventListener("change", load);
  openSidePane(h("div", { class: "readiness" },
    h("div", { class: "row" }, h("h2", { class: "grow" }, "Why it's waiting"), pick,
      h("button", { class: "btn ghost small", onclick: () => closeBrowser() }, "Close")),
    h("p", { class: "muted small" }, installed ? tf("This server is on Minecraft {installed}. Each installed mod, checked for the version above:", { installed }) : t("This server isn't installed yet. Each installed mod, checked for the version above:")),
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
      : `${r.tps_avg} TPS` + (r.tps_min !== null && r.tps_min < r.tps_avg ? " " + tf("(lowest {tps})", { tps: r.tps_min }) : "");
    const cls = { good: "ok", warn: "warn", bad: "bad" }[r.verdict] || "bad";
    return h("div", {},
      h("div", { class: "notice " + cls }, h("strong", {}, { good: "✓ ", warn: "⚠ ", bad: "✗ " }[r.verdict] || ""), t(r.summary || r.error || "")),
      h("p", { class: "muted small" }, tf("Minecraft {from} → {to}, tried {when}", { from: r.from || "?", to: r.to || "?", when: ago(r.finished) }) +
        (cur ? "." : ". " + t("That was for an earlier version of this update: test again to try this one."))),
      r.started ? h("div", { class: "rehearsal-stats" },
        stat("Started in", `${r.start_seconds} s`),
        stat("Kept up", tps, r.tps_avg !== null && r.tps_avg < 18 ? "bad-text" : ""),
        stat("Fell behind", cm.lag.count ? tf("{n} time(s), worst {ticks} ticks", { n: cm.lag.count, ticks: Math.round(cm.lag.worst_ms / 50) }) : "never", cm.lag.count >= 3 ? "bad-text" : ""),
        stat("Ran for", tf("{n} min", { n: r.minutes }))) : null,
      cm.mods.length ? h("div", { class: "mt-s" }, h("strong", {}, "Mods that complained in the log"),
        h("ul", { class: "list" }, cm.mods.map((m) => h("li", {}, h("details", { class: "grow" },
          h("summary", {}, h("strong", { translate: "no" }, m.name), " ",
            m.errors ? h("span", { class: "tag bad" }, tf("{errors} error(s)", { errors: m.errors })) : null, " ",
            m.warnings ? h("span", { class: "tag" }, tf("{warnings} warning(s)", { warnings: m.warnings })) : null),
          h("pre", { class: "rehearsal-lines", translate: "no" }, m.examples.join("\n"))))))) : null,
      cm.other.warnings + cm.other.errors ? h("details", { class: "mt-s" },
        h("summary", { class: "muted small" }, tf("{n} other warning(s) not about a particular mod", { n: cm.other.warnings + cm.other.errors })),
        h("pre", { class: "rehearsal-lines", translate: "no" }, cm.other.examples.join("\n"))) : null,
      r.diagnosis && r.diagnosis.suspects && r.diagnosis.suspects.length ? h("p", { class: "small" }, t("Suspects:") + " " + r.diagnosis.suspects.map((x) => x.name).join(", ")) : null,
      r.last_lines ? h("details", { class: "mt-s" }, h("summary", { class: "muted small" }, "The copy's last lines"),
        h("pre", { class: "rehearsal-lines", translate: "no" }, r.last_lines.join("\n"))) : null,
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
      last && last.result ? h("div", { class: "notice bad mt-s" }, t("The test couldn't be done:") + " " + t(last.result.error)) : null,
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
    if (!(await ask(tf("Test the update to Minecraft {target} on a copy? Copying the server takes a moment (longer for a big world), then the copy runs for {n} minute(s). The computer works harder meanwhile, and it needs free disk space for the copy.",
      { target: c.target, n }), { id: "rehearse-update", ok: "Test it" }))) return;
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
    const names = (list) => listNames(list.length > 6 ? [...list.slice(0, 6), tf("{n} more", { n: list.length - 6 })] : list);
    const changes = (v, x, where) => {
      const lines = [
        x.minecraft ? tf("Minecraft moves to {version} (the world is upgraded; a backup is made first).", { version: x.minecraft }) : null,
        x.loader_version ? tf("{loader} moves to {version}, the pack's build.", { loader: LOADER_LABELS[x.loader] || x.loader, version: x.loader_version }) : null,
        x.added.length ? tf("Adds {names}.", { names: names(x.added) }) : null,
        x.removed.length ? tf("Takes off {names}.", { names: names(x.removed) }) : null,
        x.updated ? tf("{n} mod(s) move to the pack's new files.", { n: x.updated }) : null,
        x.kept_removed.length ? tf(x.kept_removed.length === 1 ? "{names} stays left out, as you chose." : "{names} stay left out, as you chose.", { names: names(x.kept_removed) }) : null,
        x.kept_off?.length ? tf(x.kept_off.length === 1 ? "{names} stays switched off, as you chose." : "{names} stay switched off, as you chose.", { names: names(x.kept_off) }) : null,
        x.kept_held.length ? tf(x.kept_held.length === 1 ? "{names} stays at the version you picked." : "{names} stay at the version you picked.", { names: names(x.kept_held) }) : null,
        x.friends_added.length ? tf("Friends' download: adds {names}.", { names: names(x.friends_added) }) : null,
        x.friends_removed.length ? tf("Friends' download: takes off {names}.", { names: names(x.friends_removed) }) : null,
        x.friends_updated ? tf("Friends' download: {n} mod(s) move to the pack's new files.", { n: x.friends_updated }) : null,
        t("Its config files are updated too, except the ones you changed since (they're kept)."),
      ].filter(Boolean);
      fill(where, h("div", { class: "notice mt-s" }, h("strong", {}, tf("Updating to {name}:", { name: x.name })), h("ul", { class: "list small" }, lines.map((l) => h("li", {}, l)))),
        can("updates.apply") ? h("div", { class: "row mt-s" }, h("button", { class: "btn primary", onclick: async () => {
          if (!(await ask(tf("Update the pack to {name}?", { name: x.name }) + "\n\n" + t("A backup is made first; if the server doesn't start on the new version, everything is put back as it was."), { ok: "Update the pack" }))) return;
          act(() => api("/api/modpack/update", { method: "POST", body: { version: v.id } }), "Updating the pack…");
        } }, "Update the pack")) : null);
    };
    const look = async () => {
      fill(out, h("p", { class: "muted small" }, "Looking for newer versions of the pack…"));
      const v = await api("/api/modpack/check", { method: "POST", body: {} }).catch((e) => { fill(out, h("div", { class: "notice warn small" }, e.message)); return null; });
      if (!v) return;
      // (versions only for an older Minecraft aren't offered: the world can be damaged going back, #329)
      const older = v.older ? h("p", { class: "muted small mt-s" }, tf(v.older === 1 ? "{n} newer version of the pack for an older Minecraft than this server's {world} isn't offered: opening the world in an older Minecraft can damage it. To play one, make a new server from it."
          : "{n} newer versions of the pack for an older Minecraft than this server's {world} aren't offered: opening the world in an older Minecraft can damage it. To play one, make a new server from it.", { n: v.older, world: v.world })) : null;
      if (!v.newer.length) { fill(out, h("p", { class: "ok-text small" }, tf("✓ {name} is the newest version of the pack for this server's Minecraft.", { name: v.current ? v.current.name : r.pack.name })), older); return; }
      const channel = (c) => ({ beta: t("Beta"), alpha: t("Alpha") })[c] || c;  // (the pack's name as it is, its channel in words)
      const pick = h("select", { "aria-label": "Version of the pack" }, v.newer.map((x) => h("option", { value: x.id, translate: "no" },
        `${x.name}${x.minecraft.length ? ` (Minecraft ${x.minecraft[x.minecraft.length - 1]})` : ""}${x.channel !== "release" ? ` · ${channel(x.channel)}` : ""}`)));
      const see = async () => {
        const x = v.newer.find((y) => y.id === pick.value);
        fill(more, h("p", { class: "muted small" }, "Downloading the pack to see what changes…"));
        const d = await api("/api/modpack/check", { method: "POST", body: { version: x.id } }).catch((e) => { fill(more, h("div", { class: "notice warn small" }, e.message)); return null; });
        if (d) changes(x, d, more);
      };
      const more = h("div");
      fill(out, h("div", { class: "row wrap" }, pick, h("button", { class: "btn", onclick: see }, "See what changes")), older, more);
    };
    const pack = { pack: r.pack.name || t("a modpack"), loader: LOADER_LABELS[r.pack.loader] || r.pack.loader, version: r.pack.loader_version };
    fill(box, card("Modpack", h("p", { class: "muted small" }, r.pack.loader_version
      ? tf("This server was made from {pack}. Its mods are held at the pack's files and {loader} at {version}, so players on the pack can join; a new version of the pack is what moves them on.", pack)
      : tf("This server was made from {pack}. Its mods are held at the pack's files, so players on the pack can join; a new version of the pack is what moves them on.", pack)),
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
    if (can("updates.apply")) api("/api/beta").then((r) => {  // (making the copy is part of trying updates)
      if (!r.betas.length || !r.copies) return;
      const pick = h("select", { "aria-label": "Beta version" }, r.betas.map((v) => h("option", { value: v }, `Minecraft ${v}`)));
      fill(betaCard, card(["Test a beta version", infoTip(isOwner() ? "Craft Conductor makes a separate copy of this server (world, mods and settings) on the beta, so this server and its world aren't touched. In the copy, mods that don't support the beta yet are left out. Delete the copy when you're done."
        : "Craft Conductor makes a separate copy of this server (world, mods and settings) on the beta, so this server and its world aren't touched. In the copy, mods that don't support the beta yet are left out. The copy is the owner's, to open and to delete.")],
        h("p", { class: "muted small" }, "Try snapshots on a separate copy of this server."),
        h("div", { class: "row" }, pick, h("button", { class: "btn", onclick: async () => {
          const value = pick.value;
          if (!(await ask(isOwner() ? tf("Make a copy of this server on Minecraft {value}? It appears in your server list as a separate server.", { value })
            : tf("Make a copy of this server on Minecraft {value}? The owner gets it, as a separate server: it won't be in your server list.", { value }), { ok: "Make a copy" }))) return;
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
      if (await ask(tf("Update to Minecraft {target}?", { target: c.target }) + (running ? "\n\n" + t("Players get an in-game countdown, then the server restarts. A backup is made first and it rolls back automatically if the new version fails to start.") : ""), { id: "update-minecraft", ok: "Update" }))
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
          c.latest === c.installed ? tf("Up to date on the latest release, Minecraft {installed}.", { installed: c.installed })
            : [s.strategy === "mods-only"
              ? tf("Up to date on Minecraft {installed} (pinned to this version; checking mod updates only). ", { installed: c.installed })
              : s.mods === 0
                // (no mods hold it back: it only means the last check, made before this release or without it, didn't find it)
                ? tf("Up to date on Minecraft {installed} ({when}). Minecraft {latest} is out. ", { installed: c.installed, when: ago(c.checked_at), latest: c.latest })
                : tf("Up to date on Minecraft {installed} (newest version your mods support; {latest} waiting). ", { installed: c.installed, latest: c.latest }),
              s.mods === 0 ? h("button", { class: "btn small primary", onclick: () => act(() => api("/api/updates/check", { method: "POST", body: {} }), "Checking…") }, "Check now") : null,
              h("button", { class: "btn small", onclick: () => openReadiness(newer, c.installed) }, "Show why")])
      : c.target
        ? h("div", { class: "notice warn" }, h("strong", {}, c.installed === c.target ? tf("Ready: mod updates for Minecraft {target}", { target: c.target })
            : c.installed ? tf("Ready: Minecraft {installed} → {target}", { installed: c.installed, target: c.target }) : tf("Ready: Minecraft (new install) → {target}", { target: c.target })),
            c.loader_version ? h("span", { class: "muted" }, tf("  (loader {loader_version})", { loader_version: c.loader_version })) : null)
        : h("div", { class: "notice bad" }, "No installable combination of Minecraft, loader and required mods was found.");

    const openManual = () => openManualDownloads({ items: c.manual,
      onArrived: (r) => { if (!r.left) { closeModManager(); load(); } } });
    const manualKey = c.manual.map((m) => m.filename).join("|");
    if (c.manual.length && manualKey !== manualShown && can("mods.manage")) { manualShown = manualKey; openManual(); }  // (slides open once per set)
    const manual = c.manual.length ? card("Manual downloads needed",
      h("p", { class: "muted" }, tf("{n} mod(s) can't be downloaded by Craft Conductor: their authors don't allow other apps to. ", { n: c.manual.length }) +
        t("Download each from CurseForge and drop the files on the panel (or copy them into the manual-downloads folder)."),
        isOwner() ? " " + t("While the panel is open, Craft Conductor also finds them in your Downloads folder.") : ""),
      h("ul", { class: "list" }, c.manual.map((m) => h("li", {}, h("strong", { translate: "no" }, m.name), " ", h("code", {}, m.filename)))),
      h("div", { class: "row" }, can("mods.manage") ? h("button", { class: "btn primary", onclick: openManual }, "Download them by hand") : null,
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
            b.blockers.map((x) => h("li", {}, h("div", {}, h("strong", { translate: "no" }, x.name), x.waiting ? h("span", { class: "tag" }, "optional") : null,
              h("div", { class: "muted small" }, x.reason)))))),
        ))))) : null;

    const dropped = c.dropped.length ? card("Left out (optional or client-only)",
      h("ul", { class: "list" }, c.dropped.map((x) => h("li", {}, h("div", {}, h("strong", { translate: "no" }, x.name), h("div", { class: "muted small" }, x.reason)))))) : null;


    fill(body, 
      summary,
      laggingNotice(c.lagging, c.installed, true),
      h("div", { class: "row mb mt-s" }, applyBtn, checkBtn, h("span", { class: "muted small" }, tf("Last checked {when}", { when: ago(c.checked_at) }))),
      manual, rehearseCard, changes, blocked, dropped, packCard, h("div", { class: "mt" }, betaCard));
  };
  fill($("#main"), h("h1", { class: "view-title" }, "Updates"), body);
  load();
  return { onJobDone: load };
};
