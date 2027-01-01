using System;
using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;
using UnityEngine;

public sealed class StreamHqSevenDaysPlus : IModApi
{
    public const string Version = "1.2.0";

    public void InitMod(Mod mod)
    {
        PlusClaims.Install();
        PlusKillCredit.Install();
        PlusGodMode.Install();
        ModEvents.ChatMessage.RegisterHandler(PlusTeleport.OnChat);
        var host = new GameObject("Stream HQ Plus");
        UnityEngine.Object.DontDestroyOnLoad(host);
        host.AddComponent<PlusScreen>();
        try
        {
            FriendLink.OwnEffect = ConsoleCmdStreamHqPlus.OnYourself;
            FriendLink.OwnName = delegate (EntityAlive creature, string viewer)
            {
                PlusKillCredit.Register(creature, viewer);
                if (PlusOptions.On("names"))
                    PlusNameLabel.Attach(creature, viewer);
            };
            FriendLink.Install();
        }
        catch (Exception error) { Debug.LogError("[Stream HQ Plus] Friend link unavailable: " + error.Message); }
        PlusOptions.On("names"); // writes options.txt the first time
        Debug.Log("[Stream HQ Plus] Version " + Version + " loaded.");
    }
}

// The one console command the add-on uses. Stream HQ Lite sends it through the game's own web service, which runs it on
// the game's main thread, so there is no second connection and no extra port.
//
//   hqplus hello                                  hqplus heal <25|50|100|full|cure> [name]
//   hqplus spawn <creature> [name]                hqplus clear [name]
//   hqplus effect <key> <seconds> [name]          hqplus ground [name]      hqplus ground_undo
//   hqplus event <key> [name]
//
// [name] is the viewer's name in base64url (or -), so nothing a viewer types can end up as part of a command.
// Answers: "OK ..." done, "WAIT ..." nothing happened, try again later, "NO ..." nothing happened and it won't work.
// spawn answers in the words of the game's own spawnentity, so the app treats both the same.
public sealed class ConsoleCmdStreamHqPlus : ConsoleCmdAbstract
{
    public static readonly Regex HostileClass = new Regex(@"^(?:zombie|animalZombie|animalDireWolf)",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    // Timed effects: the game's own Twitch restrictions and boosts, plus two from Config\buffs.xml.
    private static readonly Dictionary<string, string[]> Effects = new Dictionary<string, string[]>
    {
        {"melee_only", new[] {"twitch_buffNoRanged"}},
        {"one_hit_melee", new[] {"twitch_buffNoRanged", "shqp_buffMeleeDamage"}},
        {"ranged_only", new[] {"twitch_buffNoMelee"}},
        {"no_explosives", new[] {"twitch_buffNoExplosives"}},
        {"no_turrets", new[] {"twitch_buffNoRobo"}},
        {"god", new[] {"shqp_buffGod"}},
        {"weak_melee", new[] {"twitch_buffWeakenMelee"}},
        {"weak_ranged", new[] {"twitch_buffWeakenRanged"}},
        {"headshots", new[] {"twitch_buffHeadshotOnly"}},
        {"infinite_ammo", new[] {"twitch_buffInfiniteAmmo"}},
        {"fast", new[] {"twitch_buffFast"}},
        {"slow", new[] {"twitch_buffSlow"}},
        {"jump", new[] {"twitch_buffJump"}},
        {"weak_jump", new[] {"twitch_buffWeakJump"}},
        {"no_vehicle", new[] {"twitch_buffNoVehicle"}},
        {"confused", new[] {"twitch_buffConfused"}},
        {"no_running", new[] {"twitch_buffNoRunning"}},
        {"harvest", new[] {"twitch_buffHarvester"}},
        {"bad_harvest", new[] {"twitch_buffBadHarvester"}},
        {"learner", new[] {"twitch_buffLearner"}},
        {"bad_learner", new[] {"twitch_buffBadLearner"}},
        {"crafter", new[] {"twitch_buffCrafter"}},
        {"bad_crafter", new[] {"twitch_buffBadCrafter"}},
        {"looter", new[] {"twitch_buffLooter"}},
        {"bad_looter", new[] {"twitch_buffBadLooter"}},
        {"no_crits", new[] {"twitch_buffCritImmune"}},
        {"pack_mule", new[] {"twitch_buffPackMule"}},
        {"encumbered", new[] {"twitch_buffEncumbered"}},
        {"no_time", new[] {"twitch_buffNoTime"}},
    };

    // One-off events: the game's own Twitch actions (Data\Config\gameevents.xml) and the supply drop from Config\gameevents.xml.
    private static readonly Dictionary<string, string[]> Events = new Dictionary<string, string[]>
    {
        {"trippy", new[] {"buff_trippy", "Trippy vision"}},
        {"blur", new[] {"buff_blur", "Drunk blur"}},
        {"distort", new[] {"buff_distort", "Distorted vision"}},
        {"greyscale", new[] {"buff_greyscale", "Black and white"}},
        {"painting", new[] {"buff_painting", "Painting vision"}},
        {"blind", new[] {"buff_blind", "Blackout"}},
        {"big_heads", new[] {"action_big_heads", "Big-head zombies"}},
        {"bucket_heads", new[] {"action_bucket_heads", "Bucket-head zombies"}},
        {"tiny_zombies", new[] {"action_tiny_zombies", "Tiny zombies"}},
        {"dance_off", new[] {"action_dance_off", "Zombie dance-off"}},
        {"homerun", new[] {"action_homerun", "Home-run derby"}},
        {"celebrate", new[] {"buff_celebrate", "Celebrate"}},
        {"silly_sounds", new[] {"buff_sillysounds", "Silly sounds"}},
        {"jumbled_backpack", new[] {"buff_jumbledbackpack", "Jumbled backpack"}},
        {"fog", new[] {"action_weather_fog", "Fog"}},
        {"rain", new[] {"action_weather_rain", "Rain"}},
        {"snow", new[] {"action_weather_snow", "Snow"}},
        {"storm", new[] {"action_weather_thunderstorm", "Thunderstorm"}},
        {"supply_drop", new[] {"shqp_supply_drop", "Supply drop"}},
    };

    // The game declares these as protected; its published DLL shows them as public, which is why build.cmd compiles this way.
    public override string[] getCommands() { return new[] { "hqplus" }; }

    public override string getDescription() { return "Stream HQ Lite: 7 Days to Die Plus"; }

    public override string getHelp() { return "Used by Stream HQ Lite. Try: hqplus hello"; }

    public override void Execute(List<string> args, CommandSenderInfo sender)
    {
        string answer;
        try { answer = Run(args); }
        catch (Exception error)
        {
            Debug.LogException(error);
            answer = "FAILED " + error.Message; // it may have half happened, so the app won't repeat it
        }
        SdtdConsole.Instance.Output(answer);
    }

    private static string Run(List<string> args)
    {
        string what = args.Count > 0 ? args[0].ToLowerInvariant() : "";
        if (what == "hello")
            return "OK " + StreamHqSevenDaysPlus.Version;
        var world = GameManager.Instance.World;
        var player = world == null ? null : world.GetPrimaryPlayer();
        if (player == null || GameManager.IsDedicatedServer || SingletonMonoBehaviour<ConnectionManager>.Instance.IsClient)
            return "NO This only works in a world you host yourself.";
        if (player.IsDead())
            return "WAIT Waiting for you to respawn.";
        string first = args.Count > 1 ? args[1] : "";
        if (what == "spawn" && args.Count >= 2)
            return Spawn(world, player, first, Name(args, 2));
        if (what == "event" && args.Count >= 2)
            return Event(player, first, Name(args, 2));
        if (what == "effect" || what == "heal")
            return Own(player, args);
        if (what == "clear")
            return Tell(Name(args, 1), Clear(world, player));
        if (what == "ground")
            return Tell(Name(args, 1), PlusGround.Repair(world, player, PlusGround.DefaultRadius));
        if (what == "ground_undo")
            return Tell("", PlusGround.Undo(world));
        return "NO Unknown request. The add-on and the game mod may be different versions.";
    }

    // Effects and heals only touch your own character.
    private static string Own(EntityPlayerLocal player, List<string> args)
    {
        if (args[0].ToLowerInvariant() == "effect" && args.Count >= 3)
            return Effect(player, args[1], args[2], Name(args, 3));
        if (args[0].ToLowerInvariant() == "heal" && args.Count >= 2 && Regex.IsMatch(args[1], @"\A(?:25|50|100|full|cure)\z"))
            return Tell(Name(args, 2), PlusHeal.Apply(player, args[1]));
        return "NO Unknown request.";
    }

    // For FriendLink only, in a friend's world, after their game has allowed it. The console command itself refuses there.
    public static string OnYourself(string[] words)
    {
        var world = GameManager.Instance.World;
        var player = world == null ? null : world.GetPrimaryPlayer();
        if (player == null || player.IsDead())
            return "WAIT Waiting for you to respawn.";
        return Own(player, new List<string>(words).GetRange(1, words.Length - 1));
    }

    private static string Name(List<string> args, int index)
    {
        if (args.Count <= index || args[index] == "-" || args[index].Length > 400)
            return "";
        try
        {
            string code = args[index].Replace('-', '+').Replace('_', '/');
            code = code.PadRight((code.Length + 3) / 4 * 4, '=');
            string name = Regex.Replace(Encoding.UTF8.GetString(Convert.FromBase64String(code)), @"[\p{C}\s]+", " ").Trim();
            return name.Length > 48 ? name.Substring(0, 48) : name;
        }
        catch (FormatException) { return ""; }
    }

    private static string Tell(string viewer, string text)
    {
        if (PlusOptions.On("notices"))
            PlusScreen.Show((viewer.Length > 0 ? viewer + " \u2022 " : "") + text, 5f);
        return "OK " + text;
    }

    // ---------- spawns ----------
    private static string Spawn(World world, EntityPlayerLocal player, string className, string viewer)
    {
        int id = -1;
        foreach (KeyValuePair<int, EntityClass> row in EntityClass.list.Dict)
            if (row.Value.userSpawnType != EntityClass.UserSpawnType.None && row.Value.entityClassName == className)
                id = row.Key;
        if (id == -1)
            return "Entity '" + className + "' not found";
        Vector3 spot;
        if (!FindSpot(world, player, out spot))
            return "No spawn point found near player!";
        var entity = EntityFactory.CreateEntity(id, spot);
        world.SpawnEntityInWorld(entity);
        var creature = entity as EntityAlive;
        if (creature != null && viewer.Length > 0)
        {
            PlusKillCredit.Register(creature, viewer);
            if (PlusOptions.On("names"))
                PlusNameLabel.Attach(creature, viewer);
        }
        return "Spawned " + className;
    }

    private static bool FindSpot(World world, EntityPlayerLocal player, out Vector3 spot)
    {
        spot = Vector3.zero;
        var here = World.worldToBlockPos(player.position);
        bool hold = PlusOptions.On("hold_in_base");
        if (world.IsWithinTraderArea(here) || (hold && InOwnClaim(world, here)))
            return false;
        int x, y, z;
        if (world.FindRandomSpawnPointNearPlayer(player, 15, out x, out y, out z, 10)) // the same call as the game's spawnentity
        {
            spot = new Vector3(x, y + 0.3f, z);
            return true;
        }
        // Nothing free close by, for example on player-built blocks: look a bit further out, on natural ground.
        for (int ring = 0; ring < 2; ring++)
            if (world.GetRandomSpawnPositionMinMaxToPosition(player.position, ring == 0 ? 12 : 24, ring == 0 ? 28 : 44, 10, false, out spot))
            {
                var block = World.worldToBlockPos(spot);
                if (!world.IsWithinTraderArea(block) && !InOwnClaim(world, block))
                    return true;
            }
        return false;
    }

    private static bool InOwnClaim(World world, Vector3i position)
    {
        var owner = GameManager.Instance.GetPersistentLocalPlayer();
        int size = GameStats.GetInt(EnumGameStats.LandClaimSize);
        var claims = owner == null || size <= 0 || !world.IsLandProtectionValidForPlayer(owner) ? null : owner.GetLandProtectionBlocks();
        if (claims != null)
            foreach (var claim in claims)
                if (PlusClaims.InsideClaim(position, claim, (size - 1) / 2))
                    return true;
        return false;
    }

    // ---------- everything else ----------
    private static string Effect(EntityPlayerLocal player, string key, string length, string viewer)
    {
        string[] buffs;
        int seconds;
        if (!Effects.TryGetValue(key, out buffs) || !int.TryParse(length, out seconds) || seconds < 1 || seconds > 300)
            return "NO Unknown effect, or a time outside 1 to 300 seconds.";
        foreach (string buff in buffs)
            if (BuffManager.GetBuff(buff) == null)
                return "NO This version of the game doesn't have that effect.";
        // The same effect again adds to the time that is left, up to 5 minutes.
        float left = 0f;
        foreach (var active in player.Buffs.ActiveBuffs)
            if (active.BuffName == buffs[buffs.Length - 1] && !active.Remove)
                left = Math.Max(0f, active.BuffClass.DurationMax - active.DurationInSeconds);
        float total = Math.Min(300f, left + seconds);
        foreach (string buff in buffs)
        {
            player.Buffs.AddBuff(buff, _buffDuration: total);
            if (!player.Buffs.HasBuff(buff))
                return "NO The game refused that effect.";
        }
        return Tell(viewer, char.ToUpperInvariant(key[0]) + key.Substring(1).Replace('_', ' ') + " for " + Mathf.RoundToInt(total) + " seconds");
    }

    private static string Event(EntityPlayerLocal player, string key, string viewer)
    {
        string[] row;
        if (!Events.TryGetValue(key, out row) || !GameEventManager.GameEventSequences.ContainsKey(row[0]))
            return "NO This version of the game doesn't have that event.";
        // false: not started by Twitch, so nothing is charged or refunded there.
        if (!GameEventManager.Current.HandleAction(row[0], player, player, false))
            return "WAIT " + row[1] + " is already running, or the game doesn't allow it right now.";
        return Tell(viewer, row[1]);
    }

    private static string ClassName(Entity entity)
    {
        return EntityClass.list.ContainsKey(entity.entityClass) ? EntityClass.list[entity.entityClass].entityClassName ?? "" : "";
    }

    public static bool IsLivingHostile(Entity entity)
    {
        var alive = entity as EntityAlive;
        return alive != null && !(alive is EntityPlayer) && !alive.IsDead() && (alive is EntityEnemy || HostileClass.IsMatch(ClassName(alive)));
    }

    private static string Clear(World world, EntityPlayerLocal player)
    {
        var keep = PlusOptions.List("keep_alive");
        var targets = new List<int>();
        foreach (var entity in world.Entities.list)
        {
            if (!IsLivingHostile(entity) || (entity.position - player.position).sqrMagnitude > 10000f)
                continue;
            if (!keep.Contains(ClassName(entity)))
                targets.Add(entity.entityId);
        }
        foreach (int id in targets)
        {
            var target = world.GetEntity(id) as EntityAlive;
            if (target != null)
                target.DamageEntity(new DamageSource(EnumDamageSource.Internal, EnumDamageTypes.Suicide), 99999, false, 1f);
        }
        return "Cleared " + targets.Count + (targets.Count == 1 ? " zombie" : " zombies");
    }
}
