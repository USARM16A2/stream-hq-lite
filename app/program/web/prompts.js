"use strict";
// The prompt library. Each entry makes one complete prompt that works in any AI assistant.
// Who the user is. The username and the brand are different things, so say which is which.
const meLine = (s, on = ["tiktok"], twitch = "") => { const brand = s.stream_name && s.stream_name !== "My Stream" && s.stream_name !== s.handle ? s.stream_name : "";
  const others = on.filter(p => p !== "tiktok").map(p => p === "twitch" ? `Twitch${twitch ? ` as ${twitch}` : ""}` : `YouTube${s.youtube?.channel ? ` as ${s.youtube.channel}` : ""}`).join(" and ");
  return (!on.includes("tiktok") ? `I stream live on ${others}.` : (s.handle ? `My TikTok username is ${s.handle}.` : "I stream live on TikTok.") + (others ? ` I also stream on ${others}.` : "")) + (brand ? ` My stream name or brand is ${brand}${s.handle && on.includes("tiktok") ? ". Use my username, not the brand, when you write my handle" : ""}.` : "") + ` My color is ${s.accent}.`; };
const LOOK_RULES = `Below is the complete current overlay page for my live stream. Make the change I ask for and reply with the complete new page in one code block, from <!doctype html> to </html>, with nothing left out.

Keep these working:
- It is one HTML file with everything inside it. No outside links, fonts, scripts or images. The only pictures are the gift pictures below and logo.png, my logo in its own shape (icon.png is the same picture made square): size and place it as you like, but don't redraw or recolor it.
- It reads fetch("/overlay/state") about once a second. That returns: accent (my color), colors {second, face, text, label} (my second color, the background of plates, the text color, and a color that is always readable for small labels; follow these, because I can switch color templates in the app), name (my brand), handle (my TikTok username with @, can be empty), profile (the name of the profile I'm using, such as General), platforms (where I stream: tiktok, twitch, youtube), viewers, likes, followers, subs (new subs and memberships), bits (Twitch), elapsed (stream time in seconds), goal {label, target, value}, notice {on, text}, alerts [{id, kind, type, text, coins, icon}] (kind is follow, gift, share or message, and type says it exactly: also sub, giftsub, bits, raid, superchat, jewels, member or giftmember; icon can be empty, and otherwise the gift's picture is at "gift-icon?id=" + encodeURIComponent(icon)), alert_seconds, rewards [[when, what]], top [{name, coins}] (top gifters), gifts [[gift name, count]], socials {seconds, rest, list [{site, name}]} (each one takes the icon's place for that many seconds, then the icon rests for that long), and show {icon, name, socials, viewers, likes, followers, subs, bits, timer, goal, alerts, reward_list}, each true or false.
- Keep every counter on the page and change only its text when a number changes. Don't rebuild the counters each time the page reads the numbers, and give digits one width (font-variant-numeric: tabular-nums), so nothing flashes, pulses or changes size.
- Anything whose show value is false stays hidden, so my on and off switches keep working. A count of 0 still shows.
- TikTok LIVE Studio may use an older browser: no ?? or ?. in the script, no replaceChildren, and margins instead of gap in flex rows.
- The app itself adds the Gift effects strip on top of the page when it is switched on. Don't build one, unless I ask for it.
- The background stays see-through. The page is 1920 x 1080, or 1080 x 1920 when the address has ?layout=portrait. Both need to look right.
- Put viewer names and text on the page with textContent only, never innerHTML.
- Old alerts don't replay when the page opens, and nothing shows if the app is closed.`;
const lookPrompt = (wish, c) => `You are changing the overlay page for my stream. ${LOOK_RULES}

About me: ${c.me}

What I want changed: ${wish}

Current page:

${c.page}`;
const ABOUT = c => `About my setup
- ${c.me}
- I use Stream HQ Lite ${c.version}, a small Windows app that I was given. It gets what viewers do on ${c.where}${c.tiktok ? " (TikTok through TikFinity Desktop)" : ""}, shows chat and gifts, runs one overlay page, and sends rewards to games.
- It has profiles, and I switch between them at the top of the app. Mine are: ${c.profiles}. Each profile keeps its own reward list and its own choice of what shows on stream.`;
const TALK = "Explain things in plain steps. I'm not a programmer. Ask me everything you need to know in one go before you start.";

