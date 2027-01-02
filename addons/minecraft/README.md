# Minecraft

The Minecraft add-on for Stream HQ Lite. People who don't add it see nothing about the game.

Gifts, follows, likes and chat commands can:
- **Spawn mobs** near you, with the viewer's name above them: zombies, skeletons, spiders, creepers, chickens.
- **Give you items:** bread, torches, arrows, iron, diamonds, golden apples.
- **Change the weather** for two minutes: clear, rain, thunderstorm.

It gets its own profile with its own reward list. Nothing from it reaches another game.

It works with **Minecraft: Java Edition** on a server you run yourself, which can be on your own PC. It uses the remote console that
every Minecraft server has, so no mod is needed. It doesn't work in a normal single player world, on Bedrock Edition, or on a server
that belongs to someone else. Made for Minecraft 26.4.

## Try it in a test world
1. In Stream HQ Lite, turn rewards off. In **Setup**, press **Add a downloaded add-on** and choose `Minecraft.zip`.
2. Press **Open the add-ons folder**, open `minecraft`, and run **Make a test world**. It shows Mojang's agreement, and makes a new
   private world once you agree. Your own worlds and servers aren't touched, and nobody else can join this one.
3. The world starts by itself in a second window. **Keep that window open**: closing it closes the world. Wait until the first window
   says `READY`. The first start can take a few minutes.
4. In Minecraft choose **Multiplayer**, **Direct Connection**, and type `localhost:25570`, with the colon and no space.
5. Turn rewards on. The Live tab should say "Connected to Minecraft". Use **Try a reward** in Setup.

Another day, open **Minecraft test world** on your desktop and wait for the word `Done`. To close the world, type `stop` in its window.

If Minecraft says it can't connect, the world isn't running. Start it and try again.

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
