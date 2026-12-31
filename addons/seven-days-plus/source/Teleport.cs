using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using UnityEngine;

// Optional (teleports in options.txt, off by default): teleports typed in the game's chat, in a world you host.
//   /set home <name>  (or /sethome <name>)  save where you stand under that name, for this save
//   /home [name]      go to that home (no name: your only home, else your bedroll)
//   /homes            list your homes        /delhome <name>   forget one
//   /trader           go to the nearest trader, or from a trader to the next one (host only)
//   /back             return to where the last teleport started
// Friends who join can use all but /trader, each with their own homes. They need nothing installed.
// In a vehicle, the driver's teleport takes the vehicle and its riders along; a passenger has to get out first.
// Homes are kept in homes.txt next to options.txt.
public static class PlusTeleport
{
    private static readonly Dictionary<string, Vector3> backSpots = new Dictionary<string, Vector3>();
    private static Vector3 backSpot;  // where the latest teleport started, for its reply
    // A trader is far away, so its chunks aren't loaded yet: first land at its middle, then, once
    // the ground is there, step to open ground just outside the trader's building.
    private static bool pending;
    private static Vector3 pendingCenter;
    private static int pendingRadius;
    private static float pendingAfter;
    private static float pendingUntil;

    // The host's homes: world|save|name. A friend's carry their platform id: world|save|@id|name.
    private static string SaveKey(string owner)
    {
        return GamePrefs.GetString(EnumGamePrefs.GameWorld) + "|" + GamePrefs.GetString(EnumGamePrefs.GameName) + "|"
            + (owner.Length > 0 ? "@" + owner + "|" : "");
    }

    private static string OwnerOf(ClientInfo client)
    {
        if (client == null)
            return "";
        string id = client.InternalId != null ? client.InternalId.CombinedString : "entity" + client.entityId;
        return (id ?? "").Replace("|", "_").Replace("\t", "_").Trim();
    }

    private static string CleanName(string name)
    {
        string clean = string.Join(" ", (name ?? "").Split(new[] { ' ', '\t', '|' }, StringSplitOptions.RemoveEmptyEntries));
        return clean.Length > 32 ? clean.Substring(0, 32) : clean;
    }

    // This save's homes: lower-case name -> (shown name, spot).
    private static Dictionary<string, KeyValuePair<string, Vector3>> SaveHomes(Dictionary<string, Vector3> all, string owner)
    {
        var mine = new Dictionary<string, KeyValuePair<string, Vector3>>();
        string prefix = SaveKey(owner);
        foreach (var entry in all)
            if (entry.Key.StartsWith(prefix, StringComparison.Ordinal))
            {
                string name = entry.Key.Substring(prefix.Length);
                if (name.IndexOf('|') >= 0)
                    continue;  // a friend's home (names never hold '|')
                mine[name.ToLowerInvariant()] = new KeyValuePair<string, Vector3>(name, entry.Value);
            }
        return mine;
    }

    private static void WriteHomes(string folder, Dictionary<string, Vector3> homes)
    {
        var lines = new List<string>();
        foreach (var entry in homes)
            lines.Add(entry.Key + "\t" + entry.Value.x.ToString("0.00", CultureInfo.InvariantCulture) + "\t"
                + entry.Value.y.ToString("0.00", CultureInfo.InvariantCulture) + "\t" + entry.Value.z.ToString("0.00", CultureInfo.InvariantCulture));
        Directory.CreateDirectory(folder);
        string temporary = Path.Combine(folder, "homes.tmp");
        File.WriteAllLines(temporary, lines.ToArray());
        string path = Path.Combine(folder, "homes.txt");
        if (File.Exists(path))
            File.Delete(path);
        File.Move(temporary, path);
    }

    private static Dictionary<string, Vector3> ReadHomes(string folder)
    {
        var homes = new Dictionary<string, Vector3>();
        string path = Path.Combine(folder, "homes.txt");
        if (!File.Exists(path))
            return homes;
        foreach (string line in File.ReadAllLines(path))
        {
            string[] parts = line.Split('\t');
            if (parts.Length != 4)
                continue;
            float x, y, z;
            if (float.TryParse(parts[1], NumberStyles.Float, CultureInfo.InvariantCulture, out x)
                && float.TryParse(parts[2], NumberStyles.Float, CultureInfo.InvariantCulture, out y)
                && float.TryParse(parts[3], NumberStyles.Float, CultureInfo.InvariantCulture, out z))
                homes[parts[0]] = new Vector3(x, y, z);
        }
        return homes;
    }

