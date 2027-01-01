using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using UnityEngine;

// Lets a friend who joined your world bring rewards from their own viewers. FriendLink.cs is the other half, on their PC.
//
// The friend's Stream HQ Lite decides what each gift does. Their game asks this one over the game's own connection, with
// the console command
//     hqguest <number> hello | spawn <class> [name] | item <item> <count> | xp <amount> | airdrop | horde | kill <id> | clear | effect <text>
// and gets one line back:  [HQGUEST] <number> OK|HOLD|NO <text>.   HOLD = nothing happened, ask again later.
// The game itself says who is asking (ClientInfo), so one player can't pose as another. Everything is off until you allow
// that player in Stream HQ Lite, and all limits are checked here, whatever the friend's own settings say.
// Files next to options.txt: friends.txt (Stream HQ Lite writes it) and friends-status.txt (this mod writes it).
public sealed class ConsoleCmdStreamHqGuest : ConsoleCmdAbstract
{
    public override int DefaultPermissionLevel { get { return 1000; } } // anyone may ask; PlusFriends decides
    public override string[] getCommands() { return new[] { "hqguest" }; }
    public override string getDescription() { return "Stream HQ Lite: rewards from a joined friend's viewers"; }

    public override void Execute(List<string> _params, CommandSenderInfo _senderInfo)
    {
        ClientInfo client = _senderInfo.RemoteClientInfo;
        int number;
        if (client == null || _params.Count < 2 || !int.TryParse(_params[0], out number))
            return;
        string answer;
        try { answer = PlusFriends.Handle(client, _params); }
        catch (Exception error)
        {
            Debug.LogException(error);
            answer = "NO The host's game had a problem with that reward.";
        }
        // A fresh list: the console reuses its own output list for the next command.
        client.SendPackage(NetPackageManager.GetPackage<NetPackageConsoleCmdClient>().Setup(
            new List<string> { "[HQGUEST] " + number + " " + answer }, false));
    }
}

public static class PlusFriends
{
    private sealed class Guest
    {
        public string Name = "";
        public int EntityId = -1;
        public string State = "";
        public int Delivered;
        public float Seen;
        public readonly HashSet<int> Creatures = new HashSet<int>();
        public readonly Queue<float> Recent = new Queue<float>(); // when their last spawns came, for the per-minute limit
    }

    private sealed class Rules
    {
        public bool On;
        public bool Paused;
        public int WorldMax = 40;
        public int MaxAlive = 25;
        public int PerMinute = 30;
        public readonly HashSet<string> Players = new HashSet<string>(StringComparer.Ordinal);
        public readonly HashSet<string> Allowed = new HashSet<string>(StringComparer.Ordinal);
        public readonly HashSet<string> Blocked = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    }

    private static readonly Dictionary<string, Guest> Guests = new Dictionary<string, Guest>();
    private static float nextStatus;
    private static bool statusWritten;

    // Read for every request, so a change in Stream HQ Lite (or its off switch) counts from the next reward.
    // No file, or one that can't be read, means off.
    private static Rules ReadRules()
    {
        var rules = new Rules();
        try
        {
            string path = Path.Combine(PlusOptions.Folder, "friends.txt");
            if (!File.Exists(path))
                return rules;
            bool on = false;
            foreach (string line in File.ReadAllLines(path))
            {
                int split = line.IndexOf('=');
                if (split < 1)
                    continue;
                string key = line.Substring(0, split).Trim();
                string value = line.Substring(split + 1).Trim();
                int number;
                if (key == "on") on = value == "1";
                else if (key == "paused") rules.Paused = value == "1";
                else if (key == "world_max" && int.TryParse(value, out number)) rules.WorldMax = Math.Max(1, Math.Min(100, number));
                else if (key == "max_alive" && int.TryParse(value, out number)) rules.MaxAlive = Math.Max(1, Math.Min(100, number));
                else if (key == "per_minute" && int.TryParse(value, out number)) rules.PerMinute = Math.Max(1, Math.Min(200, number));
                else if (key == "player" && value.Length > 0) rules.Players.Add(value);
                else if (key == "allow") rules.Allowed.Add(value);
                else if (key == "block" && value.Length > 0) rules.Blocked.Add(value);
            }
            rules.On = on;
        }
        catch (IOException) { rules.On = false; }
        catch (UnauthorizedAccessException) { rules.On = false; }
        return rules;
    }

