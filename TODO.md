# To do

Two lists: things only you can do (outside the code: accounts, settings, hardware), and what
Claude works on next. What's shipped is in [CHANGELOG.md](CHANGELOG.md); manual tests on real
hardware are tracked in `testing/` (`python tools/real_world_tests.py summary`), not here.

## For you (outside tasks)

- [ ] **Windows code signing:** apply to the SignPath Foundation (see
      [docs/code-signing.md](docs/code-signing.md)). Once accepted, add the repository variable
      `SIGNPATH_ORGANIZATION_ID` and the secret `SIGNPATH_API_TOKEN`; releases are then signed
      and Windows stops warning about craft-conductor. It's also the fix for #206 (Smart App
      Control blocks unsigned programs on new Windows 11 PCs).

## For Claude (next work)

The numbers are names that pull requests and issues refer to ("roadmap 47"); the order below is
the priority.

### Next, in order (decided 2026-11-30)

Nothing queued: 33 and 42 went out in 0.31.0. Next comes the 0.31.0 real-world test run;
then pick from the parked items, or from what testing and issues bring up.

### Planned (added 2026-12-10, order not decided)

- **57** Modded servers offer updates instead of applying them (a two-option switch on New server).
- **58** Inventory manager: see every inventory and container, find hidden stolen items, put
  things back.
- **59** New server: **Common choices** (keep inventory, sleeping, PvP, mob griefing...).

### Parked

Not planned now; their plans are kept below.

- **17** Scripting hooks and API tokens: only if users ask for it.
- **20** Translated user manual.
- **46** Research: wake on request.