    public static string SetHome(string folder, EntityPlayer player, string owner, string name)
    {
        name = CleanName(name);
        if (name.Length == 0)
            name = "Home";
        if (player.IsDead())
            return "Can't set a home while dead.";
        var homes = ReadHomes(folder);
        var mine = SaveHomes(homes, owner);
        KeyValuePair<string, Vector3> existing;
        if (mine.TryGetValue(name.ToLowerInvariant(), out existing))
            homes.Remove(SaveKey(owner) + existing.Key);
        else if (mine.Count >= 50)
            return "You have 50 homes in this save. Remove one with /delhome <name> first.";
        Vector3 spot = player.GetPosition();
        homes[SaveKey(owner) + name] = spot;
        WriteHomes(folder, homes);
        return "Home '" + name + "' set here (" + Mathf.RoundToInt(spot.x) + ", " + Mathf.RoundToInt(spot.z) + ").";
    }

    public static string DeleteHome(string folder, string owner, string name)
    {
        var homes = ReadHomes(folder);
        KeyValuePair<string, Vector3> existing;
        if (!SaveHomes(homes, owner).TryGetValue(CleanName(name).ToLowerInvariant(), out existing))
            return "No home called '" + CleanName(name) + "'. Type /homes to see them.";
        homes.Remove(SaveKey(owner) + existing.Key);
        WriteHomes(folder, homes);
        return "Home '" + existing.Key + "' removed.";
    }

    public static string ListHomes(string folder, EntityPlayer player, string owner)
    {
        var mine = SaveHomes(ReadHomes(folder), owner);
        if (mine.Count == 0)
            return "No homes yet. Stand somewhere and type /set home <name>.";
        var names = new List<string>();
        foreach (var entry in mine.Values)
            names.Add(entry.Key + " (" + Distance(player.GetPosition(), entry.Value) + ")");
        names.Sort(StringComparer.OrdinalIgnoreCase);
        return "Homes: " + string.Join(", ", names.ToArray()) + ". Go with /home <name>.";
    }

    private static string Go(EntityPlayer player, ClientInfo client, string owner, Vector3 target)
    {
        if (player.IsDead())
            return "Can't teleport while dead.";
        var vehicle = player.AttachedToEntity;
        if (vehicle != null && vehicle.AttachedMainEntity != player)
            return "Only the driver can teleport a vehicle; get out first, or let the driver do it.";
        backSpot = player.GetPosition();
        backSpots[owner] = backSpot;
        if (client == null)
        {
            pending = false;
            ((EntityPlayerLocal)player).TeleportToPosition(target);  // moves the vehicle too when driving
        }
        else
        {
            // The same thing the game's own teleport command does for a joined player.
            LockManager.Instance.ForceUnlockByPlayer(player.entityId);
            client.SendPackage(NetPackageManager.GetPackage<NetPackageTeleportPlayer>().Setup(target));
        }
        return "";
    }

    private static string Riders(EntityPlayer player)
    {
        var vehicle = player.AttachedToEntity;
        if (vehicle == null)
            return "";
        int others = 0;
        for (int slot = 1; slot < 8; slot++)
            if (vehicle.GetAttached(slot) != null)
                others++;
        return others > 0 ? " Vehicle and " + others + " rider" + (others == 1 ? "" : "s") + " coming along." : " Vehicle coming along.";
    }