    public static string Handle(ClientInfo client, List<string> words)
    {
        var manager = GameManager.Instance;
        var world = manager == null ? null : manager.World;
        // Only in a world you host and play in, never on a dedicated server.
        if (world == null || world.GetPrimaryPlayer() == null || !SingletonMonoBehaviour<ConnectionManager>.Instance.IsServer)
            return "HOLD The host isn't in the world yet.";
        string id = client.InternalId == null ? "" : client.InternalId.CombinedString ?? "";
        if (id.Length == 0)
            return "NO The host can't tell who you are.";
        Guest guest;
        if (!Guests.TryGetValue(id, out guest))
        {
            if (Guests.Count >= 64)
                return "HOLD Too many players are asking.";
            Guests[id] = guest = new Guest();
        }
        guest.Name = Plain(client.playerName, 40);
        guest.EntityId = client.entityId;
        guest.Seen = Time.realtimeSinceStartup;
        var rules = ReadRules();
        if (!rules.Players.Contains(id))
        {
            guest.State = "asking";
            return "HOLD Waiting for the host to allow you in their Stream HQ Lite.";
        }
        guest.State = "allowed";
        if (!rules.On)
            return "HOLD The host has friend rewards switched off right now.";
        EntityPlayer player;
        if (!world.Players.dict.TryGetValue(client.entityId, out player) || player == null)
            return "HOLD Waiting for you to spawn into the world.";
        if (player.IsDead())
            return "HOLD Waiting for you to respawn.";

        string verb = words[1];
        if (verb == "hello")
            return "OK Connected to " + Plain(world.GetPrimaryPlayer().EntityName, 40) + "'s world.";
        string permission = verb == "kill" ? "clear" : verb; // Lite clears one creature at a time
        if (!rules.Allowed.Contains(permission))
            return "NO The host doesn't allow this kind of reward from friends.";

        string answer;
        if (verb == "spawn")
            answer = words.Count >= 3 ? Spawn(world, player, guest, rules, words[2], words.Count > 3 ? DecodeName(words[3]) : "") : "NO No creature was named.";
        else if (verb == "horde" || verb == "airdrop")
            answer = WorldEvent(world, guest, rules, verb);
        else if (verb == "kill")
            answer = Kill(world, player, words.Count > 2 ? words[2] : "");
        else if (verb == "clear")
            answer = Clear(world, player);
        else if (verb == "item" || verb == "xp" || verb == "effect")
            answer = "OK"; // these touch only the friend's own character, so their game does them once this says yes
        else
            answer = "NO Unknown reward.";
        if (answer.StartsWith("OK", StringComparison.Ordinal))
        {
            if (verb != "kill")
                guest.Delivered++;
            Debug.Log("[Stream HQ Plus] Friend reward from " + guest.Name + ": " + Plain(string.Join(" ", words.GetRange(1, Math.Min(2, words.Count - 1)).ToArray()), 100));
        }
        return answer;
    }

    private static int Alive(World world, Guest guest)
    {
        guest.Creatures.RemoveWhere(delegate (int id)
        {
            Entity entity;
            return !world.Entities.dict.TryGetValue(id, out entity) || entity == null || entity.IsDead();
        });
        return guest.Creatures.Count;
    }

