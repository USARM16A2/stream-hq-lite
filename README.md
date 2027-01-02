<img src="generic/icon.png" width="128" alt="Stream HQ Lite icon">

# Stream HQ Lite

### [⬇ Download for Windows](https://github.com/USARM16A2/stream-hq-lite/raw/main/download/Stream-HQ-Lite.zip)

Unzip it, open **Start Stream HQ Lite**, pick where you stream, fill in your name, add your logo, and pick your colors. It starts plain, with nobody's branding. Nothing to install. `Start here.txt` in the folder has the rest.

A lightweight Windows control panel for streamers on TikTok, Twitch and YouTube.

- **Only your platforms:** pick one or any mix. Everything about the others stays hidden, and with a mix it all comes together in one chat, one overlay and one list. Twitch connects with one button. TikTok comes in through TikFinity Desktop and YouTube through Streamer.bot, both free.

- **One window** for chat, viewers and everything viewers do: gifts, subs, Bits, Super Chats, raids, follows, likes.
- **One overlay** for OBS or TikTok LIVE Studio, with a link for each: viewers, likes, stream time, goal bar, alerts and an on-screen notice. Each can be switched on or off while live, and the look can be changed with an AI assistant.
- **Actions tab:** each gift, sub, Bits amount, raid, channel point reward, Super Chat, like count, follow or chat command can show a message on stream or start a game reward. Viewer points are optional.
- **Gift effects strip:** shows viewers each gift with its icon and what it does, straight from your list. Gift pictures aren't included; add your own pack, or let the app fetch them as gifts arrive.
- **Your style without an AI:** the Overlay tab has your name, your logo and ready color templates, or your own four colors.
- **Waiting list:** set how many rewards can wait. Waiting rewards are kept when the stream ends.
- **Saved for later:** put waiting rewards aside and send them when you want. Ones that fail, or don't fit in the waiting list, land there too.
- **Your own designs:** keep several overlay designs and use a different one in each profile. Socials can take turns with your icon.
- **Packages:** add a ready profile, or save yours as a file for someone else.
- **Profiles:** switch with one click. Each keeps its own rewards, design and overlay choices.
- **Phone control** on your own Wi-Fi: read chat, switch profiles, run rewards.
- **Prompt library** for changing designs or connecting other games with an AI assistant, through add-ons.
- **Games are add-ons:** the app has no games in it until you add one, so you never see the ones you don't play. The first is [7 Days to Die Plus](addons/seven-days-plus): zombies, items, XP and air drops from gifts, the viewer's name above every creature they spawn, timed effects, supply drops and heals. [Minecraft](addons/minecraft) spawns mobs, gives items and changes the weather, in a private world the app makes and runs for you. [Stream Events](addons/stream-events) works with every game. See [all add-ons](addons).
- **Updates** show up in the app, for the app itself and for each add-on you have, with what is new. It installs them only when you press the button, keeps everything you made (settings, designs, profiles, add-ons), makes a backup first, and goes back by itself if a new version doesn't start.

It needs Windows, and TikFinity Desktop for TikTok or Streamer.bot for YouTube. Twitch needs nothing extra. Everything runs on your own computer.

Early version: most of it is tested against stand-ins for TikFinity, Twitch, Streamer.bot and the game, so try it off stream first.

This page holds the shared program and its updates. It isn't affiliated with TikTok, Twitch, YouTube, TikFinity, Streamer.bot, OBS, The Fun Pimps, Mojang or Microsoft. No license is granted for reuse.

## For developers
- `app/program` is the program, and all an update replaces. Keep personal details out of it.
- `package` holds the guides and starters that go in each download. `package/HANDOFF.md` has the design notes.
- **Shared download:** `python make_copy.py generic <runtime folder> download`. `generic/icon.svg` is the drawing behind `icon.png` (font: Inter Display Black).
- **Ready-made copy for one person:** make `people/<name>/person.json` (`person`, `handle`, `stream_name`, `accent`, `color`, `games`) and `icon.jpg`, then `python make_copy.py people/<name> <runtime folder> <output folder>`. `people` stays off GitHub. `<runtime folder>` is `runtime` from any earlier download.
- **Installer:** `python make_installer.py download/Stream-HQ-Lite.zip <output folder>` turns the zip into `Stream-HQ-Lite-Setup.exe`. Needs Pillow, NSIS and MinGW-w64. Make the zip first.
- **Add-ons:** each has a folder in `addons` with its own README. After changing one, raise `version`, set `date` to the day it goes out and write `notes` in its `addon.json`, set `needs` if it uses something new in the app, run its test, then `python make_addons.py` (it also fills in the table in `addons/README.md`), commit and push. Everyone who has that add-on is offered it within about 6 hours, so publish only with the owner's OK.
- **New update:** change `version` and `notes` in `app/program/version.json`, run the files in `tests`, then `python make_update.py updates`, commit and push. Everyone is offered it within about 6 hours, so publish only with the owner's OK.
- Something only one person wants becomes a setting that is off for everyone else.
