<img src="generic/icon.png" width="128" alt="Stream HQ Lite icon">

# Stream HQ Lite

### [⬇ Download for Windows](https://github.com/USARM16A2/stream-hq-lite/raw/main/download/Stream-HQ-Lite.zip)

Unzip it, open **Start Stream HQ Lite**, and fill in your TikTok username and name, add your logo, and pick your colors. It starts plain, with nobody's branding. Nothing to install. `Start here.txt` in the folder has the rest.

A lightweight Windows control panel for TikTok LIVE streamers.

- **One window** for chat, gifts, follows, shares, likes and viewers.
- **One overlay** for OBS or TikTok LIVE Studio, with a link for each: viewers, likes, stream time, goal bar, alerts and an on-screen notice. Each can be switched on or off while live, and the look can be changed with an AI assistant.
- **Gifts, Likes and Commands tabs:** each gift, like count, follow or chat command can show a message on stream or start a game reward. Viewer points are optional.
- **Gift effects strip:** shows viewers each gift with its icon and what it does, straight from your list. Gift pictures aren't included; add your own pack, or let the app fetch them as gifts arrive.
- **7 Days to Die (optional):** zombies, items, XP and air drops, with no mod needed.
- **Your style without an AI:** a Style tab with your name, your logo and ready color templates, or your own four colors.
- **Zombie limit and waiting list:** set how many zombies can be alive at once and how many rewards can wait. Waiting rewards are kept when the stream ends.
- **Your own designs:** keep several overlay designs and use a different one in each profile. Socials can take turns with your icon.
- **Packages:** add a ready profile, or save yours as a file for someone else.
- **Profiles:** switch with one click. Each keeps its own rewards, design and overlay choices.
- **Phone control** on your own Wi-Fi: read chat, switch profiles, run rewards.
- **Prompt library** for changing designs or connecting other games with an AI assistant, through add-ons.
- **Add-ons (optional):** [7 Days to Die Plus](addons/seven-days-plus) puts the viewer's name above every creature they spawn, and adds timed effects, supply drops and heals. [Download the add-on](https://github.com/USARM16A2/stream-hq-lite/raw/main/download/7-Days-to-Die-Plus.zip).
- **Updates** show up in the app. It installs them only when you press the button, keeps everything you made (settings, designs, profiles, add-ons), makes a backup first, and goes back by itself if a new version doesn't start.

It needs Windows and TikFinity Desktop. Everything runs on your own computer.

Early version: most of it is tested against stand-ins for TikFinity and the game, so try it off stream first.

This page holds the shared program and its updates. It isn't affiliated with TikTok, TikFinity, OBS or The Fun Pimps. No license is granted for reuse.

## For developers
- `app/program` is the program, and all an update replaces. Keep personal details out of it.
- `package` holds the guides and starters that go in each download. `package/HANDOFF.md` has the design notes.
- **Shared download:** `python make_copy.py generic <runtime folder> download`. `generic/icon.svg` is the drawing behind `icon.png` (font: Inter Display Black).
- **Ready-made copy for one person:** make `people/<name>/person.json` (`person`, `handle`, `stream_name`, `accent`, `color`, `games`) and `icon.jpg`, then `python make_copy.py people/<name> <runtime folder> <output folder>`. `people` stays off GitHub. `<runtime folder>` is `runtime` from any earlier download.
- **Add-ons:** each has a folder in `addons` with its own README. After changing one, run `python tests/test_seven_plus.py` and `python make_addon.py addons/seven-days-plus download/7-Days-to-Die-Plus.zip`. This doesn't send anyone an update; people add the new zip themselves.
- **New update:** change `version` and `notes` in `app/program/version.json`, run the files in `tests`, then `python make_update.py updates`, commit and push. Everyone is offered it within about 6 hours, so publish only with the owner's OK.
- Something only one person wants becomes a setting that is off for everyone else.
