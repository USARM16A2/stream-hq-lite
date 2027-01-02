# Stream HQ Lite: developer notes

## Layout
| File | Job |
|---|---|
| `app/launch.py` | Starts the newest working version and undoes one that crashes. Never replaced by an update. |
| `app/brand.json`, `app/icon.*` | This person's name, color and icon. Never replaced by an update. |
| `app/updates.json` | Where updates are looked for. Empty means update files only. |
| `app/program/version.json` | Version and what changed. |
| `app/program/updates.py` | Finds, checks, installs and undoes updates. |
| `app/program/main.py` | The app. Web server on `127.0.0.1:18770` only, opens the window (Edge or Chrome app mode). |
| `app/program/engine.py` | Counts, alerts, reward rules, waiting list, delivery loop, settings checks. |
| `app/program/tikfinity.py` | WebSocket client for TikFinity Desktop, `ws://127.0.0.1:21213/`. |
| `app/program/platforms.py` | What each platform can do. Decides what is shown or hidden. |
| `app/program/twitch.py` | The Twitch link: sign-in, EventSub WebSocket, viewer count. |
| `app/program/youtube.py` | The YouTube link, through Streamer.bot on `ws://127.0.0.1:8080/`. |
| `app/program/game7d.py` | The 7 Days to Die link and the list of rewards. |
| `app/program/gifts.py`, `web/gift-strip.js` | Gift pictures, and the Gift effects strip. |
| `app/program/looks.py`, `web/design-*.css` | Overlay designs: built-in ones and the user's own. |
| `app/program/packages.py`, `starters.json` | Packages: profiles to share, and the ready ones. |
| `app/program/addons.py` | Add-ons: loads, installs and runs them. `web/addon-guide.txt` is the guide for writing one. |
| `app/program/addoncare.py` | Looks after installed add-ons: newer versions, putting back missing files, removing. |
| `app/program/gamemods.py` | The part of an add-on that sits in the game's own folder. |
| `app/program/panels.py` | A game add-on's own buttons on the Live tab, such as Start world. |
| `app/program/phone.py`, `qr.py`, `web/phone.html` | Phone control on port 18771. |
| `app/program/store.py` | Default settings, saving with a backup copy. |
| `app/program/web/` | Control page (`index.html`, `app.js`, `prompts.js`, `style.css`), overlay (`overlay.html`). |
| `tests/` | Tests, plus a stand-in TikFinity and game in `fakes.py`. |
| `runtime/` | Unmodified Python 3.13 for Windows from python.org's NuGet package, with unused parts removed. License inside. |

Settings, session and `log.txt` are in `%LOCALAPPDATA%\Stream HQ Lite`. Run the tests with `runtime\python.exe -B tests\test_lite.py` and the same for `tests\test_platforms.py` and `tests\test_updates.py`.

## Installer
- `make_installer.py` in the repository turns the zip download into `Stream-HQ-Lite-Setup.exe` (NSIS, sources in `installer/`). It holds the same program, in `%LOCALAPPDATA%\Programs\Stream HQ Lite`, for one Windows user and without administrator rights. The zip stays available.
- `Stream HQ Lite.exe` only starts `runtime\pythonw.exe` with `app\launch.py`, so updates from inside the app work the same and never replace it. `shortcuts.py` points shortcuts at it when it is there.
- The installer and uninstaller never touch the settings folder. Uninstalling removes only shortcuts that open the installed copy.
- The installer closes a running copy first, also one from a zip, and waits until its files are free.
- Neither .exe is signed, so Windows warns about the download.
- Tried in Wine: fresh install over a running 1.11 zip copy, installing again, update, uninstall. In Wine the app needs `CopyFile2` switched off in Python's `shutil.py`, because Wine doesn't have it.

## Rules the code keeps
- Rewards start off every time. A profile without a game only shows messages (`@message`), which work with rewards off.
- A gift streak counts once, when it ends. Repeated message ids are ignored. A follow pays once per viewer, ever.
- Like milestones passed before the app connected are never paid.
- `Hold` means nothing happened, so it stays waiting. `Uncertain` means it may have happened, so it is never repeated. `Failed` means the game said no.
- Spawns wait for the zombie limit, for open ground and for respawn. Items and XP pass them.
- Viewer text goes to the pages with `textContent` only, and to the game with quotes, brackets and line breaks removed.
- POST calls need the `X-Stream-HQ: 1` header and a local Host, so websites can't press buttons.