const PROMPTS = [
  {group: "Designs", title: "Change something on my overlay", about: "Move, resize or recolor anything.", ask: "What do you want changed?", hint: "Move the likes to the bottom left and make the stream time bigger", after: "look", make: lookPrompt},
  {group: "Designs", title: "A whole new style", about: "Same information, a new look.", ask: "What style do you want?", hint: "Clean and dark with thin neon lines, a bit like a race car dashboard", after: "look",
    make: (w, c) => lookPrompt(`Give the whole overlay a new style: ${w}. Keep every piece of information it has now. Give all the pieces the same shapes, spacing and lettering so they look like one set. Text has to be readable on a phone over a busy game picture.`, c)},
  {group: "Designs", title: "Holiday or event theme", about: "A temporary look. You can go back to the original with one button.", ask: "Which holiday or event?", hint: "Halloween, with small bats when someone sends a gift", after: "look",
    make: (w, c) => lookPrompt(`Dress the overlay up for this: ${w}. Keep the layout where it is so my scene still fits. Use only shapes and drawings made in the page itself. Keep movement light, so it doesn't slow down my stream or pull attention from the game.`, c)},
  {group: "Designs", title: "Better gift and follow alerts", about: "Bigger moments for bigger gifts.", ask: "What should happen?", hint: "Small gifts slide in quietly, gifts over 100 coins get a big neon burst", after: "look",
    make: (w, c) => lookPrompt(`Improve only the alerts: ${w}. Alerts still wait their turn and never overlap. The coins value of an alert is what the whole gift was worth.`, c)},
  {group: "Designs", title: "Different overlay for each profile", about: "For example, one look for shooters and another for just chatting.", ask: "How should each profile look?", hint: "General: only the bar at the top. Playrooms: a top gifters list on the left", after: "look",
    make: (w, c) => lookPrompt(`Use the "profile" value to show a different look or layout for each of my profiles (${c.profiles}). An unknown profile uses the General look. What I want: ${w}`, c)},

  {group: "Designs", title: "Bring my design up to date", about: "Adds what newer app versions can show to a design you already have.", ask: "Anything else to change?", hint: "No, just add what's new", after: "look",
    make: (w, c) => lookPrompt(`Keep my design exactly as it is, but add what it doesn't show yet. Compare the page with the list above and add whatever is missing, for example socials taking turns with the icon. Give the new parts the same style as the rest. Tell me what you added. Also: ${w}`, c)},

  {group: "Games and gifts", title: "Bring in my own gift tracker", about: "Moves a gift tracker you already use, with all its games, into this app.", ask: "What does your tracker do now, and for which games?", hint: "Tracks TikTok gifts and triggers things in Playrooms and two other games. I start it from my desktop", after: "addon",
    make: (w, c) => `I already have a gift tracker program that was made for me. I want its games and functions inside Stream HQ Lite, so I run one app instead of two. Help me move it over, one game at a time, without losing anything it does today.

${ABOUT(c)}

What my tracker does now, in my words: ${w}

How we'll do it
1. First ask me for the tracker's whole folder, or a zip of it, including its settings files and any game mods or plugins that belong to it. Tell me to remove passwords and stream keys first. Read all of it before you suggest anything.
2. Show me a list of everything it does: each game, each gift and what it triggers, every follow, share, like or coin rule, every counter or picture it shows, and every button I use. For each one, say where it goes:
   - Counting gifts, viewers, likes, top gifters, alerts, goals and stream time: Stream HQ Lite already does this, so it isn't moved.
   - A game it controls: becomes one add-on for that game, which gets its own profile.
   - Which gift or like count triggers what: becomes that profile's list in the Actions tab, under Gifts and Likes.
   - Chat commands and viewer points: become rows in the Actions tab, under Chat commands, with their points and waiting times.
   - The way it looks: becomes a change to the overlay page.
   - Anything that doesn't fit: say so plainly and give me a choice. Don't drop it quietly.
   Wait for my OK on that list.
3. Build the add-on for the game I play most. Reuse the tracker's own working code for talking to that game, and leave out its TikTok part. Follow the add-on guide below exactly. Give it to me as one zip I can download, with addon.json and addon.py at the top.
4. Give me the lists to fill in in the Actions tab, under Gifts, Likes and Chat commands, as tables with the same columns: When, Which, What happens, Amount, and for commands also points and waiting times. Copy the values from my tracker, don't invent new ones.
5. Give me a short test with no real gifts: install the zip in Setup > Games and add-ons, turn rewards on, and use Try a reward for each reward once, in a save I don't mind losing.
6. Only when that game works, go on to the next one.
7. For the look, tell me what to type into the design prompts in this app, so the tracker's style carries over and matches the rest of the overlay.

Rules
- My old tracker stays as it is, and I keep a copy of its folder. Never change its files. Work on copies.
- Only one program may react to gifts at a time, or viewers get rewards twice. Remind me to close the old tracker before I turn rewards on here.
- Don't edit Stream HQ Lite itself. Its updates replace those files. Add-ons, reward lists and overlay changes are safe from updates.
- If the tracker can do something Stream HQ Lite can't, write me a short note I can send to whoever gave me the app.
- Say clearly what you tested and what you couldn't test.
- ${TALK}

THE ADD-ON GUIDE

${c.guide}`},
  {group: "Games and gifts", title: "Connect a new game", about: "Lets gifts do things in another game.", ask: "Which game, and what should gifts do in it?", hint: "Minecraft Java, my own world: spawn mobs and give items", after: "addon",
    make: (w, c) => `Help me connect a game to Stream HQ Lite with an add-on, so what viewers do on ${c.where} can do things in it.

${ABOUT(c)}

The game, and what I want: ${w}

Work in this order
1. Find out how another program can safely control this game: a built-in console or remote link first, then a well-known mod that accepts commands. Check current information, and tell me what you found and how sure you are. If the game is online or has anti-cheat that could ban me, stop and tell me.
2. Suggest up to 12 rewards, from small and helpful to big and chaotic. Wait for my OK.
3. Build the add-on following the guide below exactly. Give it to me as one zip I can download, with addon.json and addon.py at the top.
4. Tell me how to set up the game side, how to install the zip in Setup > Games and add-ons, and how to test each reward with Try a reward in a save I don't mind losing.

Tell me what you couldn't test. ${TALK}

THE ADD-ON GUIDE

${c.guide}`},
  {group: "Games and gifts", title: "Plan my reward list", about: "Which gift, like count or command should do what.", ask: "What kind of stream is it?", hint: "A survival game, small chat, I want cheap gifts to help me and big ones to cause trouble",
    make: (w, c) => `Help me plan what viewers on ${c.where} can trigger in my game.

${ABOUT(c)}

My stream: ${w}

The profile I have open is ${c.profile}. Its reward list now, as when > what:
${c.rules}

Chat commands now:
${c.commands}

Everything this profile can do: ${c.actions}

How the list works: ${c.tiktok ? `a gift with its own row uses that row. Any other gift uses the highest "any gift worth" row it reaches. A streak of 5 gifts counts 5 times. There are also rows for a first follow, a share, every so many likes from one viewer, and every so many likes in total.` : "there are rows for a first follow, and for these where my platforms have them: a sub or membership, each gifted one, Bits, a raid, a channel point reward by name, and a Super Chat. For amounts, only the highest row that is reached counts."}

Suggest a balanced list as a table with the same columns as the app: When, Which, What happens, Amount. Add a few chat commands too, with a waiting time for each. Use only rewards from the list above. ${c.tiktok ? "Check current TikTok coin prices for any gift you name, and tell me if you can't." : "Say what each thing costs a viewer, and tell me if you can't check it."} Say which rows could get out of hand if someone sends 50 at once. Don't promise viewers anything for money that the game might not deliver.`},
  {group: "Games and gifts", seven: true, title: "Use my rewards in a friend's world", about: "For when you join a friend's 7 Days to Die world instead of hosting your own.", ask: "How do you open the game, and do you or your friend use other mods?", hint: "I press Play in Steam. No other mods",
    make: (w, c) => `Help me set up my PC so my viewers' rewards work when I join a friend's 7 Days to Die world.

${ABOUT(c)}

How I play: ${w}

How to work with me
- If you can run commands and edit files on this PC, do the work yourself. Ask before you change or copy anything, and tell me what you changed. Buttons in Stream HQ Lite are mine to press, so tell me when and wait.
- If you can't reach my PC, walk me through it one step at a time. When a step needs a command, give me one complete PowerShell block to paste, and say what it does first.
- Only say something worked if you saw it work, or I told you it did. ${TALK}

Keep safe
- Stream HQ Lite gives me a line of launch options. The part after -webapitokensecret= is a private key. Never show it, repeat it or ask me to paste it here. Hide it when you read a file that holds it. The game's log can hold it too, so search the log for exact lines and never show me or ask me for the whole log.
- Make a dated copy of my startup file or shortcut before you change it. Don't change anything else in the game, my saves, my mods or Stream HQ Lite. Don't turn off my antivirus or firewall.

How it works
- The 7 Days to Die Plus add-on contains a game mod, StreamHQ_SevenDaysPlus. When I join a friend's world, it answers Stream HQ Lite on my PC and passes each reward to the friend's game over the normal game connection. No ports need opening.
- My friend's game decides. My friend needs Stream HQ Lite with the 7 Days to Die Plus add-on, version 1.2.0 or newer, and its game mod in the game they host from. On their Live tab, under Friends in my world, they switch it on, press Allow next to my name once I have joined, and set the limits. Another mod that answers the console command hqguest works too. Ask me to check this with my friend first. Without it my rewards only wait, so stop there and tell me.

Steps
1. If I press Play in Steam and have one copy of the game, skip to step 2. Otherwise find the Mods folder my game really loads from. The game loads mods from two places: Mods inside the game's folder, and Mods inside its data folder (normally %APPDATA%\\7DaysToDie\\Mods). If I use a startup file, read it first: it may start a separate copy of the game, use its own data folder (-UserDataFolder=), or swap folders. If you find more than one, ask me which I use.
2. Check that my friend and I match: the three main numbers of the game version at the bottom left of the main menu, and the same versions of any mods that add things to the game. If neither of us uses other mods, there's nothing more to match. Don't suggest mods we don't already use, and don't update anything for me.
3. If Setup > Games and add-ons doesn't list 7 Days to Die Plus 1.2.0 or newer, I download it from https://github.com/USARM16A2/stream-hq-lite/raw/main/download/7-Days-to-Die-Plus.zip and add the zip there without unzipping it. Rewards have to be off. In Setup, "I play" stays on "In my own world on this computer".
4. Close the game. If I press Play in Steam, I press Put it in the game next to the add-on in Setup, under Games and add-ons. It says Update it in the game when there is a newer one. If I start the game another way, copy the whole folder StreamHQ_SevenDaysPlus from %LOCALAPPDATA%\\Stream HQ Lite\\addons\\seven-days-plus into the Mods folder from step 1, replace an older copy, and run Unblock-File on the copied files. Keep only one copy between the two Mods places. "Install the game mod" only finds the Steam copy.
5. Make sure my game starts with the line from Setup > 7 Days to Die > Copy line: in Steam's Launch Options, or in my startup file or shortcut after 7DaysToDie.exe and a space. If you can edit the file, take the line straight from the clipboard without showing it. Keep what is already there. Each part may appear only once, because the game closes at startup if one is there twice. It must start 7DaysToDie.exe, not 7DaysToDie_EAC.exe: Easy Anti-Cheat has to be off, or the mod won't load.
6. Test in a throwaway world of my own. With rewards on, the Live tab should say "Connected" and "Game mod 1.2.0" or newer.
7. Test in a throwaway world my friend hosts. I join, turn rewards on, my friend allows me, and I step outside, away from bases and traders. In Setup, under Try a reward, I send one Steve zombies. One zombie should appear near me, with a name above it. The newest log in %APPDATA%\\7DaysToDie\\logs, or in the logs folder of my separate game or data folder, should contain: [Stream HQ] Joined a friend's world: rewards go through the host.

What the app's messages mean
- "Waiting for the host to allow you" and "The host has friend rewards switched off": my friend has to change that.
- "This world's host doesn't have friend rewards": my friend's game doesn't have the mod for it loaded.
- "Your limit in this world is ...": nothing is broken, the rest comes later.
- "Waiting for the game": I haven't joined yet, the mod didn't load, or the launch line is missing.
- One-off events, such as fog or supply drops, and ground repair don't work in a friend's world.

When we're done, list what you changed, where the backup copies are, what was tested and what wasn't, and how to undo it.`},
  {group: "Games and gifts", seven: true, title: "A 7 Days to Die mod for more control", about: "For things the app can't do by itself, such as timed effects or the viewer's name on a zombie.", ask: "What should it be able to do?", hint: "Show the viewer's name above the zombie they sent, and give me slow motion for 10 seconds", after: "addon",
    make: (w, c) => `Help me add a small 7 Days to Die mod that gives my stream more control over the game than Stream HQ Lite has by itself.

${ABOUT(c)}

What I want it to do: ${w}

What works today without a mod: the app sends console commands through the game's own web service, started with Steam launch options. It can spawn creatures, give items into my backpack, give XP, call air drops and clear zombies.

Work in this order
1. Ask for my game version, whether I host the world on my own PC, and the list of folders in my Mods folder. Check whether one of my mods, or a well-kept existing one, already does this. Prefer that over writing a new one.
2. If a new mod is needed, keep it tiny. The simplest way is a mod that adds new console commands, because the app's web service can already run console commands. It then needs no network code of its own. Each command does its work on the game's main thread and answers with one clear line: done, not possible right now, or refused.
3. Then make a Stream HQ Lite add-on that calls those commands, following the guide below. It sends POST http://127.0.0.1:<port>/api/command with {"command": "...", "format": "raw"} and the headers X-SDTD-API-TOKENNAME and X-SDTD-API-SECRET. The port, name and secret are in my Steam launch options. I'll put the secret into the add-on's settings.json myself, so don't ask me to paste it here.
4. Tell me how to build it, where it goes (the game's Mods folder), and how to take it out again.

Rules: back up my save and Mods folder first. Test in a throwaway world. Mods with code need Easy Anti-Cheat off, so tell me what that means for me. Never replace the game's own files. ${TALK}

THE ADD-ON GUIDE

${c.guide}`},

  {group: "Help", title: "Something isn't working", about: "Includes a problem report without keys, passwords or viewer names.", ask: "What did you do, and what happened?", hint: "I sent a test reward and nothing happened",
    make: (w, c) => `Something isn't working in Stream HQ Lite. Help me find out why, one step at a time, starting with the simplest check.

${ABOUT(c)}

What happened: ${w}

Don't edit the app's own files: its updates replace them. If it looks like a fault in the app, write a short note I can send to whoever gave it to me: what happens, how to make it happen again, and what you think causes it. ${TALK}

Problem report:

${c.report}`},
  {group: "Help", title: "Suggest a new feature", about: "Turns your idea into a clear note for the person who gave you the app.", ask: "What would you like the app to do?", hint: "Play a sound when someone passes 1,000 coins",
    make: (w, c) => `Turn my idea for Stream HQ Lite into a clear, short request that I can send to the person who makes it.

${ABOUT(c)}

My idea: ${w}

First check whether I can already do it with what the app has: overlay changes with an AI assistant, reward lists per profile, or an add-on for a game. If so, tell me how. If not, write the request: what I want, why it helps my stream, when it should and shouldn't happen, and what I should be able to switch on, off or change. Keep it under 200 words, in plain language.`},
];
