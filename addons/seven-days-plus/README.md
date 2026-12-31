# 7 Days to Die Plus

The 7 Days to Die add-on for Stream HQ Lite. People who don't add it see nothing about the game.

**What you get**
- Zombies, animals, items, XP, air drops and hordes from gifts, follows, likes and chat commands. These work without the game mod.
- The viewer's name above every zombie or animal they spawn, and "(name) got you!" when one of them kills you.
- 29 timed effects (30 seconds each, more gifts add time): slow, fast, melee only, infinite ammo, god mode and so on.
- 18 one-off events: big heads, dance-off, blackout, fog, storm and so on.
- Supply drops with a random crate, heals, and a full heal that also clears injuries and illnesses.
- Repair the ground around you after explosions, with undo.
- Spawns that find open ground near you, and wait while you are in your own land claim or at a trader.
- Off until you switch them on: explosion-proof land claims, and `/home`, `/set home`, `/trader`, `/back` in the game's chat.

## Install
For everything, you need a world you host yourself on Windows. On a dedicated server only the rewards in the first line above work.
1. In Stream HQ Lite, turn rewards off. In **Setup**, press **Add a package or add-on file** and choose `7-Days-to-Die-Plus.zip`.
2. Follow **7 Days to Die** in Setup to connect the game. It takes one line in Steam.
3. Press **Open the add-ons folder**, open `seven-days-plus`, and run **Install the game mod** with the game closed.
4. Start the game **without Easy Anti-Cheat**. The game doesn't load mods like this one with it on.
5. Turn rewards on. The Live tab should say "Game mod 1.1.0". Try a reward from Setup before you go live.

In Stream HQ Lite 1.7.3 and older, the add-on gets its own profile with its own reward list. In newer versions it brings in the
7 Days to Die profile, or adds to the one you already have.

To take it out: run **Remove the game mod**, then delete the `seven-days-plus` folder. The profile and
its basic rewards keep working until you remove the profile in Edit profiles.

## Options
`%LOCALAPPDATA%\Stream HQ Lite\7 Days Plus\options.txt` appears the first time the game starts with the mod. Each line says what it
does. Save it and the game uses it within a few seconds. Updates never replace it.

## For you or your AI assistant
| File | Job |
|---|---|
| `addon.json` | The rewards people can pick. |
| `addon.py` | Runs inside Stream HQ Lite. Turns a reward into a command for the game. |
| `source/Command.cs` | The game side: the `hqplus` command, spawns, effects and events. New ones start here. |
| `source/Screen.cs` | Names above creatures, and on-screen messages. |
| `source/Options.cs` | `options.txt` and its defaults. |
| `source/Heal.cs`, `Ground.cs`, `GodMode.cs`, `KillCredit.cs`, `Claims.cs`, `Teleport.cs` | One feature each. |
| `source/FriendLink.cs` | Rewards while you play in a friend's world. The host needs a mod that answers `hqguest`, and has to allow you. |
| `source/build.cmd` | Rebuilds the DLL with the compiler that comes with Windows. |
| `StreamHQ_SevenDaysPlus` | What goes into the game's `Mods` folder. |

- To add an effect: a line in `Effects` in `Command.cs`, a line in `addon.json`, then `build.cmd` and **Install the game mod**.
- Change `id`, `name`, the mod's folder name and `ModInfo.xml` if you share your own version, so it doesn't replace this one.
- The effects and events are the game's own Twitch ones, started without Twitch. Mod packs can rename or remove them; the add-on then
  says so and drops the reward.
- Built for the December 2026 version of the game. A game update can need a rebuild.
- No game files are included. Don't add any, and don't add files from someone else's mod.
