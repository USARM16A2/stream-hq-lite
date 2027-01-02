# Minecraft add-on

For Stream HQ Lite. [Download](../../download/Minecraft.zip), and leave the zip as it is. People who don't add it see nothing about the game.

Gifts, follows, likes and chat commands can:
- **Spawn mobs** near you, with the viewer's name above them: zombies, skeletons, spiders, creepers, chickens.
- **Give you items:** bread, torches, arrows, iron, diamonds, golden apples.
- **Change the weather** for two minutes: clear, rain, thunderstorm.

**Chat in the game:** tick **Show viewers' chat in Minecraft's chat** on the Live tab, and what viewers write shows up in the game's own chat,
also while rewards are off. Messages with links never show. `!commands` are left out unless you want them, and you can list words and names to
hide. It's off until you tick it, because people watching your stream can read it too.

It gets its own profile with its own reward list. Nothing from it reaches another game.

It works with **Minecraft: Java Edition** on a server you run yourself, which can be on your own PC. It uses the remote console that
every Minecraft server has, so no mod is needed. It doesn't work in a normal single player world, on Bedrock Edition, or on a server
that belongs to someone else. Made for Minecraft 26.4.

## Start
Needs Stream HQ Lite 1.10.1 or newer.
1. In Stream HQ Lite, turn rewards off. In **Setup**, press **Add a downloaded add-on** and choose `Minecraft.zip`.
2. On the **Live** tab, under **My Minecraft world**, read Mojang's agreement, tick the box, and press **Make my world**. The app gets
   Minecraft's server from Mojang (about 170 MB) and starts a new private world on your PC. Your own worlds stay as they are, and nobody
   else can join this one.
3. When it says the world is open: in Minecraft choose **Multiplayer**, **Direct Connection**, and paste the address shown there.
4. Turn rewards on. Use **Try a reward** in Setup before you go live.

After that it's **Start my world** and **Stop my world** on the Live tab. The world also closes, saved, when you close Stream HQ Lite.
When a new Minecraft comes out, **Update it** shows up there. It keeps a copy of your world first. Play the same version in the launcher.

Everything is in `%LOCALAPPDATA%\Stream HQ Lite\Minecraft`. To remove it, stop the world and delete that folder.

## Use it on your own server
In the server's `server.properties`, set `enable-rcon=true` and a long `rcon.password`, and restart the server. Don't open the console's
port (`rcon.port`) in your router. Then open `%LOCALAPPDATA%\Stream HQ Lite\Minecraft\options.txt` and set:
- `server_folder=` the folder that `server.properties` is in
- `player=` your name in the game, when others play there too
- `most_mobs=` how many of the viewers' mobs can be alive at once (25 to start with)

## Good to know
- Creepers break blocks. Zombies and skeletons burn in daylight, so those work best at night or underground.
- Spawns wait while you are dead, while the limit is reached, and while the world is set to Peaceful.
- A full inventory drops the items at your feet.
- Weather only shows in the Overworld.

NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.