## Platforms
- `settings.platforms` says which are chosen. `platforms.py` has the tables; `state.available` passes them to the page, and `data-for` in `index.html` hides the rest (`wanted()` in `app.js`). A TikTok-only setup has to keep looking as it did before 1.9.
- `Engine.on_platform` takes everything from Twitch and YouTube. TikTok still has its own `event_...` functions. Viewer ids get the platform in front.
- Rows with triggers that versions before 1.9 don't know are in `settings.platform_rules`, because those versions refuse them in the other lists. Rows for a platform that isn't chosen are kept and not shown.
- Viewers are added up. Likes are TikTok's plus YouTube's. The stream is over when it is over everywhere. Chat between streams doesn't keep old counts alive.
- Alerts keep the `kind` that older designs know. `type` has the exact one.
- Twitch: device code sign-in with a public client id and no secret, read-only permissions. The pass is in `twitch.json`, apart from the settings, so it isn't in packages, backups, pages or reports. Each refresh code works once, so it is saved at once. Never send Twitch's event server anything but a pong. Twitch's stream list lags a few minutes behind its start and end events.
- Subs, Bits and channel points only exist for Twitch Affiliates and Partners. What Twitch refuses is listed in Setup and doesn't stop the rest.
- YouTube directly would need Google's review, and all users would share one daily quota. That is why it goes through Streamer.bot.
- Super Chat rows use YouTube's color levels, which mean the same in every currency.

## Updates
- An update is a zip with `update.json` and `program/`. It is unpacked to `versions\<version>` in the settings folder. The program that came with the download stays untouched as the last fallback.
- The app reads `latest.json` at the update address on start and every 6 hours. It never installs by itself, and not while live or while rewards are on.
- The download must match the SHA-256 in `latest.json`. That catches damage, not a stolen account: whoever controls the update address controls what people are offered.
- `launch.py` counts starts. A version that crashes, or twice doesn't stay up for 3 seconds, is marked bad and the one before it is used.
- An update can set a new update address with `"address"` in `program/version.json`.
- Everything a person makes is in the settings folder, never in `program`. `store.back_up` copies it to `backups` before each update. `test_updates.py` checks that it survives.
- Settings must keep loading in older versions, because people can go back.

## Profiles and add-ons
- `settings.profiles` lists them: `kind` is `general`, `seven` or `addon:<id>`. `general` and `seven` can't be removed.
- Rewards are in `settings.rules` for `seven` and `settings.profile_rules[id]` for the rest. Waiting rewards carry their profile and only go out while it is selected. Switching turns rewards off.
- A new setup has no games. `store.SEVEN` joins `settings.profiles` when an add-on with `"extends": "seven"` is added; people from before that kept it. `Engine.has_seven()` decides whether anything about the game is shown (ready packages, prompts, profile choices). `game7d.py` stays in the program because the add-on builds on it.
- An add-on with `"extends": "seven"` in `addon.json` adds its rewards to the 7 Days to Die profiles and supplies their game link (`SevenDays.extra`). Its rewards are saved in `profile_rules`, never in `rules`, because older versions refuse unknown ones there. If it goes missing or breaks, the built-in rewards carry on and its saved and waiting rewards are kept.
- The game's web service answers 404 for a command it doesn't know, not an error text. Ask `help <command>` first to find out if a mod is there.
- `Engine.kind()` returns what the profile can do: `SevenDays` or `addons.AddOn`, with the same methods.
- Add-ons are in `addons\<id>` in the settings folder. Their code only runs while their profile's rewards are on.

## Updating, restoring and removing add-ons
- `addons.json` next to `latest.json` lists the newest version of each published add-on, with a SHA-256 and `needs`, the oldest app version it works with. The app reads it when it looks for its own updates. Only installed add-ons are offered, and nothing is installed by itself. An add-on without a `version` is someone's own and is never offered one. The id decides which add-on is meant, so a changed copy should get its own id; the replaced one is kept as `Before ...` in the add-ons folder.
- An update runs with rewards on and while live. The files change under `engine.lock`, between two events, and `run_game` opens the link again because `stamp()` changed. The new code is tried first. `settings.json` stays. An add-on whose panel says `waiting` (getting a server, starting a world) is left alone until that is done.
- `add-on copies` in the settings folder has a zip of each installed add-on. That is how the app knows one went missing, and how it puts it back without internet. Remove deletes the copy, moves the files to `removed add-ons`, closes the add-on's world and takes its mod out of the game. It never touches profiles, rewards or what the add-on made.
- The game's part is compared file by file, not by version. It changes only while the game is closed, and what was there goes to `game mod backups`. Only one copy of a game is looked after: Steam's, or the folder the user typed. Other copies need the mod by hand.
- A folder `test-addons` in `app/program` (`addons.json` and zips) is used instead of the published list. It is only for test copies. `make_update.py` refuses to make a release with it.