    // Limits shared by everything that brings creatures. "" = go ahead.
    private static string Limit(World world, Guest guest, Rules rules)
    {
        if (rules.Paused)
            return "HOLD The host has paused zombies.";
        int hostiles = 0;
        foreach (var entity in world.Entities.list)
            if (ConsoleCmdStreamHqPlus.IsLivingHostile(entity))
                hostiles++;
        if (hostiles >= rules.WorldMax)
            return "HOLD The host's world is full (" + rules.WorldMax + " zombies). Waiting until some die.";
        if (Alive(world, guest) >= rules.MaxAlive)
            return "HOLD Your limit in this world is " + rules.MaxAlive + " alive. Waiting until some die.";
        return TooFast(guest, rules);
    }

    private static string TooFast(Guest guest, Rules rules)
    {
        float now = Time.realtimeSinceStartup;
        while (guest.Recent.Count > 0 && now - guest.Recent.Peek() >= 60f)
            guest.Recent.Dequeue();
        if (guest.Recent.Count >= rules.PerMinute)
            return "HOLD Your limit in this world is " + rules.PerMinute + " a minute.";
        return "";
    }

    private static string Spawn(World world, EntityPlayer player, Guest guest, Rules rules, string className, string viewer)
    {
        if (!Regex.IsMatch(className, @"\A[A-Za-z0-9_]{1,80}\z"))
            return "NO That creature's name can't be used.";
        int classId = 0;
        bool found = false;
        foreach (var entry in EntityClass.list.Dict)
            if (entry.Value.entityClassName == className && entry.Value.userSpawnType != EntityClass.UserSpawnType.None)
            {
                classId = entry.Key;
                found = true;
                break;
            }
        if (!found)
            return "NO This world has no creature called " + className + ".";
        if (rules.Blocked.Contains(className))
            return "NO The host has blocked " + className + ".";
        Type kind = EntityClass.list[classId].classname;
        // No vehicles, drones, traders or loot: only things that fight or roam.
        if (kind == null || !(typeof(EntityEnemy).IsAssignableFrom(kind) || typeof(EntityAnimal).IsAssignableFrom(kind)
            || ConsoleCmdStreamHqPlus.HostileClass.IsMatch(className)))
            return "NO Only zombies and animals can be sent.";
        string wait = Limit(world, guest, rules);
        if (wait.Length > 0)
            return wait;
        if (InSafeArea(world, World.worldToBlockPos(player.GetPosition())))
            return "HOLD Waiting until you step outside the base or trader.";
        Vector3 spot = Vector3.zero;
        bool open = false;
        int x, y, z;
        if (world.FindRandomSpawnPointNearPlayer(player, 15, out x, out y, out z, 10))
        {
            spot = new Vector3(x, y + 0.3f, z);
            open = !InSafeArea(world, new Vector3i(x, y, z));
        }
        for (int ring = 0; ring < 2 && !open; ring++) // on built blocks: open ground a little further out
            open = world.GetRandomSpawnPositionMinMaxToPosition(player.GetPosition(), ring == 0 ? 12 : 24, ring == 0 ? 28 : 44, 10, false, out spot)
                && !InSafeArea(world, World.worldToBlockPos(spot));
        if (!open)
            return "HOLD No open ground near you right now.";
        Entity creature = EntityFactory.CreateEntity(classId, spot);
        world.SpawnEntityInWorld(creature);
        guest.Creatures.Add(creature.entityId);
        guest.Recent.Enqueue(Time.realtimeSinceStartup);
        var alive = creature as EntityAlive;
        // The name shows on the host's screen.
        if (alive != null && PlusOptions.On("names"))
            PlusNameLabel.Attach(alive, viewer.Length > 0 ? viewer + " (" + guest.Name + ")" : guest.Name + "'s viewer");
        return "OK Spawned " + className + " " + creature.entityId; // the number lets their game show the name too
    }

    private static string WorldEvent(World world, Guest guest, Rules rules, string verb)
    {
        string wait = verb == "horde" ? Limit(world, guest, rules) : TooFast(guest, rules);
        if (wait.Length > 0)
            return wait;
        guest.Recent.Enqueue(Time.realtimeSinceStartup);
        if (verb == "horde")
            world.aiDirector.GetComponent<AIDirectorWanderingHordeComponent>().StartSpawning(AIWanderingHordeSpawner.SpawnType.Horde);
        else
            world.aiDirector.GetComponent<AIDirectorAirDropComponent>().SpawnAirDrop();
        return "OK";
    }