    public static string Home(string folder, EntityPlayer player, ClientInfo client, string owner, string name)
    {
        var mine = SaveHomes(ReadHomes(folder), owner);
        name = CleanName(name);
        Vector3 home;
        string label;
        KeyValuePair<string, Vector3> found = default(KeyValuePair<string, Vector3>);
        if (name.Length > 0)
        {
            if (!mine.TryGetValue(name.ToLowerInvariant(), out found))
                return "No home called '" + name + "'. Type /homes to see them.";
            home = found.Value;
            label = "home '" + found.Key + "'";
        }
        else if (mine.Count == 1)
        {
            foreach (var only in mine.Values) { found = only; }
            home = found.Value;
            label = "home '" + found.Key + "'";
        }
        else if (mine.Count > 1)
            return "Which home? Type /home <name>. " + ListHomes(folder, player, owner);
        else
        {
            var players = GameManager.Instance.persistentPlayers;
            var data = client == null ? GameManager.Instance.GetPersistentLocalPlayer()
                : players == null ? null : players.GetPlayerDataFromEntityID(player.entityId);
            if (data == null || !data.HasBedrollPos)
                return "No homes yet. Stand somewhere and type /set home <name>.";
            home = data.BedrollPos.ToVector3() + new Vector3(0.5f, 1f, 0.5f);
            label = "your bedroll (no homes set yet)";
        }
        string riders = Riders(player);
        string refused = Go(player, client, owner, home);
        return refused.Length > 0 ? refused : "Going to " + label + ", " + Distance(backSpot, home) + "." + riders;
    }

    // Chat commands. Returns true when the message was one of ours (so the game doesn't send it on).
    public static ModEvents.EModEventResult OnChat(ref ModEvents.SChatMessageData data)
    {
        if (!PlusOptions.On("teleports"))
            return ModEvents.EModEventResult.Continue;
        string text = (data.Message ?? "").Trim();
        if (text.Length < 2 || text[0] != '/')
            return ModEvents.EModEventResult.Continue;
        string[] words = text.Substring(1).Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
        if (words.Length == 0)
            return ModEvents.EModEventResult.Continue;
        string command = words[0].ToLowerInvariant();
        int rest = 1;
        if (command == "set" && words.Length > 1 && words[1].ToLowerInvariant() == "home")
        {
            command = "sethome";
            rest = 2;
        }
        if (command != "sethome" && command != "home" && command != "homes" && command != "delhome" && command != "trader" && command != "back")
            return ModEvents.EModEventResult.Continue;
        var manager = GameManager.Instance;
        var world = manager == null ? null : manager.World;
        var local = world == null ? null : world.GetPrimaryPlayer();
        // Only in a world this game hosts with its owner playing in it (never a dedicated server or someone else's server).
        if (local == null || GameManager.IsDedicatedServer || !SingletonMonoBehaviour<ConnectionManager>.Instance.IsServer)
            return ModEvents.EModEventResult.Continue;
        ClientInfo client = data.ClientInfo;
        EntityPlayer player;
        if (client == null)
        {
            if (data.SenderEntityId != local.entityId)
                return ModEvents.EModEventResult.Continue;
            player = local;
        }
        else
        {
            player = world.GetEntity(data.SenderEntityId) as EntityPlayer;
            if (player == null || client.entityId != data.SenderEntityId)
                return ModEvents.EModEventResult.Continue;
        }
        string owner = OwnerOf(client);
        string name = string.Join(" ", words, rest, words.Length - rest);
        string reply;
        try
        {
            reply = command == "sethome" ? SetHome(PlusOptions.Folder, player, owner, name)
                : command == "home" ? Home(PlusOptions.Folder, player, client, owner, name)
                : command == "homes" ? ListHomes(PlusOptions.Folder, player, owner)
                : command == "delhome" ? DeleteHome(PlusOptions.Folder, owner, name)
                : command == "trader" ? (client == null ? Trader(world, local) : "/trader is for the host only. Your commands: /sethome, /home, /homes, /delhome, /back.")
                : Back(player, client, owner);
        }
        catch (Exception error)
        {
            reply = "Teleport failed: " + error.Message;
        }
        Debug.Log("[Stream HQ] Teleport" + (client == null ? "" : " (" + client.playerName + ")") + ": " + reply);
        if (client == null)
        {
            try { XUiC_ChatOutput.AddMessage(local.PlayerUI.xui, EnumGameMessages.PlainTextLocal, "[Stream HQ] " + reply); }
            catch (Exception) { GameManager.ShowTooltip(local, reply); }
        }
        else
        {
            try
            {
                manager.ChatMessageServer(null, EChatType.Whisper, -1, "[Stream HQ] " + reply, new List<int> { player.entityId }, EMessageSender.Server);
            }
            catch (Exception error) { Debug.Log("[Stream HQ] Teleport reply failed: " + error.Message); }
        }
        return ModEvents.EModEventResult.StopHandlersAndVanilla;
    }