## Add-ons for the stream itself
- `"extends": "stream"` in `addon.json`: no game and no profile of its own. `extras.py` loads them at start and after one is added. Their class `Extra` is asked at the points marked `self.extras` in `engine.py`. Each call is guarded, so a mistake in one can't stop the counts or the rewards.
- `Engine.kind()` is the game with what they add on top (`wrap`), `Engine.game()` is the game alone. One reward can become several (`split` in `enqueue`), so the waiting list only ever holds the game's own rewards and `safetime`.
- Their rewards are called `mix:...` or `safetime` (`extra_action`), so rows with them are kept while the add-on is away.
- Settings are in `settings.extras[add-on][profile]`. They go along when a profile is copied, packaged or removed.
- `page.js` from the add-on is loaded into the page and adds to `MENUS` with `extraPage`.
- `addons/stream-events` is the one there is. Combos belong to one profile, so to one game. Gifts and group calls are never added up across platforms. Its gift history is in `gift history` in the settings folder, one file for each stream, and not in update backups or problem reports.
- A random pick carries the rest of its list as `others` in the waiting list. If the game says no, `settle` tries the next one.

## Gifts, likes and commands
- Gifts and Likes in the Actions tab show the same rule list, split by trigger. In the 7 Days to Die profile, message rows are kept in `profile_rules.seven`, because older versions would refuse them in `rules`.
- Commands are in `settings.commands`. An empty `profile` means everywhere. A row for one viewer wins over the same word for everyone.
- Waiting times and points only count when the command was carried out. Points are in `points.json`.
- The app can't write in TikTok chat.

## Gift pictures and the Gift effects strip
- Gift pictures are TikTok's artwork. Never put them in the app, an update or the repository. They live in `gift-icons` in the settings folder: from a pack the user adds, or fetched once from TikTok's picture servers when a gift arrives without one (`gift_pictures`, only `*.tiktokcdn*.com`). The place of the address in TikFinity's gift event is searched for, not checked with a real gift yet.
- Color templates are the list at the top of `colors.py`. It also works out every other shade. Overlay pages get `colors` in `/overlay/state`, the app and phone pages get CSS variables.
- `logo.png` in the settings folder is the user's logo in its own shape, `icon.png` the same picture made square. A general copy without either shows no logo on stream.
- `support` in `version.json` is the https address the problem report button opens, such as a Discord invite. Empty: people are told to send it to whoever gave them the app. Never put a webhook there: anyone could misuse it.
- `reports` in `version.json` is the address of the relay (`relay/` in the repository) that passes reports on to a private Discord channel. The app shows the whole report first and sends exactly that (`reports.py`, `/api/report/send`). Empty: people copy or save it, as before. The channel's webhook is a secret of the relay only.
- `certs.py` decides which certificates https connections are checked against: `cacert.pem` (take a newer one from the certifi package now and then) plus Windows' ROOT store, never the CA store. An expired leftover there broke connections on a real PC.
- Outside links go through `links.py` (`/api/link`), which opens Discord or the default browser. A new site has to be added to `HOSTS` there.
- `shortcuts.py` makes the desktop and Start menu shortcuts. The user's own shortcut icon is `shortcut-<id>.ico` in the settings folder, otherwise `app/icon.ico`. It is separate from their logo.
- A gift finds its picture by name (`gifts.key`). `icon` in a rule is the user's own choice and wins.
- `gift-strip.js` is added to every overlay page, so it works with the user's own designs, and fills `/gifts` for a separate source. Its list is `gift_menu` in `/overlay/state`; `on` is false for game rewards while rewards are off.

## Packages
- A zip with `package.json`, optionally `design.html` and `addon/`. Adding one makes a new profile and is undone if part of it is wrong. A package with an add-on asks first, because add-ons are programs.
- Nothing private is written into one. If you add a setting that belongs in packages, check that first.

## Phone control
- Off until switched on. It has its own server, a random key in the link, and only the buttons in `phone.ALLOWED`. It never returns settings, the game key or files. Plain http, so home network only.

## Overlay link for LIVE Studio
- LIVE Studio (1.42.4, read from its code) only accepts a link with a dot followed by 2 to 6 letters, so `x=a.html` is added at the end. The server ignores it. LIVE Studio then requests the page, so the app must be running.

