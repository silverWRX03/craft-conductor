# Craft Conductor user manual

Craft Conductor (Minecraft server manager) sets up a Minecraft server on your own computer, keeps it running, keeps it and its mods up to date, and gets your friends' games ready to join. Everything happens in the **control panel**, a page in your web browser.

This manual is also inside Craft Conductor, and always matches the version you have. Craft Conductor is in beta: back up anything you can't afford to lose.

#### Help while you work

- **Help** at the top of every page, or **F1**, opens this manual's section for the page you're on. It opens beside the page, so you can read and work at the same time.
- **Contents** in it shows any other section. **Open the full manual** shows the whole manual.
- **›** folds it to a strip at the side; **‹** opens it again. **✕**, **Escape** or **Help** again closes it.
- On a phone it fills the screen: **Close** goes back to the page.
- The pictures give you a rough look at each screen. Press one to see it full size. They show example servers.

**Help** and **User manual** in the menu open the help topics and the whole manual over the page. **Close Help** or **Escape** goes back to the same place, with anything you typed still there.


## What Craft Conductor can and can't do

**It can:**

- create a Fabric, NeoForge, Forge, Quilt, Paper, Purpur or plain (vanilla) Minecraft server, with the right Java, mod loader and mods;
- keep it on the newest Minecraft **once every mod supports it**, making a backup before each update and rolling back by itself if the new version doesn't start;
- find mods and the mods they need, test a set of mods before you commit to it, and find which mod breaks a server;
- set up your friends' Minecraft (Minecraft Launcher, Prism Launcher, Modrinth App or CurseForge) with one invite;
- let you manage it from your phone or another computer, or run it on a Linux computer without a screen, or in Docker.

**It can't:**

- make your computer reachable from the internet on every network: friends outside your home need **port forwarding** on your router. Craft Conductor can ask the router to do it (UPnP) when the router allows it; otherwise the Help page shows how;
- make mods work together when their authors haven't; it can only tell you and wait for updates;
- download CurseForge mods whose authors block downloads by other apps (you download those yourself; Craft Conductor gives you the link);
- run your server while your computer is off; it isn't a hosting service. Bedrock players can join supported Java servers through Geyser (see Friends).

## Getting started

