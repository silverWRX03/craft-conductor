"use strict";
// The control panel: Help and the user manual, remote access. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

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
    h("img", { class: "help-img", src: "/help-network.svg", alt: tf("A friend on the internet connects to your router, which forwards port {port} to this computer.", { port: mc }) }),
    h("ol", { class: "steps" },
      h("li", {}, "Give this computer a fixed address on your network, so the rule keeps working: in the router's ", h("strong", {}, "LAN / DHCP"),
        " settings, look for ", h("em", {}, "address reservation"), " or ", h("em", {}, "static lease"), tf(" and reserve {ip} for it.", { ip })),
      h("li", {}, "Open your router's page in a browser. It's usually ", h("code", {}, "http://192.168.0.1"), " or ", h("code", {}, "http://192.168.1.1"),
        ", and the address and admin password are often on a sticker on the router."),
      h("li", {}, "Find ", h("strong", {}, "Port Forwarding"), ". Routers also call it Virtual Server, NAT, Port Mapping, or Applications & Gaming."),
      h("li", {}, "Add a rule: protocol ", h("strong", {}, "TCP"), ", external and internal port ", h("strong", {}, String(mc)),
        ", to ", h("strong", {}, ip), ". That's Minecraft."),
      h("li", {}, "If friends download their setup from you over the internet, add a second rule for port ", h("strong", {}, String(share)),
        " the same way. Craft Conductor only answers on it while an invite link works (a week at most)."),
      h("li", {}, "Save, then test: ask a friend (or use your phone with Wi-Fi off) to connect.")),
    h("img", { class: "help-img", src: "/help-router.svg", alt: tf("An example port forwarding rule: Minecraft, TCP, port {port}, to this computer's address.", { port: mc }) }),
    h("div", { class: "notice warn" }, h("strong", {}, "Every router is different. "),
      "The menus and names above are typical, not exact. If you can't find the setting, check your router's manual or its maker's support site ",
      "(search for your router's model and “port forwarding”), or ask your internet provider. Some providers share one public address between ",
      "customers (called CGNAT); port forwarding can't work then, and they may give you your own address if you ask."),
    h("p", { class: "muted small" }, tf("Only forward the ports above. Never forward the control panel's port ({port}): to manage Craft Conductor from elsewhere, use ", { port: location.port || (location.protocol === "https:" ? 443 : 80) }),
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
    h("p", {}, "Every mod you add is kept up to date. A new Minecraft version is only installed once every mod supports it; the ",
      h("strong", {}, "Updates"), " tab says what it's waiting for (", h("strong", {}, "Show why"), ")."),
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
      "When one stops the server anyway, the Dashboard explains why, and you decide. In ", h("strong", {}, "Manage Mods"),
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
    .catch((e) => fill(body, h("div", { class: "notice bad" }, tf("Couldn't load the manual ({a}). It's also on ", { a: t(e.message) }),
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
  const update = () => fill(list, rules.map(([text, ok]) => h("li", { class: ok(input.value) ? "ok-text" : "muted" }, (ok(input.value) ? "✓ " : "• ") + t(text))));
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
  const outside = {};   // (the way in from outside that's picked: kept when this reloads)
  const close = () => { clearInterval(timer); $("#remote").remove(); };
  document.body.append(h("div", { class: "modal-backdrop", id: "remote", role: "dialog", "aria-modal": "true", "aria-labelledby": "remote-title" },
    h("div", { class: "modal remote" },
      h("div", { class: "row modal-head" }, h("h2", { id: "remote-title", class: "grow" }, "Remote access & phones"), h("button", { class: "btn ghost small", onclick: close }, "Close")),
      body)));
  const step = (n, title, ...kids) => h("section", { class: "remote-step" }, h("h3", {}, `${n}. ${t(title)}`), ...kids);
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
        if (!strongPassword(p1.value)) { toast(tf("The password needs {a}.", { a: r.rules }), true); return; }
        if (p1.value !== p2.value) { toast("The two passwords don't match", true); return; }
        const ok = await act(() => api("/api/auth/change", { method: "POST", body: { mode: "password", secret: p1.value } }), "Password changed");
        if (ok) { load(); pushSync(true); }  // (this device is still signed in: its notifications go on)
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
    // Switched off, but a tunnel with a switch of its own still lets devices in: said here, with its Stop button (#569)
    const stopWay = (path, body) => async () => { await act(() => api(path, { method: "POST", body }), "Stopped"); load(); };
    const stillOpen = r.configured ? [] : r.ways_in.map((way) => h("div", { class: "notice small mt-s", role: "status" },
      way === "tailscale" ? "Phones and other computers can still get in through Tailscale: it has a switch of its own. "
        : "Phones and other computers can still get in through the Cloudflare link: it has a switch of its own. ",
      way === "tailscale" ? h("button", { class: "btn small", onclick: stopWay("/api/hub/phone/tailscale", { on: false }) }, "Stop using Tailscale for this")
        : h("button", { class: "btn small", onclick: stopWay("/api/hub/cloudflare/stop", {}) }, "Stop now")));
    // 3. away from home: Tailscale, or Cloudflare's quick tunnel for a few hours
    const away = [outsideChooser(r.strong, load, outside)];  // (Use Tailscale changes the pairing addresses below too, #213)
    // HTTPS (optional)
    const cert = h("input", { value: r.tls_cert || "", placeholder: "Certificate file (.crt / .pem)", "aria-label": "Certificate file" });
    const key = h("input", { value: r.tls_key || "", placeholder: "Key file (.key / .pem)", "aria-label": "Key file" });
    const https = h("details", { class: "mt-s" }, h("summary", {}, r.tls ? "HTTPS (encryption) · on" : "HTTPS (encryption) · optional"),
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
    const role = h("select", { "aria-label": "Whose phone" }, signedUp.map((p) => h("option", { value: p.id, translate: "no" }, p.name)));
    const pair = h("button", { class: "btn primary", disabled: !r.strong || !r.running_on_network || !r.addresses.length || !signedUp.length, onclick: async () => {
      const p = await api("/api/hub/devices/pair", { method: "POST", body: { host: addr.value, user: role.value } }).catch((e) => { toast(e.message, true); return null; });
      if (!p) return;
      let left = p.expires_in;
      const clock = h("span", { class: "muted small" });
      const tick = () => { left -= 1; clock.textContent = left > 0 ? tf("This code works once, for {time} more.", { time: `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` }) : t("This code has expired; make a new one."); if (left <= 0) { clearInterval(timer); pairBox.querySelector("img").classList.add("expired"); } };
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
      h("div", { class: "grow" }, h("strong", { translate: "no" }, d.name), " ", h("span", { class: "tag" }, (r.people.find((p) => p.id === d.user_id) || {}).name || "?"),
        h("div", { class: "muted small" }, tf(d.last_ip ? "paired {date} · last used {when} from {ip}" : "paired {date} · last used {when}", { date: new Date(d.created * 1000).toLocaleDateString(), when: ago(d.last_seen), ip: d.last_ip }))),
      h("button", { class: "btn small danger", onclick: async () => (await ask(tf("Sign out {a}? It will need to be paired again.", { a: d.name }), { ok: "Sign out", danger: true })) &&
        act(() => api("/api/hub/devices/remove", { method: "POST", body: { id: d.id } }), tf("{name} signed out", { name: d.name })).then(load) }, "Sign out"))))
      : h("p", { class: "empty" }, "No phones paired yet.");
    fill(body,
      step(1, "A strong password", pw),
      step(2, "Let other devices connect", h("label", { class: "row check-row" }, toggle, h("span", {}, "Allow access from phones and other computers")),
        !r.strong ? h("p", { class: "small muted" }, "Set a strong password first.") : null, restartNote, stillOpen),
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
// (An iPad calls itself a Mac, but has a touch screen: no Mac does, #600.)
const IPAD = /iPad/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
const IOS = IPAD || /iPhone|iPod/.test(navigator.userAgent);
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