## Gift pictures
- TikTok's artwork never goes in the repository or the download. `gift-list.json` only has each gift's name, coins and address on TikTok's own picture servers, put together from public lists. `gifts.keep_full` gets what is missing for people who picked TikTok, not during a live.
- To add a gift: `["Name", coins, "the address without ~tplv-obj.webp"]`. Without the address's `https://p16-webcast.tiktokcdn.com/` when it is that server.

## Tabs with a menu
- Actions, Overlay and Setup show one page at a time. `MENUS` in `app.js` lists the pages, and each one is a `.page` with the id `page-...` in `index.html`. `goTo("link")` opens one from anywhere.
- First steps on the Live tab: `STEPS` in `app.js`, ticked off in `settings.first_steps`. People from before 1.9.4 don't see the list.

## Steady overlays
- `web/steady.js` is put in every overlay page, own designs too. A counter that a design builds again and again keeps its animation where it was, so it doesn't pulse. `overlay.html` itself keeps its counters on the page and only changes their text.
- The logo gets an address that changes with the picture (`store.picture_stamp`), so the browser can keep it.

## Overlay looks
- What shows is saved per profile in `settings.overlay[id]`, and the design in `settings.looks[id]` (empty is the original, `@name` a built-in one).
- A new design is `overlay-draft.html` first (preview only, `/overlay?draft=1`) and then `designs\<id>.html` in the settings folder. `overlay-custom.html` from before 1.5 becomes the first design and is left in place. `app/program/web/overlay.html` is the original and is never overwritten.
- `main.py` adds a small script to every overlay page so sources reload when the look changes, and a content policy that lets the page read `/overlay/state` and nothing else.
- The prompt for ChatGPT is `LOOK_RULES` in `prompts.js`. Update it if `/overlay/state` changes.
- Counts are per stream (`reset_if_old`): 30 minutes without anything from TikTok and they go back to zero, at start, at the next event, or by themselves once the live is over. A shorter gap (restart, lost connection, live again) keeps them. Likes also start over after TikTok's own stream end, because TikTok's total does. Waiting rewards are always kept.
- Stream time starts and stops with TikFinity's viewer and stream-end events unless `auto_timer` is off. If the app opens mid-stream, it counts from then.

## The game link that is there now
**Own world (`LocalWorld`)**: the game (read from its code, December 2026 build) starts a web service for any world the PC hosts when launched with `-WebDashboardEnabled=true -WebDashboardPort=… -webapitokenname=… -webapitokensecret=…`. The app sends `POST /api/command` with `{"command": "...", "format": "raw"}` and the headers `X-SDTD-API-TOKENNAME` and `X-SDTD-API-SECRET`.
**Dedicated server (`Server`)**: Telnet console.

Limits found in the game's code:
- `give` and `buffplayer` don't find the player who hosts the world, so own worlds use `giveself`. `buff` is refused through this service, so timed effects need a mod.
- `spawnentity` finds no spot inside a land claim or trader area.
- `giveself` with its fourth value `true` puts items in the backpack. If that is full, the game throws the rest away silently. `false` drops one bag per item on the ground.
- `give` on a dedicated server always drops on the ground. Only a mod can change that.
- Telnet only starts on dedicated servers.
- The web service listens on the whole home network, not just this PC. The key protects it. Don't forward the port.

## Not tested yet
- The real game link works (first user, December 2026), but not every command, creature and item was checked, and names can differ in a modded game. The app compares creature names with the game once connected; it can't do that for items.
- Real Twitch and YouTube events. The Twitch part follows its documentation. The YouTube field names follow Streamer.bot's documentation and a larger app that uses them.
- Real TikFinity events. The field names match those a larger app already uses with TikFinity.
- OBS and TikTok LIVE Studio with this overlay.

## Adding a mod
Only needed for things the built-in service can't do. Keep the mod small and let the app do the rules.
1. The mod accepts a request only from this PC, checks a key, runs it on the game's main thread, and answers.
2. Each request carries an id. The mod remembers recent ids and does not run one twice.
3. Answers must separate three cases: done, nothing happened (try later), and refused.
4. In the app, add a class in `game7d.py` with `dedicated`, `command(text)` and `close()`, like `LocalWorld`, raising `Hold`, `Uncertain` or `Failed`. Add its name to `mode` in `store.py`, `validate()` in `engine.py`, `Game.__init__`, and the "I play" list in `index.html`.
5. New rewards go in `ACTIONS` and `Game.deliver()`. Add anything dangerous to `HAZARDS` in `engine.py` so Pause zombies holds it.
6. C# mods don't load with Easy Anti-Cheat on.
