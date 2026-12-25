# Changelog

What changed in each version of craft-conductor, newest first. Bugs are listed the way you'd have seen
them. Found a new one? [Report it](https://github.com/silverWRX03/craft-conductor/issues/new/choose);
its fix will say which version it's in.

## 0.31.5 (not released yet)

**Changed**
- The page your friends see when they open your invite link has the same Modern look as the app now, dark or light like their computer. It's on the website, so it works for links you've already sent.
- A mod is only moved to **Players** by itself when the server couldn't start because of it. When a server that was running crashes, Craft Conductor doesn't take a mod off any more: it restarts the server with all of its mods, says on the Dashboard which mod it was, and has a button there to move it (with a backup first). The mod may have added blocks and items to your world (#620).
- `stop` typed in a server's console, or used by an operator in the game, now keeps the server off, just like the **Stop** button. It used to count as a crash: the server was back a few seconds later, and you got a message that it had crashed. Activity says that it was stopped, and by whom. That also holds when it's used shortly before a restart or an update, while the world is still being saved (#626).

**Fixed**
- **Stop** could wait forever when a server had frozen so badly that it no longer read its console: Craft Conductor waited to type "stop" and never got to ending it by force. It now does, after the server's stop time-out. Typing a command to such a server says that it may be frozen (#574).
- A friend who asked to join again while their first request was still waiting sent you another message each time. You get one per request now (#575).
- Asking the control panel's API to install Java without saying which version answered "internal error" (#576).
- Switching off **Allow access from phones and other computers** left the secure Tailscale address and the Cloudflare link open, as they have switches of their own, without saying so. It now says which one still lets devices in, with the button that stops it (#569).
- The notice you accept before the first use said nothing is uploaded except Discord messages. It now names backups copied to a cloud you connect, too. Everyone is asked to accept the new wording once (#570).
- In **Remote access & phones**, picking Cloudflare right after pressing **Use Tailscale** jumped back to Tailscale by itself when the window reloaded. The option you pick now stays picked (#579).
- On Windows, every backup of a running server with LuckPerms failed ("Permission denied"), scheduled ones too, because LuckPerms keeps its database locked. So did an export, and the copy an update is tried on. The database is now in all three. A file that disappears while a backup is being made (a web map's pictures, say) no longer stops it either, and one that really can't be read is left out and named, unless it's part of a world (#572).
- People you've invited to the control panel no longer see where this computer keeps its folders on a server's Java page, or in error messages: your home folder shows as `~`, and the server's as "[server folder]", as in the console.
- The control panel's and the friends' downloads' connections are shared out more evenly between the devices using them.
- When a server didn't start because mods were missing, the Dashboard's **Add** button didn't always get it going (#582). It named and added only the first missing mod, though Minecraft listed them all, and then Start failed with the same message. It now names and adds every one. An installed mod whose file was gone from the mods folder is put back. With **Auto-update** off, Start now installs what you added, and nothing else. When something can't be installed, the Dashboard says why.
- A mod picked with **Show beta/alpha builds** lost that choice in your friends' mods: when you set it to **Players**, chose it on the setup page, or switched to a saved mod list, friends didn't get it ("no build"). And when it was on the server too, the **Friends** page said it was left out though friends got it. The choice now goes with the mod everywhere, and with the mods it needs; a mod friends get from the server is never called left out (#585).
- On Windows, closing Craft Conductor for friends (**I'm done**) while the launcher it had started was still open left a small window titled "Warning" for half a minute, and files in the temporary folder. The same could happen with anything else the downloaded Craft Conductor starts that stays open after it: the browser, a folder, a file, playit.gg's installer. And on Linux, programs it starts (Java, the browser, a launcher, the file manager) could be given Craft Conductor's own copies of system libraries instead of the computer's (#580).
- Phone notifications: on a phone whose old push address had stopped working, **Turn on notifications here** said they were on, but **Send a test** failed with HTTP 410 and nothing ever arrived, however often you tried. The phone now gets a new address by itself, when you open the app or press either button, and keeps what you chose to hear about (#581).
- **Play on this computer** worked only the first time. Pressed again, it opened the friends' page that asks for an invite, or, after its tab had been closed for a few minutes, an address where nothing answered. It now opens the page for the server you press it on, every time, with the server's mods as they are now. And **Put it in my launcher** on a single-player game no longer closes a page that's still setting Minecraft up, and the game doesn't count as installed when it was a friend's server that was set up from its page (#596).
- An old version of a mod could stay in a friend's game beside the new one: after an update that was cut off half-way, or with a mod that's downloaded by hand. The next update now removes what the cut-off one left, and names an old file you downloaded yourself, for you to delete (#598).
- **Servers you've joined** said "up to date" after the server got a new address, a newer modpack with other settings and scripts, or a new version of a mod you download by hand. It now says there's something new, so you know to press **Update** (#592).
- **Servers you've joined** said "can't reach it right now" for a server whose invite link had expired, as if it were offline. It says now that the invite has expired and to ask for a new link, and also when the owner made a new link or is fixing the mods. When nothing answers and the link's time is over, it says the link has probably run out (the server's owner needs this version too for that) (#599).
- An invite link opened on an iPad offered the Mac download. It now says to open the link on the computer you play on, as on an iPhone. The control panel took an iPad for a Mac too: it now names it an iPad and says how to put the app on its Home Screen (#600).
- Friends of a server made from a Modrinth pack didn't get the pack's mods that only players run, or the ones that aren't on Modrinth, and nobody was told. They get the players' mods now, at the pack's versions. For a mod from GitHub or GitLab they get a link to download it, and your **Friends** page lists those mods. A server made before this gets it with the pack's next update. A pack with a mod that's gone from Modrinth couldn't be updated at all; now it can, and it keeps that mod (#590).
- Friends could get the same mod twice, in two versions, and then Minecraft didn't start: when the server has a mod from CurseForge and another mod needs it from Modrinth, or when a friend adds a shader and the download already has Iris from CurseForge. They get one copy now, the server's (#591).
- Switching to a saved mod list could leave out a mod that's on it: one you had set to **Players** since you saved the list wasn't installed on the server. And on a server made from a modpack, after switching to another list and back, mods that you or the pack's author left out were installed, and the pack's next update didn't take off the mods it dropped. A list now keeps where each mod goes and which ones are the pack's. Lists you saved before work too (#593).
- When an update was undone because the server didn't start with a new mod, friends still got that mod, marked as one of the server's. They get what the server runs now, and your **Friends** page names the mods they don't get for now. A server whose update was undone before this: from its next update on (#594).
- With the beta choices for friends' mods written by hand in `craft-conductor.toml` as a table of their own, adding a beta mod that only players run could leave a file that Craft Conductor couldn't read any more (#585).
- **Make a modpack…** could leave out or mark wrongly a mod you had changed in the last five minutes (its **Server**, **Both** or **Players**, or its beta builds) after looking at the pack once.
- **Check my setup** was almost all in English, whatever the language: what it found, what to do about it, and its buttons. All of it is in the language picked now, and when mods don't fit together, each one has a line of its own. The report for a bug report stays in English, for whoever reads it (#602).
- A phone or browser you took out of the list of devices that get notifications (**Remove**, under **Connections** → **Phone app**) was back on it the next time Craft Conductor was opened there. It now stays off until someone turns notifications on there again (#605).
- Turning a device's notifications off and on again forgot what it should hear about: everything but "a server started" was ticked again. Its choices are kept now, for each person who signs in on it, and nobody gets someone else's (#606).
- **Allow** on a friend's request to join, or Discord's `/whitelist`, pressed while the server was starting said the friend was let in, but they couldn't join until the server was restarted: Minecraft had already read its whitelist. You're now told to try again in a moment, as on the **Players** page, and the request stays (#597).
- Rolling back a server leaves your invite links as they are.
- Rolling back the whole server could delete a mod file of your own for good: one you had moved from **Players** to **Server** after that backup. Moved the other way, it ended up on both sides. It now goes back to the side it was on. One the backup hasn't got (you added it later, or the backup is from before this version, which doesn't say) is kept in the mods folder, switched off, and the message names it. The same goes for `craft-conductor restore` on the command line (#595).
- On Windows, an update that had worked was undone when another program (an antivirus, OneDrive, a backup) had the server's list of installed files open for just that moment. Other changes, such as **Remove** on the Mods page, answered "Access is denied". Craft Conductor waits a moment now, for every small file it keeps (#640).
- With a mod file of your own in the mods folder twice, one on and one switched off, **Switch on** or **Switch off** on the Mods page wrote over the other one on Linux and Mac, and showed a bare error on Windows. **Remove** on the one that's off deleted the one that's on. And the Dashboard's help after a crash could write over a file your friends already get, when it moved one of the same name to the players. Nothing is written over now, and it says why (#641).
- After an update that was cut off, or that failed, and whose backup was damaged or gone, its new mod files stayed in the mods folder. The next update put its own beside them: two versions of a mod were there, and the server didn't start. The next update takes out what an earlier one left now (#644).
- When Craft Conductor was closed, or the computer went off, in the middle of **Update the pack**, the server's settings said it had the new version already. That version wasn't offered again, and the one after it left the mods as they were and could leave two versions of a mod of the pack's own there, so the server didn't start. The pack can be updated again now, and Craft Conductor says so. What you changed meanwhile stays, also when an update of the pack fails: mods added, removed or moved, friends' mods, versions and settings. What came with that update goes with it, and is named if you had changed it. An ordinary update never takes out a mod file of the pack's own (#644).
- Your own build of a listed mod, put over the mod's file in the mods folder, was gone after the next update. It's kept now, switched off, and the message names it. So is a mod file you add while a backup is being put back. An update that fails doesn't take out of the friends' download any more what you added there meanwhile, and **Start** with an update says which files of yours it kept, switched off (#634).
- Updating a modpack failed each time on Windows while the server ran, when the update changed only a mod file of the pack's own. The server is stopped for it first now, as for other mods (#634).
- Choosing the file of an installed mod under **Local files** took that mod off the server: the page said it was on the list already, but its file was gone, and the server started without it. Now the installed file stays. Another file by the name of a listed mod's or the modpack's isn't put over it any more: the page says to rename yours. And a mod that Modrinth only has early builds of was said to be added, but your file was thrown away; it stays as your own file now. A mod you've just removed is back on the list when you choose its file before the next start, and one you've just moved to **Players** is on the server too again (#646).
- On Windows, switching off or removing a mod file of your own while the server runs showed Windows' own error with the whole path. It says now that the server is using the file, and to stop the server first (or that another program has it open). The same goes for choosing a newer build of it under **Local files**, and for your own files for players. Moving such a file between the server and the players left it on both sides; it stays where it is now (#647).
- **Update the pack** wrote over the world you play on when the pack has a world of its own: parts of the map that were made while playing, and players' things, were replaced by the pack's. Now a world that's there stays as you play it, and the result says so; only the pack's data packs and its mods' settings for the world come in. A pack's new version could also replace the server's settings (another world, another port, the whitelist off) and its lists of players; those stay yours too. When the pack brings a file by the name of one that's there and wasn't the pack's, such as a data pack of yours, the pack's is used, and the result now names those files: yours are in the backup made just before or, in a folder that your backups leave out, beside the pack's with ".old" after the name. A file that the pack had, dropped and brings again is updated as its other files are: kept if you changed it (#649).
- A server made from a modpack, moved to another computer with **Export server…**, forgot what the pack had put where. The next pack update there kept the mods the pack had dropped, brought back the ones you had left out, and wrote over configs you had changed without saying so. The export now takes that along; for one made by an older version, it's worked out again from the pack before its next update (#589).
- **Test it on a copy first**, on the page of an update that's ready, could say that a modpack's server wouldn't start because of the pack's own mods, though the update itself doesn't mind them (#589).
- A modpack update that couldn't be finished put all settings back as they were before it, also the ones you had changed while it ran. Those stay as you set them now.
- When a modpack's site couldn't be reached from the owner's computer, a friend's **Update** in **Servers you've joined** deleted the pack's scripts and settings from the friend's game, with the settings the friend had changed in them. Friends keep them now, whatever version of Craft Conductor they have. If the pack's site has never been reached since this version was installed, a friend's older version says an error instead: they need this one (#618).
- With a table of `craft-conductor.toml` written by hand as `client = { … }` or `client.enabled = …`, changing one of its settings or rolling the server back left a file that couldn't be read any more. Both ways of writing it work now.
- A whitelist that Craft Conductor turns on by itself while the server is starting is in use as soon as the server is up.
- **Uninstall Craft Conductor…** said what it removes, keeps and leaves for you in English, whatever the language, also in its report and the file it saves. All of it is in the language picked now; the command line stays in English (#602).
- **Uninstall Craft Conductor…** with **backups** ticked deleted the backups behind a link: when the servers folder, one server's folder, or a folder above a server you added was only a link to another drive (for that last one, the server too). The same went for a folder behind a link that the settings, or a server added a second time, named by its real place. They stay now, whatever folder they're really in, and are listed for you, like everything else behind a link, also before you press **Uninstall**; the servers and worlds it counts are the ones that go. When a world, the shared Java or another folder that goes was a link itself, or a link leads to a drive that isn't plugged in, it now says where it led. And a server that's kept because it didn't stop keeps what it has in another server's folder too (#643).
- **Uninstall Craft Conductor…** with **servers** ticked but not **backups** deleted a server's older backups, when its backups had moved to another folder since: the ones still in the server's own backups folder went with the server. They stay now, and are named (#652).
- With another language picked, the red messages that say why something can't be done ("you don't have permission to do that on this server", "stop the server first", "choose playit.gg, port forwarding, or only friends at home") were still in English. So was what a page says about your server or computer: why a server stopped, what **Why am I lagging?** found, how an update's test on a copy or **Test these mods** went, the warnings about this computer's disk, memory and CPU, the setup steps on a friend's page, what a roll back undoes, what phones are told about, why a mod isn't in a pack you make, and what a start put right after a cut-off update. They're in your language now, with names, addresses and numbers as they are (#550).
- When Craft Conductor was ended by force or crashed, a server's Minecraft could go on running unnoticed. The server showed as stopped, **Start** failed each time without a reason, **Stop** said it was already stopped, and **Check my setup** offered it another port. After an update that was cut off that way, what people had played since could be lost. The server now says that its Minecraft is still running from before, with a button that saves the world and stops it, and nothing touches the server's files until then. If the world was played on after a cut-off update, it's kept in a backup of its own before the old one is put back. How many players are on isn't known then, so the pages show no number, and **Stop**, **Delete**, **Quit** and the uninstall say that players may still be on it. The **Players** page says so too, and that nothing there can be changed until it has stopped. The uninstall stops such a server too, and keeps it when it doesn't stop. The commands (`update`, `backup`, `restore` and others) leave its files alone as well (#609).
- **Check my setup** said another program was using the server's port while the server itself was starting, and its button **Use a free port** then gave the server a new port. It now says that the server is starting, and the port stays as it is (#612).
- After a power cut or a crash, Craft Conductor could refuse to open: "already running", though it wasn't. Another program had got the number that Craft Conductor's process had before. `craft-conductor stop` then said that it had asked it to stop, and a server could show as unavailable because "another Craft Conductor window" was running it. Craft Conductor now checks that it's really itself (#611).
- With **Auto-update** off, a mod you had removed, or that was moved to **Players**, stayed on the server. When it had stopped the server from starting, **Remove** on the Dashboard didn't help: the next start failed the same way. The next start now runs without it, and nothing else is updated with it (#610).
- **Remove** on the Dashboard didn't get a mod off the server when a second mod stopped it too: the server didn't start without the first one either, so that one was put back, and **Remove** said it isn't in the mod list. A mod you remove, or that's moved to **Players**, now stays off when the server didn't start with it before (there's a backup from before it under **Backups**), and the next one that stops the server is named. A removed mod also goes when Craft Conductor can't put an update together: another mod is gone from its site, or the site can't be reached. And "Minecraft 1.21.1 is out; waiting on: …" isn't said any more on a server that runs 1.21.1 already (#650).
- **Quit** right after **Start** or **Restart** could leave that server's Minecraft running after Craft Conductor had closed. So could Quit while an update, a mod test or a map was starting its server. Quit now stops those too, and an update that was being tried is taken back (#619).
- On the Home page, **Start** or **Stop** on a server's card said nothing when it was refused or failed: the card just went back, and only the server's own pages told why. The Home page says it now, with the server's name, also when the start fails a minute later (#642).
- On a busy Windows PC, the page your friends see when they open your invite could now and then stay at "Loading the server's details…", and only reloading it helped. It opens every time now (#639).
- When a mod stopped the server from starting, for example over a mistake in its settings, Craft Conductor could say it "only runs on players' computers" and take it off the server, because of a harmless message from another mod. The next start then ran without the mod's blocks and items. A mod is judged by its own error now, and only moved by itself when the start surely failed over it: not when the start took too long, when another mod stopped it, or when the mod had got over its error. In those cases the Dashboard says what happened and has the button (#620).
- After a second crash, or a second start that failed, the Dashboard could name the mod that the crash report of the one before was about. Only a report from this start counts now (#620).
- After a start that failed, the Dashboard could give a wrong reason (#625). It kept the last start's when the new one was refused before Minecraft ran ("ran out of memory", when the EULA wasn't accepted). It said "updated and started" after an update that had failed and was undone; it now says why the update didn't go in. And with an address in `server-ip` that this computer doesn't have, it blamed another program for using the port: it now names the setting and has a button to clear it, as does **Check my setup**.
- When a mod built for a newer Java kept the server from starting, the Dashboard only offered **Let Craft Conductor pick the Java version**, which was chosen already and changed nothing. It now names the mod, with a button to remove it (#624).
- On Windows, Craft Conductor could close all of a sudden, without a message, when the computer was very busy: for example while you pressed **Start** or opened **Check my setup**. It was a fault in Python 3.12.0 to 3.12.7, so it only happened when Craft Conductor was installed with pip or run from its source code with one of those, not with the downloads of 0.31.3 and 0.31.4 (#628).
- When an update of Craft Conductor didn't work and the version before it was put back, another program could be closed: one that had got a number that a process of Craft Conductor had before. And a new version that hung right at its start was left running beside the one put back (#611).
- On Windows, a command window could open when an update of Craft Conductor didn't work and the version before it was put back. It no longer does.
- When Craft Conductor was closed or the computer went off in the last seconds of a new server's setup, that server could never be used: its setup page said it was already set up, and offered nothing else. The same could happen when something failed just after everything was installed. The server's Dashboard opens now, and you can start it. And when only an old backup couldn't be deleted at the end, because a virus scanner or a sync program had it open, the setup, update or new backup before it no longer counts as failed: Craft Conductor tries again at its next clean-up of old backups (#623).
- **Remove** for a library mod under **What went wrong** on the Dashboard also removed the mods that need it, without asking, and the next start ran the world without them. It names them and asks first now, like **Manage Mods** (#622).
- On your Mods page, setting a mod from **Players** to **Both** took it out of your friends' download until an update had put it on the server, for good if that update failed, and its tag said **Server** meanwhile. Friends keep it the whole time now, and the tag says **Both**. The same goes for a saved mod list that brings a mod back from **Players** (#627).
- On a Windows PC with an ARM processor (a Snapdragon laptop, say), Craft Conductor and your friends' Craft Conductor couldn't update themselves: they looked for a download that doesn't exist. They take the Windows download now, which runs there too. A server that needs Java 8, 17 or 25 can be started there as well: Eclipse Temurin has no build of those for such a PC, so the usual Windows one is used (#637).
- A mod file of your own could also be lost by an update: one you put in the mods folder after the update began was gone when that update failed, or was cut off (the computer turned off), and was undone. One with the same file name as one of the update's files was replaced by it. Both are kept in the mods folder now, switched off, and the message names them (#634).
- On a busy Windows PC, a server's **Friends** page could take 10 seconds to say how friends reach the server, and then couldn't tell whether playit.gg's program runs. It knows at once now. Uninstalling on such a PC could take a closed Minecraft launcher for an open one, and leave Craft Conductor's games in it for you to remove; that's fixed too (#629).
- With a comment behind a mod's `[[mods]]` in `craft-conductor.toml`, **Remove** on the Mods page said the mod isn't listed, and a mod list put back had the mod twice. With the mods written as one list (`mods = [ … ]`), adding one left a file that couldn't be read any more. Every way of writing them works now (#638).
- On a Mac with Apple silicon, a server for Minecraft 1.17 or older couldn't be set up: "Temurin has no Java 8 build". Eclipse Temurin has Java 8 and 16 for Macs with an Intel processor only, so that one is used now. It needs Apple's Rosetta; when that's missing, Craft Conductor says so and how to get it, also in **Check my setup**; and **Update shared Java** still updates the other versions (#648).
- When a program with a letter like ü in its name was running on a Windows PC, choosing playit.gg on a server's **Friends** page could fail with an error. So could the **Phone app** page, when somebody in your Tailscale network has a letter like Á in their name. What other programs answer is read now, whatever is in it (#645).

## 0.31.4 (2026-12-19)

**Fixed**
- On a phone that lost its connection while Tailscale was on, pressing a button did nothing: no message, and the page seemed frozen. It now says after a few seconds that Craft Conductor didn't answer (#567).
- Connecting a cloud for backups: when the sign-in's 10 minutes ran out, the box went back to **Connect** without a word. It now says so, and shows the time you have while it waits (#565).
- The menu button on phones was read out in English by screen readers in every language (#566).
- Connecting Google Drive, Dropbox or OneDrive in a browser on this computer ended on a page that said "Success! All done. Please go back to rclone.", a program you never chose. That tab now closes by itself once you've signed in, and Craft Conductor's page says when it's connected; if the sign-in didn't go through, the tab says so in Craft Conductor's words and language, with a button back. Pressing **Cancel** on Google's page left only "Help:" in Craft Conductor's sign-in box; it now says Google Drive wasn't allowed access, and to connect again and allow it (#530, #531, #561).
- In a language other than English, names were translated as if they were the page's own words: a server called "A Minecraft server" showed as "Un servidor de Minecraft" under **Craft Conductor settings** → **Connections** and on a server's **Java** page, and a mod's own description in the mod browser came out half translated ("Añade a mod menu to view the list of mods you have installed."). Names of servers, mods, players, backups and worlds, and what mod authors write, are now shown as they are (#538, #540).
- On a server's **Java** page in another language, the folder of a Java was introduced with a word meaning a time of day ("Tu propio Java a las C:\…"), "(shared)" stayed in English, and the **Why** line was all English. Each of those is a whole sentence in the language now (#535).
- While a server was busy, its card said what with in English in every language ("Iniciando · start…"), as did the note when the job was done, "… failed" messages, and the message when you pressed something while it was still busy ("busy: start is running"). Each says what's happening in words, in your language: "Starting…", "Checking for updates…" (#537).
- In a language other than English, **Craft Conductor settings** → **About & updates** listed what each part of Craft Conductor is for, and the online services it talks to, in English; one of them came out half translated ("puerto Public IP lookups and the internet test"). They're in your language now, and CurseForge is listed as it works now: with the key built into the downloads, or your own (#533, #534).
- The **Help** page in other languages had "or" in English between two names ("Detener estos enlaces or Enlaces nuevos"), and named three buttons in English ("Post to Discord", "Connect with SSH", "Check Minecraft …") (#536).
- The sign-in page's line under the password box ("First time? The password is PASSWORD…", "Forgot it?…") stayed in English in other languages (#539).
- The message after an update said Minecraft's new version twice ("Updated: Minecraft 1.21.1 -> 1.21.4", then "Minecraft 1.21.1 -> 1.21.4"), and a vanilla server's listed a loader it hasn't got ("loader (none) -> 1.21.4"). It says the version once, then what else changed (#555).
- The bell showed a long message's first lines, then the whole message again under them. Under the first lines it now shows only the rest (#557).
- When the control panel got no answer (the connection lost, or the page reloaded during an action), a red message said "Failed to fetch" in English, whatever the language, and stayed in the bell. Leaving or reloading the page now says nothing, and when Craft Conductor doesn't answer, the message says so in your language: check this device's connection, then try again (#559).
- On a first server's **Friends** page, pressing **Got it** on the guide's three hints one after another, quickly, could forget one of them: it came back the next time, and the guide didn't end. Each one is kept now (#544).
- With another language picked, the bell's messages from a server ("The whitelist of … is now on…", "… asks to join", a crash, an update that was held back) and the note after many actions (choosing how friends join, a player's ban or operator level, a game rule, a mod moved to players) were still in English. They're in your language now (#549).
- In another language, the bell showed a server called "A Minecraft server" translated under each of its messages ("Un servidor de Minecraft"). A server's name is shown as it is there too, and inside the messages (#551).
- With another language picked, a few labels stayed in English: the secure Tailscale address and your own address in **Remote access & phones**, the world type "Single biome surface" in a server's **Settings**, and the mod browser's categories ("Adventure", "Decoration"…) and links ("Source", "Issues"). They're in your language now; a category named after a mod keeps its name (#563).
- In another language, a server called "A Minecraft server" showed translated at the top of its pages and in the side menu. Its name is shown as it is there too (#553).
- In a language other than English, the note when something was done ended in English: "Buscando actualizaciones: up to date (Minecraft 1.21.1)". The same went for a backup ("created … (checked)"), an export, a roll back, a Java install, a modpack update and most other jobs, in the note and in the bell. Each one is in your language now, with its names and versions as they are; a modpack update lists what changed one line each (#542).
- A friend who still had an older Craft Conductor for friends open, then opened a newer one, got the older one's page back, and the newer one closed without a word. The older one now closes and the newer one opens its own page. If the older one is setting Minecraft up right then, its page still comes back so the setup isn't cut off; the next time the newer one is opened, it takes over (#517).
- Choosing a folder (**Change…** under **Craft Conductor settings** → **Folders**, or on the page that asks where to keep your files) on a slow connection, a phone far away say: a path typed while the window was still opening went on after the folder it then showed, so it couldn't be found, and **New folder…** pressed while another folder was still opening made the new folder in the one shown before. What you type now replaces the folder shown, and **New folder…** and **Use this folder** wait until the folder you opened is there (#451).
- On a server's **Backups** page, opened on a slow connection, **Restore…** first showed greyed out ("Stop the server first") for a stopped server, and then the whole list was drawn again, so the keyboard or screen-reader focus on it (**Check**, say) was lost (#505).
- In a language other than English, about 190 messages with a name or number in them were shown in English: "Java 21 is already on this computer", "Checking each mod for Minecraft 1.21…", the update offer, the Dashboard's update and modpack notes, the mod and shader pickers, and the names screen readers give the **Start**, **Stop** and **Delete** buttons of each server, among others. So were about 110 questions and short notes built the same way ("Remove Sodium?", "Stop My Server? 2 player(s) will be disconnected.", "Starting My Server…", and the notes after adding or removing mods), and about 150 more kept aside before being shown: the Dashboard's compatibility and modpack-update notes, the resource and memory warnings, the browser notifications, progress such as "3 of 12", and the join page's summary of the game; also 16 longer texts that had no translation at all, such as the warning before opening ports on the router and the question about Minecraft's EULA. A server's or mod's name in such a message is no longer translated along with it, and lists of names read "A, B and C" in the language chosen (#504).
- Now and then a page of the control panel opened half-styled (switches and buttons without their look, one covering another) or broke with an error, mostly on a busy computer: one of its files hadn't loaded. Craft Conductor used a new connection for every file and every status update and could run out of them; it now keeps a few connections open and reuses them. On a phone through remote access, each click and status update also no longer sets up a new secure connection, so the panel answers faster there. Switching off **Allow access from phones and other computers** still cuts other devices off at once (#460).
- In a language other than English, about 340 more texts were still shown in English: notes such as "Saved. Check for updates to put the changes into your launcher.", the update's steps and errors ("Downloading update", "The update failed."), the first sign-in help, the playit.gg, Discord and CurseForge key steps, the export and backup settings, the Java versions page, the mods to download by hand, the bell's and the Help page's picture captions, and short words such as "Copied", "Installing…", "just now", the **Yes** and **No** buttons, "Whitelist is on", "held at a picked version" or "Back to setup" (#527).
- Connecting Google Drive for cloud backups often failed with Google's "Error 403: rate_limit_exceeded", because it signed in through rclone's Google app, shared by everyone who uses rclone. It now signs in through Craft Conductor's own Google app, which may only see the backups it makes; your own Google client ID (Advanced) still works as before (#473).

## 0.31.3 (2026-12-11)

**Fixed**
- With Google Drive connected through your own Google client ID, **Sign in again** (after the sign-in stopped working) went through rclone's shared Google app instead, which Google often refuses as rate-limited. It now uses your own client again (#515).
- With another language chosen, a server called "A Minecraft server" showed a translated name on its card, and the delete window's name box suggested the translated name, which doesn't delete it. Server, mod and device names now always show as they are (#509). And the note that closing the tab doesn't stop Craft Conductor was half English (#510).
- On a server's Backups page, the list of copies in the cloud (Google Drive, say) didn't change after the last copy finished: it kept showing the copies from before, with one the cloud no longer keeps, until the page was reloaded (#512).
- When the cloud sign-in stopped working, each backup's **Not copied** showed a long technical message from the program that talks to the cloud. It now says the sign-in stopped working: sign in again, then **Try again** (#513).
- Someone invited as a moderator who opened a server saw **Start**, **Restart** and **Stop** for a moment (they did nothing) (#514).
- Connecting Google Drive for cloud backups never finished: after signing in, the card didn't say Connected, and the sign-in ended with only "<---End paste" as its reason (#507). And pasting the short address a phone shows (`http://127.0.0.1:53682/`, without its sign-in code) said it was "from another sign-in": it now says to copy the whole address, and how on a phone (#506).
- A server's **Settings** saved from two tabs (or pages) at about the same time could undo a change: saving put back the **Memory**, **Check every** and other settings above **Advanced server settings** as that page showed them when it opened. A save changes only what was changed on that page now (#490).
- When a server didn't start because a mod another mod needs was missing, newer Fabric Loaders' message made the Dashboard blame the mod that needs it, offering only to switch it off; it says which mod is missing and offers to add it now (#494).
- On the setup page, removing one of a CurseForge modpack's mods that other pack mods need (Architectury API from All the Mods 10, say) wasn't flagged before **Create my server**; those mods are flagged now (#493), also when another pack mod carries an older copy of the removed one (Uranus's Architectury in All the Mods 10: the FTB mods are flagged, #498).
- With German, Spanish, Chinese or another language chosen, about 320 pieces of text were still in English: on **Help**, **Friends**, **Remote access & phones**, **People**, the **Craft Conductor settings** sections and **About** text, the permission names, the bell's messages ("Server is up", "Updated: …") and the unsaved-changes prompt, among others. Text with a value in it (a port, a version, an address) is translated too now, older help text names the settings sections as the app does, and **Sign out** and **Quit** no longer break in the middle of the word in the sidebar (#491, #492).
- The bell's messages from earlier on were still in English in other languages: "Minecraft … is out; waiting on: …", "Modpack loaded", "Starting point", mods found in the Downloads folder or to download by hand, mods only for players, a crash with its log lines, and the leaving-out-a-pack-mod note; making an invite or phone link with network access off said "they" in English, and one sentence in Help started with an English "the" (#497).
- In other languages some English was still left: bell messages made of two parts (a removed pack mod with its note, mods found in the Downloads folder), an update's "(new install)" and its list of changes, a crash's "exit code", the name of the starting point, a deleted server's message; and in Craft Conductor settings the Modern/Classic note, the hidden-warnings count, a passkey's "last used", the whitelist lines and the Post to Discord hint (#500).
- In other languages, the window for deleting a server was partly English: its title, what each choice does, the line to type the server's name in, the Windows Firewall note and the question about removing that rule afterwards (#502).
- On Linux, asking Craft Conductor to stop (`SIGTERM`, `systemctl stop`, or `craft-conductor stop`) could leave it hung and ignoring stop requests until force-killed (#469).
- Joining a second server, its first setup showed the other server's setup in the **Progress** box above its own, and after a reload the box listed every setup since Craft Conductor opened. It now shows only the current setup (#475).
- Pressing **Update** on a server under **Servers you've joined**, right after setting up another, headed the page with the other server's name until a reload. And **Update** ticked the Minecraft Launcher and Prism even for a server set up in the Minecraft Launcher only: it now starts with the launchers the server was set up in (#476).
- About 370 pieces of text (on the setup, mods, friends, remote access, people, updates and help pages, among others) showed in English with another language chosen; they are translated in all nine languages now (#448).
- Leaving out one of a modpack's mods on the setup page made **Create my server** fail half-way with a script error, unless it was the pack's last mod (#425).
- On the **Backups** page, the first status update after the page opened still rebuilt the list, so the keyboard or screen-reader focus (on **What was backed up?**, say) could be lost once; the list is rebuilt only when your backups or the server's running state change (#474).
- After signing out while a server's page was open, signing in with a fingerprint or face, pairing a phone and opening an invite link failed with "login required" until the page was reloaded (#426).
- With the exports folder in a folder of your own, **Uninstall Craft Conductor…** deleted any folder in it that held an export, with your own files in it; only the exports go now (#427).
- In the **Uninstall Craft Conductor** dialog, what is left for you to do on purpose showed the same red cross as a step that failed; it has a plain info mark now. And when the dialog refreshed what it would remove (right after you typed the password, say), the first click on **Uninstall** could be lost; the dialog changes in place now (#477).
- When restoring a backup failed and the server's own world (left out of the backup) couldn't be moved back, it was deleted; it's kept and put back when Craft Conductor next starts (#428).
- The Docker image, its compose file, the Docker and headless guides and the router picture in **Help** said friends' downloads use port 8798; they use 8766, so with Docker invite downloads couldn't be reached (#429).
- On the setup page, leaving out one of a modpack's mods (or putting it back with Undo) now checks the whole pack again, so a mod that needed it is flagged before **Create my server** (#471).
- The Docker guide's way to update stopped the container without letting the servers save their worlds, the headless guide's log and restart commands named the control panel's service wrongly, and two wiki links to the example service led nowhere (#430).
- In the Classic style, the **Schedule** page's timeline had no lines or hour marks, and its backup marks didn't show (#431).
- The ping words on **Connected Players** (good, fair, poor) were harder to read than the rest of the page in the light look, and "poor" in the dark look; they now meet the same strong contrast as all other text, High Contrast included (#472).
- On the **Backups** page, the keyboard focus (on **Check** or **Restore…**, say) went back to the top of the page every two seconds; the list changes only when your backups do now (#432).
- Inviting someone, pairing a phone, adding a passkey or turning notifications on at a moment when another program (an antivirus, say) held Craft Conductor's file of them could remove everyone else's; it gives an error to try again now, and nothing is lost (#433).
- **Smooth survival** and **New lands to explore** failed to set up in the weeks after a new Minecraft came out, while their performance mods caught up ("FerriteCore has no Fabric build for Minecraft 26.4"). They now start on the newest Minecraft all their mods support, and move up once the mods are ready (#465).
- `craft-conductor web-password` stopped with an error when the password is set in craft-conductor.toml; it says so now (#434).
- In craft-conductor.toml, a word where true or false goes (`cloud = "yes"`) stopped Craft Conductor with "KeyError", and `true` where a number goes was taken as 1; both say what the setting must be now (#435).
- Connecting Google Drive for cloud backups could fail with Google's "Error 403: rate_limit_exceeded" (too many people signing in through rclone's shared Google app), and the card only said "Waiting for sign-in…" until it gave up after 10 minutes. It now says why and what to do, and **Advanced: use my own Google client ID** lets you sign in through a Google app of your own (#473).
- When an update of Craft Conductor failed and putting the previous version back failed too, the copy of the previous version the message pointed to had been deleted; it's kept now (#436).
- Updating a modpack while the server ran, to a version that changes only the pack's own files: its backup was made with the world still being saved, and if putting the files in failed, the world could lose play since the update. Saving pauses for the backup now, and the server is stopped to put things back, then started again (#438).
- Deleting a server could go ahead while Craft Conductor was still busy in its folder; it says to try again in a minute now (#439).
- Saving a server's Settings could lose a change saved at the same moment from another page; they're saved together, in one go, now (#440).
- Now and then, reading a running server's latest console lines failed with "deque mutated during iteration" (#441).
- With the page in another language, some messages stayed in English: much of the **People** page (inviting someone, roles, sign-in links), the prompt about changes that aren't saved, **Messages**, the memory warning before **Start**, the password rules and the mod version picker; they're translated in all nine languages now (#447).
- Commands sent to a running server at the same moment (from the console, a scheduled message and a backup, say) could reach it mixed together; a server that had frozen while asked something held up its console page; and one that stopped or crashed while asked to save its world before a backup was waited for a full minute. Commands go in one at a time now, and the wait ends as soon as the server exits (#449).
- With the exports folder in a folder of your own, changing where exports are kept moved any folder in it that held an export, with your own files in it; only the exports move now (#443).
- After moving the servers to another folder in Craft Conductor settings → **Folders**, the page now and then went on showing the old folder (and new servers could be made there) until Craft Conductor was restarted (#451).
- People you invited saw this computer's folders and addresses in a server's problem, its last job and the exports folder, and in console lines that wrote a folder with forward slashes or named a server kept on another drive; they see none of it now, as in the console.

**Changed**
- Each person you invited can have up to 5 passkeys and 5 devices with notifications of their own; the 20 of each are yours, so their passkeys and devices never stop you adding one.
- On Linux, the control panel open in a browser on the same computer takes much less of the computer's time: telling that it's you at the computer took 10 ms or more for each of its updates, now a few.
- The Docker image is 23 MB smaller: the source it's installed from no longer stays in it, and nor do the repository's tests, website and artwork.
- The downloads' secure connections (the control panel's secure address, and Craft Conductor's own connections to mod sites, Discord and cloud backups) now use post-quantum key exchange when the other side offers it, so traffic recorded today can't be decrypted later by a quantum computer (#416).

## 0.31.2 (2026-12-07)

**Fixed**
- Removing a mod from a modpack on the setup page that another of the pack's mods needs wasn't flagged before **Create my server**, so the server then failed to start; the setup page checks the pack whenever some of its mods were taken out (#393).
- Opening the **Setup** page of a failed modpack setup again brought back the pack's mods you had removed (#395), and showed a script error (#396).
- A server from a Modrinth modpack failed to set up when one of the pack's mods had been deleted from Modrinth, after searching every other Minecraft version; it uses the file the pack lists for that mod now (or goes on without it, saying which), and a modpack never looks for another Minecraft version (#411).
- **Uninstall Craft Conductor…** left the Fabric (or other mod loader) version it had put in the Minecraft Launcher for a single-player game or a friend's server; it goes with its games now, when nothing else uses it (#401).
- **Uninstall Craft Conductor…** deleted the shared Java of a server it kept because that server was still running, so the server couldn't start again; the Java stays with it now, and the report says why (#403).
- **Uninstall Craft Conductor…** left the firewall rules Windows made itself for Craft Conductor and its Java; it removes them too now (#407).
- The uninstall's progress ticked **Windows Firewall rules** when Windows' administrator prompt was answered No; it shows they weren't removed now (#408).
- **Uninstall Craft Conductor…** reported a failure for **Tailscale Serve** when Serve had already been switched off (#415).
- Connecting Google Drive for cloud backups failed with "decode simple map: illegal base64 data"; it connects now (#398).
- `craft-conductor restore` said *stop the server first* when the server was stopped but the control panel was open; it says to restore it in the control panel (or quit it first) now (#391).
- In the Backups list, a backup whose copy in the cloud was deleted to keep **Copies to keep there** still said it was in the cloud; it says **Not kept there** now (#404).
- A backup downloaded from the cloud restored as an older backup (only its files); its details go to the cloud with it now, so it restores the same way as the original (#405).
- In the Modern style, the colour of **Start** was also on the console's **Send**, on dialog buttons and on selected cards and tabs; only **Start** and **Create my server** have it now (#392).
- Screen readers read the **New server** tabs (**Quick start**, **Custom setup**, **Headless install**) as the page's name, and pressing one moved the keyboard focus into the form; each tab is read by its own name and keeps the focus (#397).
- On a phone, the **Schedule** page's "Schedules only run while Craft Conductor is open." squeezed into a word per line under the **Start Craft Conductor with Windows** tick box; they're on lines of their own now (#399).
- On the Dashboard's **Connected Players** card, a player's ping showed only a number and a mark, with a good ping in a green almost the same as the text beside it; it shows good, fair or poor beside the number now, in clearer colours (#412).
- On a Forge 1.20.1 server with players' ping on, every start warned about missing pack metadata for Craft Conductor's ping helper; it doesn't now. After **Stop showing ping**, the activity explains the one warning Forge then gives about the helper being missing (#414).
- Putting a single-player game in your launcher asked "Which launchers should have this server?" and ended by talking about joining a server; it talks about the game now, and says its updates come through **Check for updates** (#400).
- A friend's server named on the page (because another server here has its name) was still called by its own name in the page's heading and in "Next: pick … in your launcher"; the page uses the name you gave it now (#410).

## 0.31.1 (2026-12-03)

**Fixed**
- The first-time guide on **New server** could come back a moment after **Show all options**, when the page's regular refresh crossed with it.
- A server couldn't be made on a pre-release or snapshot: **Show beta versions** offered 26.4-pre-3 and the snapshots, but **Create my server** said *is not a Minecraft version* (#378).
- A CurseForge modpack with mods only for players (All the Mods 10, say) had all its mods checked before **Create my server** could be pressed, which took minutes; the pack's own mods aren't checked again now (#379).
- A mod added for both sides showed as **Both** in **Manage Mods** but as **Players** on the Friends page until the next update (#380).
- **Escape** didn't hide an ⓘ tip that was opened with a click (#381).
- On Windows, a roll back or getting Java for a new server could fail with *Access is denied* while the antivirus was still scanning the files just unpacked; it waits for the scan now (#382).
- Setting up a server could wait forever when the mod loader's installer got stuck on a download; it's stopped after 20 minutes with a message to try again (#383).
- `craft-conductor restore` run from a script crashed at its question; it says to add `-y` now (#384).
- On Linux, the program saved as `~/craft-conductor` (where Craft Conductor keeps its servers) crashed; it says to move it now (#385).
- Microsoft Edge showed two eye buttons on password fields (#387).

**Changed**
- The user manual and the Docker page say how to uninstall Craft Conductor in Docker (#386).

## 0.31.0 (2026-12-01)

**Added**
- **Help beside the page** (roadmap 33). **Help** at the top of every page, or **F1**, opens the user manual's part for that page beside it, so you can read and work at the same time; the page makes room for it and keeps what you typed. **Contents** shows any other part, **Open the full manual** shows the whole manual at the same place, **›** folds it to a strip at the side, and **✕**, **Escape** or **Help** again closes it. It follows you to the next page. On a phone it fills the screen, with **Close**. The first-time guide points it out on the new server's Friends page.
- Pressing a picture in Help or the user manual shows it full size inside Craft Conductor, with **Close** (or **Open in a new tab ↗**).
- **Cloud backups** (roadmap 40). Connect Google Drive, Dropbox, OneDrive or S3-style storage (Amazon S3, Cloudflare R2, Backblaze B2, Wasabi, MinIO) once in **Craft Conductor settings → Folders → Cloud backups**, then tick **Also copy to** your cloud in each server's Backup settings, with **Copies to keep there**. Each new backup is copied there in the background. The Backups list shows each copy's state (uploading, waiting, in the cloud, or not copied with why and **Try again**), and **In** your cloud lists the backups there, older ones too, with **Download** to bring one back and restore it. Signing in works from a phone or another computer too (handy for Craft Conductor on a headless server or in Docker): open the sign-in link there, then paste back the address the browser ends on. Google Drive only lets Craft Conductor see the files it makes. If the sign-in expires, backups go on here, the bell says so, and **Sign in again** picks the copies back up. The first time, Craft Conductor downloads rclone, a small free program it uses to reach the cloud, and checks it's exactly the file expected.
- **Schedule**, a page of its own under Maintenance (roadmap 45). **Running hours**: choose **Use a schedule** and paint the hours a server runs on a weekly timeline (on a phone, a list of days with time wheels); it starts by itself when they begin and stops when they end, after waiting for players to leave and a backup, if you like. Starting it outside its hours asks how long to keep it on. The scheduled restart (pick the days) and backups moved here from Settings, shown as pins on the timeline. On Windows, **Start Craft Conductor with Windows** keeps the schedule running after a restart of the computer.
- A server's **Settings** has a **Server icon** card: choose any picture and it becomes the 64 × 64 icon players see next to the server in Minecraft's server list (from the next restart). The server's card on **Your servers** shows it too.
- **How to make a webhook ↗** next to **Discord webhook URL** in a server's Settings opens Discord's own instructions.
- **Uninstall Craft Conductor…** in Craft Conductor settings → About & updates, and `craft-conductor uninstall`, remove Craft Conductor from this computer in one go: the program, its settings, and what it changed on this computer and the router (Windows Firewall rules, ports opened on the router, Tailscale Serve and a Cloudflare tunnel, Linux background services, the invite link handler). Everything is listed before anything is removed; servers and worlds, backups, exports and the games it set up in launchers are kept unless ticked, and deleting servers asks again, naming them. The backup lock key goes too unless **Keep the backup lock key** is ticked (the window warns that kept backups' locked parts won't open afterwards). The running servers are stopped first, with players told in game. The report lists what was removed and what's left to do by hand (the Tailscale and playit.gg apps, phones, browsers, other computers), and is saved in Downloads when something is left. On the page it's for the owner only, in a browser on this computer, with the password typed again.
- **Make a modpack…** on the Mods page turns a server's mods into a modpack file players open in their launcher: Modrinth (`.mrpack`) or CurseForge (`.zip`), chosen when it's made. It only links to the mod sites (no mod files and no config files), and names each mod it can't include, with why (roadmap 53).
- Creating a server shows its steps (downloading the modpack, choosing the mods' files, getting Java, downloading the mods with how many of how many, downloading the Minecraft server, the first start) and a progress bar, instead of only a spinner (roadmap 49).
- **Players' ping** on the **Connected Players** card (roadmap 47). The card showed **—** for everyone because Minecraft doesn't hand each player's ping to anything outside the server. Now **Show players' ping…** (for people who may manage mods) switches on a small helper of Craft Conductor's own, a plugin on Paper and Purpur (Minecraft 1.17 or newer) or a mod on Fabric and Quilt (1.20.2 or newer), NeoForge (1.20.2 or newer) and Forge (1.20.1 or newer), that is put on that server at its next restart and passes each player's ping on. The numbers then show with the same good, fair and poor colours and words (someone who has just joined shows **—** until Minecraft has measured them, not "0 ms"). It asks first, only that server gets it, and **Stop showing ping** takes it off again. Players install nothing. **Manage Mods** lists it as **Craft Conductor Ping** (Craft Conductor's own), with no **Change version** or **Remove**, and it doesn't count as one of your mods. Vanilla servers say why there is no ping, and so does a server on an older Minecraft than that. A snapshot, pre-release or release candidate gets no helper (the card says so), a file uploaded under **Local files** (on the Mods page or for a **New server**) can't be named `craft_conductor_ping-…` (that name is the helper's), and if the helper ever stopped a server from starting, the Dashboard would offer **Stop showing ping**.

**Changed**
- **A plainer user manual** (roadmap 42): **Getting started**, **Creating a server**, **Backups**, **Friends: playing with friends** and **For friends: joining a server** are rewritten in short steps and lists, with short headings, and with the names of buttons as the app shows them.
- **Shorter explanations in the app:** the 35 longest notes and ⓘ tips (phone pairing, uninstalling, cloud backups, the world map, router forwarding and more) say the same in fewer words, in every language. The ⓘ tip on **Create backup** is translated again.
- **Rehearse** is now **Test** on the Updates page (**Test it on a copy first**, **Test the update**, **Test again**), the same word as the server's Settings use.
- Craft Conductor says **server type** for Fabric, Forge, NeoForge, Quilt, Paper and the others everywhere, as New server does; some places said "mod loader" or "loader". (Single-player games keep **Mod loader**: there's no server there.)
- **The guided setup is now the New server page itself**, one step at a time (roadmap 43). The first time you use Craft Conductor, New server shows Quick start, then Server type, Minecraft version, Mods, World and Settings, one at a time, with **Next**, **Back** and **Edit** on the steps you've done; a ready-made setup goes straight to World. **Show all options** shows the whole page as usual. Once the server is made, its Friends page points out how friends outside your home get in and where the invite links are, until **Got it**. It replaces the checklist in the corner of the page. **Friends outside your home** is no longer on the New server page: choose it on the server's Friends page (playit.gg is picked to start with, and the whitelist is on). **Your Minecraft name** moved next to the EULA, so you can join your own server.
- **One mod list.** A server's mods and the mods only your friends' Minecraft gets (a minimap, shaders) are now in one list, **Manage Mods** on the Mods page, instead of two pages. Each mod has a tag saying where it goes, **Server**, **Players** or **Both**, set by itself (a guess marked **?** when a CurseForge mod doesn't say) and changed with one click; a filter shows one side at a time. The mod browser searches every mod at once and shows where each will go before you add it, and a mod that only runs on players' computers goes to **Players** instead of being refused. A mod that stops the server by reaching for players' parts of Minecraft now moves to **Players** by itself, and the Dashboard says so. The Friends page's **Mods for players** card is gone: **What friends get** counts their mods and links to the Mods page.
- A calmer look, in both Classic and Modern: cards, rows, buttons, the top bar and the sidebar are flat without page shadows or glow (the orange **Mod manager** alert, when it needs you, still glows), the Running light no longer pulses, and only what floats above the page (dialogs, menus, the bell, messages, tooltips) casts a shadow. Under a mouse, buttons and cards change colour instead of rising. In Classic's Light theme, card and table edges are soft grey instead of black; buttons and boxes you type in keep a clear grey edge.
- A fresh look for **Modern**, in Dark and Light: softer panels without edges, rounder corners, and calmer buttons (the main button stands out in the theme's colour, and **Stop** is a soft red). The Dashboard's top cards have round icons, rounded bars and a small graph of the server's speed (TPS), the **ⓘ** buttons are smaller, and simple one-colour icons replace the colourful emoji. Modern also has a new Craft Conductor icon, in the browser tab and on your phone's home screen. **Classic** looks the same as before and keeps its stone-and-magma icon.
- The top bar only shows the server, **Start**, **Restart**, **Stop** and the bell. **Light / Dark** and **Classic / Modern** have moved to **Craft Conductor settings → Appearance → Look**, on phones too (they're no longer in the menu). The sign-in page keeps its Light / Dark switch.
- The sidebar puts the pages you use every day first (**Dashboard**, **Friends**, **Players**, **Mods**, **Updates**), with **Backups**, **Java** and **Settings** under **Maintenance**, folded until you open it. There's no separate **Console** page any more: the Dashboard's **Live console** is the console, with **Logs folder** and **Crash reports** at its top right, and an old Console link opens the Dashboard. **Help**, **User manual** and **Craft Conductor settings** sit at the bottom of the sidebar, above **Sign out**.
- A calmer Dashboard: the widgets sit straight on the page (no panel of their own colour behind them), with more room between them. The top row has five cards, **CPU**, **RAM**, **Disk** (used / total), **Players** and **Performance** (TPS and its graph), with the details in each card's tooltip. The console has an **Activity / Console** switch (Activity is what Craft Conductor did for the server), and **Check my setup**, **Why am I lagging?** (was **Find what's causing lag**) and **Play on this computer** are under it. The Updates card, the separate Activity card and the "friends ask to be let in" notice left the Dashboard (they're on the Updates and Players pages), **Runtime Parameters** no longer repeats the state shown in the top bar, and **Send** is a calmer button. Spark's 30-second profile is offered with **Why am I lagging?**'s results.
- Page names (Dashboard, Friends, Backups…) are no longer repeated at the top of each page; screen readers still hear them.
- Calmer **Friends**, **Backups**, **Settings**, **Java**, **Mods** and **Updates** pages: longer explanations sit behind **ⓘ** buttons, while short safety warnings stay on screen. The "Make a download for friends" switch is gone from **Friends** and **New server** — friends' downloads are on automatically for every server (and turned on at startup for existing servers that had them off). Across the panel, only **Start**, **Create my server** and dialog confirmations keep the filled accent colour; other action buttons use the standard button style.
- **New server** now has two tabs: **Quick start** and **Custom setup**. Quick start opens first with the preset cards — picking one lets you name the server, pick how friends outside your home join and create it right away, or switch to **Custom setup** with everything pre-filled to change the version, mods, world or settings. Its **Friends outside your home** section matches the Friends page with the one-line playit.gg warning and **ⓘ** tooltip.
- Cleaner **Backups** and **Manage Mods** rows: each backup row now has a single **Restore…** button that opens a choice between **Roll back the whole server** and **Put back an area…**; **What changed** in New server → Manage Mods starts folded until you open it; and Manage Mods rows show the mod's version and source inline after its `selected by you` tag, without the repeated Minecraft/loader line or `.jar` filename, with row buttons aligned on the right.
- The Craft Conductor website: **Try the live demo** and **Download** are right at the top, the demo's choices only show once you open the demo (a slim **Try it before you install** strip keeps the button and the QR code for your phone), the platform and download lines are easier to read, and the cards and buttons have the same calm, flat look as the app.
- A modpack's own mods are no longer checked before **Create my server** can be pressed, or when the server is installed: its maker already did that, and a big pack had to download every file first. Mods added on top are still checked (roadmap 54).
- The Windows Firewall card in About & updates no longer says its rules stay when Craft Conductor is deleted: Uninstall removes them too.

**Fixed**
- On a Mac, the invite page and the manual said to right-click the downloaded file and choose **Open**, which macOS 15 and later no longer allow (and the downloaded file isn't runnable yet). They now give the one Terminal line that opens it, and the invite page shows the invite to paste in (it no longer says the invite is already copied).
- In the user manual inside Craft Conductor, **Getting started**'s numbered steps started again at 1 halfway through.
- The user manual and Help named some things that weren't there any more: **Open the ports on my router by itself** (it's **Automatic port forwarding (UPnP)**), **Before a new Minecraft goes in by itself, try it on a copy of the server first** (it's **Test new Minecraft versions on a copy first**), a **Friends** step on New server, and some backup settings. The low disk space warning sent you to **Settings → Backup copies**, which no longer exists: it now says **Craft Conductor settings → Folders**.
- On a friend's computer, opening Craft Conductor again without an invite showed the server set up last instead of **Servers you've joined**, until the computer was restarted. It now always starts at the list, and a finished setup has **← Servers you've joined** to go back to it (#354).
- Two servers with the same name (two people who both kept "A Minecraft Server") looked the same in a friend's launchers and in **Servers you've joined**. The friend's page now asks for a name for the second one, suggesting "A Minecraft Server (2)", and keeps it when it's updated (#355, #306).
- On an iPhone, opening a pairing link could show the sign-in page instead of the pairing page, for example in a tab already on the sign-in page (#356).
- With playit.gg installed but not running, a server's Friends page offered to download and install it again. It now says it's installed but stopped, and how to start it (#357).
- Rolling back to a backup made before a modpack update put the mods back but left the pack on the new version, so its update wasn't offered again. The pack's version goes back too now (#358).
- A server whose setup failed, opened again at its **Setup** page, forgot its **Local files** mods (with no way to remove one that kept the setup failing) and its name. The form now shows what it was made with: its mods, your own files (removing one takes it out of the server), its modpack and its name (#359).
- Someone invited saw a Java version in a server's Activity hidden as if it were an address (`jdk-[address hidden]`). Version numbers in names aren't hidden any more, only real addresses (#360).
- Mods downloaded by hand, on a phone: the panel showed text about the computer's Downloads folder, the **Download** link could get the wrong version of the file, and the list had little room. On another device it now shows only what applies there, the link downloads the exact file, and the list gets most of the screen (#361).
- Notifications were turned on in two places (**Sounds & notifications**, and **Connections → Phone app**), so it was easy to pick the wrong one. They're now turned on in one place, **Sounds & notifications → Notifications**: on a phone, notifications that come even when the app is closed; on a computer, the browser's, with those that come when the tab is closed below. **Phone app** points there (#332).
- The folder browser (**Change…** for where files are kept, and **Choose the folder…** for mods downloaded by hand) could open the folder it started on instead of the one you typed, when you typed it before the list had loaded.
- In the Modern look, the mod browser showed **← Back to the list** on wide screens too, where the mod's page is already beside the list.
- A Forge server for Minecraft 1.20.3 couldn't be made: setup failed with "Forge installer did not produce …win_args.txt" (`unix_args.txt` on Linux and macOS). Forge's only build for 1.20.3 (and its first builds for 1.20.4, which a modpack can ask for) installs differently from the others; Craft Conductor now starts those from the jar they install, and they run like any other Forge server (#340).
- On Windows, a setting saved at the same moment Craft Conductor was reading its settings could fail with "Access is denied", or Craft Conductor could take its settings for empty for a moment. A save then could put every other setting back to its default. Now it waits that moment out. The secure Tailscale address also keeps its way in after a restart, instead of moving when Windows hadn't let go of it yet.

## 0.30.7 (2026-11-22)

**Fixed**
- Importing a world (or a modpack or an exported server) that held a file with `?`, `*`, `<`, `>`, `"` or `|` in its name failed with "[Errno 22] Invalid argument" on Windows, and nothing was imported. Such a file is left out like the other names Windows can't make, and the rest comes in (#314).
- **Roll back to this** while another program held a server file open (an editor with `server.properties`) said "it couldn't be unpacked ([Errno 13] Permission denied …)". It names the file that's open in another program and asks you to close it and try again; the server is still left as it was (#316).
- With UPnP switched off on the router, **Craft Conductor settings → Connections → Router** said "Your server is open to the internet" right above "It didn't work: no router answered". It only says the server is open once the router opened a port; until then it says nothing is open on your router now (#326).
- Deleting a server that had a Windows Firewall rule only brought the rule up after the server was gone. The **Delete** confirmation now says the server has a rule in Windows Firewall, and that you'll be asked whether to remove it (#311).
- When the Cloudflare quick tunnel closed by itself after 4 hours, only Craft Conductor's command window said so: the **Control panel away from home** card kept showing "On the internet until …". The bell (and phones that get tunnel notifications) now say the control panel is off the internet again, and the card says when it closed (#323).
- On a friend's computer, setting up a second server with the same name as one set up before (two people who both kept "A Minecraft Server") took the first off **Servers you've joined**, so it could no longer be updated without a new invite. Both are kept, each shown with its computer's address (#305).
- On Windows, **Browse…** in the folder browser opened Windows' folder picker behind the browser, so nothing seemed to happen (and pressing it again said a picker was already open). The picker now comes up in front (#304).
- Someone invited with **Manage mods** on a server whose setup waited for a mod downloaded by hand couldn't reach the box to drop it in: every page sent them to the Dashboard, which only said "1 manual download(s) needed". Their **Your servers** card now has **See progress**, which opens the setup's progress with the hand-download panel (#334).
- An export of a server with an accented name ("Rückkehr Café") dropped those letters from the file name ("Rckkehr Caf …"). The export keeps the server's name as it is written, in any language (#300).
- Adding a player while Mojang was busy (it limits how many names one network can look up) said "there is no Minecraft account named …". Craft Conductor asks Mojang's other lookup, and when both are busy it says Mojang is busy and to try again in a minute; a running server's "That player does not exist" is checked the same way (#307).
- For a server friends join through playit.gg, **Check my setup → Test from the internet** tested your home's address and said the server "can't be reached from the internet", an address friends never use. It says friends join through playit.gg and points to the playit.gg tunnel line instead (#308).
- With a folder chosen for backups (**Craft Conductor settings → Folders**), a server folder from elsewhere added to the list (with `craft-conductor start` in it) kept its backups in its own folder. It follows the chosen folder, with the backups it had; a backups folder set by hand in its `craft-conductor.toml` stays (#302).
- After a new server's setup failed, trying again forgot how friends outside your home join: the server's Friends page said "Not chosen yet". The way chosen when the server was made is kept, and the setup page says which it is (#301).
- A server made with `craft-conductor create` in the servers folder while the control panel was open said "not installed yet" until it was started. The panel sees the Minecraft version as soon as create finishes (#303).
- After **Update shared Java**, the old release (about 190 MB) could stay forever: a note left by a server's Java that had ended named a process number Windows later gave to another program (Chrome, say), so it counted as still in use. A note only counts while its process is the one that wrote it (#315).
- Two control panels on one computer (two Craft Conductor homes, both opened at `localhost`) signed each other out. Each panel's sign-in is its own now, and paired phones stay paired through the update (#324).
- A phone said "Notifications are on for this device" but got none when Craft Conductor no longer knew it (installed again, or another home at the same Tailscale address). It's turned on again by itself, with this Craft Conductor's key (#309).
- Signing in as someone else on a phone kept its notifications going to the person before, while it said they were on. A device's notifications follow whoever is signed in, and **Sign out** stops them for the person leaving (#313).
- The phone's "Turn on notifications" strip stayed after notifications were turned on from it, until the app was opened again. It goes as soon as they're on (#312).
- On an iPhone, the bottom of the menu (**Sign out**) was hidden behind Safari's address bar. The menu fits the part of the screen that's visible (#345).
- An update on a disk too full for its backup still warned the players for 10 minutes and stopped the server, and only then said the backup couldn't be made. Once its files are downloaded, the update checks that the backup will fit (by the size of the last one) and says so straight away; the server keeps running (#310).
- **Updates → Look for a new version of the pack** offered the pack's versions for older Minecraft versions too, and updating to one moved the world back to an older Minecraft without a warning, which can damage it. They aren't offered any more (the card says how many were left out), and such a version is refused (#329).
- On a phone, **Mods → 🔎 Download mods** left about an inch of the screen for the results, and the **Add selected mods** bar scrolled away with the page. The browser takes the whole screen, its filters fold into **Filters** (the search stays), the bar stays at the bottom, and a mod's page opens over the list with **← Back to the list** (#331).

## 0.30.6 (2026-11-15)

**Added**
- While friends ask to be let in, **Players** in the sidebar and the server's card on **Your servers** show a red dot with how many, until each is answered. Moderators see it too (and get it in their bell); people who can't answer requests don't (#239).
- The folder browser has **Browse…**, which opens the computer's own folder picker (File Explorer's on Windows) when the page is open on the computer Craft Conductor runs on. The list of folders keeps the same height, so the window no longer jumps as folders are opened (#229).
- Importing a world on **New server** says which mods it was played with (from its `level.dat`) when the server won't have them, since their blocks and items are lost: **Choose another world** or **Use it anyway** (#234).

**Changed**
- A Vanilla server has no **Mods** page in its sidebar, and adding a mod to one is refused before anything is written: each try used to leave a `[[mods]]` entry that made its `craft-conductor.toml` unusable (#237).
- On a friend's computer, two servers with the same name (two people who both kept "A Minecraft Server") each get their own game folder, launcher profile, Prism instance and extras; setting one up no longer undoes the other. A server set up before keeps its folder. An export takes the server's own id along, so friends keep their setup after a move; a copy imported next to the original gets a new one (#254).

**Fixed**
- Friends of a server made from a modpack got its mods but not its configs and scripts, so a pack like All the Mods 11 refused them ("registries with unknown keys"). Their Craft Conductor now downloads the pack itself from CurseForge or Modrinth and takes its files from it, as launchers do; a friend's own `options.txt` is kept (#288).
- A stop asked for while the server was still starting was lost ("An unexpected error occurred while trying to execute that command"), and the server came up and ran until it was forced to stop two minutes later. It's sent again as soon as the server is up (#293).
- On Linux started with no locale (cron, `runuser -l`, a minimal container), Java couldn't start from a folder with letters outside ASCII. Craft Conductor starts it with `LC_ALL=C.UTF-8` then (#292).
- On a computer without a screen, the sign-in page said the password was PASSWORD and the password page that you were signed in with PASSWORD, though a one-time password had been made (and PASSWORD is refused there). They point at the one-time password now, and it no longer ends in a "!" that read like punctuation (#291).
- **Roll back to this** could fail once with "Access is denied" while OneDrive was syncing the server's folder. It tries again for a few seconds (#290).
- New server → a modpack linked the newest file of a mod to download by hand (All the Mods 11's Player Animation Library 1.2.9), but setup waited for the pack's own file (1.2.8), so the one downloaded never counted. The page links and takes the pack's file now (#280).
- A text and naming batch (#287): "an Craft Conductor" is "a Craft Conductor"; a new server named "Rückkehr Café" gets the id `ruckkehr-cafe` (not `r-ckkehr-caf`); output sent to a file or another program on Windows is UTF-8, so accented names read right; and an imported export whose name was damaged is named in the log (not "imported None").
- A damaged world on Minecraft 26.x ("Failed to load world data. World files may be corrupted") got no explanation on the Dashboard. It's explained as a damaged world, with **Open Backups** (#286).
- A server made with **Only friends at home** showed "You chose playit.gg" while its setup ran. The box follows the choice the server was made with (#285).
- **Check my setup → Reachable from the internet** answered from a 5-minute cache, so a port just opened or closed was reported wrongly. It asks again each time (#284).
- A mistake typed into a server's `craft-conductor.toml` while Craft Conductor runs (`warn_minutes = 5`) was only in the console until a restart. The server's card on **Your servers** names it at once, while the server keeps its earlier settings (#283).
- With a folder chosen for backups (**Craft Conductor settings → Folders**), a new server's backups went back into its own folder once its setup finished. They stay in the chosen folder (#282).
- "The whitelist of … is now on" was in the bell but not in the server's **Activity**. It's in both (#281).

## 0.30.5 (2026-11-01)

**Fixed**
- A single server run with `craft-conductor run --web` answered "internal error" to a mod check run in the background, to a friend asking to join (and to **Allow** or **Ignore**), and to the **Use a free port** fix (#255).
- Changes to a server's craft-conductor.toml made at the same moment (two settings saved close together, or a setting changed while mods were being updated) could lose all but one, and a page or the server could read the file half-written and report "[server] loader is required". Changes take turns now, and the file is replaced whole, so a crash or power cut mid-save can't leave it cut short either (#256).
- Sending a new server's setup page again (a second click, or a second browser) while its setup was still running could delete the world being imported and move files into its mods, before being told the server was busy. It's refused before anything is changed now (#257).
- With the server stopped, two players added to the whitelist (or made operators, or banned) at the same moment, such as two **Allow** clicks on join requests or the Discord whitelist sync, kept only one of them. Each is kept now (#258).
- Saving two mod lists at the same moment (two clicks, or two browsers) could fail on Windows with "The process cannot access the file because it is being used by another process", or keep only one of them. Two changes to a server's settings at once could also lose one. They take turns now (#259).
- On a friend's computer, adding two shaders, resource packs or mods to their own extras in quick succession (or one while **Set up** was checking them) could keep only one of them. Each is kept now (#260).
- On Windows, accented letters and emoji came out garbled ("CafÃ©") in the report downloaded from **Check my setup**, in the explanation of a crash, and in what **Find what's causing lag** found. They're read as Minecraft and Craft Conductor write them now (#261).
- On a slow connection (a phone away from home) or a busy computer, the **Console** could show the same lines two or more times, as could the events on the **Dashboard** and while a new server is set up, and **Test these mods**' test boot showed each line of its log several times and its result (and **Mod test finished**) more than once. The page now waits for each answer before asking again, so each shows once (#262).
- Two servers whose folders have the same name (added from different places) both copied their backups into one folder under **Also copy every backup to**, and keeping the newest few of one deleted the other's copies: a server backed up every hour could leave the other with none. Each server gets a folder of its own now (`Survival-2` for the second); copies already made aren't touched (#263).
- With a folder chosen for backups (**Craft Conductor settings → Folders**), a new or imported server named like one taken off the list (its files kept) could be given that server's backups folder, and keeping the newest few of the new server deleted the kept server's backups, the oldest first. A new server gets a folder of its own now (#264).
- A number in a stopped server's `server.properties` that isn't one (`max-players=twenty`, typed by hand) made the whole control panel say "reconnecting" on every page, though Minecraft itself just uses its default. Craft Conductor uses the default too now (#265).
- A setting of the wrong kind typed into a server's `craft-conductor.toml` (`warn_minutes = 5` rather than a list, or a number for a folder) stopped Craft Conductor altogether, every server's page with it. The server is listed with what's wrong instead, as for other mistakes in the file. `jvm_args` written as one string (`"-XX:+UseZGC -Xss2m"`) works too: each letter went to Java as a flag of its own (#266).
- **Import a server…** answered "internal error" for an export whose details were damaged or edited (a name that's a number, a list that isn't one). Those details are left out now, and the server is imported (#267).
- A modpack file whose list of files was damaged (a detail of the wrong kind) stopped the install halfway, with the server's mod loader and Minecraft version already changed, and answered "internal error". The pack is read without those details now, before anything changes (#268).
- A pasted invite link with a damaged port or address (`:99999`, a broken `[` address) printed a Python error from `craft-conductor join` instead of saying the link isn't an invite (#269).
- **Security:** when a message to a server's Discord webhook couldn't be sent, the webhook's whole address (which works as its password) was written into the server's activity on the **Dashboard**, where everyone invited to view that server could read it. Only what went wrong is written now. If your webhook ever failed while others had access, make a new one in Discord (Edit Channel → Integrations → Webhooks) and paste it into the server's settings (#270).
- While **Rehearse the update** was trying an update on a copy of a server, the server could be deleted, taken off the list or moved to another folder (**Craft Conductor settings → Folders**). The copy runs from inside the server's folder, so on Windows deleting stopped halfway and the copy was left running with no way to stop it. These now ask to stop the rehearsal first (#271).
- A damaged `hub.json` (Craft Conductor's own settings, or one edited by hand) with a part of the wrong kind could stop Craft Conductor (the list of server folders added from elsewhere), or make every page say "reconnecting" (the friends' download port), or the router or Discord page answer "internal error". Such a part is ignored now, as if it weren't set. The same for the getting-started guide's part of it, a damaged note of a folder move under way (it stopped Craft Conductor starting), and a shared mod list whose mods aren't a list ("internal error" on importing it) (#272).
- An unexpected error in Craft Conductor's own background work (looking for servers, the router, friends' downloads, a server's schedules) stopped Craft Conductor altogether, or left a server's Minecraft running with Stop no longer reaching it; in **Whitelist through Discord** it stopped the bot for good, without a word. It's written in the log and the work carries on now (the bot connects again) (#273).
- A damaged sign-in file (`web-auth.json` holding `null`) made every page, and signing in, answer "internal error", locking the owner out. It's treated like one that can't be read: sign in on this computer with the default password, then choose your own. A damaged list of invited people broke the **People** page, and a damaged list of paired phones (or of phones getting notifications) broke every paired phone's page (or the notifications) (#274).
- A server whose `craft-conductor.lock.json` (the list of what's installed) was damaged vanished from the Servers page, or was listed as if its `craft-conductor.toml` had the problem. It's listed with what's actually wrong now (#275).
- The **World** page could take half a minute to open when the server was too busy to answer (while still starting, or generating chunks): it asked about each game rule in turn, waiting 2 seconds for each. It stops at the first one that gets no answer now (#276).
- Messages that went only to Discord and phones ("The whitelist of … is now on", "Bedrock players: Geyser was set up…") were only in the server's **Activity** when neither was set up. They're in the bell too now (#241).
- The bell kept only the first 500 characters of a message, so a failed setup's message stopped in the middle of the Java error, before where the details file is. It keeps the whole message now, and a long one scrolls (#244).
- Right after a failed update put the previous version back, **Update now** said "no craft-conductor update is available" until **Check for updates** was pressed. It looks for the update itself now (#245).
- On a Fabric (or Quilt) server, a mod that stopped the start with "… provided by '<mod>'" got no explanation on the Dashboard. It's named now, and one that only runs on players' computers gets **Move … to players' mods** and **Switch … off**, as on NeoForge (#231).
- All the Mods 11 couldn't be created: the players' check said Player Animation Library was missing, though it was downloaded by hand. A mod to download by hand counts for players too now (#242).
- After Craft Conductor restarted, an open setup page never found the mods downloaded by hand in Downloads. It asks again which files to look for (#243).
- On **New server**, choosing **Open a port on my router** replaced a port you had typed with one Craft Conductor picked. A port you type stays (only 25565 is swapped) (#232).
- Retrying a failed setup kept a mod file you had removed on the setup page, and the world imported on the first try though you had chosen a new world, so it failed the same way. The retry now does what the form says (#235).
- A mod file of your own moved to players' mods couldn't be put back on the server. **Manage Friends Mods** has **Put back on the server** for your own files now (#236).
- Importing a world last played on a newer Minecraft than the server's gave no warning, and the setup's first start saved it in the older version (which can lose what the newer one added). The **World** card now says so, with **Use Minecraft …**, **Choose another world** and **Import anyway**; the server isn't made until you choose (#233).
- Screen readers read every console line aloud, drowning out errors. The console isn't announced by itself any more (it can still be read on purpose). On **Players**, pressing **Whitelist** (or another button) with no name says "Type a player name first." (#238).

## 0.30.4 (2026-10-29)

**Changed**
- **Restart** with players on the server asks first: "Players online. Do you want to give them a minute warning and restart?" **Yes** tells them "Server restarting in 60 seconds" in game and restarts a minute later (**Stop** during that minute stops the server instead); **No** leaves the server running. With nobody on, it restarts straight away as before (#205).
- The website's **Real-world testing** page has **All Tests Completed** in its **Test run** list: every test's latest result from all test runs, with the newest version it passed in, so what's still never been tried is easy to see. The Dad Test is on hold for now and no longer shown.
- The website's **Product walkthrough** shows the video's thumbnail until you press it to play.

**Fixed**
- When the new version stopped right after an update's restart (before it was up), the previous version only came back after 3 minutes of "Waiting for the new version to start…". It now comes back within seconds, and says the new version stopped right after starting (#194).
- **Router (UPnP)** opened the port of every server on the router, also those set to **Only friends at home**, so a server meant for your home (often without its whitelist on) could be reached from the whole internet. Only servers set to **Open a port on my router** are forwarded now, and switching one back takes its forward away (#201).
- Bedrock players couldn't join a server with Geyser 2.12: it takes only Bedrock's new connection method at first, and a player who adds the server by address got straight back to **Back**. Craft Conductor now sets Geyser to take both (after its first start, the bell asks you to restart the server once), with a UDP port of its own for the new one, and the Friends page, Router (UPnP) and Windows Firewall cover all of Bedrock's ports. On Windows, the Bedrock invite link has **Add to Minecraft** (#211).
- A Bedrock player's name (a dot and their Xbox gamertag, like `.Steve`) was refused on the **Players** page ("not a valid player name"), so they could only be whitelisted with a console command, and they never showed as online. The Players page, join requests and Discord's `/whitelist` take it now, and Bedrock players show in **Connected Players** (#212).
- Making a server from a big CurseForge modpack (All the Mods 11) ignored the pack's server pack again ("couldn't read … server pack"), so which mods are only for players was guessed from Modrinth. CurseForge's download site changed how it answers; the server pack's list is read again (#191).
- Updating a modpack could be refused with "MixinExtras 0.3.5 is the one there" when one mod carries an old copy of MixinExtras, though Fabric Loader brings a newer one and uses it. The newer copy counts now (#192).
- After a failed start, the Dashboard kept saying "The server didn't start" once the server had started, if that start installed a mod change first. The message goes as soon as the server is up (#188).
- A map preview and a **Test these mods** run started at about the same time could pick the same temporary port; the test then failed with no reason given, as if the mods didn't work together. Each gets its own port now (#163).
- On **New server**, a port you typed went back to the suggested one when you went to another page and came back, while the name and other choices were kept. It's kept now (#195).
- A friend whose Craft Conductor was still open got the old mod list when they opened the same invite link again, and wasn't told when the owner had paused the links to fix the mods. Opening the link again asks the server again (#210).
- After an update that failed and put the previous version back, `craft-conductor-windows-x64.failed.exe` stayed in Craft Conductor's folder for good. It's removed when Craft Conductor next starts (#193).
- A mod file of your own that only runs on players' computers was said to have "crashed while loading, check for an update". The Dashboard now says it only runs on players' computers and offers **Move … to players' mods** (your own files in the friends' download) or **Switch … off** (#189).
- When a new server's first start failed, the pop-up at the top held the whole Java error (dozens of "at …" lines) and covered the setup page's buttons. Pop-ups stay short now; the whole message is in the bell (#204).
- With **Only friends at home** chosen, the "Creating your server…" page still showed how to forward ports on your router. It's only shown for **Open a port on my router** now; with playit.gg it says the Friends page walks you through it (#196).
- The router guide said never to forward the control panel's port "8765", even when the control panel uses another port. It names the port it really uses (#203).
- A Modrinth modpack server was described by the version's title only ("Chaos Cubed Hotfix 3.0"), not the pack. It's "Vanilla Perfected 1.0.3+26.2 (Chaos Cubed Hotfix 3.0)" now, and the pack's newer versions show their version numbers (#197).
- With the server folder in OneDrive, **Roll back to this** failed with "Access is denied" and left copies of the server behind (`server.replaced`, `server.restoring`): OneDrive marks the folders it syncs read-only. Craft Conductor deletes read-only folders now, everywhere it deletes folders, and an old copy it still can't delete no longer stops a restore (#216).
- A Java download cut off by closing Craft Conductor stayed in the shared Java folder for good (`.download-…`). It's removed the next time the shared Java is tidied (#199).
- When Craft Conductor put right something it was stopped in the middle of (a roll back, an update, **Replace the world**), it only said so in the server's **Activity**. The page now says so once, and it's in the bell (#200).
- With only MBs of disk space left, the warning said "Only 0.0 GB of disk space left". It says "Only 30 MB" now, in **Check my setup** too (#215).
- What an invited person did showed in the activity as "players/action". It says what they did now: "kicked Steve", "added Sam to the whitelist", "broadcast "…"" (#209).
- The invite page (and the sign-in page) couldn't be scrolled in a full-screen window, so the button that creates the sign-in could be cut off. They scroll when they're taller than the window now (#208).
- In **Manage Mods**, a mod row with a long notice squeezed its own buttons so that "required" and "Remove" broke in the middle of the word. They keep their width now (#190).
- With Craft Conductor's home on a USB stick, **Use these folders** on the first visit refused the folders the servers were already in ("on a removable drive"). Keeping folders where they are is always allowed now, with a warning to keep the drive plugged in (#214).
- After **Use Tailscale** in **Remote access & phones**, the phone pairing list didn't offer the secure Tailscale address until the dialog was opened again. It does straight away now (#213).
- Starting a server didn't ask when other programs already use most of the memory: only when the servers together were given more than the computer has. It also asks now when the server is given more than is free right now (#187).
- A friend's setup page showed the word "null" above the launcher choice when the server's whitelist is off. It's gone (#164).
- A mod with only beta builds (Simple Voice Chat), added in **Add Friends Mods** with **Show beta builds**, wasn't added to the server ("only has beta builds") and was left out of the friends' download. The beta you agreed to now holds for both (#165).
- With a screen reader: the **Your servers** cards' buttons now say which server they're for ("Start Alpha"), "running" is no longer said again every few seconds, the **Players** page's name and reason boxes and the **Java** page's version box have names, and the **Console** page has a page heading like the others (#217).

## 0.30.3 (2026-10-25)

**Fixed**
- When a new server's first start failed (a modpack with a mod that only runs on players' computers, such as Controlify in Actium), the setup page forgot the modpack, the server's name and its port: pressing **Create my server** again would have made a plain server. It keeps all your choices now, and when the mod to blame only runs on players' computers it offers **Move … to players' mods** or **Leave … out** (#174).
- Closing Craft Conductor during **Settings → Replace the world…** put the old world back the next time, but left the half-unpacked new world next to it, so every backup grew by its size. It's removed now (#175).
- Closing Craft Conductor during **Backups → Roll back to this** left the server as it was, but nothing said the roll back hadn't happened, and the half-unpacked backup stayed next to the server. Craft Conductor now says so when it opens and removes it (#176).
- The guided setup ticked **Join it yourself** and **A friend joined** when nobody had joined: banning a player by name, or adding one to the whitelist, counted as them joining. Only players who join the game count now (#178).
- After Craft Conductor restarted, the guided setup's checklist stayed on top of the sign-in page. It's hidden until you sign in again (#179).
- Some text boxes had only grey example text and no name for screen readers: on **Mods**, the Modrinth search, the CurseForge project id and the saved mod list's name; on **Backups**, the backup's label and **Also copy every backup to**. Each has its own name now (#180).
- On **New server**, choosing a **Quick start** card with the keyboard sent focus back to the top of the page. It now stays on the server type the card picked, and the same goes for the other choices that redraw the form (#181).
- The guided setup's checklist could cover buttons, such as **+ New single-player game** on the **Servers** page. The page now leaves room for it: beside the page on a wide screen, below it otherwise (#182).
- The bug report from **Check my setup** hid Java's version as if it were an address (`jdk-<ip>+1`), and four-part mod versions too, and turned the time at the start of each line of the server's log into `[<ip>]`. Version numbers and times are kept now; players' addresses are still taken out (#183).

## 0.30.2 (2026-10-25)

**Fixed**
- Joining a friend's server with **Prism Launcher** added nothing to Prism when Prism keeps its instances in another folder (Prism's **Settings → Launcher → Folders → Instances**, e.g. on another drive): the instance went to Prism's usual folder, where Prism doesn't look, and nothing launched. It now goes in the folder Prism uses. Single-player worlds are found there too (#169).
- Joining a friend's server with the **Minecraft Launcher** made a profile that closed the game as soon as Play was pressed, unless you'd played that Minecraft version before: the launcher looked for that version's game file without downloading it. The launcher now downloads it (#170).
- On Windows, two copies of Craft Conductor on one computer could both use the friends' download port (8766) without any message, so a friend's invite could reach the other copy and fail. The second one now gets "port in use", as on Mac and Linux (#171).

**Changed**
- Website publishing uses Ubuntu’s official HTTPS package mirror for browser-test dependencies, avoiding long stalls on the runner’s Azure mirror.
- The website’s **Product walkthrough** now plays the Craft Conductor YouTube video. The player loads only when you press **Watch video**.
- The project website now matches the app's Modern look, with Roboto text, a cyan selection in the sidebar and orange branding. **What it does** has centered text and shows large, uncropped screenshots in a sliding carousel with arrows and keyboard controls, with each title and description below its picture. The taller homepage has a larger video area; **Download** and **Try the demo** remain in the sidebar.

## 0.30.1 (2026-10-21)

**Fixed**
- After **Craft Conductor settings → Folders** moved the servers (or the backups, or the exports) to another drive, files that hold a secret had that folder's permissions, readable by every account on the computer: a server's `server.properties` with Minecraft's management secret until the server started again, and backups with their locked part. They're now this account's only in their new place, as they were before. A `server.properties` with its passwords put back by restoring a backup was the same until the server started; it's private at once now too (#138).
- Restoring a backup made before **Folders → Backups** moved the backups put back that server's old backups folder setting with it: its **Backups** page then listed none, and **Keep them in each server's folder** said "Moved." but left its backups behind. Restoring now keeps where the backups are kept (#136).
- On Windows, **Updates → Rehearse it on a copy first** stopped at once while the server was running ("another process has locked a portion of the file", for `world\session.lock`). The copy now leaves that file out, as backups and exports do; the copy makes its own (#131).
- A rehearsal counted each line of a logged error's stack trace as one more error, so a good update could read "errors: 96". A stack trace is now one error, counted for the mod it went through when it names one (#131).
- On Windows, the Java Craft Conductor downloads couldn't start ("could not find java.dll") when Craft Conductor's folder had letters outside the computer's code page: Japanese, Chinese or Cyrillic letters on an English Windows, as in a user name. A server couldn't be made at all. Java finds its own files by its folder's name, through that code page, so the Java Craft Conductor downloads now goes in a folder of your account's own in ProgramData (`C:\ProgramData\craft-conductor-java-<your account's id>`, readable by your account only) whenever Craft Conductor's folder has such letters. If that folder can't be made, Craft Conductor says why before downloading, and what to do instead (#139).
- Updating a CurseForge modpack without a server pack could fail before changing anything ("Stellaris 2.0.7 needs sky_aesthetics, which is missing", updating All the Mods 11 to 0.12.0): Modrinth says Sky Aesthetics only runs on players' computers, so it went in the friends' download only, though Stellaris on the server requires it. A mod that one of the pack's server mods requires now stays on the server, whatever Modrinth says; new servers made from such a pack too (#135).
- A CurseForge mod you added that only players run (Modrinth says so), such as Iris & Oculus Search, was left off the server but not put in the friends' download, though the mods it needs were, and **Manage Friends Mods** said they were "needed by curseforge:1583035". It now goes in the friends' download by itself, and what it needs says "needed by Iris & Oculus Search" (#144).
- After Craft Conductor put everything back from a move of the servers that was stopped halfway, "Moving the servers was stopped halfway…" popped up every time **Craft Conductor settings** was opened, and went in the bell again each time. It's now said once in each browser (#141).
- Exporting a server twice in the same minute kept only the second export: it had the same name and replaced the first without asking. Each export is kept now; the second is named "… (2)" (#137).
- Removing a mod in **Manage Mods** before the next update, after it went in your friends' mods too (it runs on both sides), asked about it by its short name ("sophisticated-backpacks is also in your friends' mods…") and left the mods that went in with it (Sophisticated Core) in friends' mods. The question now names it and them, and removes them all (#142).
- On **New server**, **Remove …** in a mod's **Dependency unavailable** box took it off the server without asking about your friends' mods, so it stayed there with the mods it needed, and **Create my server** then stopped on mods you thought you'd removed. It asks now, as the row's own **Remove** does (#147).
- A mod whose required mod only has beta builds for the server's Minecraft (Just Enough Items needs MezzConfig on NeoForge 1.21.1) couldn't be added to an existing server, and the message said no build existed. **Manage Mods** and the mod browser's **Add selected mods** now say it only has beta builds and ask whether to add it anyway, as **New server** does, and the line under the mod browser's selection says it only has beta builds too. When the mod itself has a release, the question no longer says it only has beta builds; it says it takes them too (#133).
- On NeoForge 1.21.1, Just Enough Items couldn't be installed: the update said "Just Enough Items … is made for Minecraft 1.21 only, not 1.21.1", though NeoForge loads it (every JEI build for 1.21.1 says 1.21 in its file). Craft Conductor's check now takes what the loader takes: on NeoForge and Forge 1.21.1, mods made for 1.21 (and the other exceptions their loaders make) (#158).
- In **Manage Mods**, a mod you added that another of your mods needs (Fabric API, needed by AppleSkin) was listed twice, once as yours and once as a dependency, and removing the other mod said it would go too. It's listed once, says which mods also need it, and stays when they're removed (#159).
- A mod added by its short name that only players run (Sodium from CurseForge) stayed in **Manage Mods** as "sodium · Added; installed with the next update", without the reason or **Move to players' mods**, until some other install; and a CurseForge mod added by its short name could be listed twice ("appleskin" and "AppleSkin"). **Check now** notes what's left off the server even when there's nothing to install, and each mod is listed once, by its name (#134).
- **New server** waited for you to download by hand a CurseForge mod its author keeps to CurseForge (Entity Culling), then left it off the server because only players run it, so the download was for nothing. A mod only players run isn't asked for any more (#146).
- On a Paper server, some lines in the **Console** and the Dashboard's live console showed colour codes as text ("␛[38;2;85;255;85mChunky␛[0m"), from `plugins` and plugins such as TAB. They're left out now, as on the other lines (#132).
- "Mod test finished" (after **Test these mods → Keep working**) showed at the far left of a wide window, and only a strip of the page behind it was dimmed, the rest still clickable. It's in the middle of the screen now, with the whole page behind it (#140).
- On a fresh install, **Change…** for a folder Craft Conductor hasn't made yet (Exports, on **Where should Craft Conductor keep your files?**) opened the folder browser on "there's no folder at …\exports", with nothing to browse. It opens on the nearest folder that's there (#145).

## 0.30.0 (2026-10-20)

**Added**
- **Two looks: Modern and Classic.** The **Classic / Modern** switch at the top right of every page (beside the bell, on phones too) changes how Craft Conductor looks. **Modern**, the look it now has at first, is electric cyan on deep slate in the dark theme and deep cyan on cool grey-white in the light theme: panels with rounded corners told apart by their shade, a fine lit top edge and soft shadows, a gentle cyan glow on the page you're on, the Running label and the main buttons, a plain background, words as you'd write them, and a dark console and config editor in the light theme too. Every word in Modern is at least 7 times as bright or dark as what's behind it (the strictest level of the web's accessibility guidelines, WCAG AAA), every button, link and switch is at least 44 pixels across with a mouse too, buttons lift a little under the mouse (not when your computer asks for less motion), and pages fit a phone or a window zoomed to 400% without scrolling sideways. **Classic** is the look Craft Conductor had until now, with its graph-paper background. Both have Light and Dark and every page and number, and switching keeps what you typed, the console and where you were. Each person's choice is remembered in their browser for them (someone else signing in there gets their own, or Modern), apart from Light / Dark. Friends' invite pages are Modern.

**Changed**
- Text is bigger and easier to read: the pages use the Roboto font, which comes with Craft Conductor (never fetched from the internet), at 16 pixels for ordinary text; the console and the config editor keep their fixed-width font.
- The keyboard's outline is a thick ring on everything, in both looks (orange in Classic, cyan in Modern), and is no longer cut off at the edge of the menu and of lists.
- On a phone or tablet, buttons, menu links and switches are at least 44 pixels across, so they're easier to tap (in Modern, with a mouse too); the Light / Dark slider is a little bigger everywhere.
- In the light theme the orange, the warning yellow and the error red are a little deeper, so text in them is easier to read; so are the console's times in the dark theme.

**Fixed**
- A long list of results (the mod browser, a friend's Shaders, Resource packs and More mods) could stop at its last loaded row with **Load more** when you dragged the scroll bar straight to the bottom, instead of loading the next ones by itself (#143).
- Screen readers now find each page's title as its main heading, once (it was a second-level heading, with no main one, and Help, User manual, New server and Craft Conductor settings had it twice).
- On a phone or a narrow window in the light theme, the menu's close button covered the Craft Conductor title, and links scrolled up beside it. The title now sits below the button, and only the links scroll when they don't fit.
- In the config editor, **Escape** then **Tab** moved the keyboard to the page behind the editor's window (to **Skip to main content**) instead of to the window's next button (#149).
- **Check my setup** stopped checking Windows Firewall, showing only the general hint that Windows asks the first time, when one of the computer's firewall rules had an accented letter in its name or folder (as Windows' own rules have outside English) (#150).

## 0.29.0 (2026-10-19)

**Before you update:** friends' invite links set to work 30 days or "Until I make new ones" stop when this version starts: links now work 1, 3 or 7 days. Make new ones on the Friends page afterwards; friends who already set up keep playing.

**Added**
- **A website, with a demo you can try in the browser:** [silverwrx03.github.io/craft-conductor](https://silverwrx03.github.io/craft-conductor/) says what Craft Conductor does, with real screenshots, the downloads and how to get started. **Try the demo** opens Craft Conductor's own control panel with made-up servers, players and mods: make your first server, or look around one with friends on it (let a friend in, add mods, back up, update, invite). Nothing is installed or sent anywhere. Scan its QR code to try the phone version (it can be installed like an app). The demo always shows the newest published release.
- **The website's Real-world testing page looks like the homepage**, with the same sidebar (the ☰ Menu on a phone) and the same Light/Dark switch, remembered between them. The website now has a `sitemap.xml` for search engines (the friends' invite page is kept out of search), and the README links to the website.
- **A bell for messages you missed.** The messages at the top of the screen still go after a few seconds (errors after 12), but the bell at the top right of every page now keeps the last 100: newest first, each with its time and its server, with a red dot while some are unread. It also has the notices that stay at the top (Undo, Mod test finished, Craft Conductor updates), the browser notifications this browser showed, and the phone notifications this device got. Opening it marks them read; **Clear** empties it. It's kept in this browser for the person signed in, and **Sign out** clears it.
- **Friends outside your home: playit.gg first, and an open port explained.** A server's **Friends** page, **New server**'s Friends step and **Craft Conductor settings → Sharing with friends** ask how friends who aren't on your Wi-Fi join: **playit.gg** (chosen at first: nothing opened on your router, free for Minecraft), **Open a port on my router**, or **Only friends at home**. playit.gg's downsides are said plainly next to it (a separate company in the middle, an account, some lag, its free plan's limits, no players' addresses), and its setup goes step by step: on Windows, **Download and install playit.gg** downloads its installer from playit.gg's GitHub release only when pressed, and opens it only after checking it (GitHub's SHA-256 and the signature of Developed Methods LLC, playit.gg's company); on Linux, playit.gg's own commands to copy. Opening a port says the risks first (bots scan for Minecraft servers all day, griefing, your home's address becomes public), then Craft Conductor picks a free port that isn't 25565 (and a UDP one for Bedrock players with Geyser) and says which to forward; Router (UPnP) and the Windows Firewall rule use it.
- **The whitelist is on whenever a server can be reached from the internet** (playit.gg or an open port, Router on, a public address, a playit.gg address, or Check my setup reaching it). New servers made that way start with it on, with **Your Minecraft name** put on it so you can join; a server made from now on that becomes reachable later gets it turned on, with a notice. Turning it off asks every time ("anyone who finds it can join"), on the Dashboard, the Players page, Settings and New server. Servers made before this are left as they are.
- **The control panel from away from home, two free ways.** **Remote access & phones → Away from home** chooses between **Tailscale** (recommended: private to your own devices and the people you share this computer with; the manual says how they join) and **Cloudflare's quick tunnel**, which puts the control panel on the internet for 4 hours: **Download cloudflared** gets Cloudflare's program from its GitHub release only when pressed and checks it (GitHub's and Cloudflare's checksums, and on Windows Cloudflare's signature), and **Open to the internet for 4 hours** says the downsides first (anyone with the address reaches the sign-in page, Cloudflare sees what passes through, a new address every time). It closes by itself after 4 hours, on **Stop now**, or when Craft Conductor closes.
- **Update a modpack server to the pack's next version.** A server made from a Modrinth or CurseForge modpack now remembers which pack and version it came from. **Updates → Look for a new version of the pack** lists its newer versions; **See what changes** says which mods it adds, takes off or moves to new files, and whether Minecraft or the loader's build changes; **Update the pack** does it like any update (a backup, the countdown, a test start). A pack mod you removed stays removed, one you held at another build stays there, mods you added stay, and config files you changed are kept. The friends' download follows the pack's mods for players. If the new version can't be installed or doesn't start, everything is put back, settings included. Servers made before this version don't know their pack, so they don't offer it (#95).
- **Move a mod to players' mods.** When a mod that only runs on players' computers stops the server, the Dashboard says so and offers **Move … to players' mods**: it comes off the server, even when another mod lists it as required, and stays in your friends' download. **Manage Mods** has **Move to players' mods** and **Put back on the server** too.
- **Choose where your servers, backups and exports are kept.** After you choose your password, Craft Conductor asks once where each should go, with where they go now filled in (servers and exports in your `craft-conductor` folder, backups in each server's folder): **Change…** opens a folder browser of the computer, with **New folder…**. Change them later in **Craft Conductor settings → Folders**: Craft Conductor moves what's there, after saying what and how much. On the same drive the folders are renamed; to another drive every file is copied and checked against the original before the original is deleted, and if anything goes wrong (or Craft Conductor is stopped halfway) everything stays where it was. The servers concerned must be stopped first. Folders inside each other, Craft Conductor's own and the computer's own folders, network folders and removable drives are refused, saying why; a OneDrive, Dropbox or Google Drive folder is fine for backups and exports, with a warning for servers. Each folder gets a `README.txt` saying what's in it. Not with `craft-conductor run` or in Docker, where everything stays in its own folder.
- **Import a server… lists your exports.** It shows the exports in the exports folder, each with **Import** (nothing to upload); **Another file…** picks one from elsewhere.
- **CurseForge mods you download by hand are found by themselves.** When a mod's author only lets people download it from CurseForge's page, download it there as before: Craft Conductor now finds it in your Downloads folder (wherever Windows has it, `~/Downloads` on a Mac, your desktop's Downloads folder on Linux), on **New server** and in the **Download these mods by hand** panel, and loads it. A message says what was found, and the warnings go. It looks only for the files it's waiting for, copies them (they stay in Downloads) and checks each one against CurseForge's checksum; a file with the right name but other contents is marked **wrong file**. Saved somewhere else? After you press a download link and the file isn't in Downloads, it asks where you saved it: **Choose the folder…** opens a folder browser of the computer it runs on, with **Always look here** or **Just this time**. The folders it always looks in are listed in **Craft Conductor settings → Folders**, with **Forget**. On a phone or another computer, the page says the files are saved on that device, to drop them on the page. Only the owner can use it.
- **Craft Conductor settings → Advanced → Safety rules**: if you know the risk, tick one to switch it off (a PIN or a short password from other devices, Tailscale Funnel, the password reset without its code, no limit on wrong passwords, or choosing the forwarded port yourself, even 25565). It asks first, only works at the server's computer, and a warning stays at the top of the page while one is off. Power users can set them in `craft-conductor.toml` (`[web] accept_risks`).

**Changed**
- CurseForge doesn't say whether a mod runs on servers, so Craft Conductor now asks Modrinth about the same mod (found by its file, or its name): one Modrinth says only runs on players' computers stays off the server, for mods you add and for a CurseForge modpack without a server pack, whose players' mods go in the friends' download (#94).
- **Reset it to PASSWORD** on the sign-in page now asks for a code it writes to a file in Craft Conductor's folder (`craft-conductor-reset-code.txt`). `craft-conductor web-password --reset` works as before.
- Requests that come through a tunnel never count as "on this computer" any more, even when the tunnel adds nothing to say so (playit.gg's don't): no PIN sign-in, password reset or Open folder through them. Craft Conductor checks which program opened the connection. Tailscale gets a way in of its own (moved there by itself; the address stays the same), and wrong passwords are counted for each visitor, so one person can't lock everyone out.
- **Invite links work 1, 3 (a weekend, the usual) or 7 days**, no longer 30 days or until replaced: the friends' download port is only open while a link works, and Router (UPnP) now takes it back from your router within a minute of the last link ending, not at its next half-hourly renewal.
- The **playit.gg tunnel for friends' downloads** (Sharing with friends) is gone: playit.gg now asks for a paid plan for that kind of tunnel, and Craft Conductor never needs one. Friends outside download through your router's port instead, open only while a link works.

**Fixed**
- The Dashboard said playit.gg's program was running when only its tray icon was.
- **Ban IP** on a player who joined through playit.gg banned this computer's own address, which shut out everyone who joins through it and the owner too. It's now refused, with a reminder to ban the name instead.
- On an Android phone, the words next to **Turn on notifications here** (Phone app, This device) were squeezed into a narrow strip beside the button and spilled down the screen. They're now a sentence above the button, and the same for **Send a test** and **Turn off** (#117).
- Friends joining a server made from a CurseForge modpack got the newest build of each of the pack's players-only mods, not the file the pack lists, so their game could differ from the real pack. On servers made from now on, those mods are held at the pack's files too, like the server's own (**Change version** on the Friends page frees one) (#95).
- A server made from a modpack could refuse players on the pack ("Incompatible client! Please use NeoForge 26.1.2.122"): it took the newest build of the mod loader, not the pack's (26.1.2.109). The loader is now held at the pack's build (`[server] loader_version`), and updating the pack moves it (#95).
- A mod's dependency that it only needs on players' computers was installed on the server anyway (Iris Search's Iris, and Iris's Sodium, which then stopped the server), because its mod site only says "required". The mod's own file says where, and such a dependency now stays off the server and goes in the friends' download instead (#93).
- A Java that was slow to answer once (an antivirus scanning it, say) was taken for "not Java" until its file changed, so Craft Conductor downloaded another or said it was missing. Now it's asked again a minute later.

## 0.28.0 (2026-10-16)

**Added**
- **Invite people to help, each with their own sign-in and their own servers.** **Craft Conductor settings → Sign-in & security → People…** makes a one-time invite link (it works once, for 24 hours) for someone who helps run a server; they choose a username and a strong password, and sign in with them from their own phone or computer. For each server you give them, pick a role: **Viewer** (status and who's online), **Moderator** (kick, ban, the whitelist, join requests, a message to everyone), **Operator** (start, stop, restart, backups, update checks) or **Manager** (both, plus the console with addresses hidden, the mods list and everyday settings); or tick what they may do under **Customize permissions**. Risky permissions (console commands, OP, mods, Java and launch settings, applying updates, configuration files, restoring or exporting, deleting the server) are never part of a role and say why when ticked. Servers they weren't given stay hidden from them; **Edit**, **New sign-in link** and **Remove** count at once. Craft Conductor's own settings, updates, remote access, the router and the firewall stay yours. Their phone notifications only tell them about their servers. They can add fingerprint or face sign-in under **Your account**.
- **Deleting a server offers to remove its Windows Firewall rule.** After **Delete**, a question (**Remove** / **Keep**) offers to remove the "Craft Conductor: ... (TCP port)" rule Craft Conductor made for that server's port, which stayed in Windows Firewall forever. Windows asks for permission once. The rule stays when another server here uses the same port. The same question is asked for the friends' download rule when it is switched off, **Check my setup** lists and removes rules for ports nothing uses any more (**Old Windows Firewall rules**), and since Craft Conductor has no uninstaller on Windows, **Remove all Craft Conductor's firewall rules…** (Craft Conductor settings → About & updates) and `craft-conductor firewall remove` take them all out before you delete it (#112).

**Changed**
- **A paired phone now belongs to a person you invited, and can do only what they can, on their servers.** Before, a "helper" phone could start, stop and update every server. Phones paired before this no longer sign in: invite their owner (People…) and pair the phone again for them in Remote access & phones. Phone notifications turned on before this need turning on again (Phone app).
- Changing your own password now signs out only your own sessions: the people you invited keep theirs (remove someone, or make them a new sign-in link, to sign them out). **Reset it to PASSWORD** still signs everyone out.
- **A modpack's mods are locked to the pack's own files.** A server made from a Modrinth or CurseForge modpack now installs the exact file or version the pack lists for each mod and keeps it there: mods are no longer updated by themselves (only a new version of the pack changes them; **Change version** in Manage Mods still lets you pick another build), and a pack's mods no longer bring extra dependencies the pack doesn't list. A player on the real pack can join, and mods you removed stay removed (#48, #44).

**Fixed**
- **Keyboard focus was lost every few seconds**, which made keyboard and screen-reader use close to impossible: the server list, the sidebar, and parts of the Dashboard, Players and Settings pages were rebuilt on every update, so a control focused with Tab was thrown away and the next Tab started again at the top. A part of the page is now rebuilt only when what it shows has changed, and when it is, the focus goes back to the same control (Start becoming Stop on a server's card keeps it too) (#88).
- Removing mods from a modpack in **Manage Mods** asked a pop-up question for each one (ten mods, ten pop-ups). **Remove** now acts at once and a bar offers **Undo** for a few seconds (#111).
- A `craft-conductor.toml` edited by hand while Craft Conductor ran was ignored until it was restarted: a backup schedule turned off in the file kept making backups (15 of them, 125 MB each, until it was turned off in Settings). Craft Conductor now reads the file again when it changes (a file with a mistake in it is ignored, and the log says so once) (#104).
- The reason an **Import a server...** was refused (such as "there isn't enough free disk space") was only in a pop-up that was easy to miss: the user saw only that no server appeared. It now also stays in a red notice above the server list until dismissed (#106).
- **Import a server...** gave the imported server exactly the name of the one it came from, so two cards looked alike and it was easy to press **Stop** on the wrong one. The import is now named "Name (2)" when that name is already in the list (#105).
- The lag report headlined "The biggest cost: ..." even when the server ran at 20 ticks per second and never logged lag, so a healthy server read as a problem. It now says it kept up fine, and names where most of the time went only in case it lags later (#109).
- The log said "backing up ... before-install" for a brand-new server although no backup file was left. That copy of the setup's files is only kept in case the first install fails, and the log now says it was removed once the install worked (#113).
- **Message** on the Players page asked what to say in the browser's own pop-up box, unlike every other question. It now asks in the page, with **Send** and **Cancel** (#108).
- A mod made for exactly one Minecraft version was reported as "made for Minecraft 1.21 or later, older than 1.21.1, not 1.21.1", which reads as a contradiction. It now says "made for Minecraft 1.21 only, not 1.21.1" (#110).
- After a failed update the saved reason (shown with "update manually to try again") read "server did not finish starting:" with nothing after the colon. It now ends with the most telling line the server printed, or says it printed nothing (#103).
- On the Updates page, a server with no mods said "Up to date ... the newest version your mods support. 26.3 is waiting.", though no mods were holding it back, and the update showed only after **Show why**. It now says it's up to date as of the last check, that the newer Minecraft is out, and has a **Check now** button right there (#102).
- **Stop** asked "Stop the server?" in the top bar but not on the server's card on the Servers page. Both now ask only when players are connected (and stop at once on an empty server) (#101).
- A crashed server's message showed Windows' raw exit code ("Server crashed (exit 4294967295); restarting."). It now says "it was ended unexpectedly (exit code -1)", and other codes as the signed number Windows tools show (#100).
- Adding a player who doesn't exist to the whitelist (or making them an operator, banning them and so on) while the server runs showed a success message ("sent: whitelist add ..."); the refusal was only in the console. Craft Conductor now waits for the server's answer and says so: "there is no Minecraft account named ...", "Player is already whitelisted" and the like (#99).
- Opening **Server Settings** on a running server sent about 20 commands, so the console and `latest.log` filled with "Incorrect argument for command" lines that looked like errors, and on Minecraft 1.21.11 and 26.x eight of the twelve game rules were missing from the list because the game renamed them. The settings page now asks for the names the server's version uses, finds the renamed rules (day-night cycle, weather, mob spawning, phantoms, natural regeneration, advancement messages, respawn radius), and doesn't ask again about a rule the server doesn't have (#98).
- The Dashboard's **Disk** card showed the space used as its big number with "free" underneath, which read as the free space. It now says "used of 960 GB · 520 GB free on server volume" (#97).
- **Check my setup** said "Windows Firewall lets port 25565 through" when the rule behind it was the one Windows makes for the Java program (any port), which reads like a rule Craft Conductor made for that port. It now says which kind of rule it is (#96).
- On **Check my setup**, the fix buttons that ask a question (**Read and accept the EULA**, **Ask my router**) seemed to do nothing: the question opened underneath the panel, out of sight, and each press added another one. It now opens on top (#89).
- A **Forge** server for Minecraft 26.x (Forge 66 and later) couldn't start ("Unable to access jarfile forge-26.3-66.0.12-shim.jar"): Craft Conductor kept the loader's files but not the small launcher jar they start through (#90).
- A CurseForge modpack whose official server pack is bigger than 512 MiB (All the Mods 11's is over 600 MB) was treated as having none, so every mod, including the ones that only run on players' computers, went on the server (Sodium crashed its first start). Craft Conductor now reads just the list of files in the server pack, whatever its size (#92).
- The mod check said a mod was too old when its version had a hyphen (it called Moonlight Lib 1.21.1-3.7.2 older than 1.21-3.2.3, and blocked a working modpack). Versions are now compared the way Forge and NeoForge compare them (#91).

## 0.27.0 (2026-10-12)

**Added**
- **Choose what goes into an export.** **Export server…** asks what to put in the `.zip`: the world, mods and plugins, their settings, player lists, web map files, backups. Passwords, keys and players' IP addresses only go when you tick them, locked with a password Craft Conductor makes for the export and shows once; **Import a server...** asks for it (or imports without them).
- **Backup settings on the Backups page.** Choose what backups hold (the world, mods, settings, player lists, web map files), and whether passwords, keys, IP bans and logs go in: those are locked to this computer and your account, so only Craft Conductor here can open them. **Backups to keep** and **Also copy every backup to** moved here from Settings, each backup says what it holds, and a card at the bottom points to **Export server…** for moving the server to a different PC.
- **Server mods that run on both sides go to friends too.** A Modrinth mod you add to the server with the mod browser (or the World generation mods on New server) that also runs on players' computers is added to your friends' mods, with the mods it needs that run on both sides, and a message says so ("Xaero's Minimap also runs on players' computers, so it was added to your friends' mods too"), the way a mod picked for players that runs on both sides already went on the server. Removing it from the server asks whether to remove it, and the mods that went with it, from friends' mods too. Removing a mod from friends' mods and the server likewise asks about the mods it needed that are in friends' mods.
- **The mod browser leaves out what you already have.** Mods already on the server or in your friends' mods (picked, or there because another mod needs them) no longer show in the mod browser's results; the top of the list says how many were left out ("2 already added, hidden").

**Changed**
- **A single-player world that's open in Minecraft isn't copied.** **Import a world** on New server (and replacing a server's world) now refuses a singleplayer world while Minecraft has it open, and says to choose **Save and Quit to Title** first: a copy made while the game saves could catch the world half-written. (Minecraft 1.16 and newer mark an open world.)
- **Server exports leave secrets out.** **Export server** no longer puts the server's Discord webhook URL or CurseForge key in the `.zip` (anyone with the file could use them). After **Import a server...**, Craft Conductor says to enter them again, and where.
- **Passwords are kept only as hashes, and files holding secrets are yours alone.** A `[web] password` typed into `craft-conductor.toml` (or `hub.json`) is replaced by its hash the first time Craft Conductor reads it (signing in is unchanged; to change it, type a new one there), and backup notes no longer keep it as typed. Files holding a secret Craft Conductor has to use (the CurseForge key, the Discord token and webhook, push and HTTPS keys, friends' invite secrets, an RCON password) are readable only by your account, now also on Windows (where Craft Conductor's folder on another drive was readable by every account), and so is a server's `craft-conductor.toml` or `server.properties` once it holds one, and a server export.
- **Restoring a backup that left something out keeps the server's own copy.** A backup without the logs (the default) used to delete the server's logs when restored; what a backup doesn't hold now stays as it is.
- **Servers come back after Craft Conductor updates itself.** **Update now** stopped every server and left them stopped until you pressed **Start**; the servers that were running now start again on the new version, once it has proven itself (or on the previous version, if the update is rolled back). Players are told "Server restarting in 1 minute" rather than "stopping".

**Fixed**
- **Export server** left your own mod files for players (the server's `client-mods` folder) behind, so friends of the server on its new computer didn't get them.
- On Minecraft 26.x servers, the Dashboard's **Connected Players** and the Players page's **Online now** said nobody was online while players were in the game, and **Player activity** recorded no one. Minecraft 26.x writes joins and leaves to its log differently ("System chat: … joined the game"), and Craft Conductor now reads both forms.
- On Windows, **Create my server** failed with "'charmap' codec can't encode characters" for a server named in Chinese, Korean, Hindi, Arabic or Vietnamese, or with an emoji. A name with accents (like "Ángel's Café") showed up garbled ("Ã©") once the server had run, and saving the server's Settings could then fail the same way. Server names in any language now work, and read the same in every Minecraft version.
- A server whose message of the day (`motd` in server.properties) has two lines or colours showed `\n` or colour codes (like `§a`, or `\u00A7a`) in its name: in the server list, invites and friends' launchers, and **Delete everything** asked you to type them. The name is now one line of plain text.
- Ticking or unticking **required** next to a mod on the Mods page also undid the mod's other settings: a mod added with its early (beta or alpha) builds lost them, so it was dropped (or held the update back) at the next update, and a mod used as its datapack was switched back to the mod build and taken out of the world. The box now changes only that, and the mod keeps its place in the list.
- A scheduled restart never happened when a scheduled backup was due at the same minute (for example backups **Every hour** and a restart **Every day at 4:00**): only the backup was made. Both happen now, the backup first.
- A scheduled backup or restart was silently skipped when Craft Conductor was busy for more than 10 minutes at that time (a long update or backup). It now happens as soon as that's done (a restart isn't repeated if the server restarted meanwhile).
- Backups (and exports, and the copies made to try a beta or rehearse an update) of a running server waited a fixed 5 seconds for Minecraft to save the world before copying it. A big world on a slow disk can take longer, so a backup could hold half-written parts of the world. Craft Conductor now waits until the server says the world is saved (up to a minute; if it never says so, the backup is still made, with a warning in the activity).
- A Craft Conductor setting saved while automatic port forwarding (Router, UPnP) was talking to the router could be silently undone: turning off access from other devices, the CurseForge key, the Discord bot, friends' download settings, the update channel or the guided setup's progress went back to what it was before. The control panel kept working with the new setting, but the old one came back the next time Craft Conductor started. Every change to these settings is now saved on its own, and none undoes another.
- On Windows, the Players page showed no bans when a ban's reason was written in Chinese or Russian, or had letters like "Á", and banning, unbanning, opping or whitelisting someone while the server was stopped then wiped the whole list: every earlier ban was gone. The lists are now read as Minecraft writes them, and a list that can't be read (damaged, or edited by hand) is never replaced: Craft Conductor says which file to fix instead.
- On Windows, a `craft-conductor.toml` edited by hand with a comment or a folder name in another language (Chinese, or accents like "Música") could make the server show as unavailable ("can't decode byte"), or point **Also copy every backup to** at a folder with a garbled name, so backup copies quietly stopped. The file is now read and written as UTF-8, as TOML files are meant to be.
- Restoring a **Saved mod list** (or going back with its "Before …" list) turned mods used as their datapack back into regular mods, so they weren't installed at the next update and their datapack left the world. Saved lists now keep that, like a mod's early builds.
- Double-clicking **Create my server** (or pressing Enter twice) sent it twice: the server was made once, but a red message beside it said "port 25566 is already used by another server here … pick another". The button now waits until the server is being made.
- Double-clicking **Start**, **Restart** or **Stop** at the top of a server's pages pressed it twice: a red "busy: start is running" appeared beside "start: started" (and Stop asked its question twice). Each now counts once.
- A server could be given the port the control panel or friends' downloads use (in its **Settings**, or on New server despite the red note), and then couldn't start; the friends' download port could likewise be set to a server's port. Both are refused now, with a message saying which port is taken.
- When another program was using the control panel's port (8765), or Windows kept it for itself, Craft Conductor showed the address and then stopped with "An attempt was made to access a socket in a way forbidden by its access permissions". It now uses the next free port that time and opens it (opening Craft Conductor again finds it too); a port you chose yourself with `--web-port` is kept, with a message saying it's taken and what to do.
- On Windows, a **Broadcast** or console command with letters outside English reached the server garbled ("Café" as "Caf�", "大家好" as "???"), and the **Console** showed what the server said in other languages garbled too ("CafÃ©", or "???" on Paper and on Minecraft 1.20.4 and older). The console now speaks UTF-8 both ways, on every server type and Java (checked with vanilla, Fabric, Forge and Paper, Minecraft 1.16.5 to 26.3).
- Quitting Craft Conductor while **Test these mods** or **Find which mods break it** was booting a test server, or a map preview was making its land, left that throwaway server running on its own afterwards, holding its memory and port until the computer restarted. It's stopped too now, and a test cut off this way is tidied up at the next start.

## 0.26.0 (2026-10-09)

**Added**
- **Datapack builds.** When a mod you picked has no build for your server type but has a datapack build on Modrinth (like Terralith on Forge for Minecraft 26.x), its row in **Manage Mods** offers **Stay on Forge: use its datapack**: the datapack goes in the world's datapacks folder, so the world is made with it. It needs no other mods (Terralith's doesn't need Lithostitched), the map preview uses it too, and players don't need it.
- **CurseForge modpacks.** The mod browser's modpacks now have **CurseForge** as a source, next to Modrinth (it was missing). A CurseForge pack sets up the server with its Minecraft version, mod loader, mods and configs. When the pack's author publishes an official server pack, the pack's mods that the server pack leaves out only run on players' computers, so they go in your friends' download instead of on the server.
- **Downloading mods by hand, in one place.** When a CurseForge mod's author doesn't let other apps download it, a panel slides open on the right with a **Download ↗** link for each file and a box at the bottom: **Drag mods that were downloaded here**. Each dropped file is matched to its mod by CurseForge's checksum (so a renamed file works) and saved for the server.
- **Mods that won't start together are found before anyone plays.** Craft Conductor now looks inside each mod file for the mods (and versions of them) it needs, the same check Fabric, Forge and NeoForge do when Minecraft starts. It runs on the New server page (**Create my server** waits until the mods check out), after every change on the Mods and Friends pages, before an update goes in (an update whose mods wouldn't start isn't installed), for single-player games (**Install** waits) and in **Check my setup**. A mod that wouldn't start makes **Manage Mods** (or **Manage Friends Mods**) glow and opens on it, with a version that works when there is one ("Use Iris 1.10.9").
- **Change version.** Every mod in the mod managers (server, friends, setup, modpacks, single-player) can be held at a version you pick: its builds are listed newest first, release builds always and beta or alpha ones when you ask, with the ones not made for your Minecraft version marked. Updates leave a held mod where it is until you pick **Newest** again.
- **Friends' invites wait until their Minecraft would start.** While players' mods have a problem, the invite links are paused (friends who open an earlier link are told to try again later) and **Post to Discord** and new links wait.

**Changed**
- **Manage Mods glows when it needs you.** The red dot is gone: the **Manage Mods** button glows lava orange and pulses (steady with **Less motion**) while a mod can't be used as it is or must be downloaded by hand. After you change the server type or Minecraft version, the page scrolls to it, and it starts with **What changed**: the mods that came or went, and why ("Lithostitched was removed: Terralith has no build for Forge 26.2, so nothing needs it now."). **Manage Friends Mods** does the same for players' mods with no build for the new choice, after the server's.
- A mod you picked is also looked for on the other site (Modrinth or CurseForge) when the one you picked it from has no build for your Minecraft version and server type, and comes from there (**from CurseForge** on its row), as the mods it needs already did.
- For a mod with no build for your server type, **Manage Mods** says which server types have one, with a **Use NeoForge** (or **Use Fabric** …) button for each, and whether it has a datapack build.
- **Mods you download by hand, before the server is made.** On New server, choosing a modpack or CurseForge mods now finds the ones whose authors require downloading them from CurseForge, and the **Manage Mods** button glows orange. Manage Mods lists them at the top with a link to each exact file, and **Load downloaded mods** opens a file picker on your Downloads folder. **Create my server** waits until they're all loaded.
- **Manage Mods** now slides open as wide as the mod browser and the map preview, and like them goes back with the **‹ Back to …** bar on the left instead of a **Close** button (the mod browser's **Close** button is gone too).
- **Use this modpack** keeps the mod browser open while the pack loads ("Loading modpack…", with a message to wait), then goes back to setup with the pack ready.
- **The map preview starts clean** (New server → World generation & map preview): it shows the land and the spawn point, and no longer marks villages, temples and other structures by itself. Tick **Show Points of Interest** under the map to see them. The first time for a seed it warns that this gives away what players would normally have to discover (an unfair advantage in competitive speedrunning without a set seed, and a "soft cheat" to some Minecraft purists); **Keep Hidden** is the default. Unticking hides them at once, and if they can't be loaded the map still works, with **Try again**.
- The map preview panel no longer has its own **Villages, temples and other structures** box, which was easy to mistake for showing them on the map. Maps are always made with them (hidden until **Show Points of Interest**); whether the server's world has them stays on the **World** card, and the panel says when it won't. **Use this seed** no longer changes that setting.
- The world-generation mods next to the map preview, and the mods in a new single-player game, keep coming as you scroll down, as in the mod browser (they stopped after the first 20).
- Creating a server that needs mods downloaded by hand no longer fails with "these mods must be downloaded by hand first". Setup waits, opens the panel, and carries on by itself once the files are in (**Stop setting up** stops it).
- The Updates page's **Manual downloads needed** card opens the same panel instead of an **Upload** button for each file.
- **License.** Craft Conductor moved from Apache-2.0 to GPL-3.0-or-later. See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

**Fixed**
- A friend opening an invite saw a blank box where the server's icon should be, when the server has no `server-icon.png` of its own. It now shows the Craft Conductor icon there instead.
- A friend's Minecraft stopped with "Incompatible mods found!" on a Fabric server with Terralith: players didn't get Lithostitched, which Terralith needs, because Modrinth says Lithostitched only runs on servers. Players now get it. Mods whose files need a different version of another mod (Iris needing a newer Sodium than there is for the server's Minecraft) are now found before the invite goes out, with the version that works.
- Switching a new server from Fabric to Forge with Terralith gave no sign anything had changed: Lithostitched quietly disappeared, Manage Mods looked the same, and **Create my server** then failed saying there was no Terralith for that Minecraft. Terralith has no Forge build for Minecraft 26.x; the page now says so as soon as you switch, says what it does have, and offers its datapack. (#81)
- Choosing a CurseForge modpack such as RLCraft with **Use this modpack** made the New server page switch to Vanilla (no Mods section, wrong Minecraft version) when the pack's files don't name their mod loader on CurseForge. The loader and Minecraft version now come from the pack itself.
- A server made from RLCraft (and other older CurseForge packs) failed to set up with "… has no forge build for 1.12.2" for mods like Realistic Terrain Generation and Kiwi. Those mods only have beta or alpha builds, and the server only accepted releases; each pack mod now accepts the kind of build the pack uses.
- In **Manage Mods** on a new server, **Choose another Minecraft version** (on a mod that isn't available for the chosen version) did nothing. It now closes the panel and takes you to the Minecraft version.
- A new Quilt server on Minecraft 26.1 failed to start ("Unsupported class file major version 69") and was rolled back. Craft Conductor picked an old Quilt Loader (0.24.0) that can't read Minecraft 26.1, because Quilt lists its loaders out of order; it now picks the newest stable Quilt Loader. Single-player Quilt games had the same problem. (#72)

## 0.25.0 (2026-10-06)

**Added**
- A small red dot on **Craft Conductor settings**, **About & updates** and **Check for Craft Conductor updates** while a Craft Conductor update is available, also after you pressed **Later**. **About & updates** now says which version is waiting and has its own **Update now** button.
- While Craft Conductor updates itself, an **Updating Craft Conductor…** screen shows the step (preparing, downloading with a real progress bar, verifying, installing, restarting) and then **Restarting Craft Conductor…** while the control panel is away. If the update or the restart fails, it says what went wrong, and offers **Try again**, **Retry connection**, **View update log** and how to restart by hand.
- If an update doesn't work, the version you had comes back. Craft Conductor keeps it aside, starts the new version once to check that it runs before restarting, and, after the restart, has a watcher (run from the old version) put the old one back if the new one doesn't come up in three minutes or stops right away. The page that asked for the update reloads into the old version and says so ("The update to Craft Conductor X didn't work, so Craft Conductor Y is back.").
- Other browsers and computers with Craft Conductor open are told the update is under way and, when the new version is running, asked **Launch the new version**: they reload only when you accept. Phones with notifications on are told when an update is available, when Craft Conductor was updated and when an update didn't work (updating is only done in the control panel).
- Screenshots of the update message, the red dots, the update screens and the "launch the new version" message in the manual and wiki.

**Changed**
- **Later** on the update message now lasts until Craft Conductor is restarted (it used to hide that version for good, in this browser). It's offered again by itself after a restart if the update is still there, and **Check for Craft Conductor updates** offers it again at once.
- **Update now** no longer asks a second question: it closes the message and starts the update.

**Fixed**
- The update message came back while the update was installing, and again after **Update now** was pressed. Craft Conductor now knows an update is under way and offers nothing, and pressing **Update now** twice (or from two browsers) starts one update only.
- After an update, the new Craft Conductor opened another browser tab. The tab you already had now reconnects and reloads itself into the new version, and no new tab opens.
- A failed update (download, checksum, install or restart) left the page saying "reconnecting" or the message coming back; it's now a clear message that you can retry, and the red dot stays.
- The map preview remembers **Keep making the map as I move** when you leave and return, including after reopening the page.
- Remote access can be applied without quitting Craft Conductor. New server setup applies it after successful creation, then continues to phone setup before Friends, keeping your work and running servers intact.

## 0.24.0 (2026-10-06)

**Fixed**
- Making a new server could put it on an older Minecraft than the one chosen (B6). With a mod whose required mod had no build for the chosen Minecraft and server type (for example Biomes O' Plenty needing GlitchCore on NeoForge), Craft Conductor quietly went back through older Minecraft versions until the mods worked, and made the server on that one. A new server is now always made on the Minecraft version and server type you picked; when a mod can't be used, it says so instead.
- A mod's required mod was only looked for on the site the mod came from: a CurseForge mod whose required mod had a build on Modrinth only (or the other way round) couldn't be installed. Required mods are now looked for on both CurseForge and Modrinth, for your Minecraft version and server type, and a mod found on both is installed once.

**Changed**
- **New server → Minecraft version:** the recommended choice is now **Newest release**: the newest Minecraft the server type runs, named under the list. It used to be "Newest version your mods support", which let the mods pick an older Minecraft. The server still upgrades only once every mod supports the next Minecraft.
- When a mod you pick can't be used on your Minecraft version and server type, its row says **Dependency unavailable** with which mods need which ("Biomes O' Plenty requires GlitchCore, but no compatible GlitchCore release was found for Minecraft 1.21.2 using NeoForge. Craft Conductor checked CurseForge and Modrinth."), the Minecraft versions that appear to work (**Use Minecraft …**, after asking), **Choose another Minecraft version** and **Remove**. Mods picked from CurseForge are checked too. If setup fails for this reason, the message says the same, that your Minecraft version has not been changed, and which versions would work.

## 0.23.2 (2026-10-05)

**Fixed**
- On a new Windows computer, setting up a server failed while downloading Java, with "certificate verify failed: unable to get local issuer certificate" (#64). Windows only has some of the security certificates it trusts at first and fetches the others the first time it needs one, which Craft Conductor's downloads didn't let it do. Now, when a site's certificate can't be checked, Craft Conductor has Windows check it once (Windows then fetches what's missing from Windows Update) and tries again.

## 0.23.1 (2026-10-05)
**Changed**
- Server **Settings**: **Save settings** and **Cancel** stay at the bottom of the screen while you scroll, and say when something isn't saved yet. Going to another page with changes not saved asks you to **Save settings** or **Cancel changes** first (or **Stay here**); before, the changes were silently lost.
- The **Remote access & phones** dialog keeps its title and **Close** at the top while you scroll, so you don't have to scroll back up to close it.

**Fixed**
- Checkboxes no longer end up above their words, or alone on a line, on some screen widths: every checkbox in Craft Conductor now sits beside its words, on a phone too. It showed on a server's **Settings** page, **Allow access to this control panel from other devices**, **It's a rented server on the internet** (Install on a Linux computer), **Also show mods with only alpha/beta builds**, and on a phone in **New server** (**Show beta versions**, **Villages, temples and other structures**, **I accept the Minecraft EULA**). The Settings checkboxes are now grouped together under the fields they belong with.
- Pairing a phone at the **Tailscale, secure** address opened a page saying "This address isn't allowed… add it to [web] allowed_hosts" when Tailscale was already serving the control panel (for example, set up before Craft Conductor was reinstalled), because **Use Tailscale for the phone app** was never pressed. The Tailscale address is now allowed as soon as Craft Conductor offers it.

## 0.23.0 (2026-10-05)

**Fixed**
- On a paired phone, the Dashboard's **Message** button for a player answered "a paired phone can't do that" (it types a console command, which a phone can't). It isn't offered there any more; Kick, Make op and Ban are.
- Checkboxes and their labels line up in the Post the invite to Discord dialog, including on narrow screens.
- Servers set to stay on one Minecraft version no longer claim another update check will unlock a newer version. Update readiness can explicitly check the selected version so its update can be reviewed and applied.

**Added**
- **Connected Players** on the Dashboard is now a compact list that copes with 20 or more players. The header says how many are on and how many the server allows (**14 / 30**). Each player has a row with an online dot, their head, their name, a role badge, their ping and a **Kick** button (it asks first, like before); pressing the row opens **Message**, **Make op** / **Remove op**, **Ban** and **More…**. The list scrolls inside the card, so the Dashboard doesn't grow.
- **Role badges** show only what is known for sure: **OP**, from the server's `ops.json`, with the level when it isn't 4 (**OP 2**; hover to see what it can do). There is no MOD or group badge, because a permissions plugin's groups (LuckPerms and the like) can't be read reliably from outside, and no "you" badge, because Craft Conductor doesn't know which Minecraft account is yours.
- **Ping** is shown, with a word and a mark besides the colour (good, fair, poor), wherever the server can say it. None of the server types Craft Conductor runs does that by itself, so it shows **—** with the reason in its tooltip and under **Why no ping?** below the list; Craft Conductor doesn't add a mod or plugin to your server just for this.
- **Whitelist** under the list opens a small panel: whether the whitelist is on, a switch to turn it on or off, the names on it with **Remove**, and **Add** by name (the Players page's calls and name check). **Broadcast** sends a message to everyone online with the server's `say` command (one line, up to 256 characters; line breaks and control characters are refused, like in the Console) and shows it in the Dashboard's console.
- The card follows joins and leaves without reloading the Dashboard: rows are updated in place, so the open actions, the keyboard focus, the scroll position and the heads stay put. A screen reader hears who joined or left once, politely, and not on every refresh. A viewer's phone sees the list without any buttons; a helper's phone can Kick, use the Whitelist and Broadcast, and the server refuses all three for a viewer.
- Discord invites can include Bedrock internet and local join links when Geyser is enabled, with the server address and configured Bedrock port.
- Friends' mods land on the right side. A mod you pick for players (the friends part of **New server**, or **Mods for players** on the Friends page) that runs on both the client and the server is now also added to the server's own mods, with the mods it requires, and a message says so ("X also runs on the server, so it was added there too, with Y"). The list marks it **also on the server**, and removing it from the players' list asks whether to remove it from the server too. Mods that only run on players' computers stay with the players.

- One shared Java for every server on this computer. Java that Craft Conductor downloads now goes into one folder (`craft-conductor/.craft-conductor/java/`, `/data/.craft-conductor/java/` in Docker) instead of a copy inside each server, so servers that need the same Java share one copy, downloaded once. The **Java** page shows each version's size, which servers use it, and how much sharing saves.
- Java already on your computer is used before anything is downloaded: Java you installed (Eclipse Adoptium, Microsoft, Oracle, your Linux distribution), `java` on the PATH and `JAVA_HOME`. Each is only run to ask its version and architecture, once; an Intel build on an Apple silicon Mac doesn't count. The one picked is written into the server's settings, and the Java page lists everything found, with **Use this one** and **Look again**.
- The **Java** page says which Java the server runs on and why ("Shared Java 21, also used by Survival and Creative", "Your own Java at …"), and what it will download at the next start, if anything, with **Download Java 21 now**. **Update shared Java** and **Remove** are there too.

**Changed**
- The Dashboard asks for who is online with one light request every 5 seconds (it reads only the operators and, with the Whitelist panel open, the whitelist) instead of reading all the players' files, and asks the server nothing.
- The mod browser (**Download mods**, **Download plugins**, **Mods for players**, modpacks) and the shaders, resource packs and **More mods** on the page your friends set up from no longer stop every 20 results at a **Load more** button: the results keep coming as you scroll. The next 20 load in the background while you're still reading the last ones, without moving the list, what you ticked or the mod open on the right. **Loading more…** shows when the network is slow, **Try again** when loading fails, and **That's everything** at the end. A batch whose results all lack a build for your Minecraft no longer leaves the list stuck with nothing to scroll to, and the "result(s) hidden" count adds up across batches. With a keyboard or a screen reader, new results are announced and **Load more** is still at the bottom.
- A newer Java than Minecraft asks for is no longer picked by itself when the right one is missing (some loaders and older mods break on one): the Java page offers **Use Java 25**, and asks first.
- Updating Java no longer needs the server stopped: a new patch release goes in next to the old one, servers move to it at their next start, and the old one is removed once no server runs on it. Deleting a server never removes a Java another server uses.
- Servers from before this version kept their own copy of Java in their `.craft-conductor/java` folder. It isn't used any more and isn't moved: the Java page points it out with its size, and you can delete it by hand.
- **Add BlueMap** and **Add Dynmap** (World page → Web map) only show for a map that has a build for the server's loader and Minecraft version, asked of Modrinth once and remembered for a while rather than on every page view. When neither has one, the card says "BlueMap and Dynmap don't support Minecraft X yet" instead of adding a mod that the next update would skip or be held back by, and adding one by hand is refused with the reason.
- A web map you added that has no build for a newer Minecraft is now counted under **Show why** on the Updates page, like any other mod, even before it is installed.
- On the page your friends set up from, **More mods** lists only mods that run on their computer alone (the server's own mods come with the download already).

## 0.22.3 (2026-10-04)

**Added**
- Help shows a picture of the screen for each of its topics (press one to see it full size), and the user manual's **See this screen** now has pictures for every page: signing in, the guided setup, Check my setup, Performance, a server that didn't start, Backups, the invite page and setup page your friends see, Remote access & phones, a phone, and more. The wiki and the README show the same pictures.

**Fixed**
- The pictures in the manual and on the wiki showed empty test servers, and one showed a folder from the computer it was taken on. They're retaken with example servers, players and mods.
- While a new Minecraft waited for mods, the Updates page said "craft-conductor reminds you" instead of "Craft Conductor reminds you".
- **Replace world** could delete a folder outside the server: the world's folder name (`level-name` in server.properties, which a modpack, an imported server or a backup can bring) was used as given, so `../something` pointed the swap, and the clean-up after it, at another folder. A world folder name that isn't a plain name is now refused, and setting up a server with a world, the config editor and the world folder button check it too.
- A restored backup could bring back a link pointing just outside the server's folder (at the folder holding every server). Restoring now refuses any link that leads outside the server.
- If Craft Conductor was stopped (the computer turned off, the process killed) in the middle of an update, the server was left half-updated, or, during a rollback, without its folder at all ("the Minecraft EULA has not been accepted"). The next start now puts the backup made before the update back first, and the update isn't tried again by itself. A restore or a world swap cut off half-way is put right the same way, instead of Minecraft making a brand-new world.
- If the backup before an update couldn't be made (a full disk), the update stopped with an error and left the server stopped. The server now keeps its version and is started again, and you're told why.
- If an update failed and putting its backup back failed too (a full disk, a damaged backup), Craft Conductor raised an error and could later start the server on half-updated files. It now says what happened, doesn't start it until the backup is back (the next start tries again), and an earlier backup can still be restored from the Backups page.
- A restore that failed (damaged backup, full disk) left a half-unpacked copy of the server taking up space next to it; a restore cut short could also delete the only good copy of the server. A failed backup left its unfinished file behind, filling the disk further.
- **Restore** on Windows, with a file in the server folder still open in another program, could lose the server folder. It's now put back.
- A config file reached through a link (a config folder linked from elsewhere) could be edited from the Mods page, changing a file outside the server; a leftover link where the editor writes its temporary file could make it write anywhere. Saving a config file whose name has `[` in it could delete another file's saved versions.
- An update countdown stopped part-way if a message for players contained a line break. Console commands with control characters (a NUL, an escape code) were passed on to the server, and a refused command still showed in the console as if it had run; they're now refused with a message, and not shown.

**Changed**
- Worlds (`.zip` or a singleplayer save), modpacks, server exports and backups are checked before anything is written: files whose names could land outside their folder or can't exist on Windows (`NUL`, names with `:`, trailing dots) are left out, and links in a singleplayer save aren't copied; the activity log lists what was left out, once per file. Anything that unpacks to more than the free disk space (keeping 256 MB to spare), or holds an unreasonable number of files, is refused with a message saying so, before the server's settings change. Files Craft Conductor unpacks are readable only by you, and saving a config file from the Mods page keeps its permissions.

## 0.22.2 (2026-10-04)

**Fixed**
- A CurseForge key entered in Craft Conductor settings → Connections → CurseForge within a few minutes of another one was accepted without being checked with CurseForge.
- The Minecraft server, and so every mod on it, could read the CurseForge key (yours, or the one built into the downloads) and Docker's first password from its environment; so could the loader installers and launchers Craft Conductor starts. They no longer get them.
- A mod build whose file name (chosen by its author on Modrinth or CurseForge) pointed outside the mods folder was saved outside it. That build is now left out, with the reason on the Updates page.
- When NeoForge's download site listed only part of its builds (on 2026-09-28 no NeoForge 1.21.1 server could be made for hours), Craft Conductor said "neoforge has no build for 1.21.1 yet". It now says NeoForge's list is incomplete and to try again later, and servers that already run NeoForge keep the NeoForge they have and carry on with their mod updates.

- A rented server set up with **It's a rented server on the internet** (`craft-conductor service install --panel --local-only`) opened its control panel to the internet anyway once its service started: the service always asked for every address. It now only listens on the server itself, reached through the SSH tunnel, as the guide says.
- On a computer without a screen, `craft-conductor start` opened the control panel to the whole network by itself. It now stays on that computer (reached through an SSH tunnel, with a one-time password) until you turn on access from other devices or start it with `--web-host 0.0.0.0`.

**Changed**
- Update checks of NeoForge servers read NeoForge's full list of builds once, instead of once for each newer Minecraft version.
- Craft Conductor updates itself more carefully: it never installs an older version (or the same one again), and refuses a download that's bigger than published, cut short, doesn't match the release's `SHA256SUMS.txt` or changed after it was checked, so the version you have keeps running. pip and pipx installs now update from the release's checked wheel (pip fetches nothing else) rather than from the source code at the release's tag.
- `craft-conductor service install --panel` keeps the control panel on that computer unless you add `--network`. **Install on a Linux computer** (the installer) still opens it to your home network, as before. The Docker example and `docker-compose.yml` publish it on `127.0.0.1` only.
- Switching on **Open the ports on my router by itself (UPnP)** asks first, saying in plain words that it makes your server reachable from the whole internet, and the page says so for as long as it's on. It never forwards the control panel's port or a server's RCON port.
- Friends' invite links stop working by themselves after 7 days. On the Friends page, **Links work for** picks 1 day, 7 days, 30 days or until you make new ones, the page shows when they stop, and **Post to Discord** says so in the message. Links stay shareable (not single-use), so one posted in a Discord channel works for everyone there.

**Added**
- [How to report a security problem privately](SECURITY.md) (also offered when you open a new issue), and [how to contribute](CONTRIBUTING.md).
- An update channel: Craft Conductor settings → About & updates → **Updates**: **Stable versions only** (the default) or **Beta versions too**. Also `[craft-conductor] update_channel` and `craft-conductor self-update --channel beta`. Betas are published as GitHub pre-releases, and Docker's `:latest` stays on the newest stable release (`:beta` for betas).
- **Stop these links** on the Friends page stops the invite links at once, without making new ones.
- **Cancel this code** under a phone's pairing QR code stops it before its five minutes are up. Turning off access from other devices cancels codes not used yet too.

## 0.22.1 (2026-10-04)

**Added**
- CurseForge works out of the box: the downloads come with Craft Conductor's own CurseForge API key. A key you enter in Craft Conductor settings → Connections → CurseForge is still used instead.
- Craft Conductor's shared list of mod conflicts is online: the Mods page warns when mods you have together are known not to work, and **Share mod conflicts anonymously** (Craft Conductor settings → Connections → Mod conflicts) now sends what Find which mods break it finds.

**Fixed**
- Translated phone setup instructions include the new Connections section and remain available after the settings reorganization.
- The world-generation preview could show only a checkerboard even though land and landmarks had been generated.
- Update readiness no longer calls failed lookups ready or leaves local mod files out. Minecraft upgrades wait for unverified local files, and explicitly chosen upgrades also respect the setting to wait for every mod.
- Release-ready indicators stay green in both themes.
- Required dependencies that cannot be looked up no longer silently disappear from the install plan.
- Selecting a world-generation mod offers required beta libraries by name, including TerraBlender for Oh The Biomes We’ve Gone, instead of leaving the dependency unresolved under a release-only selection.
- Bedrock setup offers compatible Geyser beta builds with an early-build confirmation instead of saying no build exists.
- Restored the slide animations when opening and closing side panels, while keeping the underlying page's scroll position.

**Changed**
- Craft Conductor settings are grouped into Appearance, Sounds & notifications, Sign-in & security, Connections, and About & updates.
- Help and User manual open over the current page, with contents on the left. Close Help or Escape returns to the same page and preserves unsaved entries.
- Updated the application and Windows icons from the supplied artwork, and refreshed the Help and manual screenshots.

## 0.22.0 (2026-10-02)

**Changed**
- The control panel and invite pages now use the Industrial Silver, Obsidian and Magma theme, with raised widgets, a boxed console, four dashboard resource cards, and a mobile navigation drawer with a remembered Light / Dark slider.
- The command, configuration, data folders, services, invite links, and downloads now consistently
  use `craft-conductor`. Python imports use `craft_conductor`; environment variables use
  `CRAFT_CONDUCTOR_*`. Help, the manual, wiki, translations, and build tooling use the same names.
- This is a clean-install testing release: previous installation paths, commands, environment
  variables, and invite schemes are not supported or migrated. Set up a fresh installation;
  copy any worlds you want to keep before switching.

**Fixed**
- The classic single-server control panel now initializes its navigation summary correctly instead of failing to load the dashboard.

## 0.21.1 (2026-09-29)

**Fixed**
- After Craft Conductor updated itself on Windows, it could stop being able to download anything: "couldn't load the list of Minecraft versions: request failed: … No such file or directory: …\\_MEI…\\base_library.zip". The restarted copy was still using the old copy's unpacked files, which Windows deleted when the old copy closed. This update itself is installed by the old version, so if you see that message once more, quit Craft Conductor and open it again.

## 0.21.0 (2026-09-29)

**Fixed**
- Servers made in the control panel never checked for updates by themselves, never ran their scheduled restarts and backups, and weren't restarted after a crash, unless the first-run notice had also been accepted on the command line: they waited for the notice without noticing it had been accepted in the control panel.
- **Find what's causing lag** on Minecraft 26.x said "the computer may be too slow or busy" when nothing was wrong: it didn't understand 26.x's profiler, and nobody being online (Minecraft then pauses the server) left nothing to measure. It now says so, and asks to look again while players are on.
- The world generation map preview failed on Minecraft 26.x with "the world has no region files to draw: the server didn't save any land", with or without mods: Minecraft 26.x keeps the world's land in a new folder. Once found, the map also came out full of holes (26.x saves blocks differently); both are fixed. The same new folders are now used by **Put back an area** from a backup and by the lag finder's look at the world.
- The map preview's footer said "made with all 2 of the server's mods" when the mods you picked had brought others along; it now counts those too ("and the 4 they need"), and the download step names them.
- Windows: **Rehearse the update** could fail with "The update didn't start on the copy: … server did not finish starting:" and nothing after it, when the update needed a new Java (Minecraft 26.x needs Java 25) and Craft Conductor's folder had a long path: the copy's Java went past Windows' 260-character limit. The copy now uses the server's own Java, so a Java downloaded for the rehearsal is there for the real update too. The message now gives the reason, and the copy's last lines are shown.
- A failed rehearsal said "update or remove the mod named" when no mod was named.
- Windows: **Open the ports on my router by itself (UPnP)** said "no router answered" with UPnP switched on and no firewall in the way, on computers with several network adapters (Wi-Fi Direct, Hyper-V, VPNs): the search for the router went out an adapter with no router behind it. It now goes out the one the internet goes through.
- **Use Tailscale for the phone app** said "Tailscale isn't installed on this computer" (after half a minute) when Tailscale was installed but Serve wasn't switched on for your Tailscale account yet. It now gives the link to switch it on straight away.
- Windows: **Test these mods** and the map preview downloaded Java again each time instead of using the Java that was already there.
- Windows: some refused requests (for example a phone at an address that isn't allowed) could show "connection reset" instead of the reason, in the control panel, the friends' setup page and the friends' download.

**Added**
- Windows: **Check my setup** now looks at Windows Firewall itself (no administrator rights needed): whether the server's port and the friends' download port get through on the network you're on (Windows calls many home networks "public"), and whether an old "Cancel" on Windows' own prompt blocks Java. **Let them through Windows Firewall** adds rules for Craft Conductor's own ports after one administrator prompt, and only from the server's own computer.

**Changed**
- The server's **Settings** say what the update choices mean: **Minecraft version** (Newest version your mods support, Only the newest version, Stay on this version) and **Mod builds to use**, instead of "latest-compatible" and "release".
- No more empty "before install" backup offered under **Roll back to this**: the first install's backup, of a server with no world yet, goes once the install worked. A backup before mod updates is named for them, instead of "before-26.3-to-26.3".
- The server type and world type buttons tell screen readers which one is picked.
- When a map preview's private server crashes, the message says which mod it blames (like a server's own start does), and its log is kept (`previews/last-failed.log`) instead of being deleted.

## 0.20.1 (2026-09-28)

**Fixed**
- Pairing a phone, even with the secure Tailscale address, only opened Craft Conductor as a web page: nothing offered the app. After pairing, the phone now offers **Install the app** (Android). An iPhone is shown how to add it to the Home Screen first and pair it there, because the Home Screen app doesn't share Safari's sign-in (before, it asked for the password).

**Added**
- **Pair with a code** on the phone's sign-in page: type the short code shown under the pairing QR code.
- Pairing a phone at an address that only opens in the browser now says so clearly, with **Set up the secure Tailscale address** right there.

## 0.20.0 (2026-09-28)

**Added**
- **Purpur servers:** Paper with many more gameplay settings. Pick it under New server → 1. Server type. It runs the same plugins as Paper (from Modrinth and Hangar), and `purpur.yml` can be edited under Mod config files.
- **Sounds** (Craft Conductor settings → Sounds): a soft click for buttons, rising notes for Start, Save and Install, falling notes for Stop and Delete, a sound when something goes wrong, and a chime when a server finishes starting or a friend asks to join. They're on at a quiet volume; each kind can be turned off, and Android phones can vibrate too. Each device keeps its own choice.
- **Fingerprint or face sign-in** (Craft Conductor settings → Fingerprint or face sign-in): add a passkey on your phone (at its secure address) or computer, and sign in with your fingerprint, face or screen lock instead of the password.
- **Mod conflict memory** (Craft Conductor settings → Mod conflicts): if you opt in, conflicts that "Find which mods break it" finds are shared anonymously (only the loader, the Minecraft version and mod ids). Conflicts three people have reported show as warnings on everyone's Mods page. The warnings start once Craft Conductor's shared list is online.

## 0.19.1 (2026-09-28)

A security and speed check of the whole of Craft Conductor.

**Fixed**
- With HTTPS on (your own certificate), one connection that never finished saying hello could freeze the control panel for everyone until Craft Conductor was restarted.
- A paired phone set up as a **Helper**, which may ban and unban players but not use the console, could slip a console command of its own into **Ban IP** or **Pardon IP**. Addresses are now checked strictly, and the server never takes more than one command at a time.
- A request with a broken length could make the control panel (even before signing in) or the friend's join page wait and keep reading.
- The sign-in limit (5 tries in 5 minutes) could be got round by sending many tries at once.
- The router set-up (UPnP) could be pointed elsewhere by a device on your network that redirected its answer.
- Links from mod sites are only ever web addresses.

**Changed**
- Faster, lighter polling: Craft Conductor reads the computer's memory size once instead of every few seconds (on a Mac that started a program each time), and re-reads a server's settings, the paired phones and the notice only when they change.

## 0.19.0 (2026-09-28)

**Added**
- **Limits per server** (Settings): **CPU cores it may use** keeps a server to some of the computer's cores, and **Lower priority** lets everything else go first when the computer is busy. Handy with several servers on one computer.
- **Too many servers at once:** the Servers page shows how much memory the running servers are given out of the computer's, and starting one that doesn't fit asks first (**Start anyway**).
- **Warnings about the computer:** little disk space left where the servers or backups are, the CPU busy for minutes, memory running out. They show at the top of the page, go to the log, and are sent to phones with notifications on.
- **Choose which notifications each phone gets** (Craft Conductor settings → Phone app → Notify this device about): crashes, friends asking to join, updates, lag, backups, the tunnel, this computer, a server starting, everything else.

**Changed**
- The phone app follows the phone's light or dark setting as it changes, and colours the status bar to match.

## 0.18.2 (2026-09-28)

**Fixed**
- The guided setup was offered even to people who already had a server. It's now only offered before your first one (Help still starts it).
- On a phone, Craft Conductor stayed a browser tab with no word why, and a paired phone had no way to turn on notifications. Phones only install it as an app from a secure address: the top of the page now says so on a plain address (with a link to the Tailscale one when there is one), offers **Install the app** on a secure one, and **Turn on notifications** once it's installed. Pairing a phone picks the secure Tailscale address first.

## 0.18.1 (2026-09-28)

**Changed**
- **The user manual is on the [wiki](https://github.com/silverWRX03/craft-conductor/wiki/Craft-Conductor-Manual)** too, a page a section with pictures and a sidebar, plus **Power users** pages (the command line, `craft-conductor.toml`, running it as a service, and more). **User manual → On the wiki, with pictures** opens it. The README is now short, for getting started.
- **Choosing a password** now lists what it needs under the boxes (4 or more characters, or a strong one with remote access on; 4 to 8 digits for a PIN; both boxes the same) and ticks each one off as you type, instead of saying only after you press Save.

## 0.18.0 (2026-09-28)

**Added**
- **Keyboard and screen readers:** a **Skip to main content** link, a clear outline on whatever the keyboard is on, windows that keep the keyboard inside them and close with Escape, page titles that name the page and server, and messages that screen readers read out. See the user manual's "Keyboard and screen readers".
- **Display** (Craft Conductor settings, replacing Size): **High contrast** and **Less motion**, next to the size. Both follow your computer's own settings unless you pick one.
- **Player activity** (Players page): who played and for how long, a week-by-hour grid of when people are on, and the quietest time, which **Restart every day at this time** makes the scheduled restart.
- **Whitelist through Discord** (Craft Conductor settings → Discord): friends type `/whitelist <their Minecraft name>` in your Discord server. **Ask me first** puts them on the Players page; **Let them in straight away** adds them at once, optionally only for members with a role. Bots added before this version need adding again (the link on that card) for the command to appear.
- **Landmarks on the map preview** (New server → World generation & map preview): villages, outposts, temples, mansions, monuments, shipwrecks, ruined portals, ancient cities and more (a mod's own structures too) are marked on the map, with a list of where each one is.
- **Web map** (Settings → Web map): add **BlueMap** (3D) or **Dynmap** in one click, then **Open the map** to see the world and who is where in a browser. The Dashboard links to it while it runs.

## 0.17.0 (2026-09-28)

**Added**
- **The phone app** (Craft Conductor settings → **Phone app**): put Craft Conductor on your phone's home screen like an app, and get **notifications** even when it's closed: a server crashed or won't start, a friend asks to join, an update was held back, it's lagging, and everything else that goes to Discord. **Use Tailscale for the phone app** gives the control panel the secure address phones need, reachable only from your own devices. Tap a notification to open that server.

## 0.16.0 (2026-09-28)

**Changed**
- **Craft Conductor branding**, with a new icon (the same stone-and-lava picture, now with "CC"). The project moved to [github.com/silverWRX03/craft-conductor](https://github.com/silverWRX03/craft-conductor); the old address forwards there.
  - The downloads are now `craft-conductor-windows-x64.exe`, `craft-conductor-macos-arm64`, `craft-conductor-linux-x64` and `craft-conductor-linux-arm64` (and `craft-conductor-join-...` for friends). Copies of craft-conductor update themselves as before.
  - The invite page moved to [silverwrx03.github.io/craft-conductor/join/](https://silverwrx03.github.io/craft-conductor/join/). Invite links made before this version point to the old page, which is gone: make a new invite link and send it again (an invite code pasted into the app still works).

**Fixed**
- On a phone, the sentence at the top of the Servers page was squeezed into one word per line.

## 0.15.0 (2026-09-28)

**Added**
- **Lag finder** (Dashboard → Performance → **Find what's causing lag**): 30 seconds of Minecraft's own profiler plus a look through the saved world say, in plain words, what's making the server lag (mobs, hoppers and other machines, making new land, a mod's things), where (by coordinates) and what to do. It also runs by itself when the server keeps falling behind while people play, and tells you (switch it off in Settings → Updates).
- **Compare 10 seeds** (New server → World generation & map preview): maps of 10 random seeds side by side, to pick the one you like. It asks first, since it takes a while and works the computer hard.
- **Snapshots:** every backup now notes the whole server (Minecraft version, mods, settings, mod configs, craft-conductor's settings). The Backups page says what changed since the backup before, and **Roll back to this** shows what it will undo, then puts all of it back, mod list and settings included.
- **Guided setup:** a checklist from making your first server to a friend joining it, ticking itself as you go. The first time you use craft-conductor it asks (**Guide me** or **Skip**, asked only once); start it again any time from Help or the Servers page.
- **Modded single-player games** (Servers page): pick a mod loader and mods, and craft-conductor puts the game into your launcher (Minecraft Launcher, Prism, Modrinth App or CurseForge) and keeps it up to date. Minecraft moves up once every mod supports the new version; your worlds are kept.

**Fixed**
- Backups made within the same second could be listed (and pruned) in the wrong order.

## 0.14.0 (2026-09-28)

**Added**
- **Update rehearsal** (Updates → **Rehearse it on a copy first**): an update is tried on a copy of the server and its world, which runs for a few minutes where nobody can join. The report says whether it started, how well it kept up, and which mods wrote warnings or errors; then **Update for real**. The server itself isn't touched.
- A setting to rehearse automatic updates to a new Minecraft first (Settings → Updates): if the copy doesn't work, the update is held back and you're told.

## 0.13.0 (2026-09-28)

**Added**
- **Explore the map preview:** drag the map to move and scroll to zoom out and see much more of the world. **Make this area** has the private server make the land you're looking at, and **Keep making the map as I move** does that by itself as you go. The server stops on its own after a few minutes of not being needed.

## 0.12.1 (2026-09-27)

**Added**
- **Size** (craft-conductor settings): how big text and buttons are in this browser. **Automatic** (the default) makes craft-conductor's pages bigger on big screens, so they fill a large monitor instead of sitting small in a corner.

**Changed**
- craft-conductor has a new icon: the stone "Craft Conductor" letters on lava-cracked bricks in a metal frame.

**Fixed**
- **Preview map** finished but showed an empty map ("0 biome(s) in view"): the map was drawn around 0,0 when the world's spawn couldn't be read, while the land had been made around the real spawn elsewhere. It's now drawn where the land is, and if there's nothing to draw it says why instead of showing a blank map.

## 0.12.0 (2026-09-27)

**Added**
- **Router set up by itself** (craft-conductor settings → Sharing with friends → Router): with UPnP, craft-conductor forwards each server's port and the friends' download port on your router, and takes them back when switched off or on quit. It says when forwarding can't help (CGNAT, two routers).
- **Fix buttons in Check my setup:** accept the EULA, download Java, use memory that fits, delete old backups when the disk is full, use a free port, turn account checks back on, use your public IP, ask the router to forward the port.
- **What went wrong** on the Dashboard: when a server crashes or won't start, the cause in plain words with buttons to fix it (remove or switch off the mod to blame, add a missing mod, more memory, the right Java, a free port).
- **Quick start** on New server: ready-made starting points (vanilla Minecraft with friends, smooth survival, new lands to explore, plugins, a modpack).
- **Backups are checked** right after they're made (and on request), and **Put back an area…** restores one part of the world from a backup, keeping the rest.

## 0.11.0 (2026-09-27)

**Added**
- **World generation & map preview** (New server → World): pick world-generation mods from Modrinth, and see a map of a seed before you create the server. craft-conductor makes the world in a private test server with the server's mods and draws it from above, with the biome under the pointer; earlier maps stay listed so you can compare seeds and **Use this seed**.

## 0.10.0 (2026-09-27)

**Added**
- **Languages:** craft-conductor's pages, the friends' joining page and the invite page in Spanish, Portuguese, French, German, Hindi, Chinese (Simplified), Vietnamese, Arabic (right to left) and Korean, besides English: **craft-conductor settings → Language**, or automatically in your browser's language. The translations are machine-made; the user manual stays in English.
- **Rented servers (a VPS):** **Install on a Linux computer** works for a server on the internet too, keeping its control panel private and reached through an SSH tunnel (**Open an SSH tunnel**), with a [guide](docs/rented-server.md).
- **Paper plugins from Hangar** (PaperMC's plugin site) next to Modrinth, kept updated like mods; plugins and mods you added yourself can be switched off, on or removed.
- **playit.gg tunnels** for when you can't forward ports: a tunnel address per server and for friends' downloads, and a **playit.gg tunnel** card on the Dashboard that checks it's working (through the tunnel, the way a friend's game connects) and says when it stops. playit.gg is an outside service: disruptions on its side are out of craft-conductor's control.
- **The friends' download** (`craft-conductor-join-...`): the same craft-conductor under its own name, opening straight into joining a server (even on a computer that runs servers). Invite links offer it.
- Windows code signing through SignPath Foundation is ready in the release workflow; it switches on once the project is accepted ([code signing policy](docs/code-signing.md)).
- **Co-admins:** pair a device as a **Helper** (everyday controls) or a **Viewer** (look only), for a friend who helps run the server; what they do shows in the activity.
- **Discord live status message** (craft-conductor settings → Discord): one message in a channel showing each server's state, players and version, kept up to date.
- **Saved mod lists** (Mods page): save the mods under a name, switch lists and switch back (the current list is saved first), and download or load a list as a file.
- **World tools** (Settings): game rules with what they do, a world border, and pre-generating terrain with Chunky (added in one click), with progress.
- **Bedrock players** (phones, tablets, consoles, Windows): **Let Bedrock players join** on the Friends page adds Geyser and Floodgate and says which port to use and forward.
- **Ask to be let in:** friends joining a server with a whitelist send their Minecraft name from their craft-conductor; it shows on the Players page with **Allow** / **Ignore** (and as a notification).
- **Servers you've joined** (friends' craft-conductor) marks the servers that changed since you set up, so you know when to press **Update**.
- **Performance** on the Dashboard: ticks per second and ms per tick with a graph of the last hour, what slows a server down, and (with the spark mod) a 30-second profile.
- **Notifications** from the browser (craft-conductor settings → Notifications): a server stopping unexpectedly, an update being ready, someone joining, a job failing, while the tab is in the background.
- **Schedules** (Settings → Schedule): restart the server every day or week, back up every few hours or daily, or any cron expression; scheduled restarts give players the countdown and can skip while people are online.
- **Backup copies** (Settings → Backup copies): every backup is also copied to a USB drive or a cloud-synced folder, keeping the newest few.
- **🩺 Check my setup** on the Dashboard: Java, memory, disk space, the port, accounts, the friends' port and public address, the firewall and craft-conductor updates, each with what to do. **Test from the internet** checks friends outside can connect (asks ifconfig.co, only when pressed). **Report for a bug report** downloads the logs and settings with secrets taken out.
- **Play on this computer** on a server's Dashboard: sets up this computer's Minecraft for the server (on the server's own computer), after saying what running both on one computer needs: memory and CPU with this computer's numbers, lag spikes, and heavy modpacks.

## 0.9.2 (2026-09-27)

**Added**
- **Don't ask me again** on questions you meet often (Stop the server?, Quit craft-conductor?, Update to Minecraft…?, beta-only mods, Aikar's flags), and **Don't show again** on notices you've read. **craft-conductor settings → Warnings** brings them back.
- Closing the browser tab no longer loses work silently: the browser asks first while a file is uploading, settings or a config file aren't saved, a New server form is started, picked mods aren't added, or a mod test is running.

**Changed**
- Questions ("Stop the server?", "Delete …?") appear in craft-conductor's own dialog in the middle of the screen, with clear button names, instead of the browser's.
- The Servers page says once that closing the tab doesn't stop craft-conductor (**Got it** hides it), and the New server progress says you can close the page while it installs.

**Fixed**
- Closing craft-conductor's page (a friend setting up their game) and then pressing **Open in craft-conductor** or opening craft-conductor again didn't bring it back. It now shows the page again, with the progress or results, and the browser asks before the tab is closed while Minecraft is being set up.
- An invite link that lost its invite on the way (some apps cut links short) ended at "This invite link isn't complete"; the invite page now has a box to paste the link or invite code.

## 0.9.1 (2026-09-27)

**Added**
- A **user manual** in the app (**User manual** in the menu, and on Help), with contents, print and "Open on GitHub".
- **One-click friend invites:** friends click a link, press Download and run the file; craft-conductor sets up their game. Next time, the link's **Open in craft-conductor** opens their craft-conductor directly (Windows and Linux). The raw invite codes are still there for power users.

**Changed**
- Messages that need an answer are shown in the middle of the screen with the page blurred behind; everyday messages are at the top of the screen instead of the bottom-right corner.
- Discord posts say "Click here to join".

**Fixed**
- New server kept the previous server's type and mods after a server was created, and skipped the first step (where "install on a Linux computer" was). "Or on another computer" is now at every step.

**Fixed (security review)**
- An "Open in craft-conductor" link could pass extra options to craft-conductor; it now only ever carries the invite.

## 0.9.0 (2026-09-27)

**Added**
- **Install on a Linux computer over SSH** from the New server page.
- Friends connect to your server over **HTTPS**, and only to your server (the invite carries its certificate's fingerprint). craft-conductor itself always comes from GitHub.

**Changed**
- The **"no password"** sign-in option was removed; there's always a password or PIN.
- New servers always start with the **whitelist off**, even when a modpack's settings turn it on.
- Old `http://` invites stop working; send friends a new one.

**Fixed (security review)**
- The friends' download port could be tied up by idle connections; connections are now limited and time out.
- The friends' port showed internal error details to visitors.
- A reverse proxy or tunnel on the same computer could make remote visitors count as "this computer".
- Friends' pages accepted non-HTTPS "download it yourself" links.

**Faster (efficiency review)**
- The control panel stops polling while its tab is hidden, and the browser keeps its copy of the page's files.
- Fewer repeated checks on macOS (memory size, CPU use), and friends on your network and the internet no longer invalidate each other's cached download.

## 0.8.2 (2026-09-27)

**Added**
- **"Runs on" filter** in the mod browser: Modrinth mods tagged server-side, client-side or both (server-side and both for servers, client-side and both for friends).

**Fixed**
- Windows: installing for a friend failed with **"The process cannot access the file because it is being used by another process"**; craft-conductor now shows the real error and waits out antivirus scans.
- The mod browser's **Add selected mods** button could be pushed off the screen, and the mod's details scrolled away with the list.
- Iris added without **Sodium** (and other mods whose required mods are listed by version only); a friend's extras now show what they bring along.
- The friend's shaders/resource packs/mods picker had **no thumbnails**, and now works like the mod browser.

## 0.8.1 (2026-09-26)

**Added**
- **Set up now** for friends on the New server page (mods for players, their own files, companions added automatically).

**Fixed**
- The **day theme stayed dark** in browsers that force dark mode (Chrome's Auto Dark Mode, Dark Reader).
- The New server progress shrank to the bottom of the window; it stays on the page now.

## 0.8.0 (2026-09-26)

**Added**
- **Paper** servers (plugins); **phone remote control** paired by QR code, with a strong-password rule for remote access; a **Docker** image; installing on a **Linux computer without a screen**.
- **Show why** on Updates: every mod in green, yellow or red for the newest Minecraft.
- Friends can add their own **shaders, resource packs and mods**, choose Minecraft's **memory**, and are warned before an update removes extras.
- A **Help** page with a router port-forwarding guide; **Aikar's flags** offered above 16 GB of memory; CurseForge built in to release builds.

**Fixed**
- Creating a server failed with **HTTP 408** from Modrinth.
- "What's happening" showed the previous server's messages; failures now always say where the report is saved.
- Quick add on the New server page was removed (it duplicated Download mods).

## 0.7.0 (2026-09-26)

- The in-page **mod browser** (Modrinth and CurseForge), modpacks, friend launchers (Minecraft Launcher, Prism, Modrinth App, CurseForge), **export/import** of servers, world options and world import, beta Minecraft versions, a **mod config editor**, **Test these mods** / find the culprits, and day/night themes.

## 0.6.0 (2026-09-26)

- **Friend downloads:** set up friends' Minecraft for your server.

## 0.5.0 (2026-09-26)

- Advanced server settings, popular mods, step-by-step setup, deleting servers.

## 0.4.0 (2026-09-26)

- A server list with several servers, and servers no longer start by themselves.
- Fixed the default password.

## 0.3.0 (2026-09-25)

- Dashboard with CPU and memory bars, players online with their heads, and the console.

## 0.2.1 (2026-09-25)

- Fixed the setup page and the default password for folders from craft-conductor 0.1.

## 0.2.0 (2026-09-25)

- Set up a new server from the web page.

## 0.1.0 (2026-09-25)

- First release: a modded Minecraft server manager that keeps a server and its mods up to date, with Java management.