Dropped (2026-11-29): 12 (players' bases and web map pins on the map), 19 (Velocity proxy
networks), 21 (servers on hosting sites), 24 (one dashboard for several computers), 30 (native
Bedrock servers: Geyser already lets Bedrock players join), 51 (recent servers in the left panel:
it made the panel busier), a store phone app (the installable web app does the job), and 49's
dinosaur game; 55 (Report a bug and GitHub links in the left panel: Help has them, 2026-11-30);
44 (a modded server helper: New server's guide and the one mod list cover it, 2026-11-30).

Done since the last tidy: 33 (help beside the page) and 42 (readability pass), #374, released in 0.31.0; 40 (cloud backups, #373); the bugs found testing 0.30.7 (#354–#361, #332, #306), 45 (the
Schedule page, #370), 43 (the first-time guide and the one mod list, #371 and #372); 39 (choose where files are kept), 48 (hand downloads found in
Downloads, 0.29.0), 52 (the website), 56 (#254, 0.30.6). On main for 0.31.0 (merged 2026-11-29):
37 webhook help link and 50 server icon (#336); 49 setup steps, 53 make a modpack and 54 no load
check for a pack's own mods (#337); 47 players' ping (#338, with #341 and #342); 38 clean
uninstall (#352); and the Forge 1.20.3 fix (#343).

## Plans (details to start from)

Written down so the work can start without re-deriving it. The house rules in AGENTS.md apply to
all of them: manual (and wiki screenshots when a screen changes), CHANGELOG, translations
(`webui/i18n/*.json`), tests, a security then efficiency review, then PR, CI, merge, release.
Small items are grouped into one release to pay those costs once. Inspect the current code
before choosing an implementation. "To decide" marks details not settled yet: ask, don't assume.

**17. Scripting hooks and API tokens** — medium. Parked: only if users ask for it.
- Hooks: per server in `craft-conductor.toml` `[hooks]` (on_start, on_stop, on_join, on_leave, before_update,
  after_update, on_crash) = a script path inside the server folder (no shell strings; run with
  `subprocess.run([path], env=...)`, the event as environment variables such as CRAFT_CONDUCTOR_EVENT,
  CRAFT_CONDUCTOR_PLAYER; a timeout; output to the log). Owner-only to set (Settings → Hooks), never from a
  paired phone. Players' names must be validated before they go into env (they already are, by
  NAME_RE).
- API tokens: Craft Conductor settings → API tokens: make/revoke named tokens with a role
  (viewer/helper/owner-lite), stored hashed like paired devices (`webauth.Devices` pattern), sent
  as `Authorization: Bearer`. Same `device_allowed` rules; rate limit; list last used. Reuse the
  people and roles of 29 (0.28.0). Document the API (a Power users wiki page).

**20. Translated user manual** — large (mostly text). Parked.
- `manual.md` split by `## ` sections already (wiki). Add `manual.<lang>.md` for each language in
  `webui/i18n/` (machine-made, marked as such), served by language like `i18n/*.json`; the
  in-app manual picks the page language; the wiki gets per-language pages
  (`packaging/wiki.py`). "A way for people to fix translations": a "Suggest a better
  translation" link to a GitHub issue form with the section and language filled in.

**33. Contextual help in a collapsible right-side drawer.**
- Goal: pressing Help in a page/section opens that specific section's help in a drawer
  sliding in from the right, keeping the current task visible.
- Map each Help entry point to the corresponding manual section. Reuse the maintained help
  content instead of duplicating it; provide general help as a fallback where needed.
- Add an obvious control to collapse the drawer back to the right. Opening/closing it must
  preserve the current page, unsaved form values, selections, and scroll position.
- Make the drawer usable on small screens and with a keyboard/screen reader: meaningful
  labels, appropriate focus handling, Escape to close, focus returned to its trigger, and
  reduced-motion support. The Mod manager's drawer (`mod-manager-drawer` in `app.js`) is a
  starting point.
- Acceptance: Help opens the correct section from each supported context; collapse returns
  to the same work state; keyboard and mobile users can open, read, and close it reliably.

**40. Backups to Google Drive, Dropbox, OneDrive and iCloud Drive.**
- Much of it works already: the backups folder (**Craft Conductor settings → Folders**, item 39)
  can be a folder OneDrive, Dropbox or Google Drive syncs, and **Also copy every backup to** keeps
  a second copy anywhere.
- Decided (2026-11-29): **rclone for every service**, no S3 code of our own (S3 by hand means
  SigV4 signing, multipart uploads over 5 GB and list/delete, all in the standard library).
  - Craft Conductor downloads rclone itself like Java and playit.gg: a pinned version checked
    against rclone's published SHA-256 sums (MIT license: THIRD_PARTY_NOTICES.md).
  - S3-style storage (AWS, Cloudflare R2, Backblaze B2, Wasabi, MinIO): a form (endpoint, bucket,
    keys); the keys reach rclone through environment variables, never its command line.
  - Google Drive, Dropbox, OneDrive: rclone's browser sign-in, set up on the computer itself.
  - iCloud Drive: not through rclone (it keeps asking for Apple's two-factor code); its synced
    folder works already.
  - Scope: copy every backup to the cloud after it's made, keep the newest N there, and restore
    from the cloud (download, then the usual restore).
  - rclone's config holds sign-in tokens: in Craft Conductor's folder, readable by the account
    only, never logged, in an export only locked like the other secrets. Run as an argument
    list, never a shell.

**42. Readability and basic-operation review.**
- Go through the app's text and the websites (the invite page, the wiki, the website): plain
  words, short sentences, names that match the buttons, and that each page's main task works.

**46. Research: wake on request.** Parked.
- Can a stopped server start when a player tries to join (a small listener on the server's port
  that shows "starting, join again in a minute" in the server list, then hands the port over)?
  Look at how existing tools do it, the Minecraft status/handshake protocol, Bedrock, and the
  start time of big modpacks. Report before building.

**57. Modded servers: offer updates, never apply them by themselves** — medium.
- Today (read in the code 2026-12-10): **Auto-update** (`updates.auto_upgrade`) is on by
  default for every server. A modded server made on **Newest release** (`strategy =
  "latest-compatible"`) moves to a newer Minecraft by itself once the loader and every mod support
  it, and moves its mods and its loader build to their newest builds. A server on a version the
  person picked (`mods-only`) keeps its Minecraft, but its mods and loader build still update by
  themselves. A modpack server holds its Minecraft, its loader build and the pack's own mods, but
  mods added on top still update by themselves. Starting a stopped server by hand updates it
  first (`daemon.py`, the `auto_upgrade` branch of start).
- Decided: on every non-vanilla server (Fabric, Forge, NeoForge, Quilt, Paper/Purpur plugins, a
  modpack), updates are **offered, never applied** unless the person chooses otherwise. Vanilla
  stays as it is now (updates itself).
- New server, step **2. Minecraft version**: under the version dropdown, a two-option switch that
  looks like the Dashboard's **Activity / Console** switch (reuse `fieldset.cc-style-switch`
  from `consolePanel` in `app-cards.js`: a pair of radios, keyboard and screen reader ready):
  **Ask me first** (default, selected) | **Update by itself**. One short line under it says
  what the choice does. Shown only for non-vanilla server types and modpacks; vanilla doesn't
  show it. Fix the step's info tip ("Newest release moves up once every mod supports the next
  version...") to match. The step's summary line (collapsed step) names the choice.
- **Ask me first** writes `auto_upgrade = false`. The update check still runs every
  `check_interval`, and an update found is offered: the bell (once per new set of changes, as
  `daemon.check_for_updates` already does), the Dashboard's updates line, and the Updates page,
  where **Update** applies it (backup, test start, roll back, as now). It covers Minecraft, the
  loader build and every mod: nothing moves until **Update** is pressed. Check the start-by-hand
  path and the scheduled restart don't apply anything either.
- **Update by itself** writes `auto_upgrade = true`: today's behaviour.
- The server's **Settings → Updates** gets the same switch in place of the **Auto-update**
  checkbox (for modded servers; vanilla keeps the checkbox).
- `craft-conductor setup` (CLI): the same default for modded servers, and a flag to choose.
- To decide: existing modded servers that have **Auto-update** on. Recommended: don't flip them
  silently; after the update that brings this, the bell says once "Modded servers now ask before
  updating. This one still updates by itself." with **Ask me first**.
- Tests: a modded setup writes `auto_upgrade = false` by default and `true` when chosen; vanilla
  never shows the switch and keeps updating itself; with it off, no path applies an update
  (timer, start by hand, scheduled restart); a browser test for the switch (keyboard, labels).
- Manual (**Creating a server**, **Updates**), Help, translations, CHANGELOG, a screenshot of
  step 2, real-world tests.

**58. Inventory manager: see, search and put back players' things** — large, in three phases
that ship separately.
- Goal: let an owner see every player's inventory and every container, find where stolen items
  were hidden, and put a player's or a container's things back after theft or griefing.
- Decided (2026-12-10): **no client mod** (friends would have to install it, and nothing here
  needs one). Phases 1 and 2 need **no mod at all**, so they work on every server type, vanilla
  too. Phase 3 is optional.
- Looked at: **ModPanel** (github.com/lighscent/ModPanel, GPL-3.0, early): a Paper/Spigot plugin
  with a web page to see and drag items in a player's inventory; no containers, shulkers,
  logging or roll back; it bundles Mojang's item pictures in its download (don't copy that).
  **InvView** (Fabric, a NeoForge port) and **Inventory EX**: open players' inventories and ender
  chests by command; no shulker contents. Loggers with roll back: **CoreProtect** (Paper plugin),
  **CoreProtectNeo** and **NeoProtect** (NeoForge), **Ledger**, **ChestLogger**, **MineTracer**
  (Fabric). Most are small or tied to one Minecraft version.
- **Phase 1: see everything** (no mod).
  - Read the world's own files with the standard library: players
    (`playerdata/<uuid>.dat`: inventory, armour, off hand, ender chest) and region files
    (containers: chests, barrels, shulker boxes, hoppers, dispensers, droppers, furnaces...;
    entities that carry things: chest minecarts and boats, donkeys, mules, llamas, item frames)
    in every dimension. Nested: shulker boxes and bundles held as items (the
    `minecraft:container` / `bundle_contents` components from 1.20.5, `BlockEntityTag` before).
    An NBT reader (gzip, zlib, struct) and an Anvil reader. Region files saved with LZ4 (the
    `region-file-compression` setting) can't be read with the standard library: say so.
  - A running server's files are behind what's in memory: `save-all flush` first (as backups do),
    or read the newest backup. Index in the background and keep the index per region file until
    that file changes; never read a whole big world per request.
  - Page: a large Minecraft-style grid (rows of 9, hotbar, armour, off hand). Clicking a shulker
    box or bundle opens it inside the grid. Hover or focus shows the name, count, custom name,
    enchantments and damage. Lists: **Players**, **Containers** (by dimension and place).
    Keyboard and screen reader: every slot is a button with its item as its label.
  - Item pictures: from the Minecraft client file Mojang offers for that version, downloaded to
    this computer and checked against the SHA-1 in Mojang's version manifest, and a modded item's
    picture from its mod file on the server. Never bundled with Craft Conductor or sent anywhere.
    Flat pictures first; blocks drawn in 3D later. An item without a picture shows its name.
- **Phase 2: find hidden stashes and put things back** (no mod, backups as a time machine).
  - **Search** every player, ender chest and container (shulkers inside them too) for an item,
    a custom name or an enchantment, with counts and places.
  - **What changed** between two backups, or a backup and now: per player and per container,
    what's gone and what's new; containers placed since (far from anyone's builds, underground,
    in the Nether, inside shulkers in ender chests); match what vanished from one place to what
    turned up in another ("32 diamonds left this chest; 32 turned up in a new chest at ...").
  - **Put back**: one container, or one player's inventory or ender chest, as it was in a
    backup. Live, through the server's own commands (`/item replace`, `/data modify ... Items`),
    with the item syntax of that Minecraft version (components from 1.20.5, NBT before).
  - To decide: a player who's offline (write their file while they can't join, or wait until
    they join and use commands) and a container in an unloaded chunk (`/forceload` for a moment,
    or only while the server is stopped).
  - Guard rails: the server's owner (and people allowed to manage the server) only; a backup
    before every put-back; **Undo**; every look-up of a player and every change in **Activity**,
    with who did it in the panel.
- **Phase 3 (optional): who did it**. Offer a server-side logger that fits the server's loader
  and Minecraft version (research which are kept up before building), read its SQLite database
  read-only (`sqlite3` is in the standard library) and show its history on the grid ("Steve took
  32 diamonds at 14:02"); roll back through the logger's own commands. Nothing on players'
  computers.
- Each phase: manual, Help, translations, CHANGELOG, screenshots, real-world tests (a real
  theft and put-back on a test server, vanilla and modded).

**59. New server: Common choices** — medium.
- A **Common choices** card at the top of the **Settings** step on New server: the handful of
  things most people change, as plain switches. Everything else stays in the full settings
  list below it.
- Recommended list (2026-12-10; the owner's research plus ours):
  1. **Keep items when you die**: `keepInventory` / `keep_inventory`.
  2. **One player can skip the night**: `playersSleepingPercentage` / `players_sleeping_percentage`,
     on = 1, off = Minecraft's 100.
  3. **Players can hurt each other (PvP)**: `pvp`.
  4. **Creepers and endermen change blocks**: `mobGriefing` / `mob_griefing`.
  5. **Fire spreads**: `doFireTick` before 1.21.11; from 1.21.11 there's no switch, only
     `fire_spread_radius_around_player` (off = 0; check what Minecraft's default is).
  6. **Phantoms** (players who don't sleep): `doInsomnia` / `spawn_phantoms`.
  7. **Monsters** (without switching to Peaceful): `spawn-monsters` / `spawn_monsters`.
  8. **Friends can build near spawn**: `spawn-protection` 0 (16 by default).
  - Not on the card, but added to the game rules list (World tools) and the full settings:
    **Raids** (`disableRaids` / `raids`) and **Wandering traders** (`doTraderSpawning` /
    `spawn_wandering_traders`).
- Game rules live in the world, not in `server.properties`: the setup spec gets `gamerules`,
  set through the console during the first start that setup already does, with the version's
  names (`worldtools.RENAMED`, `GONE`, `registry_names`). The result says if one couldn't be set.
- An imported world keeps its own game rules: the card shows only the `server.properties` ones,
  with a line saying the world keeps its rules and where to change them (World tools).
- After the server is made, the same card at the top of the server's **Settings** page, reading
  the live values while it runs.
- To verify first (found while planning): since 1.21.9 Minecraft no longer reads `pvp`,
  `allow-nether`, `spawn-monsters` and `enable-command-block` from `server.properties`; they're
  game rules now (`pvp`, `allow_entering_nether_using_portals`, `spawn_monsters`,
  `command_blocks_work`). `serverprops.PROPS` still writes them, so on 1.21.9 and later those four
  settings may do nothing. Check on a real 26.x server; if confirmed, file a bug and fix it
  before or with this (each setting goes to the right place for the server's version).
- Tests: each choice lands in the right place for an old and a new Minecraft version; an imported
  world's rules aren't touched; a browser test for the card. Manual, Help, translations,
  CHANGELOG, screenshot, real-world tests.