Want to look first? The [project website](https://silverwrx03.github.io/craft-conductor/) has **Try the demo** and **Download** (under **Menu** on a phone).

#### Install it

1. Download Craft Conductor from the [releases page](https://github.com/silverWRX03/craft-conductor/releases/latest): Windows, Mac (Apple silicon) or Linux.
2. Open the file. If Windows or your Mac stops it, see **If Windows or your Mac blocks it** below.
3. Craft Conductor opens in your browser. Press **Run my own server**, and the control panel opens in a new tab.
4. Read the notice (what Craft Conductor does and doesn't do) and accept it.
5. Sign in with the password `PASSWORD` (in capitals), then choose your own (see **Your password** below).
6. Choose where your files go (see **Where your files go** below). The usual places are fine.
7. Make your first server: the **New server** page walks you through it (see **The guided setup**).

> Joining a friend's server instead? Press **Join a friend's Minecraft server** in step 3, and see **For friends: joining a server**.

#### If Windows or your Mac blocks it

Craft Conductor isn't code-signed yet, so the first start can take an extra step.

- **Windows says it "protected your PC":** choose **More info**, then **Run anyway**.
- **Windows blocks it with no Run anyway button:** that's **Smart App Control** (on some new Windows 11 PCs). Open **Windows Security → App & browser control → Smart App Control settings** and turn it **Off**. Open Craft Conductor, then turn Smart App Control back **On** the same way.
- **Older Windows 11 can't turn Smart App Control back on** without reinstalling Windows. On those, use another computer instead of turning it off.
- **Mac:** the first time, a double-click doesn't open it (macOS says Apple could not verify it), because Craft Conductor isn't notarized by Apple yet. Right-click → **Open** doesn't get past that any more. Open **Terminal** (Applications → Utilities) and run the lines below, once. After that, double-clicking it works.

```sh
cd ~/Downloads
chmod +x craft-conductor-macos-arm64
xattr -d com.apple.quarantine craft-conductor-macos-arm64
./craft-conductor-macos-arm64
```

(If `xattr` says "No such xattr", that's fine: carry on.)

#### Your password

- The first password is `PASSWORD`. Craft Conductor asks you to change it right away.
- Choose a password (4 or more characters) or a PIN (4 to 8 digits). A PIN only works in a browser on this computer.
- **Your password needs** lists the rules and ticks each one off as you type.
- To use Craft Conductor from your phone or another computer, the password must be **strong**: 12 or more characters, with an uppercase letter, a lowercase letter and a special character (like ! ? # %). With remote access on, the list asks for that.

#### Where your files go

Craft Conductor asks once: **Where should Craft Conductor keep your files?**

- **Servers:** worlds, mods and settings.
- **Backups:** saved copies of your servers.
- **Exports:** servers packed up to move to another computer.

To keep one somewhere else (another drive, say), press its **Change…**, pick a folder and press **Use this folder**. **New folder…** makes one. On the server's own computer, **Browse…** opens your usual folder picker instead.

Then press **Use these folders**. You can change them later in **Craft Conductor settings → Folders** (see **Where Craft Conductor keeps things**).

#### Closing the tab

- **Closing the browser tab doesn't stop Craft Conductor.** Your servers keep running, and anything in progress (making a server, an update) carries on.
- To come back, open Craft Conductor again from its icon.
- To stop everything, press **Quit** at the bottom of the menu. Every server saves its world and stops first, one that's still starting too: that can take a minute or two.
- If closing the tab would lose something (an upload, unsaved settings, a half-filled form, a mod test's report), your browser asks first ("Leave site?").

### The guided setup

The first time, before you have a server, the **New server** page goes one step at a time:

- **Quick start:** pick a ready-made setup, or press **Custom setup →**. A ready-made setup fills in the first steps and skips to **World**.
- Then **Server type**, **Minecraft version**, **Mods** (only for a server type that runs them) and **World**.
- The last step, **Settings**, has **Your Minecraft name** (it goes on the whitelist, so you can join your own server), the Minecraft EULA and **Create my server**.

- A bar at the top shows which step you're on.
- **Next →** opens the next step. A finished step folds to one line with your choice and **Edit**. **Back** goes back.
- Don't want the guide? **Show all options** shows the whole page, and the guide isn't shown again.

When the server is made, its **Friends** page opens with three tips. Each one stays until you press **Got it**:

- **Works on any network** (next to playit.gg): how friends who aren't on your Wi-Fi get in.
- **Send to friends** (over the invite links): what to send them.
- **Help for this page:** **Help** at the top, or **F1**, opens the help for the page you're on.

To run the guide again: **Help → Guide me**, or **🧭 Guided setup** on the **Servers** page.

## Creating a server

Go to **New server**. It has two tabs: **Quick start** (a ready-made server in a few clicks) and **Custom setup** (choose everything yourself).

#### Quick start

Pick a starting point. It fills in the server for you, and you can create it straight away, or press **Customize version, mods or world →** to change anything:

- **Vanilla Minecraft with friends:** plain Minecraft, the newest version.
- **Smooth survival:** Fabric with performance mods (Lithium, FerriteCore, Krypton): less lag, the same game.
- **New lands to explore:** Fabric with Terralith (new biomes made of vanilla blocks) and performance mods.
- **Plugins (Paper):** a Paper server to add plugins to (add them in Custom setup).
- **A modpack:** opens the modpacks in the mod browser (see **Modpacks** below).

Their mods run on the server only, so friends join with plain Minecraft. The memory is set to suit the server, within what this computer has.

Right after a new Minecraft comes out, some of these mods may not have a version for it yet. The server then starts on the newest Minecraft they all support (step 2 says so), and moves up once they support the next one.

#### Custom setup, step by step

**1. Server type**

- **Fabric**, **NeoForge**, **Forge** and **Quilt** run mods.
- **Paper** runs plugins (Spigot and Bukkit ones too). **Purpur** is Paper with more gameplay settings.
- **Vanilla** is plain Minecraft.

**2. Minecraft version**

- **Newest release** is best for most servers. The server starts on the newest Minecraft its server type runs, then moves up only once every mod supports the next version.
- Pick a specific version to stay on it (mods still update).
- Tick **Show beta versions** to try snapshots and pre-releases. A world opened in one can't go back.
- Your mods never change the version or server type you pick. Craft Conductor finds builds of the mods for your choice, or tells you which one it can't find (see **When a mod can't be used** below).

> NeoForge and Forge can take a few days to support a new Minecraft. The note under the list says which version you'll get.

**3. Mods** (or plugins)

- **Download mods** opens the mod browser beside the form. Search Modrinth and CurseForge, read a mod's page on the right, tick the ones you want, and press **Add selected mods**.
- Mods that need other mods bring them along, from Modrinth or CurseForge. A mod found on both is installed once. If a mod with the same name is on your server from the other site, and it may be another mod, Craft Conductor asks first: tick it by itself, press **Add selected mods**, then **Add anyway**.
- **Runs on** narrows Modrinth mods by where they run (on the server, or on both the server and players' computers).
- **Local files** adds `.jar` files from your computer.
- **Required** mods must work on your Minecraft version, or the server isn't made. An optional mod that doesn't work is left out.
- **Test these mods** checks that they work together before you create the server.

The mod browser in detail:

- The results keep coming as you scroll. What you ticked, and where you were, stay put.
- Results with no build for your Minecraft version are hidden and counted at the top ("5 result(s) hidden"), and so are mods you already have ("2 already added, hidden").
- **Couldn't load more** has **Try again**. **That's everything** is the end of the search.
- With a keyboard, Tab through the results, or press **Load more** at the bottom.
- On a phone it fills the screen: the filters are under **Filters**, and **← Back to the list** closes a mod's page.
- Tick **Also show mods with only alpha/beta builds** to include less stable mods (with a warning).

**4. World**

- A new world: a seed, the world type, structures, and hardcore if you like. See **World generation & map preview** below.
- Or **Import a world**: a single-player save, or a world `.zip`, from any Java version.

Importing a world, Craft Conductor checks it first:

- A world that's open in Minecraft is refused until you choose **Save and Quit to Title** there (or close Minecraft).
- A world bigger than the free disk space is refused before anything is written.
- **A world from a newer Minecraft** than the server's could lose what the newer version added. The **World** card offers **Use Minecraft …** (the world's version), **Choose another world** or **Import anyway**.
- **A world played with mods** this server won't have loses their blocks and items. The **World** card says which: add them on the Mods card, **Choose another world**, or **Use it anyway**.
- Files that would land outside the world's folder, or that Windows can't have (like `NUL` or a name with `:`), are left out. The activity log says which.

**5. Settings**

- The server's name (shown in the multiplayer list), max players, difficulty, game mode, memory and port.
- Above 16 GB of memory, Craft Conductor offers **Aikar's flags** (Java settings that avoid lag spikes).
- **Advanced settings** has the rest of Minecraft's server settings.
- **Friends outside your home** picks how friends who aren't on your Wi-Fi join (see **Friends outside your home**).
- The whitelist starts **on** when the internet can reach the server. **Your Minecraft name** puts you on it, so you can join. With **Only friends at home**, it starts **off**.

**Where each mod goes**

- Every mod in the list has a tag: **Both** (the server and friends' games), **Server** or **Players** (friends' games only). Craft Conductor sets it; press the tag to change it.
- Mods that your server's mods need on players' computers are added by themselves.
- Every server gets an invite link for friends (see **Friends: playing with friends**).

#### Create it

Accept the Minecraft EULA and press **Create my server**. Craft Conductor downloads Java, Minecraft, the server type and the mods, then starts the server once to check it works.

- The page lists each step and ticks it off: **Getting Java**, **Downloading the mods**, **Downloading the Minecraft server**, **Starting the server once to check it works**.
- Below it, the page shows how to open your router for friends outside your home.
- When it's ready, the server's **Dashboard** (or its **Friends** page) opens.
- Some modpacks bring their own server settings, and those count over the ones on the setup page: the difficulty, the port, the seed. A message then lists each one that's different, with both values, and **Server settings** takes you to the page to change them. It also names the ones that page doesn't have (the difficulty, the game mode, `server-ip`, or a mod's own): those are in the file `server.properties`. If you leave the setup page before the server is done, the message comes when you next open the server in the same browser. Your whitelist choice always stays, and so does your port when the modpack's is already used here. The message also says when the modpack turns the account check (online mode) off, because anyone can then join with any name. A server keeps its own settings for remote control (RCON) and its own lists of operators, whitelisted and banned players.

**If it fails**, the page says why, and where the full report is saved. Change your choices and try again: setup comes back with all of them, also after Craft Conductor was closed in between. A world you chose to import is still chosen, and data packs a modpack brings for the world go into yours. Take the modpack off, or pick another one, and everything it brought goes too: its settings, scripts and mods, except files you've changed since, and its own world and data packs. The server gets a new world, or yours without them. A world you copied into the server's folder by hand is never written over: when another one goes there, yours is kept beside it (`world-old`), and a message says so. A data pack or another file that you put in the world's folder goes into the world you pick next; when that one has a file of the same name, yours is kept beside it (as `mine.zip.old`), and that's said too. Any other file of yours with the same name as one of the modpack's is kept too (as `a.toml.old`), and gets its own name back when you take the modpack off and try again. When a mod seems to be one that only players run, setup says why it stopped the server, and you choose: **Move … to players' mods** (your friends still get it) or **Leave … out** (nobody does).

#### Will the mods start together?

After each change to the mods, Craft Conductor downloads them and looks inside each file the way Fabric, Forge and NeoForge do: does every mod have the mods (and versions) it needs?

- While it checks, **Create my server** waits ("Checking that the mods start together…").
- When something wouldn't start, **Manage Mods** glows and the page goes to it. The mod's row is red and says what's wrong, for example "Iris 1.11.4 needs Sodium any 0.9.x version, but Sodium 0.8.9 is the one there."
- Fix it with the version that works when there is one (**Use Iris 1.10.9**), **Change version** or **Remove**.
- A modpack's own mods aren't checked (its maker did that), unless you took some of them out: then the whole pack is checked, so a mod that needs one you took out is flagged before **Create my server**. Mods you add on top are always checked.

#### When a mod can't be used

Craft Conductor looks for each mod (and each mod it needs) on Modrinth and on CurseForge. If only the other site has a build for your choice, it comes from there, and its row says **from CurseForge** (or **from Modrinth**).

If neither site has one, **Manage Mods** glows orange, and the mod's row says **Dependency unavailable** (or **No Forge build for Minecraft …** for the mod itself), and which mod needs it. Craft Conductor never changes your server type or Minecraft version by itself. Instead, the row offers what would work:

- **Use NeoForge** (or **Use Fabric** …): another server type that has the mod.
- **Stay on Forge: use its datapack:** when the mod has a datapack build, it goes in the world instead. A datapack needs no other mods, and players don't need it.
- **Use Minecraft …:** another Minecraft version that works. It asks first, then checks your other mods again.
- **Choose another Minecraft version**, or **Remove** the mod.

**Changing the server type or Minecraft version** checks your mods again. If one can't be used, the page goes to **Manage Mods** and the button glows until you open it. **What changed** at the top says which mods came or went, and why.

#### Modpacks

1. Press **Modpacks** (or **A modpack** under Quick start), and pick **Modrinth** or **CurseForge** as the source. CurseForge needs an API key; the browser asks for one the first time.
2. Pick a pack, choose its version and press **Use this modpack**. A big pack takes a while to load.
3. Setup comes back with the pack's Minecraft version, server type, mods and configs.

- **The pack's mods stay at the pack's exact files**, so players on the real pack can join. Only a new version of the pack changes them. Mods you add yourself still update. **Change version** in Manage Mods can free a pack mod.
- **The server type stays at the pack's build** too (NeoForge 21.1.109, say), because a newer one can refuse players on the pack.
- **Manage Mods** lists the pack's mods, marked with its name. **Remove** leaves one out, with **Undo** for a few seconds. **‹ Back to setup** (or **Escape**) goes back.
- **Mods only players run** stay off the server and go in friends' download. A Modrinth pack says which ones they are. For a CurseForge pack, Craft Conductor compares it with the pack's official server pack, or asks Modrinth about each mod.
- **A Modrinth pack's mods from other sites** (GitHub or GitLab): the server downloads them by itself. Friends get a link to each, to download it themselves: the **Friends** page lists them under **What friends get**. To save your friends that, download the file and add it under **Players** on the Mods page: Craft Conductor then hands it to them with the rest.
- A mod with only beta or alpha builds gets the same kind of build the pack uses.
- **A pack mod that's gone from Modrinth** (its maker deleted it): the server gets the file the pack lists for it. Friends get that file too. If it can't be downloaded either, the server is set up without that mod, and the activity log names it (an update of the pack says so in its message). **One that's gone from CurseForge** can't be downloaded any more: the server and your friends go without it, and the setup page and the activity log say so. A pack is always set up on its own Minecraft version: if it can't be, setup says why and doesn't look for another version.
- **A failed setup opened again** keeps the pack's mods you removed.

#### World generation & map preview

Under the new world's settings, **World generation & map preview** opens beside the form. Look at a world before you make it:

1. Tick **World generation mods** if you like (they're added to the server's mods).
2. Type a **seed** (or press 🎲 for a random one), pick the world type and a map size.
3. Press **Preview map**. Craft Conductor makes the world in a private server on this computer (nobody can join it), with your mods, and draws it from above. North is up, one pixel is one block, and ★ is the spawn point.

- **Move around:** drag to move, and scroll (or press **+** and **−**) to zoom. **⌖ Back to spawn** brings you back.
- **A checkered area** is land that isn't made yet: press **Make this area**, or tick **Keep making the map as I move**.
- **Show Points of Interest** marks villages, temples, outposts, strongholds and the like (point at one for its name and coordinates). The first time for a world, it warns that this shows what players would normally find by exploring: **Keep Hidden** leaves the map clean.
- **Use this seed** makes a seed the server's. **Earlier maps** keeps the seeds you've looked at.
- **Compare 10 seeds** makes maps of 10 random seeds side by side, so you can pick the one you like. It takes a while, and the computer works hard meanwhile. **Stop comparing** keeps the maps made so far.
- The first map takes a minute or two (Minecraft and the mods are downloaded); the next ones are quicker. **Stop** cancels it.
- Maps need Minecraft 1.18 or newer, and aren't made for modpacks or imported worlds.
- If a map can't be made, it says why. The private server's log is kept as `last-failed.log` in the `previews` folder of Craft Conductor's own folder (`.craft-conductor`) until Craft Conductor restarts.

#### Mods you download by hand

Some CurseForge authors don't let other apps download their mods. When your server needs one, **Manage Mods** glows and lists them: "The owners of these mods require you to download them directly from CurseForge."

1. Press **Download from CurseForge ↗** next to each mod. It starts the download of the exact file the server needs.
2. Craft Conductor finds the files in this computer's Downloads folder by itself, and marks each one **✓ loaded**. (Or press **Load downloaded mods** to pick them yourself.)
3. **Create my server** waits until they're all in.

- **Saved somewhere else?** Press **Choose the folder…**, open the folder, then press **Always look here** or **Just this time**. **Craft Conductor settings → Folders** lists the folders it looks in.
- **On a phone or another computer**, files download to that device: press **Load downloaded mods** or drag the files onto the section.
- Craft Conductor only looks for the files it's waiting for, by name, and keeps a file only when it matches CurseForge's checksum. A file with the right name but other contents is marked **wrong file**: download it again.
- For a server that's already made, a panel opens with a **Download ↗** link for each mod. Drag the files onto **Drag mods that were downloaded here** at the bottom of the panel. The Updates page's **Manual downloads needed** card opens the same panel (**Download them by hand**).
- While a new server is being made, setup waits for them ("Waiting for 2 mod(s) to be downloaded by hand") and carries on by itself once they're in. **Stop setting up** stops it instead.

### On another computer (Linux, over SSH)

A spare PC, a home server or a Raspberry Pi 4 or 5 (64-bit) can run your servers without a screen.

1. On **New server**, open the **Headless install** tab.
2. Type its address (for example `192.168.1.50`) and a normal user name on it (not root), and press **Connect with SSH**.
3. A terminal opens: type that computer's password when SSH asks (the first time, answer `yes`). Craft Conductor never sees the password.
4. When it finishes, it shows that computer's control panel address and a one-time password. Open it and choose your own password.

See also the [headless guide](https://github.com/silverWRX03/craft-conductor/blob/main/docs/headless.md) and [Docker](https://github.com/silverWRX03/craft-conductor/blob/main/docs/docker.md).

**A rented server (a VPS)** works the same way: type its internet address, and Craft Conductor ticks **Rented VPS (keep control panel private behind SSH tunnel)**. Its control panel stays private, and you reach it through SSH: press **🔐 Open an SSH tunnel** (keep the window open), then **Open its control panel**. Open the Minecraft port in the server's firewall (the page shows the command). The [rented servers guide](https://github.com/silverWRX03/craft-conductor/blob/main/docs/rented-server.md) covers what to rent, firewalls and keeping it safe.

## Messages

Everyday messages ("Saved", or what went wrong) appear at the **top of the screen** for a few seconds; click one to dismiss it. When Craft Conductor needs an answer (use Aikar's flags? install a craft-conductor update? a mod test finished), it asks in the **middle of the screen** with the page blurred behind, and waits until you choose. A long mod test shows its progress at the top while you keep working.

**Missed a message?** The **bell** at the top right of every page (🔔, **Messages**) keeps the last 100, newest first, each with its time and the server it was about (or "Craft Conductor"). It has the everyday messages at the top of the screen, the notices that stay there (**Undo**, **Mod test finished**, an update available, being installed from another device, or installed), the browser notifications this browser showed (**Notifications**, below), the phone notifications this device got (**Phone app**), and, for Craft Conductor's owner, the servers' messages that go to Discord and phones (a whitelist turned on, Geyser set up), even when neither is set up. Each message is kept whole: a long one (a Java error) scrolls. A red dot on the bell means some are unread, and opening the list marks them all read; new ones are marked **New** until then. **Clear** empties the list. With the keyboard: Tab to the bell, Enter opens the list, Tab moves through **Clear**, **Close** and the messages, and Escape closes it and goes back to the bell. Questions that wait for an answer aren't kept, nor the password of an export.

The list is kept in this browser, for the person signed in: it's still there after a reload or a restart of Craft Conductor, and each phone or computer has its own. Only one person's list is kept in a browser at a time: when someone else signs in here, they start with an empty one (and the one before is removed), and **Sign out** clears it. When you change what someone you invited may do on a server, what they were told about it goes from their list.

Questions you'll meet again and again ("Stop the server?", "Quit Craft Conductor?", "Update to Minecraft …?", mods with only beta builds, Aikar's flags) have a **Don't ask me again** box, and notices you've read (online-mode is off, a mod test takes a while, closing the tab doesn't stop Craft Conductor) have **Don't show again** or **Got it**. Craft Conductor remembers that in this browser; **Craft Conductor settings → Sounds & notifications → Warnings → Show all warnings again** brings them all back. Questions about deleting or replacing things always ask.

**Warnings about this computer** show in a strip at the top of every page while they last: little disk space left on the drive with a server or its backups (under 10 GB, and in red under 3 GB), the CPU busy (90% or more) for five minutes, the computer almost out of memory, or the running servers given more memory than the computer has. Each says what to do. Craft Conductor looks every minute; each warning is also written to the log and sent to phones with notifications on, once when it starts (and again only after it has gone away, at most every six hours). **Hide** hides it on this page until it changes.

## Your servers

**Servers** lists every server with its state, version, players and port: **Start**, **Open**, **Delete**, and **Folder** (on the server's own computer). While another program has one of a server's files open, **Delete** deletes nothing and names the file; if it does stop halfway, the server stays on the list as **unavailable**, and **Delete** there deletes the rest. **Import a server...** adds one exported from another computer: it lists the exports in the exports folder (copy the export from the other computer there), each with **Import**, so nothing has to be uploaded; **Another file…** picks one from anywhere else. If a server with the same name is already here, the imported one is named "Name (2)" (then (3), and so on) so the two cards can't be mixed up; rename it in Settings if you like. When an import is refused (for example, not enough free disk space), the reason stays in a red notice above the list until you press **Dismiss**.

Under the list: how much memory the running servers are given, out of this computer's. Starting a server that would take more than the computer can spare (keeping 1.5 GB for everything else) asks first, with **Start anyway**: servers that together are given more memory than the computer has slow right down or crash.

### Modded single-player games

Below the servers, **Modded single-player games** sets up modded Minecraft for playing on your own, and keeps it up to date. Craft Conductor isn't a launcher: the game goes into the one you use (the Minecraft Launcher, Prism Launcher, the Modrinth App or CurseForge).

- **+ New single-player game:** a name, the mod loader (Fabric, NeoForge, Forge or Quilt), the memory for the game, and the Minecraft version: a fixed one, or **The newest one all the mods support**. Search Modrinth and **Add** mods (only mods that run on players' computers are listed, more as you scroll down); mods they need are added by themselves. **Make the game**.
- **Manage Mods** (in **Edit**) checks that the mods start together, the same check as for servers (see **Mods → Change version, and will they start?**): a mod that wouldn't start is red, with a version that works when there is one and **Change version**. **Install…** and **Check for updates** say so too, and the game isn't put in your launcher until it's fixed.
- **Install…** shows what goes in, then **Put it in my launcher** opens the same page friends use to join a server (in a new tab, on this computer): pick your launchers, and add shaders or resource packs if you like.
- **Check for updates** lists what an update changes (Minecraft, the loader, each mod), and **Update it in my launcher** brings it in. With **the newest one all the mods support**, the game moves to a new Minecraft once every mod is ready for it; until then it stays where it is and the mods still get their updates. Your worlds are kept: only the mods change.
- **Edit** changes the name, mods, memory or Minecraft version (the mod loader stays once it's installed); **Delete** makes Craft Conductor forget the game. The game and its worlds stay in your launcher.

## Dashboard

**Start**, **Restart** and **Stop** are at the top of every server page. In the sidebar, the pages you use every day come first: **Dashboard**, **Friends**, **Players**, **Mods** and **Updates**. **Backups**, **Java** and **Settings** are under **Maintenance**, folded until you open it (this browser remembers whether it's open, and it opens by itself while you're on one of those pages). **Help**, **User manual** and **Craft Conductor settings** are at the bottom, above **Sign out**. The pages don't repeat their name at the top (the sidebar shows where you are; screen readers still hear it).

The Dashboard's top row has five cards: **CPU**, **RAM** (used / allowed), **Disk** (used / total on the server's drive), **Players** and **Performance** (see below). Hover over a card for the details (the CPU's cores, this computer's memory, free disk space). On a phone they form a grid of two. The **Live console** sits alongside **Connected Players** (see below) and **Runtime Parameters** (uptime, versions, mods, port) on a wide screen, with those details below it on a phone. Under the console are **🩺 Check my setup**, **🐢 Why am I lagging?** and, on the server's own computer, **🎮 Play on this computer**. Updates are on the **Updates** page, and friends asking to be let in on the **Players** page (with a red dot on **Players** in the sidebar). Stopping warns players and saves the world first. **Stop** (at the top of the page and on a server's card on the Servers page alike) asks "Stop the server?" only when players are connected, and stops at once on an empty server. **Restart** with players connected asks "Players online. Do you want to give them a minute warning and restart?": **Yes** says "Server restarting in 60 seconds" in game and restarts a minute later (pressing **Stop** during that minute stops the server instead), **No** leaves the server running. On an empty server it restarts at once.

**When something goes wrong** (the server crashed, or didn't start), the Dashboard says what happened in plain words, shows what Minecraft said, and offers the fixes Craft Conductor can do: **Remove** or **Switch off** the mod to blame (when other mods you picked need it, it names them and asks first, because they'd be removed too; **Stop showing ping** when it's Craft Conductor's own ping helper), **Add** the mods that others need (all that are missing at once; one whose file is gone from the mods folder is put back), **Give it more memory** when it ran out, **Let Craft Conductor pick the Java version** when one that's too old was chosen by hand (when a mod needs a newer Java than this Minecraft uses, it's named, to remove it or use another version of it), **Use a free port**, **Clear the address** when `server-ip` in the server's settings holds one this computer doesn't have (after a new router, say), **Accept the EULA**, or **Open Backups** when the world looks damaged. After a fix, **Start the server**: a mod you removed is off the server from that start, also when automatic updates are off. One that the server doesn't start without is put back and stays, also with updates, and a message says so; press **Remove** on it here once more to take it off for good. **Dismiss** hides the message.

### Connected Players

The **Connected Players** card on the Dashboard is a compact way to look after who is on, without leaving the page. The header says how many are on and how many the server allows (**14 / 30**). Each player has a row: a dot (they're online), their head, their name, a **role badge**, their **ping**, and a **Kick** button. With many players the list scrolls inside the card, so the Dashboard doesn't grow.

- **Press a row** to open the other actions: **Message** (a private message to that player; it types a console command, so only for those who may type console commands), **Make op** / **Remove op**, **Ban** and **More…** (the Players page). Press the row again, or press Escape, to close them. **Kick** asks first, like the other risky buttons, and has **Don't ask me again**.
- **Role badges** show only what Craft Conductor can tell for sure. **OP** is an operator from the server's `ops.json`; when the level isn't the usual 4 it says so (**OP 2**), and hovering over it says what that level can do. Nothing else is guessed: there's no MOD or group badge, because groups from a permissions plugin such as LuckPerms live in the plugin's own database, which can't be read reliably (or cheaply) from outside while the server runs. There's no "you" badge either, because Craft Conductor doesn't know which Minecraft account is yours.
- **Ping** is shown, in milliseconds with a word (good under 100, fair under 200, poor above) and a different mark for each, once the server can tell it. Someone who has just joined shows **—** for their first few seconds: Minecraft says 0 until it has measured them (about 15 seconds), and that isn't shown as "0 ms". After that a 0 is real (someone playing on the server's own computer). Minecraft doesn't share each player's ping with anything outside the server, so until you switch it on the card shows **—** with the reason in its tooltip (and under **Why no ping?** below the list, for touch screens).
- **Show players' ping…** (under the list; for people who may manage mods) switches it on for this server only. It asks first, saying what is added: a small helper of Craft Conductor's own, a plugin on Paper and Purpur or a mod on Fabric, Quilt, NeoForge and Forge, that only runs on the server. **Turn on** adds it the next time the server starts (the card says "Ping shows after the next restart.", then "Waiting for the server to report ping…" for a moment once it's running), and from then on the numbers follow every few seconds. Players install nothing and join exactly as before, with plain Minecraft or a modpack. The helper only reads each player's ping and writes it to one small file in the server's folder for Craft Conductor to read; it opens no port, adds no commands and doesn't fill the console. Craft Conductor never adds it to a server you didn't switch it on for. **Stop showing ping** (it asks first) takes it off the server again at the next restart, and the card goes back to **—**.
- **Which servers:** Paper and Purpur on Minecraft 1.17 or newer, Fabric, Quilt and NeoForge on Minecraft 1.20.2 or newer, and Forge on Minecraft 1.20.1 or newer. A server of another kind says why on the card: a Vanilla server can't run mods or plugins ("Minecraft doesn't share each player's ping without a mod or plugin, and plain Minecraft runs neither."), and a server with an older Minecraft says which version it needs. A snapshot, pre-release or release candidate such as 1.21.4-rc1 gets no helper either (some server types refuse to start with one), and the card says so ("Craft Conductor's ping helper doesn't run on pre-releases, release candidates or snapshots."). The helper is listed in **Manage Mods** (or **Plugins**) as **Craft Conductor Ping** with "Craft Conductor's own: shows players' ping"; it has no **Change version** or **Remove**, because **Stop showing ping** does that, and it isn't counted as one of your mods or as a file you added by hand. A file you upload under **Local files** (on the Mods page, or when making a **New server**) can't be named `craft_conductor_ping-…`: that name is kept for the helper, so rename the file. If the helper itself ever stops a server from starting, the Dashboard offers **Stop showing ping** for it (see **When something goes wrong** above), which takes it off at the next start. A newer Craft Conductor brings a newer helper by itself at the next start.
- **Whitelist** (under the list) opens a small panel: whether the whitelist is on, a switch to turn it on or off, the names on it with **Remove**, and a box to **Add** a name (1 to 16 letters, numbers or `_`, the same check as on the Players page). **Everything else is on the Players page →** links there.
- **Broadcast** sends a message to everyone online with the server's `say` command, up to 256 characters, in one line: line breaks and control characters are refused, like in the console. It appears in the console beside it.
- **Live:** the list follows joins and leaves within a few seconds, and roles and ping are read every few seconds with one light request for the whole list, not one per player. Rows are updated in place, so the open actions, the keyboard focus, the scroll position and the heads stay put. A screen reader hears who joined or left once, politely ("Mia joined."), not on every refresh.
- **People you invited:** a **Moderator** has Kick, Whitelist, Broadcast and Ban (Make op only if you gave them **Make players operators (OP)**; someone with only that has just Make op and Remove op here), a **Viewer** sees the list without any buttons. The server refuses them for a viewer, not just the page (see People and what they may do).

### Performance

While the server runs, the **Performance** card in the Dashboard's top row shows how well it keeps up: **TPS** (ticks per second; 20 is smooth, under about 17 players feel lag), with a small graph of the last hour where the other cards have their bar. Hover over it for what that means and, where the server reports it, **ms per tick** (under 50 keeps up). Craft Conductor asks the server now and then while the Dashboard is open (Minecraft 1.20.3 and newer, Paper, Purpur, Forge and NeoForge can tell). When it's behind, **What slows a server down** (under the console) lists the usual causes.

**🐢 Why am I lagging?** (under the console, while the server runs) watches the server for 30 seconds with Minecraft's own profiler, then looks through the saved world. The report says, in plain words, where each tick's time goes (mobs and other entities, machines like hoppers and furnaces, loading and making land, ...), which kinds cost most (cows, hoppers, a mod's machine; mods are named), and the busiest places by their coordinates ("around x 1208, z -392 in the Overworld: 410 in all (380 cow, ...)"), each with what to do about it. With the **spark** mod installed, its results also offer **Profile 30 s with spark** (**More detail**): a detailed report of what the server spends its time on, on spark's website, with a link to the latest. Craft Conductor also does this by itself when the server keeps falling behind while people play (at most once an hour), and tells you (on Discord too, if set up); switch that off under Settings → Updates.

### Check my setup

**🩺 Check my setup** (under the console on the Dashboard) checks what most often stops a server or keeps friends out, and says what to do about each: the server is installed and the EULA accepted, Java is there, the server's memory fits this computer, there's disk space, the port is free (or another program has it, or `server-ip` holds an address this computer doesn't have), accounts (online-mode), whether the server's mods work together (each mod file says which other mods, and which versions, it needs: the same check Fabric, Forge and NeoForge do before they start, so it finds a missing mod or a wrong version before the server refuses to start), the friends' download port and public address, the router's port forwarding, Windows Firewall, and whether Craft Conductor has an update.

- **Fix buttons:** where Craft Conductor can put something right itself, the check has a button: **Read and accept the EULA**, **Download Java 21 now** (or the version it needs), **Use N GB** (memory that fits this computer), **Delete old backups (keep the newest 3)** when the disk is nearly full, **Use a free port** when another program has the server's, **Clear the address** when `server-ip` isn't this computer's, **Turn it on (from the next start)** for account checks, **Use my public IP** for friends' downloads, **Ask my router (UPnP)** to forward the port, and **Let them through Windows Firewall**. Changes to memory, the port and accounts apply at the server's next start. The checks run again afterwards.
- **Windows Firewall:** it reads the firewall's rules (no administrator rights needed) and says whether the server's port and the friends' download port get through on the network you're on. Windows calls many home networks "public", and its own "allow Java?" prompt only ticks private networks, so friends on your Wi-Fi can be blocked even after Allow; answering Cancel there blocks Java altogether. **Let them through Windows Firewall** asks for permission once (Windows' administrator prompt, on this computer only), then adds rules named "Craft Conductor: …" for those ports on private and public networks, and removes Windows' block rules for Craft Conductor's own Java. When a port gets through only because of the rule Windows made for the Java program (it allows any port), the line says so, instead of reading like a rule for that port. When you **Delete** a server in a browser on this computer, its confirmation says when it has such a rule, and afterwards a question offers to remove the rule Craft Conductor made for its port (**Remove** or **Keep**; Windows asks for permission once); the rule stays when another server here uses the same port. Switching off a server's friend download (or stopping its links) offers the same for the friends' download rule once nothing shares it. **Check my setup** lists rules for ports nothing here uses any more (**Old Windows Firewall rules**) with a **Remove old rules** button that shows them first (if another copy of Craft Conductor on this computer uses those ports, press **Keep**). **Uninstall Craft Conductor…** removes every rule Craft Conductor made, with the rest (see Removing Craft Conductor). To remove only the rules, press **Remove firewall rules…** in Craft Conductor settings → About & updates, or run `craft-conductor firewall remove` (`craft-conductor firewall list` only lists them). You can see or delete the rules under Windows Security → Firewall → Advanced settings → Inbound Rules.
- **Test from the internet** (with the server running) asks ifconfig.co, an outside service, to connect to your public address on the server's port: the surest way to know friends outside your home can join. It runs only when you press it.
- **Report for a bug report** downloads a zip with the checks, versions, the server's settings and the ends of the logs, with passwords, keys, webhooks, invite secrets and players' IP addresses taken out. Look through it, then attach it to a [bug report](https://github.com/silverWRX03/craft-conductor/issues/new/choose).

### Playing on the same computer

**🎮 Play on this computer** (under the console on the Dashboard, in a browser on the server's own computer) sets up this computer's Minecraft for the server, the same way friends' Craft Conductor does: the right Minecraft version and mods, added to the launchers you pick, joining at `localhost`. Press it again after the server updates.

Before it starts, Craft Conductor says what running both on one computer means, with this computer's numbers:

- **Resource heavy:** the game and the server both take a lot of memory (RAM) and CPU. Craft Conductor adds up the server's memory, Minecraft's and about 3 GB for everything else; if that's more than the computer has, it says so, and both would lag or crash. Give the server less memory (Settings), choose less for Minecraft, or play on another computer.
- **Lag spikes:** when players join or the server loads new terrain while you're in an intense moment, the game can drop frames and the server can lag (TPS).
- **Heavy modpacks:** a heavy modpack (100+ mods) or a large public server (15+ players) strains a personal computer heavily and isn't recommended; Craft Conductor says how many mods the server has and how many players it allows, and flags 100+ mods.

The general warning has **Don't ask me again**; a memory shortage or a heavy server is always pointed out.

## Console

The console is the **Live console** on the server's **Dashboard** (there's no separate Console page; an old link to it opens the Dashboard, ready to type). It shows Minecraft's live output. The switch at its top right, **Activity / Console**, shows instead **Activity**: what Craft Conductor did for this server (starting and stopping it, backups, updates and problems), newest first. The command box is there either way, and this browser remembers which you chose. Someone you invited who may not read the console sees only Activity. Type a server command (without the `/`, e.g. `say hello`) and press **Send**; the up/down arrows recall earlier commands. One command at a time: a command with a line break or other control characters is refused (a line break would sneak in a second command). `stop` typed there, or an operator's `/stop` in the game, does the same as the **Stop** button: the server stays off until someone presses **Start** (or its running hours begin again), and Activity says who stopped it. Only when the server ends without being told to, that's a crash, and it starts again by itself (an operator's `/stop` counts as one too when the game rule that logs operators' commands is off: Craft Conductor can't see it then). **Logs folder** and **Crash reports**, at the top right of the Live console, open those folders (on the server's own computer).

## Players

Players online and players who have joined before: press a player to show **Kick**, **Op/De-op**, **Whitelist**, **Ban/Pardon** and **Ban IP** (press again, or Escape, to close them; the Dashboard's **Connected Players** card has the quick versions of these). **Search players** at the top narrows every list on the page to the names (and banned IP addresses) that match. The **Whitelist** card turns it on (only listed players can join) or off. **Add or manage a player** works for people who haven't joined yet. On a server where Bedrock players can join (Geyser and Floodgate), a Bedrock player's name is a dot (.) and their Xbox gamertag. While a server's Minecraft is **still running from before** (see Troubleshooting), the page can't show who's on, and nothing on it can be changed until that one has stopped.

**Asking to join:** when the whitelist is on, friends setting up with your invite can send their Minecraft name. They appear at the top of the Players page; while any wait, **Players** in the sidebar and the server's card on **Your servers** show a red dot with how many, for moderators too, and the bell says so: **Allow** adds them to the whitelist, **Ignore** drops the request. A browser notification can tell you too (Craft Conductor settings → Sounds & notifications → Notifications). Only someone with your invite can ask, and requests are limited.

**Player activity** (at the bottom of the Players page): who played over the **Last 7, 30 or 90 days**, with their time played, visits and when they were last seen, and a grid of the week, one square per hour, darker when more people are usually on (your computer's time). After a few days of play it names the **quietest time** (usually nobody on, preferring the early morning) and the busiest, and **Restart every day at this time** makes that the scheduled restart (the Schedule page). Craft Conductor notes each visit as players join and leave (in `.craft-conductor/activity.jsonl`, kept for 90 days); nothing is sent anywhere.

## Mods

A Vanilla server can't run mods, so it has no Mods page (it's back once the server is switched to a server type that runs mods). Installed mods with their versions: **Download mods** (the mod browser), **Local files**, mark a mod required or optional, **Remove** it (with the mods it needed, if nothing else needs them), and **Mod config files** to edit a mod's settings in the page (with colours for TOML, JSON, YAML and more; files reached through a link, such as a config folder shared between servers, are left out, so the editor never changes a file outside the server; a `.json` file may have comments in it, and one with a mistake isn't saved: the page says where it is). **Test these mods** checks a set of mods in a throwaway server, so your world is never touched; if they don't start together, **Find the culprits** adds them back a group at a time until it knows which ones clash. Changes apply at the next restart.

**One mod list.** Every mod is in one list, **Manage Mods**: the server's mods and the ones only your friends' Minecraft gets (a minimap, shaders). Each has a tag saying where it goes: **Server** (the server only), **Players** (friends' download only) or **Both**. Craft Conductor sets it from what Modrinth says about the mod, the mod's own file, or the same mod on Modrinth for a CurseForge one; when nobody says, it guesses **Both** and the tag shows a **?**. Click a tag to change it. A mod that only runs on players' computers, added with **Download mods**, goes to **Players** by itself. The filter at the top shows **All**, **Server**, **Players** or **Both**, and the Mods page counts each ("12 mods · 7 Both · 3 Server · 2 Players"). The mod browser searches every mod at once and shows each one's tag before you add it; **All sides** narrows it to one side.

**Change version, and will they start?** Every mod in **Manage Mods** (and in the setup page's list, a modpack's mods and single-player games) has **Change version**: click the version number on its row. It opens the mod's builds, newest first, under three buttons: **Show release builds** (always on), **Show beta builds** and **Show alpha builds**. A build that isn't made for the server's Minecraft version is marked "⚠ made for Minecraft …": you can still pick it, and the check below says whether it would start. **Use this version** holds the mod at that build: its row says **held at …**, and updates leave it there until you pick **Newest (updates by itself)** again. A held build that isn't made for a newer Minecraft keeps the server on its Minecraft version until you pick another. The server's own mods change with the next update; players' mods change at once.

After every change, Craft Conductor looks inside the mod files, the way Fabric, Forge and NeoForge do before Minecraft starts, and checks that each mod has the other mods, and the versions of them, it says it needs, on the server and on players' computers. It takes what the server type takes: NeoForge and Forge on Minecraft 1.21.1 also load mods made for 1.21 (Just Enough Items for 1.21.1 says so), and Craft Conductor counts them as fine there too. When one wouldn't start, **Manage Mods** glows and opens on that mod: its row is red, says what's wrong, and offers a version that works when Craft Conductor finds one ("Use Iris 1.10.9"), besides **Change version** and **Remove**. An update whose mods wouldn't start together isn't installed: the server keeps the mods it has and keeps running, and the update says which mod needs what.

**Mods only players run.** Some mods only run on players' computers (shaders, minimaps, menus) and can stop a server. Craft Conductor leaves them off the server when it can tell: Modrinth says so, a CurseForge mod is the same as one Modrinth says so about (found by its file, or its name), or a mod's own file says it needs another mod on players' computers only (Iris Search needs Iris there, and Iris needs Sodium). Such a mod is tagged **Players**, and goes in your friends' download instead, so players still get it (with the mods it needs). When one Craft Conductor couldn't tell about stops the server, because it reaches for parts of Minecraft only players' computers have, the Dashboard says which mod it was and why, and you choose: **Move … to players' mods** (off the server from the next start, and still in your friends' download) or **Remove** (off the server and out of their download). Craft Conductor never does either by itself: a mod with a fault can look the same, and blocks and items it added to the world go with it (a backup is made first; for a mod file of your own, make one yourself). When the server didn't start, it stays off until you choose; after a crash it restarts with the mod still on. A mod file of your own (one Modrinth and CurseForge don't know) is tagged **Server**; **Players** puts it with your friends' own files, and a file of your own tagged **Players** goes back to the server's mods folder (from its next start) with **Server**.

**Craft Conductor Ping:** when you've switched on players' ping (**Show players' ping…** on the Dashboard's **Connected Players** card, see above), **Manage Mods** (or **Plugins**) shows one extra row for Craft Conductor's own helper. It has no **Change version**, **Switch off** or **Remove**: **Stop showing ping** on the Dashboard takes it out at the next restart. It isn't counted among your mods and isn't checked as one of them.

**Known conflicts:** when other people found that mods on this page don't work together (on the same server type and Minecraft version), a warning says which, and how many people reported it. It comes from Craft Conductor's shared list of mod conflicts (see Craft Conductor settings → Connections → Mod conflicts). If your server starts fine, you can ignore it.

**Paper and Purpur servers (plugins):** the page is called **Plugins**. **Download plugins** searches **Modrinth** and **Hangar** (PaperMC's own plugin site; pick it as the source): tick plugins and press **Add selected**, and Craft Conductor keeps them updated with Minecraft like mods, checking each file (Hangar's SHA-256). A plugin Hangar only links to elsewhere is listed to download yourself. **Plugins you added yourself** (jars dropped into the plugins folder, or uploaded with **Local files**) can be **switched off** (kept as `.jar.disabled`), switched back on, or removed. Plugin settings are under **Mod config files** (the `plugins/<plugin>/` folders), with `purpur.yml`, `bukkit.yml` and `spigot.yml` from the server folder (Purpur's own settings are in `purpur.yml`).

**Make a modpack…** turns the server's mods into a file players open in their launcher (Modrinth App, Prism, CurseForge) to get the same mods: choose **Modrinth (.mrpack)** or **CurseForge (.zip)**, and press **Download**. The pack holds links to the mod sites only: no mod files, and none of your config files (some mods keep passwords or tokens in theirs). It goes on the same Minecraft version and server type as the server. A `.mrpack` says for each mod whether it runs on the server, on players' computers or both; mods only players run go in too. Each mod that can't go in is listed under **Not included**, with why, in the dialog and in the pack itself: a `.mrpack` can only link to Modrinth and a CurseForge pack only to CurseForge, so a mod only on the other site is left out; so are files you added by hand and datapacks. The button is there for servers that run mods (Fabric, Quilt, Forge, NeoForge) once they're installed.

**Saved mod lists:** **Save the current mods** under a name, and **Switch to it** later: the mods you had are saved first as "Before …", so you can always switch back. Craft Conductor offers to install the switched list right away (the server restarts after the countdown). **⬇** downloads a list as a file, and **Load a list from a file…** adds one, say from another server. The friends' extra mods are part of each list, with the beta or alpha builds you chose for them, and so is where each mod goes (**Server**, **Both** or **Players**). On a server made from a modpack, the pack's mods stay the pack's when you switch to another list and back.

## Updates

**Show why** checks builds for the selected Minecraft version and server type. Green means a release build is available, yellow means only early builds, red means none, and gray means compatibility could not be checked. A failed lookup never means ready. Local JAR files appear as unknown: identify them on **Mods**, or disable them before changing Minecraft versions. Updates to managed mods on the current Minecraft version remain available. Explicitly choosing a Minecraft version still respects the setting to wait for every mod.

If you chose a specific Minecraft version during setup, **Settings → Minecraft version** defaults to **Stay on this version (mods still update)**. **Check now** then checks only updates for the current Minecraft version. In **Show why**, use **Check Minecraft …** to prepare an update to the selected version, including its required dependencies. Return to Updates to review and apply it. This check does not install anything or change your update setting. To follow future compatible Minecraft releases, change **Minecraft version** in Settings.

Craft Conductor checks for updates by itself and applies them when it's safe:

- **Mod updates** for your Minecraft version are applied at the next restart.
- **A new Minecraft version** is only used once every mod supports it. Until then, **Show why** lists every mod in green (ready), yellow (ready, but only with an alpha/beta build) or red (no build yet), and the loader.
- Before an update goes in, Craft Conductor checks that its mods start together (see **Mods → Change version, and will they start?**). If they wouldn't, nothing changes and the server keeps running; fix the mod it names in **Manage Mods** and update again.
- Before every update Craft Conductor makes a backup; if the new version doesn't start, it rolls back by itself. Players get an in-game countdown first.
- If that backup can't be made (the disk is full, say), the update isn't done: the server keeps the version it has and is started again, and you're told why.
- If Craft Conductor is stopped in the middle of an update (the computer turns off or crashes), the next start puts the backup back before the server runs, so it never runs half-updated, and you're told. That update isn't tried again by itself: update from this page to try it again.
- While the server is being updated, what's in its folder can't be changed from the page: its whitelist, port and other game settings, players, mods' config files, its icon, and your own mod files. It would be gone again if the update has to be undone. The page says so; try again when the update is done.
- A mod file of your own isn't lost in an update. One you put in the mods folder after an update began that then failed, or was cut off, is kept there, switched off. So is one with the same file name as one of the update's files, and your own build of a listed mod that you put over its file: yours gets another name, like **name (2).jar**. And so is another build of a listed mod that came back with an older backup and that no backup's details know. The message says which ones; you can switch them on again on the Mods page.
- Once a month, Craft Conductor reminds you which mods are holding the server back, so you can decide to drop them. **Remove them and update** takes them off and updates; if that update isn't done, they stay.
- **Test it on a copy first** (when an update is ready) tries the update before it touches your server. Craft Conductor copies the server and its world, installs the update on the copy, and runs it for the time you pick under **Watch it for**. Nobody can join the copy.
- **Test the update** starts it. The report says whether the copy started (and how long that took), how well it kept up (TPS: 20 is perfect), how often it fell behind, and which mods wrote warnings or errors (open a mod to see its lines).
- **Update for real** then does the real update, with its backup as always. **Apply update ✓** means this exact update worked on a copy.
- If the copy didn't start, or stopped by itself, the report names the mod it blames, and the button becomes **Update anyway**. It's better to update or remove that mod first.
- A test needs free disk space for the copy, and makes the computer work harder while it runs. The copy gets less memory if the real server is running and memory is short (the report says so). The copy is deleted afterwards.
- **Settings → Test new Minecraft versions on a copy first:** automatic updates to a new Minecraft version are tested on a copy first. If the test fails, the update waits and you're told (on Discord too, if it's set up). Then test again, or update from the Updates page. Mod updates for the same Minecraft aren't tested this way.
- **Test a beta version** tries a snapshot or pre-release on a copy of the server. (When someone you've invited makes one, you get the copy: they don't see it.)

**Modpack:** a server made from a modpack (from this version of Craft Conductor on) remembers which pack and version it came from. **Look for a new version of the pack** lists the pack's newer versions for this server's Minecraft or a newer one (a version only for an older Minecraft isn't offered, and the card says how many: opening a world in an older Minecraft can damage it, so make a new server from that version instead); pick one and **See what changes** says which mods it adds, takes off or moves to new files, whether Minecraft or the server type's build changes (the server type stays at the pack's build), and what it leaves as you chose: a pack mod you removed stays removed, one you held at another build (**Change version**) stays there, a mod file of the pack's own that you switched off or removed on the Mods page stays off or out, and mods you added yourself are left alone. The friends' download follows the pack's mods for players the same way; a pack mod that you moved to **Players** goes from there too once the pack no longer has it. **Update the pack** then updates the server like any update (a backup first, the countdown, a test start): the pack's new config files and scripts go in too, except the ones you changed since the pack put them there (they're kept, and the message says which). Once the server has a world, it stays as you play it: the pack's own files for the world aren't used, only its data packs and its mods' settings (`datapacks`, `serverconfig`). The server's own settings (`server.properties`) stay as they are too, and the message says so; so do its lists of players. Only a server without that file gets the pack's settings, and the message and **Activity** name them. A port that's already used here isn't taken over: the server keeps the one it had in its newest backup, or gets a free one. If the new version can't be installed or doesn't start, everything is put back as it was, `craft-conductor.toml` included.

## Schedule

**Running hours:** choose **Use a schedule** and the server starts by itself when its hours begin and stops when they end; **No schedule** (the default) runs it from Start until Stop, and keeps the hours you set for later. On a computer each day is a rail: click an empty spot to add hours, drag a bar's ends in 30-minute steps, and click a bar or a day's name to open that day, with drum pickers for the times, **+ Add hours**, **Delete** and **Copy to other days**. On a phone the days are a list: tap one to open it. **Evenings & weekends**, **Copy Mon to weekdays**, **When my players are on** (from Player activity) and **Clear** fill it in quickly. **Next:** says when the hours next start or stop the server. Hours that run to midnight and on from midnight the next day are one stretch: the server isn't stopped in between. Times use this computer's clock and your 12- or 24-hour setting.

**When hours end:** **Wait for players to leave, up to** (10 minutes to 2 hours) holds the stop while anyone is online, and **Back up first** makes a backup before it stops. Players get the in-game countdown first.

**Starting outside the hours:** Start asks how long to keep it running: **For 1 hour**, **For 2 hours** (each says when it stops), or **Until I stop it** (it runs past the end of its hours until you press Stop).

**Maintenance tasks:** **Scheduled restart** on the days you pick (M T W T F S S) at a time, with **Skip if players are online**; **Scheduled backups** every hour to every 12 hours, or every day at a time. While a server stays off and nothing in it has changed since its last backup, no new one is made: it would only push an older one out. Both show as pins on the timeline (white: restart, green: backup). **Advanced (cron)** takes any cron expression (five parts: minute, hour, day of the month, month, day of the week; `30 5 * * 1-5` is 5:30 on weekdays). A backup and a restart at the same time both happen, the backup first; one that comes while Craft Conductor is busy happens as soon as that's done. **Save schedule** saves it all; **Reset** goes back to what's saved. The same settings are `[schedule]` in `craft-conductor.toml`.

**Start Craft Conductor with Windows:** schedules only run while Craft Conductor is open. On Windows, this starts it when you sign in, without opening a browser tab.

## Backups

A backup is a copy of the whole server that you can go back to. Craft Conductor makes one before every update by itself, and you can make one any time.

#### Make a backup

- Type a label if you like (say "before the castle"), then press **Back up now**. It works while the server runs.
- Craft Conductor keeps the newest 10 (change it under **Backups to keep**).
- To make them by itself, set **Scheduled backups** on the **Schedule** page. A server that stays off isn't backed up again until something in it changes.
- Backups go in the server's own `backups` folder. If you chose a folder for backups (**Craft Conductor settings → Folders**), they go there instead, in a folder named after the server.

#### The list

- Each backup is checked right after it's made: every file is read back. **✓ checked** means it can be restored. If something is wrong, it says what (and a message tells you). **Check** checks an older one.
- Each row says how many things changed since the backup before.
- **What was backed up?** shows what the backup holds, **what changed** (mods added, removed or updated, a new Minecraft, settings, config files, the world's size) and its check.

#### What goes in a backup

Under **Backup settings**, tick what your backups hold (the ones you make and the scheduled ones):

- **World**, **Mods and plugins**, **Mod and plugin configs**, **Player lists (ops, whitelist, bans)** and **Web map files (BlueMap, Dynmap)**.
- **Passwords, keys and IP bans** and **Logs and crash reports** (the logs show players' IP addresses). These two are *locked to this computer*.

Each backup also notes the Minecraft version, the mods, the server's settings and Craft Conductor's settings for it, so it can put the whole server back.

> Backups made before an update or a new world always hold everything needed to go back.

**The locked part:** only Craft Conductor on the computer, and the account, that made the backup can open it. Restored anywhere else, the backup brings back everything else, and the server keeps its own passwords, keys, IP bans and logs.

#### Restore a backup

Stop the server first, then press **Restore…** on a backup and choose:

- **Roll back the whole server:** it first lists exactly what it will undo, then puts everything back: the world, the mods, the configs and Craft Conductor's settings for the server. For a server made from a modpack, the pack's version goes back too. A mod file of your own goes back to where it was at the backup: with the server's mods or with your friends'. One the backup hasn't got is kept in the mods folder, switched off, and the message says which. When the backup is of another type of server (a Fabric server's, restored into a new Vanilla one, say), the server is the backup's type from then on, with its mods; the question before it says so. With an older backup that only has the files (and with `craft-conductor restore`), the settings stay as they are: a mod from the backup that isn't in the server's mod list any more stays on, but isn't updated by itself. The message names it; add it on the Mods page again to have it updated. (`craft-conductor restore` of a backup of another type of server puts the settings back too.)
- **Put back an area…:** undoes damage in one place (griefing, a creeper crater) and keeps the rest of the world as it is now. Type two opposite corners (the x and z numbers F3 shows in the game) and pick the Overworld, the Nether or the End. Blocks, chests, animals and villagers there go back to how they were; players' inventories don't change. It needs a backup that holds the world, with the dimension you pick (one from an older Minecraft is fine). The world is backed up first, so you can undo it.

Restoring is safe:

- The backup is unpacked next to the server first. The server is only replaced once that worked.
- A damaged backup, one that's too big for the free disk space, or one with a file that would land outside the server's folder is refused. The server stays exactly as it was.
- A roll back is done whole or not at all. If it fails (a settings file is open in another program, say), everything is put back as it was. If Craft Conductor is closed or the computer goes off in the middle of one, that's done at the next start, and a message says so. If nearly all of it was done, the message says that the roll back had finished.
- If a backup left something out (say the logs), the server keeps its own copy of it.
- Is a folder in the server's folder a link to another disk (the world, say)? Backups hold what it leads to. Restoring puts that back as an ordinary folder in the server's folder, and what's on the other disk stays as it is.
- A backup without the world or the mods still puts Minecraft's version back. When that's another version than the server has now, the question before it says what can happen: an older Minecraft can lose what the newer one added to the world, and mods for another version may not start.
- A backup of another type of server that has no details file (the `.json` beside it; copies made by version 0.31.4 or older in a second folder have none) is refused, and the message says which type it is of. Make a new server of that type and restore it there.
- A backup that was cut short (the disk filled up, or Craft Conductor stopped while making it) is never listed, and its unfinished file is removed.
- Backups made before Craft Conductor 0.15 only hold the files: **Restore the whole server** puts those back, and an update check then puts Minecraft and the mods right.

#### A second copy, somewhere safe

A backup on the same disk is lost if the disk breaks. Keep a second copy somewhere else:

- **Also copy every backup to:** a USB drive, or a folder that OneDrive, Dropbox or Google Drive syncs. Each backup is copied there too, in a folder named after the server, with its details (its settings and mod list), keeping the newest few. If the copy can't be made (the drive isn't plugged in, or is full), the backup is still made, and the message says why there's no copy. (Two servers with the same folder name each get their own: `Survival` and `Survival-2`.) When you delete a server, its copies there and in your cloud stay, and a new server with its name gets a folder of its own. Only copies that this server made are ever deleted to keep the newest few: after you set it up again on a new computer (with version 0.31.5 or later), the old computer's copies stay, in the same folder and in your cloud's list below. Delete them yourself when you don't need them any more.
- **Your cloud:** connect one first in **Craft Conductor settings → Folders → Cloud backups** (Google Drive, Dropbox, OneDrive or S3-style storage). Then Backup settings show **Also copy to** your cloud, and **Copies to keep there** (older ones there are deleted).

With a cloud connected:

- Each new backup is copied there in the background, one at a time, into a folder named after the server inside `Craft Conductor backups`, with its details (its settings and mod list), so one brought back restores the same way as the original.
- The **Cloud** column shows each copy: **Uploading** (with how far it got), **Waiting**, **In Google Drive** (or your cloud), **Not kept there** (its copy there was deleted to keep **Copies to keep there**), or **Not copied** with the reason and **Try again**.
- Copies that still wait when you quit Craft Conductor, or when the computer goes off, go on by themselves soon after you open it again; one that was under way is made again from the start. **Not copied** stays there too, until you press **Try again**.
- **Copy now** copies an older backup.
- The **In** your cloud card lists the server's backups there. **Cloud only** ones have **Download**: it puts the backup back in the list, so you can **Restore…** it. The next clean-up of old backups leaves it there; it goes once as many new ones as are kept have been made.
- If the cloud sign-in stops working, backups are still made on this computer, and the bell tells you. After you sign in again, new backups are copied by themselves; for each one that says **Not copied**, press **Try again**.
- After you move the servers folder (**Craft Conductor settings → Folders**), a server's copies are still its own, in the cloud and in the folder above.

> Moving the server to another computer? Backups are for this computer. Use **Export server…** (at the bottom of this page, or **Settings → Move to another computer**): it packs the server in one file, and you pick what goes in.

## Java

Each Minecraft version needs a particular Java. Craft Conductor finds or downloads the right one, and the **Java** page says which one this server runs on and why.

- **This server's Java** shows what Minecraft needs and what the server **Uses**: **Shared Java 21** (with the other servers that use it, for example "also used by Survival and Creative"), **Your own Java** at a folder on this computer, or **Nothing yet** with what will be downloaded at the next start (**Download Java 21 now** gets it straight away). **Run the server on** forces a version if a modpack needs one; "auto" follows Minecraft.
- **Shared Java:** Java that Craft Conductor downloads (Eclipse Temurin) goes into one folder for every server on this computer, so two servers that need Java 21 share one copy, downloaded once. The table shows each version's size and which servers use it, and how much sharing saves. **Update shared Java** gets new patch releases: they go in next to the old ones, and each server moves to the new one at its next start. A running server keeps the Java it started with until it restarts, and an older release is removed once no server runs on it. **Remove** deletes a version no server uses. On Windows, Java can't run from a folder named with letters outside your Windows language's (Japanese letters on an English Windows, say, as in your user folder): when Craft Conductor's folder has such letters, the Java it downloads goes in `C:\ProgramData\craft-conductor-java-<your account's id>` instead, a folder only your account can open. If that can't be made (another account made a folder of that name), it says so before downloading, and a Java you install yourself (from adoptium.net) is found and used instead.
- **Java already on your computer is used first.** Before downloading, Craft Conductor looks for Java you installed yourself (from Eclipse Adoptium, Microsoft, Oracle or your Linux distribution, in the usual folders, `java` on the PATH and `JAVA_HOME`). Each one is only asked its version (run with `-version`) to see what it is and what kind of computer it's built for: on an Apple silicon Mac, an Intel build you installed doesn't count. One that is exactly the version needed is used, and written into the server's settings so the choice stays fixed. **Found on this computer** lists them, with **Use this one**; **Look again** after installing another.
- **A newer Java is only used when you say so.** If only a newer Java is here (say Java 25 for a Minecraft that asks for 21), the page offers **Use Java 25**: most servers run fine on a newer Java, but some server types and older mods break on one, so it asks first. Choose "auto" to go back.
- Craft Conductor never changes your computer's own Java, or another server's choice. **Use the shared Java instead** switches a server from your own Java back to the shared one.
- **On Windows**, the first start on a new Java release can bring back Windows' "allow Java?" question, because the new release is a new program to Windows: answer **Allow**, or use **Check my setup → Let them through Windows Firewall**.
- **On a Mac with Apple silicon**, Minecraft 1.17 and older run on the Java for Intel Macs: there's no other Java 8 or 16 to download. It needs Apple's Rosetta. When Craft Conductor says that Rosetta is missing, open **Terminal** (Applications → Utilities), run `softwareupdate --install-rosetta`, and start the server again.
- **In Docker**, the shared Java lives in `/data`, so it survives image updates; Java on the computer running Docker isn't used inside the container.
- **Servers from before version 0.23** kept their own copy of Java in their `.craft-conductor/java` folder. That copy isn't used any more, and the Java page points it out with its size: delete the folder by hand to free the space.

## Settings

The server's version and upgrade choices, memory (with Aikar's flags above 16 GB), port, name and Minecraft's settings.

Nothing changes until you press **Save settings**. It stays at the bottom of the screen with **Cancel** (which puts back what's saved) while you scroll through the settings, and says when you have changes that aren't saved. Going to another page with changes not saved (the menu, another server, the browser's Back button) asks first: **Save settings**, **Cancel changes** or **Stay here**. Help and the user manual open over the page without asking.

**Minecraft version:** **Newest version your mods support** (recommended: it moves up once every mod works on the next one), **Only the newest version** (waits until every mod supports the very newest), or **Stay on this version** (mods still update). **Mod builds to use:** releases only, or betas and alphas too (less stable).

**Limits** (for several servers on one computer), from the next start:

- **CPU cores it may use:** **All** (the default), or a number: the server then only uses that many of the computer's cores, leaving the others for other servers and everything else. Not on Macs (macOS doesn't allow it).
- **Lower priority:** the computer serves this server after everything else when it's busy. Good for a server friends use now and then, next to your main one.

**PvP, monsters, the Nether and command blocks** (under **Advanced server settings**): from Minecraft 1.21.9 on, the world keeps these as game rules, and `server.properties` no longer decides them. The switches show what the running game uses, and a change works at once, without a restart. While the server is off they're greyed out: start it to see and change them. When an update takes the server from an older Minecraft to 1.21.9 or newer, Craft Conductor sets them in the game as `server.properties` had them, at the first start. **Spawn animals** and **Spawn villagers** do nothing any more from Minecraft 1.21.2 on, so they're greyed out there.

**Schedule:** the server's hours, scheduled restart and backups have their own page now (see **Schedule**).

**Server icon:** the picture players see next to the server in Minecraft's server list (`server-icon.png`). **Choose a picture…** takes any picture and makes it 64 × 64 (the middle of one that isn't square); **Remove** goes back to Minecraft's own. Minecraft shows a new icon from the next restart. The server's card on **Your servers** shows it too, and friends get it with their setup. People you invited can change it if they may change everyday settings.

**Discord webhook URL** (yours only): messages about the server (it's up, it crashed, an update is ready) are posted to a Discord channel. **How to make a webhook ↗** next to it opens Discord's own instructions: in Discord, the channel's **Edit Channel → Integrations → Webhooks**, then **Copy Webhook URL** and paste it here.

**Web map:** a live map of the world that you and your friends open in a browser. **Add BlueMap** (3D, looks like the game; it needs more disk space and a while to draw the first time) or **Add Dynmap** (flat, like a road map; lighter). Only the maps that have a build for your server's Minecraft version and server type are offered (Craft Conductor asks Modrinth, and remembers the answer for a while); when neither has one yet, the card says "BlueMap and Dynmap don't support Minecraft X yet", and it offers them again once they do. A map you added that has no build for a newer Minecraft counts in **Show why** on the Updates page, like any other mod. Craft Conductor adds it from Modrinth and offers to install it now (the server restarts after the countdown). The first time the server starts with it, the map sets itself up. BlueMap draws with Minecraft's own textures, which it downloads from Mojang, so it waits for **OK, download them**. Then **Open the map** (BlueMap uses port 8100, Dynmap 8123; **Change port** picks another, from the next restart). The Dashboard shows **See where everyone is on the map** while it runs. The address on your network is shown too; for friends outside your home, forward the map's port on your router like the game's. Anyone with the address can see the map. Remove it on the Mods page to stop it.

**World tools** (while the server runs; they use its own commands):

- **Game rules:** keep inventory, the day and weather cycle, mob griefing, fire spread, phantoms, how many players must sleep, and more, each with what it does. **Another game rule** sets any rule by name, for power users.
- **World border:** keep the world to a size (blocks wide) around a centre, so it stays manageable and players can find each other.
- **Pre-generate terrain:** making new terrain is the heaviest thing a server does; generating it ahead of time avoids lag spikes when people explore. It uses the free **Chunky** mod: **Add Chunky** installs it, then pick a radius and **Start** (with **Pause**, **Continue** and **Cancel**) and watch the progress.

**Move to another computer:** **Export server…** asks what goes in the `.zip`: the world, mods and plugins (with your own mods for players), their settings, player lists, web map files, and backups. Craft Conductor's settings for the server, Minecraft and its server type always go; logs never do. Passwords, keys and players' IP addresses (the Discord webhook URL, the CurseForge key, the friends' invite secret, the control panel password, the RCON password, IP bans) stay behind unless you tick them: then they're locked in the export with a password Craft Conductor makes and shows once, so write it down. On the other computer, install Craft Conductor, then **Servers → Import a server...**: it asks for that password, or imports without them. The server is on the list once all of it is in: an import that's cut off (Craft Conductor was closed, the computer went off) leaves nothing, so import it again. The folder of **Also copy every backup to** is the old computer's, so choose one again there. Afterwards Craft Conductor lists what stayed behind and where to enter it again (a new RCON password is made by itself). **To carry the export, copy it (or press Download): don't move the file.** On this computer an export is readable by your account only; a copy takes the permissions of where it goes, but a moved file keeps them, and another computer's account then can't open it (copying it in File Explorer and pressing **Continue** fixes that).

## Friends: playing with friends

Send your friends an invite link. Their Craft Conductor sets up their Minecraft with the right version and mods, and adds your server to it.

#### Invite friends

On the server's **Friends** page:

1. Copy a link and send it (by Discord, text or email). The **Local link** is for friends on your Wi-Fi, the **Internet link** for everyone else. **Post to Discord** posts it for you.
2. Your friend clicks it, presses **Download** and opens the file. Craft Conductor sets up their game (see **For friends: joining a server**). Next time, the link opens their Craft Conductor straight away.

For friends outside your home, first choose how they get in, at the top of the page (see **Friends outside your home** below).

> For power users, **Advanced: invite codes and security** shows the raw invite codes (for `craft-conductor join <code>`).

#### How long links work

- A link isn't single-use: anyone who has it can use it, so you can post it in a Discord channel.
- It stops working by itself after the time under **Links work for**: 1 day, 3 days (a weekend) or 7 days at most. The page shows when.
- **Stop these links** stops them at once. **New links** makes new ones, and the old ones stop.
- Once a link stops, nobody new can set up with it. Friends who set up already keep playing, but need a new link to update their game.
- Links made with Craft Conductor 0.28 or earlier stopped when it was updated: make new ones.

> Want only people you know to play? Keep the whitelist on. A link lets friends set up and **ask to be let in**, and you decide.

#### What friends get

- The Minecraft version, the server type and every mod that runs on players' computers (mods only the server runs are left out).
- The mods tagged **Players** on the Mods page, and the memory you choose for their Minecraft.
- For a server made from a modpack: the pack's own files too (configs, scripts, resource packs, shaders). A friend's own `options.txt` is kept. A resource pack or shader that Craft Conductor can't download for them (its author wants it downloaded from the page, or it's on another site) is named while their game is set up, with its link. One of their own with the same name stays as it is.
- A link to each mod they have to download themselves: a CurseForge mod whose author wants that, or a modpack's mod from GitHub or GitLab. **What friends get** names them.
- Mods that the server's mods need on players' computers are added by themselves (a message says which and why).
- One copy of each mod. When the server has a mod from CurseForge, friends get that one, also when another mod or a shader they add asks for it on Modrinth.
- Not a new mod whose update was undone because the server didn't start with it: **What friends get** names it. Friends get it once the server runs it. A mod they had already stays.

**What friends get** counts them ("9 mods: 7 Both, 2 Players"). **Edit on Mods page** opens the one mod list, where you add and remove mods and choose where each goes:

- A **Players** mod that also runs on servers can be set to **Both** or **Server**: it's added to the server too, with the mods it needs. With **Both**, friends keep it meanwhile.
- A **Server** mod stays out of friends' download, unless a mod they get needs it.
- A Modrinth mod you add to the server that runs on both sides goes to friends too. When you **Remove** it, Craft Conductor asks whether to remove it from friends' download too (**Cancel** keeps it for them).

#### Will their Minecraft start?

Craft Conductor looks inside every mod friends get, the way Fabric, Forge and NeoForge do, and checks that each one has the mods (and versions) it needs. It checks again whenever their mods change.

- If a mod the server runs is missing, friends get it anyway.
- Anything else pauses the invite: the page says **Invite links paused**, and the links and **Post to Discord** are hidden.
- **Fix on the Mods page** takes you to **Manage Mods**. The mod's row is red, with a version that works when there is one ("Use Iris 1.10.9") and **Change version**.
- Friends who open a link meanwhile are told you're fixing the mods. Once it's fixed, the same links work again.

#### Is it safe?

- The link opens Craft Conductor's invite page on GitHub. The invite itself is after the `#`, which browsers never send anywhere.
- Friends' Craft Conductor connects only to your computer, only over HTTPS: the invite carries your Craft Conductor's fingerprint, and anything else is refused.
- The Craft Conductor program always comes from GitHub, never from your server.
- The friends' port never opens the control panel.

### Friends outside your home

At the top of the **Friends** page, choose how friends who aren't on your Wi-Fi get in. (The same choice is in **New server**, and for every server in **Craft Conductor settings → Connections → Sharing with friends**.)

- **playit.gg** (the default): nothing is opened on your router. Friends join through an address playit.gg gives you. Free for Minecraft Java and Bedrock.
- **Open a port on my router:** friends join with your home's internet address, through a port your router forwards.
- **Only friends at home:** only people on this computer's Wi-Fi or network can join.

**The internet link needs one more port.** Friends' Craft Conductor downloads the setup from this computer, on the friends' download port (TCP 8766 unless you changed it). So press **Use my public IP**, and forward that port on your router, by hand or with UPnP (see **Open a port on my router** below). The port only answers while a link works.

#### The whitelist

The whitelist is on whenever the internet can reach the server: with playit.gg or an open port, with UPnP on, with a public address, or once **Check my setup** reached it from the internet.

- A new server made that way starts with the whitelist on. Type **Your Minecraft name** in New server and you're on it, so you can join (or add yourself on the **Players** page).
- A server that becomes reachable later gets its whitelist turned on by itself, and the bell says so. (Servers made with Craft Conductor 0.28 or earlier are left as they are.)
- You can still turn it off, but Craft Conductor asks every time: bots look for Minecraft servers all day, and strangers can grief your world. **Turn it off anyway** turns it off; **Keep it on** leaves it on. **New server** asks the same, each time you press **Create my server**. Once you've said yes, Craft Conductor doesn't turn it on again by itself.

#### playit.gg

[playit.gg](https://playit.gg) is another company's service in the middle: everything players send goes through it.

- **You need a playit.gg account** (13 or older, by its terms), and its program runs on this computer.
- **If playit.gg has problems**, or its program isn't running, friends can't join through it. Friends on your network still can.
- **It can add lag:** free tunnels aren't always routed through the nearest place.
- **The free plan** covers Minecraft Java and Bedrock. playit.gg doesn't publish its exact limits, and its plans can change.
- **IP bans don't work through it:** everyone seems to come from this computer. Name bans and the whitelist do work. Craft Conductor refuses **Ban IP** for those players, because it would shut everyone out, you too.

The Friends page walks you through it:

1. **Get playit.gg's program.** On Windows, press **Download and install playit.gg** (on the server's own computer). Craft Conductor downloads the installer from playit.gg's GitHub, checks it, and only then opens it. It keeps running by itself, also when Craft Conductor is closed (uninstall it in Windows' **Apps** list). On Linux, the page shows playit.gg's own commands to copy; on a Mac, a link to playit.gg/download.
2. **Connect it to your playit.gg account.** The program shows a link: open it and sign in, or make a free account. Craft Conductor never sees your playit.gg account.
3. **Add a tunnel** on playit.gg: **Minecraft Java** to this computer's port (the page says which), and **Minecraft Bedrock** to the Bedrock port if Geyser is on. **Never** point a tunnel at the control panel's port (8765 unless changed): anyone on the internet could then reach your control panel.
4. **Paste the address** playit.gg gives you and press **Save**.

Then the Dashboard shows **playit.gg tunnel**: whether it's working, answers with another server (point the tunnel at this server's port), or can't be reached. It also says if playit.gg's program isn't running. Craft Conductor checks every 5 minutes and tells you when the tunnel stops or starts working.

#### Open a port on my router

Before you choose it, know what it means: anyone on the internet can reach the server, not just your friends, and anyone who joins can see your home's internet address. Keep the whitelist on, and close the port when you don't need it.

**Craft Conductor picks the port:** a random free one between 30000 and 39999, not Minecraft's usual 25565 (the one bots try first). With Geyser on, it picks a Bedrock port too. The server has to be stopped for that. The page then says exactly which ports to forward to this computer.

- **With UPnP:** switch on **Craft Conductor settings → Connections → Sharing with friends → Router → Automatic port forwarding (UPnP)**. It asks you first, with the same warning. Craft Conductor then asks your router to forward each server's port (only servers set to **Open a port on my router**), and the friends' download port while a link works. It never forwards the control panel's port. It takes the ports back when you switch it off or quit. It also warns when forwarding can't help (your provider shares one address between homes, or there are two routers): then choose playit.gg.
- **Windows Firewall:** **Check my setup → Let them through Windows Firewall** adds the rules for these ports. Deleting the server offers to remove them.
- **By hand:** many routers have UPnP switched off. **Help → Router setup** has pictures; every router is different, so check its manual if you get stuck.

### Bedrock players (phones, tablets, consoles)

Friends playing Minecraft on a phone, a tablet, Windows (the Microsoft Store version) or a console can join a Fabric, Quilt, NeoForge, Paper or Purpur server through [Geyser](https://geysermc.org). They don't need Java Edition or Craft Conductor.

1. On the **Friends** page, press **Let Bedrock players join**. Craft Conductor adds the Geyser and Floodgate mods and offers to install them (the server restarts after the countdown).
2. Restart the server once more when the bell asks (Craft Conductor then sets Geyser to take both of Bedrock's ways to connect).
3. **Post to Discord** now offers a **Bedrock internet link** and a **Bedrock local link**. They open a page with the server's address and port, and how to add it in Bedrock. On Windows, its **Add to Minecraft** button does it. These links don't expire.
4. Players add the server with your address and the Bedrock port (19132 unless Geyser's config says otherwise), and sign in with their own Microsoft account.

- **Outside your home:** forward the Bedrock ports too (the Friends page lists them; UPnP does it for you), or add a **Minecraft Bedrock** tunnel on playit.gg. Java tunnels aren't used for Bedrock.
- **With the whitelist on:** on the **Players** page, in **Add or manage a player**, type a dot (.) and their **Xbox gamertag** (not a Java name), then press **Whitelist**. That's their name in the game too.
- Xbox, PlayStation and Switch can't add servers by themselves: GeyserMC's guide shows the workarounds.
- If a working Geyser build is only a beta or alpha, Craft Conductor asks before using it.
- To turn it off, remove Geyser and Floodgate on the Mods page.

## For friends: joining a server

Someone sent you an invite link to their Minecraft server. Craft Conductor sets up your Minecraft with the right version and mods, and adds the server to it.

#### Join

1. Click the invite link. On the page it opens, press **Download Craft Conductor** (it picks your computer's version).
2. Open the file you downloaded. Craft Conductor finds your invite by itself and checks it's really your friend's server. If it asks, press **Copy the invite** on the invite page and paste it in.
3. Tick your launchers: the Minecraft Launcher, Prism Launcher, the Modrinth App or CurseForge. The ones on your computer are already ticked.
4. Choose how much memory Minecraft gets. **Update** keeps your choice; if you leave it at the server's suggestion, it follows that when it changes.
5. Add extras if you like (see **Make it yours** below), then press the button to set it up.
6. In your launcher, pick the server's name and press **Play**. Prism Launcher joins it straight away, and so does the Minecraft Launcher on Minecraft 1.20 and newer. With the Modrinth App and CurseForge (and the Minecraft Launcher on an older Minecraft), choose **Multiplayer**: the server is in the list.

Craft Conductor never asks for your Microsoft password: your launcher signs you in.

> Windows says it "protected your PC"? Choose **More info → Run anyway**. See also **If Windows or your Mac blocks it** under **Getting started**.

#### On a Mac, the first time

A double-click doesn't open it the first time, because it isn't notarized by Apple. The invite page shows the line below too:

Open **Terminal** (Applications → Utilities) and run:

```sh
cd ~/Downloads
chmod +x craft-conductor-join-macos-arm64
xattr -d com.apple.quarantine craft-conductor-join-macos-arm64
./craft-conductor-join-macos-arm64
```

When Craft Conductor asks for your invite, press **Copy** next to it on the invite page and paste it in.

After that, double-clicking the file works.

#### Make it yours (optional)

- Add **shaders**, **resource packs** or **more mods** that only run on your computer. Each opens a browser like the server's: search, tick what you want, and press **Add selected**.
- Shaders bring what they need to run (Iris, or Oculus on Forge). Mods bring the mods they need, listed under them.
- **More mods** only lists mods that run on your computer alone: the server's own mods come with the download already.

#### Where it goes

- Each launcher gets its own copy, in a folder of its own. Your other worlds and installations aren't touched.
- Prism Launcher's copy goes in Prism's instances folder, also if you moved it in Prism's **Settings → Launcher → Folders**.
- The Modrinth App gets a `.mrpack` file to import. CurseForge gets a `.zip` (**Create Custom Profile → Import**).

#### When the server updates

- Click the invite link again and press **Open in Craft Conductor**. Or open Craft Conductor and press **Update** next to the server under **Servers you've joined**.
- Close Minecraft first: while the game is open, **Update** changes nothing and says so.
- **Update** starts with the launchers you set the server up in ticked. When only some of them are behind (one failed the last time), it starts with just those.
- Craft Conductor checks your servers when it opens, and marks the ones that **changed** (a new Minecraft, different mods, a newer modpack or a new address), so you know when to update.
- Mods you downloaded by hand are your own files, so Craft Conductor doesn't delete them. When the server doesn't use one any more, the page names the old file at the end: delete it from the mods folder yourself.
- If some of your extras don't work on the new Minecraft yet, it tells you first. **Continue** removes those mods and switches those shaders or resource packs off. Their files stay, and it asks this once: you can switch them back on and press **Update**, but the game may crash. **Cancel** keeps everything as it is, but you can't join the updated server until you continue.

#### Good to know

- **Already have Craft Conductor?** On the invite page, press **Open in Craft Conductor** (Windows and Linux). On a Mac, press **Copy the invite** and open Craft Conductor.
- **Opening Craft Conductor without a link** starts at **Servers you've joined**. Once a server is set up, **← Servers you've joined** goes back to the list.
- **Two servers with the same name** (two friends who both kept "A Minecraft Server"): the page asks you to name the new one, and suggests "A Minecraft Server (2)". Your launchers, the multiplayer list, **Servers you've joined** and the page itself (its heading and what to pick in your launcher) show that name, and updates keep it.
- **The server has a whitelist?** The setup page shows **Ask to be let in**: type your Minecraft name and press it. The owner lets you in with one click.
- **Closed the page by mistake?** Craft Conductor keeps going. Open it again (or press **Open in Craft Conductor** on the invite page) and the page comes back. While it's setting Minecraft up, your browser asks before closing the tab.
- **Another language?** The invite page and the joining page follow your browser's language. Pick another at the bottom of either page.

#### If something goes wrong

- **"Paste your invite" or "This invite link isn't complete":** the app you opened the link in cut it short (the invite is the long part after the `#`). Copy the whole link again (in Discord: right-click it → **Copy Link**), paste it in the box and press **Open invite**.
- **"The server's owner is fixing its mods":** Minecraft wouldn't start with the server's mods, so setup waits until the owner fixes them. Try again later: the same invite works.

## Remote access and phones

By default only the server's own computer can open the control panel: it listens on `127.0.0.1` (this computer only), even on a computer without a screen, until you turn on access from other devices. **Craft Conductor settings → Connections → Remote access & phones** (also a button on the New server page) lets other devices in:

- It needs a **strong password**: 12+ characters with an uppercase letter, a lowercase letter and a special character. PINs don't work from other devices.
- During **New server** setup, tick **Let other devices on my network (like my phone) open this control panel** and keep working. After the server is created successfully, Craft Conductor applies remote access and opens phone setup, followed by **Continue to Friends** if you chose a friends' download. Only the control-panel listener restarts: your work, sign-in and Minecraft servers stay open. Outside setup, use **Apply remote access** to apply a saved change. If it cannot apply, the previous connection is restored so you can retry.
- **Pair a phone** for one of the people you invited (see People and what they may do): pick the person, then scan the QR code with the phone's camera and open the link. The code works once, for five minutes; **Cancel this code** stops it sooner (so does turning off access from other devices, or removing every phone). The phone signs in by itself afterwards, with its own key. At the **Tailscale, secure** address, the phone then offers to install the app (see The phone app); at other addresses Craft Conductor opens in the phone's browser, and the dialog says so. No secure address yet? **Set up the secure Tailscale address** is right there.
- **Pair with a code:** the code is also shown under the QR code (like `ABCD-EFGH-JKLM`). On the phone's sign-in page, choose **Pair with a code** and type it. That's how an iPhone's Home Screen app is paired: it doesn't share Safari's sign-in.
- A paired phone does exactly what its person may do, on their servers, never more. What it does shows in the activity with the person's and the phone's names. Phones paired before people could be invited (the old helper and viewer phones) no longer sign in: pair them again for a person.
- **People, and their phones:** **People…** opens the list of people you invited (see People and what they may do).
- Each paired phone is listed with its person and when it was last used, and can be signed out on its own; removing a person, or making them a new sign-in link, signs out their phones. Signing out a phone also turns off its notifications. If another device of that person stops getting them too, open Craft Conductor there: they come on again by themselves.
- Away from home: see **Away from home** below. For HTTPS on the home network too, give Craft Conductor a certificate (for example from `tailscale cert`).

### Away from home

On your home Wi-Fi, a phone reaches this computer directly. Away from home, **Remote access & phones → 3. Away from home** offers two free ways to reach the control panel. They're for the control panel only: how friends join the game is on each server's Friends page (see Friends outside your home). Both need the strong password first.

- **Tailscale (recommended)** keeps the control panel private: only your own devices, and the people you share this computer with, can open it. Tailscale is free for personal use (up to 6 people, any number of devices) and encrypts everything all the way, so Tailscale itself can't see what passes through. Install it on this computer and on your phone from tailscale.com/download, sign in to the same account on both, then press **Use Tailscale**. The control panel gets an address like `https://your-computer.your-tailnet.ts.net` (the same one the phone app uses; see The phone app). **Stop using Tailscale for this** takes it away again.
  - **The people you invited** need Tailscale too, with a free account of their own. Either **share just this computer** with them (Tailscale's admin console → Machines → this computer → Share…; they reach this computer and nothing else of yours), or **invite them to your Tailscale network** (admin console → Users → Invite users; they count toward the 6 people, and can reach your other devices too unless you limit it there). Either way they open the `https://….ts.net` address, sign in with their own username and password, and can do only what you gave them (see People and what they may do).
  - **Funnel** (Tailscale putting that address on the internet, for anyone) is only offered when you switch that safety rule off (see Advanced, under Craft Conductor settings): **Put it on the internet too (Funnel)**, and **Back to only my devices**.
- **Cloudflare quick tunnel, for a few hours** puts the control panel on the internet: anyone who has its address can reach the sign-in page. It's free and needs no account. **Download cloudflared** gets Cloudflare's program, `cloudflared`, only when you press it: from Cloudflare's own GitHub page, checked against the checksum GitHub lists for it and the one in Cloudflare's release notes, and on Windows against Cloudflare's signature (Cloudflare, Inc.); a file that fails a check isn't kept. On a Mac, install it with Homebrew (`brew install cloudflared`) instead. **Open to the internet for 4 hours** checks it again and starts it as its own program, then shows the address (like `https://some-random-words.trycloudflare.com`) and until when it's open. It closes by itself after 4 hours, when you press **Stop now**, or when Craft Conductor closes. When it closes by itself, the bell (and your phone, when its notifications include "A tunnel stopped or works again") says the control panel is off the internet again, and this card says when it closed. The downsides, said before it opens:
  - anyone on the internet who has the address can reach the sign-in page;
  - Cloudflare, another company, sits in the middle and can see what passes through, your password too;
  - the address is random and changes every time: fingerprint sign-in and the installed phone app made at one address don't work at the next;
  - Cloudflare says quick tunnels are for testing, with no promise they stay up, under its terms of use.
- **Never** forward the control panel's port on your router, and never point a playit.gg tunnel at it: those put it on the internet with nothing to tell the visitors apart.

Whichever way, a request that comes through a tunnel never counts as "on this computer": no PIN sign-in, no password reset, and no **Open folder** or other action that only works at the computer. Each tunnel gets a way in of its own that only its program uses (Craft Conductor picks a free port for it on this computer only), and wrong passwords are counted for each visitor, from what that tunnel says about them, so one person can't lock everyone out (or you, at the computer). Through Funnel, each visitor is counted by their own internet address too.

Earlier versions pointed Tailscale at the control panel's usual port; the first start of this version moves it to Tailscale's own way in (the address stays the same).

### The phone app

Craft Conductor can live on your phone's home screen like an app, and send **notifications** even when it's closed: when a server crashes or won't start, a friend asks to join, an update is held back, the lag finder finds something, and everything else Craft Conductor would post to Discord. It's set up under **Craft Conductor settings → Connections → Phone app**:

1. **A secure address.** Phones only install web apps and deliver their notifications for a page with a real certificate. The easy way is **Tailscale** (free for personal use): install it on this computer and your phone, signed in to the same account, then press **Check for Tailscale** and **Use Tailscale for the phone app**. The control panel gets an address like `https://your-computer.your-tailnet.ts.net` that only your own devices can reach; it isn't on the internet. (The first time, Tailscale may ask you to switch HTTPS on for your account: follow the link, then press the button again.) It needs a strong password first, because the phone signs in as another device. Your own domain with a real certificate works too (add its name to `[web] allowed_hosts`). Cloudflare's quick tunnel (see Away from home) has a real certificate as well, but its address changes every time, so an app installed from it stops working.
2. **Put it on your phone.** Pair the phone under **Remote access & phones** with the **Tailscale, secure** address (Tailscale on on the phone), or open the secure address on the phone and sign in. After scanning the pairing QR code:
   - **Android:** the phone is paired, then **Install the app** puts Craft Conductor on the home screen (or, in Chrome's menu, **⋮ → Install app** or **Add to Home screen**). If there's no such option, the QR code opened inside the camera app: open the page in Chrome first.
   - **iPhone or iPad:** the page says **Get the app first**: press **Share → Add to Home Screen**, open Craft Conductor from the Home Screen, choose **Pair with a code** and type the code the page shows. iPhones only allow notifications for apps added this way, and the Home Screen app doesn't share Safari's sign-in, which is why it's paired there. (**Just use it in Safari** pairs Safari instead.)
3. **Turn on notifications here**, in the app, under **Craft Conductor settings → Sounds & notifications → Notifications** (notifications are turned on there, on every device; **Connections → Phone app** installs the app and gives it its secure address). **Send a test** checks it works. Each device with notifications on is listed under **Connections → Phone app**; **Remove** stops them for that device, and **Turn off** does it on the device itself; either way they stay off until someone turns them on there again. Notifications this device gets also go in its **bell** (see **Messages**), for the person signed in there. A device's notifications are for whoever is signed in on it: when someone else signs in there (or Craft Conductor was installed again since), they're turned on again for that person by itself, and **Sign out** stops them for the person leaving. When a device's address at its push service has stopped working for good, the device gets a new one by itself the next time you open Craft Conductor there, or when you press **Send a test**; its choices stay.
4. **Choose what you hear about.** Under **Notify this device about**, tick what this device should get: a server crashed or wouldn't start, friends asking to join, updates, lag, backups, the playit.gg tunnel, this computer (disk space, CPU, memory), a server started (off at first) and everything else. Each device has its own choices, kept when notifications are turned off and on again. When several people sign in on it, each has their own.

The app follows the phone's light or dark setting (unless you pick Light or Dark with the theme slider), and the phone's status bar matches.

**On the phone, the top of the page says where you are.** Opened at a plain address (like `http://192.168.1.50:8765`, the home network address, or a pairing code made for it), Craft Conductor is a web page in the browser: phones won't install it as an app from there, and "Add to Home Screen" only makes a bookmark that opens a browser tab. The message says so, and links to the secure Tailscale address when there is one. At the secure address it offers **Install the app** (or says how: Share → Add to Home Screen on an iPhone), and once it's installed, **Turn on notifications**. **Not now** hides it for two weeks. A paired phone, which can't open Craft Conductor settings, turns its notifications on here. When pairing a phone, the **Tailscale, secure** address is picked first, and the dialog says when another address will only open in the browser.

Notifications go through your phone's own push service (Apple's, Google's, Mozilla's or Microsoft's), encrypted so that only your phone can read them. A paired phone can turn its own notifications on and off, even as a viewer. Someone you invited is only told about their own servers, never about Craft Conductor itself.

## People and what they may do

You can invite people who help run your servers: a friend who moderates, someone who restarts the server when you're away. Each person signs in with **their own username and password**, from their own phone or computer, and only sees the servers you give them, with what you choose they may do on each. You stay the **owner**: only you sign in with Craft Conductor's own password, and only you can invite people, change what they may do, update Craft Conductor, change remote access, the router and the firewall, or make and import servers.

A friends' invite link (the one on a server's Friends page, for joining and downloading mods) is something else: it never lets anyone into the control panel.

**Invite someone:** **Craft Conductor settings → Sign-in & security → People…** (also **People…** in Remote access & phones). It needs your own strong password and access from other devices on (see Remote access and phones), since they sign in from their own devices.

1. Press **Invite someone**, and type their name (it's shown to you, and in each server's activity next to what they do).
2. Tick each **server** they may use, and pick a **role** for it. A new person starts as a **Viewer**. Under the role, a line says what it allows.
3. For something in between, open **Customize permissions** and tick what they may do, grouped like the pages (Status, Players, Power, Backups, Updates, Console, Settings, Mods, Launch, Files, Danger). The role then says **Custom**.
4. Pick the address in the link (one they can reach), and press **Make the invite link**. Send them the link (or let them scan the QR code) privately, not in a group chat.

The link works **once, for 24 hours**: whoever opens it first chooses the sign-in. It opens a page that says **Welcome**, where they choose a username and a strong password and press **Create my sign-in**. Opening the link only looks: it isn't used up until they press the button. Next time, on the sign-in page, they press **Invited? Sign in with your username**, and the page remembers that on their device.

| Role | What it may do |
| --- | --- |
| **Viewer** | See the server's status, who's online, its activity and performance. |
| **Moderator** | Viewer, and manage players: kick, ban and unban, the whitelist and join requests, and a message to everyone online. |
| **Operator** | Viewer, and start, stop and restart the server, make and check backups, and check for updates. |
| **Manager** | Moderator and Operator, and read the console (with IP addresses and this computer's folders hidden), see the mods and check them, and change everyday settings (game rules, the world border, `server.properties`, when updates and backups happen). |

Moderator and Operator are separate: a moderator can't restart the server, and an operator can't kick anyone, unless you give them both (Manager, or Custom).

**Risky permissions are never part of a role.** They're marked **risky** under Customize permissions, and each one says why when ticked; saving asks once more. Give them only to someone you'd trust with this computer:

- **Type console commands**: a console command can do anything an operator can, and some mods add commands that reach files on this computer.
- **Make players operators (OP)**: on the Dashboard, for players who are online, and on the Players page for someone who manages players too. With everyday settings, also change what operators and command blocks can do.
- **Add, remove and upload mods and plugins; change what friends download**: mods are programs that run on this computer (and in friends' games).
- **Change Java, memory and launch settings**, and finish setting up a new server.
- **Apply updates** (Minecraft and mods), test them first and change how updates happen.
- **Open** and **Edit the configuration files** (**Mod config files**, on the Mods page).
- **Restore backups**: the whole server or an area of its world. With everyday settings, also switch to another world folder.
- **Change how many backups are kept** (**Backups to keep**, on the Backups page; keeping fewer deletes the oldest).
- **Export the server and download the export**: the whole server, worlds and players' data included.
- **See and share the friends' invite link.**
- **Delete the server.**

**Some things need two permissions**, and the words under Customize permissions say so: scheduled restarts and running hours need everyday settings and **Start, stop and restart the server**, and scheduled backups need everyday settings and **See, make and check backups**. Manager has all three.

Some always stay yours, whatever you tick: the setup check (**Check my setup**) and its report, **Open folder** buttons, a server's ports, the Discord webhook, where backups are copied and what they keep of passwords and keys, replacing the world (**Replace the world…**), picking a world, mods or a modpack, uploading files and looking at map previews while a server is set up, the test boot of **Test these mods**, posting the invite to Discord, and the address friends are given.

**The list** shows each person with their username (or **invite not used yet** and when the link stops working), what they may do on each server, a warning when they have risky permissions, and their paired phones:

- **Edit**: their name, their servers and what they may do. It counts at once, even for pages they have open. A server of theirs whose folder is away just now is listed by its folder's name, and what they may do there stays unless you change it.
- **New sign-in link**: when they forgot their password, or the first link expired. Their password, fingerprint sign-ins and paired phones stop working at once, until they use the new link (their username stays).
- **Cancel the link**: an invite not used yet stops working.
- **Remove**: they're signed out everywhere at once, their phones and fingerprint sign-ins too.

**Their phones:** in **Remote access & phones**, pick the person and **Show a pairing QR code** (see Remote access and phones). A phone paired for someone can do exactly what they can, never more, and changes to what they may do apply to it at once. Phones paired before people could be invited (the old "helper" and "viewer" phones, which could act on every server) no longer sign in: invite their owner and pair them again.

**What they see:** the menu has only the pages they can use, and the server list only their servers, without folders. Buttons they can't use are left out, and a setting they may see but not change is greyed out and says why; Craft Conductor's server checks every request anyway, so a link or an old page can't do more. A server they weren't given looks the same as one that doesn't exist. Their **Craft Conductor settings** has **Your account** (change their password, add fingerprint or face sign-in, see their paired phones), the appearance and sound settings, and phone notifications, which only tell them about their servers, and no more than these pages show them: a friend's request to join goes to those who manage players, for example.

**If you forget your own password,** **Reset it to PASSWORD** on the server's own computer (or `craft-conductor web-password --reset`) signs everyone out (on the sign-in page it asks for a code it writes to a file in Craft Conductor's folder, `craft-conductor-reset-code.txt`: open the file and type the code, which works once, for 10 minutes), phones too, and links and pairing codes not used yet stop working. The people you invited keep their accounts and sign in again with their own passwords. Changing your own password (on the page, or with `craft-conductor web-password --set` or `--pin`) signs out only your own sessions. Both commands work while Craft Conductor is running, and while it's closed: people are signed out when it opens. Notifications end wherever someone is signed out, and come on again by themselves when they sign in there; the browser you change your password in keeps its own.

## Craft Conductor settings

Choose a section from the menu: **Appearance** (Look, Language and Display), **Sounds & notifications** (Sounds, Notifications and Warnings), **Sign-in & security**, **Connections** (Remote access & phones, Phone app, Sharing with friends, CurseForge, Discord and Mod conflicts), **Folders** (Where files are kept, Cloud backups, Mods downloaded by hand), **About & updates**, or **Advanced** (Safety rules). Switching sections preserves what you typed. Settings that need saving have a Save button.

- **Sign-in:** change your password or PIN. There's always one.
- **People:** invite people to help, each with their own sign-in and what they may do on each server (see People and what they may do).
- **Remote access & phones:** see above.
- **Advanced → Safety rules:** Craft Conductor keeps some rules on for everyone. If you know the risk and want to take it, tick one to switch it off: **Other devices and tunnels may sign in with a PIN or a password that isn't strong** (never the default PASSWORD), **Tailscale may put the control panel on the internet, for anyone (Funnel)**, **Resetting the password on this computer doesn't need the code from the file**, **No limit on wrong passwords and codes**, and **You choose the port friends use from outside, even 25565** (then each server's Friends page has **Choose the port yourself** under Open a port on my router). Ticking asks first, only works in a browser on the server's own computer, and shows a warning to dismiss with **I understand**; unticking works from anywhere. While one is off, the top of every page says so. Power users can list them in `craft-conductor.toml` instead (`[web] accept_risks`, see the Configuration page of the wiki); those can't be unticked here. Two rules can't be switched off: a request through a tunnel never counts as on this computer, and the programs Craft Conductor downloads are always checked.
- **Sharing with friends:** the friends' port and your public address, **Friends outside your home** for each server (playit.gg, a port on your router, or only at home), and **Router**: open the ports on your router by itself (UPnP).
- **CurseForge:** the downloads of Craft Conductor come with Craft Conductor's own CurseForge API key, so CurseForge works without one of your own. If you prefer your own (free, from console.curseforge.com), enter it here; it's used instead.
- **Discord:** add a bot to post invites to a channel. **Live status message:** pick a Discord server and channel, and **Keep a status message there**: one message that always shows whether each server is online, how many are playing and its Minecraft version (and your public address, if set). Craft Conductor edits it as things change and says when Craft Conductor is closed; **Stop** ends it. The bot never reads the channel.
  - **Whitelist through Discord:** friends type `/whitelist` and their Minecraft name in your Discord server (with several Minecraft servers, they pick one too). Only they see the answer. Pick what happens: **Ask me first** puts them on the Players page to **Allow** or **Ignore** (and tells you, like any request to join), or **Let them in straight away** adds them to the whitelist at once, optionally **only members with a role** you pick (others are asked for instead). **Turn on** starts it; the card shows whether Craft Conductor is listening. It works while Craft Conductor is open. If `/whitelist` doesn't show up in Discord, add the bot again with **Add it to another Discord server** (bots added before Craft Conductor 0.18 lack the permission for commands) and restart Discord. The bot still never reads messages: Discord only sends it the command.
- **Notifications:** on a phone or in the installed app, **Turn on notifications here**: notifications that come even when Craft Conductor is closed (see **Phone app**). On a computer, **Notify me in this browser** shows a notification when a server stops unexpectedly, an update is ready, someone joins (off by default) or something Craft Conductor was doing fails, while Craft Conductor's tab is in the background. The browser asks first. It works when the address is localhost (or HTTPS). Below it, **Notifications when the tab is closed** turns on the same notifications as a phone's for this computer's browser. Each notification shown also goes in the **bell** (see **Messages**).
- **Display:** kept in this browser.
  - **Size:** how big text and buttons are: **Automatic** (bigger on big screens), Smaller, Normal, Larger or Largest.
  - **Contrast:** **High contrast** gives black or white backgrounds, stronger text, borders on every button, underlined links and a thick outline around what the keyboard is on. **Automatic** turns it on when your computer asks for more contrast.
  - **Motion:** **Less motion** stops the animations (sliding panes, the spinning and drifting). **Automatic** follows your computer's "reduce motion" setting.
- **Language:** Craft Conductor's pages in English, Español, Português, Français, Deutsch, हिन्दी, 中文, Tiếng Việt, العربية (right to left) or 한국어. **Automatic** follows your browser's language. The choice is kept in this browser; the buttons, menus and short messages are translated by machine (so they may have mistakes), and this manual stays in English.
- **Sounds:** short sounds when you press a button (a soft click; rising notes for Start, Save and Install; falling notes for Stop and Delete), when something goes wrong, and a chime while Craft Conductor is open when a server finishes starting or a friend asks to join. They're on at **Quiet** at first: **Volume** (**Off**, **Quiet**, **Normal**), and a tick for each kind of sound. On an Android phone, **Vibrate on button presses** buzzes too (iPhones don't let web apps vibrate; on an iPhone the silent switch keeps them quiet). Kept on this device: each phone and computer has its own choice. Moving around with the keyboard never makes a sound, and a sound is never the only sign something happened.
- **Fingerprint or face sign-in:** sign in with this device's fingerprint, face or screen lock (a passkey) instead of typing the password. On the device, sign in with the password, then press **Add fingerprint or face sign-in on this device**; next time the sign-in page shows **Sign in with fingerprint or face**. It needs a secure address (on a phone, the Tailscale one; see The phone app) or `localhost` on the server's computer, and it only works at the address where it was added. Each one is listed with **Remove**; choosing a new password removes yours (the people you invited keep theirs, under **Your account**). You need your own password first. Not available when the password is set in `craft-conductor.toml`.
- **Mod conflicts:** **Share mod conflicts anonymously** (off until you switch it on). When **Find which mods break it** finds a mod that doesn't work, Craft Conductor sends only the server type, the Minecraft version and the ids of the mods involved to Craft Conductor's relay, nothing about you or your server. Once three different people report the same conflict, it's on the shared list, and the Mods page warns anyone who has those mods together (everyone gets the warnings, whether they share or not). The list is fetched at most once a day.
- **Folders → Where files are kept:** **Servers**, **Backups** and **Exports**, each with where it is and **Change…** (the folder browser; **New folder…** makes one, and in a browser on this computer **Browse…** opens its own folder picker, File Explorer's on Windows). Craft Conductor moves what's there to the new folder (from an exports folder of your own, only the exports: your other files stay), after saying what it moves and how much: on the same drive the folders are just renamed; to another drive each file is copied, the copy read back and compared with the original (SHA-256), and only then is the original deleted. If a copy goes wrong, or Craft Conductor is stopped halfway, nothing is lost: everything stays (or is put back) where it was, and the next start says so. The servers concerned must be stopped first (it says which), and they can't start until the move is done. **Keep them in each server's folder** puts backups back inside each server's folder. A server whose `craft-conductor.toml` names a backups folder of its own keeps it. The new folder must be new or empty, and can't be inside another of the three (or hold one), inside Craft Conductor's own folder or the folder its program is in, one of the computer's own folders (`C:\`, Windows, Program Files, `/`, `/usr`...), on the network or on a removable drive (a USB stick or a memory card); each refusal says why. A folder that OneDrive, Dropbox or Google Drive syncs is fine for backups and exports; for servers you're warned first (a running world would sync all day, and files locked while they sync can stop a server from saving). On the computer itself, **📂 Servers folder** (and the others) open them. With `craft-conductor run` (one server in its own folder) or in Docker (everything in its `/data` volume), the folders can't be changed, and the card says why.
- **Folders → Cloud backups:** connect one cloud for every server's backups; each server then turns it on in its **Backups → Backup settings** (see Backups). Pick **Google Drive**, **Dropbox**, **OneDrive** or **S3-style storage** (Amazon S3, Cloudflare R2, Backblaze B2, Wasabi, MinIO and others) and press **Connect**. The first time, Craft Conductor downloads rclone, a small free program it uses to reach the cloud (about 30 MB, from rclone's own releases, checked against the exact file it expects). For Google Drive, Dropbox and OneDrive: **Sign in to …** opens the service's own sign-in page in a new tab. In a browser on this computer, signing in finishes by itself: the sign-in tab closes, and the card says **Connected**. On a phone or another computer (Craft Conductor on a headless server or in Docker, say), the browser ends on a page that won't load, at an address starting with `http://127.0.0.1:53682/`: copy that whole address, with everything after the `?` (the page may show only `127.0.0.1:53682`; on Android, ⋮ → Share → Copy takes it all), paste it in the box and press **Finish**. Google Drive is asked for the files Craft Conductor makes only, not the rest of your Drive. Google signs in through Craft Conductor's own Google app, which may only see the files Craft Conductor makes ([privacy](https://silverwrx03.github.io/craft-conductor/privacy/)); a copy run from its source code has none built in and uses rclone's, shared by everyone who uses rclone. When too many sign in at once, Google shows "Error 403: rate_limit_exceeded". Try again later, or use your own: in Google Cloud Console make a project, turn on the Google Drive API, set up its consent screen (the `drive.file` scope; add yourself as a test user), and make an OAuth client of type **Desktop app**. While the consent screen is in testing, Google ends the sign-in after 7 days: publish it (its Audience page) to keep it. It stays free, and Google doesn't need to review an app that only asks for the files it makes. Then, under Google Drive, open **Advanced: use my own Google client ID**, type its **Client ID** and **Client secret**, and press **Connect**. They're kept with the sign-in, only readable by your account, and **Sign in again** uses them too. For S3-style storage, choose the **Storage type** and type the **Endpoint** your storage gives, the **Bucket**, the **Access key ID** and the **Secret key**: they're tried before they're kept. What Craft Conductor keeps to reach the cloud is in a file only your account can read, and never shown again. Once connected, the card shows the cloud, the folder (`Craft Conductor backups`), how many servers copy there and which, and after **Test** (which checks the cloud still answers) the space used and free. **Disconnect** forgets the cloud here: copies already there stay. If the sign-in expires or the keys stop working, the card says **Paused**, with **Sign in again** (or **Change keys**). iCloud Drive has no way in for other programs: use its synced folder with **Also copy every backup to** instead.
- **Folders → Mods downloaded by hand:** where Craft Conductor looks for the CurseForge mods you download by hand: this computer's **Downloads** folder (or that it can't see one), and each folder you chose with **Always look here**, with **Forget** to stop looking there. The owner's only.
- **Warnings:** how many warnings you've hidden with "Don't ask me again", and **Show all warnings again**.
- **About Craft Conductor:** the version, **Check for Craft Conductor updates**, the Craft Conductor folder, the notice and open-source licenses. **Removing Craft Conductor** has **Uninstall Craft Conductor…** (see Removing Craft Conductor). Craft Conductor also checks by itself: when a new version is out, a message shows the version you have and the new one, with a link to what's new, and offers **Update now** or **Later**.
  - **Update now** closes the message at once and shows **Updating Craft Conductor…**, with the step it's on (preparing, downloading with a progress bar when the size is known, verifying, installing, restarting). Craft Conductor installs the update, stops your servers cleanly (with a 1-minute warning if players are online) and restarts on the new version; the servers that were running start again once the new version is running properly (not one that was stopped during that minute). Pressing it more than once, or from another browser, starts nothing more. This same browser tab waits, shows **Restarting Craft Conductor…** while the control panel is away, and reloads itself into the new version as soon as that version answers (no new tab opens); then you sign in again. Craft Conductor never says it's updated until the new version is really running.
  - **If an update doesn't work, the old version comes back.** Before replacing anything, Craft Conductor keeps the version you have. After installing, it starts the new one once to check that it runs; if it doesn't, the old one is put back at once and keeps running, and the screen says so with **Try again**. After the restart a small watcher (run from the old version) gives the new one three minutes to say it's up, and a few seconds to stay up (a new one that stops before it's up is noticed within seconds); if it doesn't, the watcher stops it, puts the old version back and starts it again (on Linux, when Craft Conductor runs as a service, it's the service that is stopped and started). Quitting Craft Conductor yourself in those seconds is fine: it stays closed, and on the new version. When the old version is put back, this page reloads by itself into it and tells you: "The update to Craft Conductor X didn't work, so Craft Conductor Y is back." If the old version can't be put back, the message says so, with **Retry connection**, **View update log** and **Restart Craft Conductor manually**.
  - **Other browsers and computers.** Only the browser that pressed **Update now** reloads by itself. Every other page that has Craft Conductor open says the update is under way, and when the new version is running it asks **Launch the new version**: the page reloads only when you press it (the browser's own notification says the same when its tab is in the background and Notifications are on). If the update didn't work, they're told that too, once.
  - **Phones.** Phones with notifications on (Craft Conductor settings → Sounds & notifications → Notifications, **Updates**) are told when an update is available, when Craft Conductor was updated, and when an update didn't work. Updating is only done in the control panel: tapping the notification opens it.
  - **Later** stops the message from appearing by itself until Craft Conductor is restarted. It doesn't hide the update: a small **red dot** stays on **Craft Conductor settings**, on **About & updates** and on **Check for Craft Conductor updates**, and **About Craft Conductor** says which version is waiting, with an **Update now** button. **Check for Craft Conductor updates** offers the update again at once, even after Later. The dots go away when Craft Conductor is updated, or a new check finds nothing newer.
  - **Updates:** **Stable versions only (recommended)**, the default, or **Beta versions too (early, less tested)**: betas come out before a version is released, for people who like to try things first.
  - Every update is downloaded completely and checked against the checksum published with it (the release's `SHA256SUMS.txt`) before anything is replaced. If it doesn't match (a damaged, cut-short or tampered download), nothing changes and the version you have keeps running. Craft Conductor never installs an older version than the one you have, so after leaving beta, the next update is the next stable version.
- The top bar keeps to what you use every day: the server's status and name, **Start**, **Restart** and **Stop**, and the bell. How Craft Conductor looks is set in **Craft Conductor settings → Appearance → Look**.
- **Classic / Modern**, in **Look**, changes how Craft Conductor looks. **Modern**, the look it has at first, is electric cyan on deep slate (Dark) or deep cyan on cool grey-white (Light): flat, rounded panels told apart by their shade and a thin edge, cyan on the page you're on, the **Running** label and the main buttons, a plain background and words as you'd write them. Only what floats above the page, such as a dialog, a menu or the bell's list, casts a shadow. The console and the config editor stay dark in the light theme too. Modern is made to be easy to read and to use: every word is at least 7 times as bright or dark as what's behind it, every button, link and switch is at least 44 pixels across (with a mouse too), and pages fit a phone, or a window zoomed to 400%, without scrolling sideways. Under a mouse, what you can press changes colour; the cards that only show something stay as they are. **Classic** is the Industrial Silver, Obsidian and Magma look: square edges, capital letters, orange, flat panels with thin edges and a graph-paper background. Both work in Light and Dark, with every page and every number. Switching changes the whole page at once, without reloading it. Use **Tab** to reach it and the **arrow keys** to choose.
  - **Each person's own:** your choice is remembered in this browser for you (the owner, or each person you invited, with their own sign-in), so someone else signing in here gets theirs, or Modern if they've never chosen. Another browser or phone starts at Modern. The sign-in page shows the look last used in this browser. Friends' invite pages are always Modern.
- The **Light / Dark** switch, beside Classic / Modern in **Look**, switches the whole app between themes and remembers your choice in this browser, separately from Classic / Modern. The sign-in page has its own Light / Dark switch in its corner. On phones and tablets, the hamburger menu at the top left opens the navigation; Escape or tapping outside closes it.
- The pages' text is in Roboto, a font that comes with Craft Conductor (it's never fetched from the internet), at 16 pixels or more for ordinary text; the console and the config editor keep a fixed-width font so columns line up. On a phone or tablet, every button, link in the menu and switch is at least 44 pixels across, so it's easy to tap (in Modern, on every screen).

### Keyboard and screen readers

Everything in Craft Conductor works with the keyboard and a screen reader (NVDA, JAWS, VoiceOver, TalkBack, Narrator).

- **Tab** and **Shift+Tab** move between buttons, links and fields; **Enter** or **Space** presses a button. A thick outline shows where you are, in both looks: orange in Classic, cyan in Modern (a glow is never the only sign). Each page's title is its main heading, so a screen reader's list of headings starts with it.
- The first **Tab** on a page reaches **Skip to main content**, which jumps past the menu. After you pick a page in the menu, the keyboard starts at the top of that page, and the browser tab's title names the page and the server.
- A window that opens (a question, Check my setup, a mod's config files…) keeps **Tab** inside it until it closes. **Escape** closes it (the same as its Close or Cancel button), and the keyboard goes back to where you were.
- In the config file editor, **Tab** indents. To leave the editor, press **Escape**, then **Tab**. **Ctrl+S** saves.
- On the map preview, the arrow keys move the map, and **+** and **-** zoom.
- Messages (Saved, errors, a server starting or stopping) are read out by screen readers as they appear. The server console isn't read out by itself (a busy server would drown out everything else): move into it to read it, like any other part of the page.

## Removing Craft Conductor

Craft Conductor can remove itself from this computer in one go: the program, its settings, and what it changed on this computer and your router (firewall rules, port forwarding, background services and the like), so there's nothing left to hunt for. Your **servers and worlds**, **backups**, **exports** and the **games it set up in launchers** stay unless you tick them, and you see everything before anything is removed.

**From the control panel:** Craft Conductor settings → About & updates → **Uninstall Craft Conductor…**. Only the owner has it, and only in a browser on the computer Craft Conductor runs on: never from a phone, another computer, an invited person's sign-in or through a tunnel. The window shows:

- **What happens** to each thing Craft Conductor added that's on this computer, with the exact folders, and **For you:** where something needs you. What isn't here is listed under **Not here, nothing to do**.
- The servers that are running: they're stopped cleanly first, and players on them are told in game and given a minute. With players on, tick **Stop them anyway** (or wait until they've left). One marked **still running from before** can't tell its players first, and may have some on: it asks for the tick too.
- **What goes too**, with every box off: **Delete my servers and worlds** (it asks again, naming how many servers and worlds, and which: **Delete them** or **Keep them**), **Delete my backups**, **Delete my exports**, **Delete the games it set up in launchers**, and **Keep the backup lock key**. Each tick updates the list.

Type your password (or PIN) again and press **Uninstall**. Each step shows as it's done, then the report: **Removed**, **Kept**, **Couldn't be removed** and **Left for you to do**. Then Craft Conductor closes; the report stays on the page until you close it. When something is left for you to do, the report is also saved as `Craft Conductor uninstall report.txt` in your Downloads folder, in the language of the control panel (Craft Conductor's own folder may be gone by then).

**The backup lock key.** The locked parts of each backup (passwords, keys, IP bans, logs) open only with this computer's backup lock key, which is kept with Craft Conductor's settings. It's deleted with them, so **the locked parts of the backups you keep won't open anywhere afterwards**; the rest of each backup (the world, mods and settings) still restores. The window warns you. If you might install Craft Conductor here again and want them back, tick **Keep the backup lock key** (`--keep-lockbox-key`): it stays in `craft-conductor/.craft-conductor/`, so the removal isn't quite complete.

**What goes, in this order** (one that fails doesn't stop the rest; it goes in the report):

1. The running servers are stopped, including the ones another Craft Conductor looks after (`craft-conductor run`) and those whose Minecraft is still running from before (you're asked first: their players can't be told). A server that doesn't stop (or whose pid file can't be read) is kept with its backups, whatever you ticked; when it can't be told which server is still running, every server is kept.
2. The control panel's Tailscale Serve address, when Craft Conductor set it up, is switched off (when it's off already, there's nothing to do), and a Cloudflare quick tunnel is stopped. The Tailscale and playit.gg apps stay: you installed them.
3. The ports Craft Conductor opened on your router (UPnP) are taken back. Ports the router doesn't answer for are listed, to remove in the router's settings.
4. Its Windows Firewall rules, with one Windows administrator prompt, and the rules Windows made itself for Craft Conductor's program and its Java (when its "allow?" prompt was answered). Answer No and they're listed, with the command to remove them later, and the step shows ℹ (left for you to do), not the red mark of a step that failed.
5. Its background services on Linux (systemd), and lingering unless other services of yours use it. A service set up for the whole computer needs root: run the command with `sudo`, or the report gives the commands.
6. The invite link handler: `craft-conductor://` links stop opening Craft Conductor.
7. If ticked, the games it set up: the Minecraft Launcher installations and Prism Launcher instances it made (Play on this computer, single-player games, friends' servers you joined), with their worlds, and a mod loader version (Fabric, say) it put in the Minecraft Launcher for them, when nothing else there uses it. Only what Craft Conductor recorded making is removed (a loader version it has no record of putting there is listed for you), and nothing while that launcher is open (the report says to close it, and how to delete them yourself). The Modrinth App and CurseForge made their profiles themselves, so those are listed for you.
8. If ticked: the exports, the backups (with the copies in a backups copy folder; copies there that another computer made stay, and the list says so), then the servers and their worlds. A server's folder in the servers folder goes whole, as when you **Delete** a server. From any other folder (one you added from elsewhere, or the Craft Conductor folder itself for a server kept there), only the server's own files go (its server folder, `craft-conductor.toml`, its lock file, manual downloads and state), and the folder itself only if nothing else is left in it. A server whose folder, or a folder above one you added, is a link or junction stays, with its backups; it's listed under **For you to do** before you press **Uninstall**, and in the report. A server folder (`[server] dir`) outside the server's folder is never deleted: the report lists it for you. Likewise a backups folder you pointed a server at loses only its backups (the `.tar.gz` files, their notes and unfinished ones); your other files there stay. With **Delete my backups** not ticked, backups in a folder that goes stay too, whatever that folder is called. And when something that's kept has a link or junction in it, what that leads to stays with it, also in a folder that would go; it's listed under **For you to do** first. The same goes for the games on this computer that stay (your own installations in the Minecraft Launcher, Prism Launcher's instances, the profiles in the Modrinth App and CurseForge): when one has a link in its folder to a server's world, say, or to one of the games in step 7, that stays. When the folder of such a game can't be looked at, nothing of steps 7 and 8 is deleted, and the list says why.
9. Its settings and state, the `.craft-conductor` folder: sign-in, people, paired phones and passkeys, logs, the shared Java, the downloaded cloudflared and the backup lock key. The shared Java stays while a server that didn't stop may still be running on it (the report says so). Then `craft-conductor` in your home folder, if nothing is left in it. On Windows, the shared Java in `C:\ProgramData\craft-conductor-java-<your account's id>` goes too, when Craft Conductor put it there for your account (another account's folder of that name is never touched); it's kept while a server that didn't stop may still use it.
10. The program. On Windows the `.exe` is deleted once Craft Conductor has closed (it's tried for up to 10 minutes, with no windows popping up; the report says to delete it yourself if it's still there after that); on Linux and macOS at once. Installed with pip or pipx, or running in Docker, it can't remove itself: the report gives the command (`pipx uninstall craft-conductor`, `python -m pip uninstall craft-conductor`, or `docker rm` and `docker rmi`).

Nothing outside what Craft Conductor made is deleted: every file and folder comes from its own list, a folder that may hold your own files loses only Craft Conductor's own files, nothing is deleted through a link or junction (what it leads to stays, and is listed for you), and never your home folder, a drive or a system folder.

**Left for you** (listed in the report, never touched): the Tailscale and playit.gg apps; paired phones (remove the control panel app, and its passkey in the phone's password manager); browsers (the installed control panel app and its site data); friends' computers and computers you set up over SSH, which each have their own Craft Conductor to uninstall there; Docker containers and images; and router ports the router didn't confirm.

**From the command line** (on a computer without a screen, say): `craft-conductor uninstall` prints the same list and changes nothing yet. In a terminal it then asks **Remove Craft Conductor now? (y/n)** (and, with `--delete-servers`, to type how many servers it deletes); `--yes` does it without asking. Choose what goes too with `--delete-servers`, `--delete-backups`, `--delete-exports`, `--delete-games` and `--keep-lockbox-key`. It removes the Craft Conductor in `CRAFT_CONDUCTOR_HOME` (or `craft-conductor` in your home folder), whichever folder you run it from, and refuses while that Craft Conductor is running: Quit it first (or `craft-conductor stop`; on Linux, stop its service). It prints the report, saves it in Downloads when something is left for you, and ends with exit code 1 if something couldn't be removed. In Docker, stop the container and run the image once more on the same volume: `docker run --rm -v craft-conductor-data:/data ghcr.io/silverwrx03/craft-conductor:latest craft-conductor uninstall --yes` (or `docker compose run --rm craft-conductor craft-conductor uninstall --yes`). For a server run on its own with `craft-conductor run`, name its folder: `craft-conductor -C <folder> uninstall`. While the control panel's Craft Conductor is installed on this computer too, that keeps what the two share (firewall rules, router ports, services, the invite link handler, launcher games, the shared Java in ProgramData and the program); `craft-conductor uninstall` without `-C` removes those.

## Troubleshooting

**The server won't start or setup failed.** The message says where the failure report is (in the server folder, under `.craft-conductor/logs`). It has the error, what Craft Conductor was doing and the server's last output; Minecraft's own log is `logs/latest.log` in the server folder. If a mod is to blame, Craft Conductor names it: remove it or wait for an update. If it only runs on players' computers (it reached for parts of Minecraft that only players have), **Move … to players' mods** takes it off the server and keeps it for your friends.

**"Port ... is busy."** Another program (or another server) uses that port. Pick another on the server's Settings page, or for the friends' port under Craft Conductor settings → Connections → Sharing with friends.

**The control panel is on another port (like 8767).** When another program uses the control panel's usual port (8765), or Windows keeps it for itself (it sets some ports aside for Hyper-V and WSL), Craft Conductor uses the next free port that time, says so in its window, and opens that address; opening Craft Conductor again goes there too. A phone set up through Tailscale only reaches the usual port: close the other program, or restart the computer, and the next start is back on 8765. If you chose the port yourself (`craft-conductor start --web-port …`), it's kept, and Craft Conductor says when it can't use it ("couldn't use port …") instead of moving.

**Friends can't connect from outside.** Check both ports are forwarded to this computer's local address, that you pressed **Use my public IP** again (home addresses change), and that your internet provider allows it (some don't; Tailscale or a VPN works then).

**"That invite is from an older Craft Conductor."** Invites changed in Craft Conductor 0.9 (to HTTPS). Update Craft Conductor on the server, then send friends the new invite from the Friends page.

**"This invite has expired."** The invite link's time ran out, or the server's owner stopped it. Ask them for a new link (on their Friends page: **New links**). You can still play on the server; the new link is only needed to set up or update your game. **Servers you've joined** says it too. When the server's computer doesn't answer and your link's time is over, it says the link has probably run out.

**"The server's security certificate doesn't match the invite."** Craft Conductor refused to connect because the server isn't the one the invite is for. Ask for a new invite; if it happens again, someone may be interfering with the connection (on public Wi-Fi, say).

**Something's wrong and I don't know what.** Open the server's Dashboard and press **🩺 Check my setup**: it goes through the usual causes and says what to do. For friends who can't connect from outside, press **Test from the internet** there.

**I closed the browser tab.** Craft Conductor and your servers are still running. Open Craft Conductor again from its icon (or go to the same address in your browser): you're back where you were, and a server being created shows **See progress** on the Servers page.

**Forgot the password.** In a browser on the server's own computer, choose "Reset it to PASSWORD" on the sign-in page and type the code from the file it names (`craft-conductor-reset-code.txt` in Craft Conductor's folder), or run `craft-conductor web-password --reset` there. "This only works in a browser on the server's own computer" in that browser? Something passed the connection on (a tunnel's program, or a browser running as another account): use the command instead.

**A CurseForge mod can't be downloaded.** Its author blocks downloads by other apps. A panel slides open with a link to the file: download it from CurseForge and drag it onto the box at the bottom of the panel, or let Craft Conductor find it in your Downloads folder (see **Mods you download by hand**); Craft Conductor checks it's the right file. The Updates page's **Manual downloads needed** card opens the panel again.

**"… isn't the file CurseForge lists (its checksum is different)".** The file dropped on the manual downloads panel has the right name but isn't the version Craft Conductor needs. Use the panel's **Download ↗** link: it opens that exact file on CurseForge.

**A CurseForge modpack: "the author … doesn't allow other apps to download its modpack file".** The pack's author doesn't allow it, so Craft Conductor can't build a server from it. Try another version of the pack, or another pack.

**"NeoForge's download site lists only … right now".** NeoForge's own site sometimes has an incomplete list of its builds for a few hours. A new NeoForge server can't be made until NeoForge fixes it: try again later. Servers that already run NeoForge keep the NeoForge they have, and still get their mod updates.

**"Its file has a name that isn't safe to save".** The mod's author gave that build's file a name that would put it outside the mods folder, or one Windows can't use. Craft Conductor leaves it out (or waits, if the mod is required) until the author fixes it.

**"This export's passwords and keys are locked".** The export was made with passwords, keys or IP addresses locked in it. Type the password Craft Conductor showed when it was made (six groups of four letters and digits, like `K7QM-2XHD-…`), or choose **Import without them**: everything else is imported, and you enter those again. **"That password isn't the one this export was locked with"** means it was mistyped, or it's another export's.

**"Its passwords, keys and IP bans were locked on another computer or account".** A roll back to a backup made on another computer, or for another account (or after `.craft-conductor/backup.key` was deleted): everything else came back, and the server kept its own passwords, keys, IP bans and logs.

**"That world is open in Minecraft".** Minecraft is playing that singleplayer world. In Minecraft, choose **Save and Quit to Title** (or close Minecraft), then pick the world again. (Minecraft 1.16 and newer mark an open world; for an older one, close Minecraft before copying it.)

**"The world's folder name (level-name in server.properties) must be a plain folder name".** The world folder setting points outside the server's folder (it can come with a modpack, an imported server or a backup). Pick a plain name, like `world`, under the server's Settings → World folder name.

**"Left … file(s) out of …" in the activity log.** A world, modpack, server export or backup held files with names that could have been written outside their folder, or that Windows can't have (such as `NUL`, or a name with `:`). Those files were skipped and everything else was brought in. If something you need is missing, look at where the file came from.

**"There isn't enough free disk space for …".** Importing, restoring or unpacking it would have filled the disk (Craft Conductor keeps 256 MB free for Minecraft to save the world). Free some space, or delete old backups or exports, and try again.

**"Craft Conductor was stopped in the middle of something".** The computer turned off, or Craft Conductor was closed, during an update, a restore or a world swap. On the next start Craft Conductor put things back the way they were before (from the backup made before the update). If the world had been played on since that update stopped, or you had put another one there, the world as it was is kept first, in a backup of its own (**world-before-putting-back**), and the message names it. If it says the backup couldn't be put back, free some disk space and start the server again, or pick an earlier backup on the Backups page. If a restore was stopped while something of the server's (its world, say) was set aside and another program has it open, the server doesn't start without it: close that program, then press **Start** again. The message names the folder it's in. When something else has taken its place meanwhile, that folder is kept beside the server's, as `server.restoring-` with the date: look there for your files before you delete it.

**"Its Minecraft is still running from before".** Craft Conductor was ended by force (in the Task Manager, say) or crashed while the server ran, so the server's Minecraft went on by itself. Players can still join it, but Craft Conductor can't see or control it, so **Start**, updates, backups and changes to the server's files wait. Press **Save the world and stop it** on the Dashboard (or **Stop**), then **Start**. If it doesn't stop within the server's stop time-out, the Dashboard offers **End it anyway**: what it hadn't saved yet is lost then, so give it a few minutes first. Craft Conductor never ends it by itself. Until it's stopped, the pages show "—" or nothing where the number of players would be, commands, broadcasts and changes on the **Players** page wait too, and Stop, Delete and Quit say that players may still be on it (Quit leaves it running). In a terminal, `craft-conductor stop` saves the world and stops it; `update`, `backup` and `restore` wait until then.

**The day theme stays dark.** Your browser is forcing dark mode on pages (Chrome's "Auto Dark Mode for Web Contents", or a dark-mode extension). Craft Conductor 0.8.1 and newer keep the day theme light anyway.

**Windows: "The process cannot access the file because it is being used by another process".** Usually antivirus scanning a new download. Craft Conductor 0.8.2 and newer wait and retry, and show the real reason if a download fails.

## Where Craft Conductor keeps things

The **servers**, **backups** and **exports** folders are chosen once, after the first sign-in, and can be changed in **Craft Conductor settings → Folders** (which moves what's there). Each of them has a short `README.txt` saying what's in it. At first they're:

```
C:\Users\you\craft-conductor\
  servers\                    the servers folder
    <server>\                 one folder per server, named after it
      craft-conductor.toml    its settings in Craft Conductor
      server\                 Minecraft: the world, mods or plugins, server.properties
      backups\                its backups (when there's no backups folder)
      manual-downloads\       mods downloaded by hand from CurseForge
      .craft-conductor\       what Craft Conductor remembers about it (logs, reports)
  exports\                    the exports folder
    <server>\<name> <date>.craft-conductor.zip   (a second one that minute: <name> <date> (2)...)
  .craft-conductor\           Craft Conductor's own settings (below)
```

A backups folder, when you choose one, holds one folder per server with its backups: `<backups folder>\<server>\<date>-<label>.tar.gz`, and a note for each.

- **Your servers:** the servers folder above, one folder per server. A whole server folder you copy in there by hand is on the list by itself soon after the copy is done. Each has `craft-conductor.toml` (its settings), `server/` (Minecraft, the world and mods) and its backups. If you edit `craft-conductor.toml` by hand while Craft Conductor runs, it reads the file again within a few seconds (a file with a mistake in it is ignored, and the log says so); settings that apply when the server starts, like memory and the port, take effect at its next start.
- **Craft Conductor's own settings:** `craft-conductor/.craft-conductor/` (sign-in, the people you invited and their paired phones, friends' certificate, CurseForge key and Discord token; readable only by your account, on Windows too; with `backup.key`, which locks backups' passwords, keys and logs to this computer and account: deleting it can't be undone, and backups made before then restore without their locked part). Passwords and PINs are kept only as hashes. A server's `craft-conductor.toml` and `server.properties` are readable only by your account too once they hold a secret (a Discord webhook, a CurseForge key, the friends' invite secret, an RCON password), and so are server exports.
- **Shared Java:** `craft-conductor/.craft-conductor/java/`, one folder per Java version and release, used by every server on this computer (`/data/.craft-conductor/java/` in Docker; on Windows, `C:\ProgramData\craft-conductor-java-<your account's id>` when Craft Conductor's folder is named with letters Java can't use, see the Java page; **Uninstall Craft Conductor…** removes it). Backups and server exports leave Java out.
- **Friends' setups:** a folder of their own per launcher; their extras and joined servers are remembered in `.minecraft/craft-conductor/`.

## Command line

Everything also works in a terminal:

```
craft-conductor start              # the control panel with your servers (what double-clicking does)
craft-conductor join <invite>      # set up this computer's Minecraft for a friend's server
craft-conductor status             # what's installed
craft-conductor check / update     # see and apply updates
craft-conductor backup / restore   # back up or restore a server
craft-conductor player ...         # kick, ban/pardon, op/deop and whitelist
craft-conductor web-password       # show or change the sign-in (--set, --pin, --reset)
craft-conductor service install --panel   # Linux: run craft-conductor at boot (this machine only;
                                          #   add --network to open the panel to your home network)
craft-conductor self-update        # update craft-conductor itself (--channel beta for early versions)
craft-conductor uninstall          # remove Craft Conductor from this computer: shows what happens; --yes does it
```

`craft-conductor run`, in a server's folder, runs only that server. With its control panel switched off and no running hours set, it ends when the server is stopped with `stop` in its console or `/stop` in the game: nothing would be left that could start it again.

Run `craft-conductor --help` (or `craft-conductor <command> --help`) for everything.

## Getting help

Found a bug or have an idea? [Report it on GitHub](https://github.com/silverWRX03/craft-conductor/issues/new/choose): a short form asks what happened and your Craft Conductor version (shown at the bottom of the menu). Attach the failure report if there is one (it doesn't contain passwords). What changed in each version, and which version fixed what, is in the [changelog](https://github.com/silverWRX03/craft-conductor/blob/main/CHANGELOG.md).
