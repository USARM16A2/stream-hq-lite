# Stream HQ Lite

A lightweight Windows control panel for TikTok LIVE streamers.

- **One window** for chat, gifts, follows, shares, likes and viewers.
- **One overlay link** for OBS or TikTok LIVE Studio: viewers, likes, stream time, goal bar, alerts and an on-screen notice. Each can be switched on or off while live, and the look can be changed with an AI assistant.
- **7 Days to Die (optional):** gifts, follows and likes trigger zombies, items, XP and air drops from a list you edit.
- **Profiles:** switch with one click. Each keeps its own reward list and overlay choices.
- **Phone control** on your own Wi-Fi: read chat, switch profiles, run rewards.
- **Prompt library** for changing designs or connecting other games with an AI assistant, through add-ons.
- **Updates** show up in the app. It installs them only when you press the button, keeps your settings, and goes back by itself if a new version doesn't start.

It needs Windows and TikFinity Desktop. Everything runs on your own computer.

Early version: most of it is tested against stand-ins for TikFinity and the game, so try it off stream first.

This page holds the shared program and its updates. It isn't affiliated with TikTok, TikFinity, OBS or The Fun Pimps. No license is granted for reuse.

## For developers
- `app/program` is the program, and all an update replaces. Keep personal details out of it.
- `package` holds the guides and starters that go in each download. `package/HANDOFF.md` has the design notes.
- **New person:** make `people/<name>/person.json` (`person`, `stream_name`, `accent`, `color`, `games`) and `icon.jpg`, then `python make_copy.py people/<name> <runtime folder> <output folder>`. `people` stays off GitHub. `<runtime folder>` is `runtime` from any earlier download.
- **New update:** change `version` and `notes` in `app/program/version.json`, run both files in `tests`, then `python make_update.py updates`, commit and push. Everyone is offered it within about 6 hours, so publish only with the owner's OK.
- Something only one person wants becomes a setting that is off for everyone else.