    public static string Trader(World world, EntityPlayerLocal player)
    {
        List<TraderArea> areas = world.TraderAreas;
        if (areas == null || areas.Count == 0)
            return "This world has no traders.";
        var traders = new List<TraderArea>(areas);
        traders.Sort(delegate (TraderArea a, TraderArea b)
        {
            int byX = a.Position.x.CompareTo(b.Position.x);
            return byX != 0 ? byX : a.Position.z.CompareTo(b.Position.z);
        });
        Vector3 here = player.GetPosition();
        int at = -1, nearest = 0;
        float best = float.MaxValue;
        for (int i = 0; i < traders.Count; i++)
        {
            float distance = Flat(here, Center(traders[i]));
            if (distance < best)
            {
                best = distance;
                nearest = i;
            }
            if (traders[i].IsWithinProtectArea(here) || distance <= Mathf.Max(traders[i].PrefabSize.x, traders[i].PrefabSize.z) / 2f + 25f)
                at = i;
        }
        int next = at >= 0 ? (at + 1) % traders.Count : nearest;
        if (at >= 0 && traders.Count == 1)
            return "You're already at the only trader in this world.";
        TraderArea trader = traders[next];
        Vector3 center = Center(trader);
        string riders = Riders(player);
        string refused = Go(player, null, "", new Vector3(center.x, -1f, center.z));
        if (refused.Length > 0)
            return refused;
        pending = true;
        pendingCenter = center;
        pendingRadius = Mathf.Max(trader.PrefabSize.x, trader.PrefabSize.z) / 2 + 3;
        pendingAfter = Time.realtimeSinceStartup + 3f;
        pendingUntil = Time.realtimeSinceStartup + 20f;
        return "Trader " + (next + 1) + " of " + traders.Count + ", " + Distance(here, center) + "." + riders;
    }

    public static string Back(EntityPlayer player, ClientInfo client, string owner)
    {
        Vector3 target;
        if (!backSpots.TryGetValue(owner, out target))
            return "Nothing to go back to yet.";
        string riders = Riders(player);
        string refused = Go(player, client, owner, target);
        return refused.Length > 0 ? refused : "Back to where you were, " + Distance(backSpot, target) + "." + riders;
    }

    // Called every frame by the bridge: finishes a trader teleport once the trader's chunks have loaded.
    public static void Tick(World world, EntityPlayerLocal player)
    {
        if (!pending || player == null || world == null)
            return;
        float now = Time.realtimeSinceStartup;
        if (now > pendingUntil || player.IsDead())
        {
            pending = false;
            return;
        }
        if (now < pendingAfter || !player.Spawned)
            return;
        Vector3 spot;
        if (world.GetRandomSpawnPositionMinMaxToPosition(pendingCenter, pendingRadius, pendingRadius + 4, 1, false, out spot,
                player.entityId, true, 20, true, EnumLandClaimOwner.Ally, true))
        {
            pending = false;
            player.TeleportToPosition(spot + new Vector3(0f, 0.5f, 0f));
        }
        else
            pendingAfter = now + 1f;
    }

    private static Vector3 Center(TraderArea trader)
    {
        return new Vector3(trader.Position.x + trader.PrefabSize.x / 2f, trader.Position.y, trader.Position.z + trader.PrefabSize.z / 2f);
    }

    private static float Flat(Vector3 a, Vector3 b)
    {
        return new Vector2(a.x - b.x, a.z - b.z).magnitude;
    }

    private static string Distance(Vector3 from, Vector3 to)
    {
        float meters = Flat(from, to);
        string size = meters >= 1000f ? (meters / 1000f).ToString("0.0", CultureInfo.InvariantCulture) + " km" : Mathf.RoundToInt(meters) + " m";
        string[] names = { "north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west" };
        float angle = Mathf.Atan2(to.x - from.x, to.z - from.z) * Mathf.Rad2Deg;
        int index = Mathf.RoundToInt(((angle + 360f) % 360f) / 45f) % 8;
        return size + " " + names[index];
    }
}