    private static string Kill(World world, EntityPlayer player, string id)
    {
        int number;
        Entity entity;
        if (int.TryParse(id, out number) && world.Entities.dict.TryGetValue(number, out entity) && CanClear(entity, player))
            Remove(entity);
        return "OK"; // also when it's already gone, far away or a boss: nothing to retry
    }

    private static string Clear(World world, EntityPlayer player)
    {
        var targets = new List<Entity>();
        foreach (var entity in world.Entities.list)
            if (CanClear(entity, player))
                targets.Add(entity);
        foreach (var entity in targets)
            Remove(entity);
        return "OK Cleared " + targets.Count + " nearby.";
    }

    // Living hostiles near the friend, except the creatures in keep_alive (options.txt).
    private static bool CanClear(Entity entity, EntityPlayer player)
    {
        if (entity == null || !ConsoleCmdStreamHqPlus.IsLivingHostile(entity) || (entity.GetPosition() - player.GetPosition()).sqrMagnitude > 12100f)
            return false;
        int classId = entity.entityClass;
        return !EntityClass.list.ContainsKey(classId) || !PlusOptions.List("keep_alive").Contains(EntityClass.list[classId].entityClassName ?? "");
    }

    private static void Remove(Entity entity)
    {
        entity.DamageEntity(new DamageSource(EnumDamageSource.Internal, EnumDamageTypes.Suicide), 99999, false);
    }

    // The trader, or anyone's working land claim: yours and the friend's own.
    private static bool InSafeArea(World world, Vector3i position)
    {
        return world.IsWithinTraderArea(position) || PlusClaims.InsideAnyClaim(world, position);
    }

    private static string DecodeName(string text)
    {
        if (text.Length > 200)
            return "";
        try
        {
            string padded = text.Replace('-', '+').Replace('_', '/');
            padded += new string('=', (4 - padded.Length % 4) % 4);
            return Plain(Encoding.UTF8.GetString(Convert.FromBase64String(padded)).TrimEnd('\uFFFD'), 32);
        }
        catch (FormatException) { return ""; }
    }

    private static string Plain(string text, int limit)
    {
        string clean = Regex.Replace(text ?? "", @"[\p{C}\s]+", " ").Replace("[", "(").Replace("]", ")").Trim();
        return clean.Length > limit ? clean.Substring(0, limit) : clean;
    }

    // Every 2 seconds while this is on or a friend's game is asking: who, whether allowed, alive now, rewards delivered.
    // The first line says that this mod is here.
    public static void Tick(World world)
    {
        float now = Time.realtimeSinceStartup;
        if (now < nextStatus)
            return;
        nextStatus = now + 2f;
        bool hosting = world != null && world.GetPrimaryPlayer() != null && SingletonMonoBehaviour<ConnectionManager>.Instance.IsServer;
        if (Guests.Count == 0 && !statusWritten && !(hosting && ReadRules().On))
            return;
        var gone = new List<string>();
        var lines = new List<string>();
        if (hosting)
            lines.Add("mod\t" + StreamHqSevenDaysPlus.Version);
        foreach (var entry in Guests)
        {
            Guest guest = entry.Value;
            int alive = world == null ? 0 : Alive(world, guest);
            if (world == null || (now - guest.Seen > 600f && alive == 0))
                gone.Add(entry.Key);
            else if (now - guest.Seen <= 20f)
                lines.Add(entry.Key + "\t" + guest.Name + "\t" + guest.State + "\t" + alive + "\t" + guest.Delivered);
        }
        foreach (string key in gone)
            Guests.Remove(key);
        try
        {
            Directory.CreateDirectory(PlusOptions.Folder);
            File.WriteAllLines(Path.Combine(PlusOptions.Folder, "friends-status.txt"), lines.ToArray());
            statusWritten = Guests.Count > 0 || hosting;
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }
}
