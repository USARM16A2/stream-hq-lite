# Stream Events
An add-on for [Stream HQ Lite](../..) that works with every game you have in it, and with none.
[Download](https://github.com/USARM16A2/stream-hq-lite/raw/main/download/Stream-Events.zip)

## What it adds
Three pages in the **Actions** tab:
- **Gift history:** who sent what, for each stream and all streams together. Gifts on TikTok, subs and Bits on Twitch, and Super Chats, Jewels and memberships on YouTube each have their own list. You can save a list for a spreadsheet. If you like, the stream shows when someone becomes the top supporter.
- **Combos and bosses:** a combo sends several rewards at once, such as a boss with a horde. A random one picks from your list, and nothing comes twice until everything has had its turn. If your game doesn't have the one it picked, the next one is tried. Each can show a message on stream.
- **Group calls:** when enough different viewers type a command in time, something happens. For example, five people type `!rescue` within a minute and you get a full heal.

**Safe time** joins the lists of what gifts and commands can do: for that many seconds, zombies and anything else dangerous wait. They arrive afterwards.

## What stays apart
- Combos, random bosses and group calls belong to the profile you make them in. One made for a game only uses that game's rewards, and never shows up in another.
- Each platform is counted by itself. Five viewers for a group call means five on the same platform.

## Install
You need Stream HQ Lite 1.10 or newer. Look under **Setup**, then **Updates**.
1. Turn rewards off. In **Setup**, under **Games and add-ons**, press **Add a downloaded add-on** and choose `Stream-Events.zip`. Leave it zipped.
2. Open the **Actions** tab. The three pages are at the bottom of the menu.
3. Combos need a game, so switch to your game's profile first. Save one, then pick it under **What happens** for a gift.

Gift history and group calls with a message also work without a game.

To take it out: press **Open the add-ons folder** in Setup, delete the `stream-events` folder, and press **Check the folder again**. Gifts that set off a
combo stay in your list, but do nothing until you choose something else or add it again.

## Good to know
- The gift history holds viewers' names. It stays on your computer, in `%LOCALAPPDATA%\Stream HQ Lite\gift history`, and never goes into packages or problem reports.
- Safe time holds back your own viewers' rewards. Rewards from friends who joined your world follow **Pause zombies** instead.
