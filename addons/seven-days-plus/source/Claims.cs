using System;
using System.Collections.Generic;
using System.Reflection.Emit;
using HarmonyLib;
using UnityEngine;

// Optional (claim_protection in options.txt, off by default): explosions do no damage to blocks inside a land claim.
// Only replaces the hardness calculation used by Explosion.AttackBlocks.
// Entity damage and ordinary block damage continue through their existing paths.
public static class PlusClaims
{
    private const string HarmonyId = "streamhqlite.sevendaysplus.claims";

    public static void Install()
    {
        try
        {
            var attack = AccessTools.Method(typeof(Explosion), "AttackBlocks", new[] { typeof(int), typeof(ItemValue) });
            var transpiler = AccessTools.Method(typeof(PlusClaims), "ProtectClaimedBlocks");
            if (attack == null || transpiler == null)
                throw new InvalidOperationException("Explosion method not found");
            new Harmony(HarmonyId).Patch(attack, transpiler: new HarmonyMethod(transpiler));
            Debug.Log("[Stream HQ Plus] Claim explosion protection loaded.");
        }
        catch (Exception error)
        {
            Debug.LogError("[Stream HQ Plus] Claim explosion protection unavailable: " + error.Message);
        }
    }

    public static IEnumerable<CodeInstruction> ProtectClaimedBlocks(IEnumerable<CodeInstruction> instructions)
    {
        var original = AccessTools.Method(typeof(WorldBase), "GetLandProtectionHardnessModifier",
            new[] { typeof(Vector3i), typeof(EntityAlive), typeof(PersistentPlayerData) });
        var replacement = AccessTools.Method(typeof(PlusClaims), "ExplosionHardness");
        var code = new List<CodeInstruction>(instructions);
        int matches = 0;
        foreach (var instruction in code)
        {
            if (instruction.Calls(original))
            {
                instruction.opcode = OpCodes.Call;
                instruction.operand = replacement;
                matches++;
            }
        }
        if (matches != 1)
            throw new InvalidOperationException("Unexpected explosion block-damage implementation");
        return code;
    }

    public static float ExplosionHardness(WorldBase worldBase, Vector3i position, EntityAlive attacker, PersistentPlayerData attackerData)
    {
        if (!PlusOptions.On("claim_protection"))
            return worldBase.GetLandProtectionHardnessModifier(position, attacker, attackerData);
        return InsideAnyClaim(worldBase as World, position) ? float.PositiveInfinity
            : worldBase.GetLandProtectionHardnessModifier(position, attacker, attackerData);
    }

    // A working land claim of anyone in this world.
    public static bool InsideAnyClaim(World world, Vector3i position)
    {
        var manager = GameManager.Instance;
        int claimSize = GameStats.GetInt(EnumGameStats.LandClaimSize);
        if (world == null || manager == null || claimSize <= 0)
            return false;
        int radius = (claimSize - 1) / 2;
        var players = manager.GetPersistentPlayerList();
        if (players != null)
            foreach (var player in players.Players.Values)
                if (ClaimContains(world, player, position, radius))
                    return true;
        return ClaimContains(world, manager.GetPersistentLocalPlayer(), position, radius);
    }

    private static bool ClaimContains(World world, PersistentPlayerData player, Vector3i position, int radius)
    {
        if (player == null || !world.IsLandProtectionValidForPlayer(player))
            return false;
        var claims = player.GetLandProtectionBlocks();
        if (claims == null)
            return false;
        foreach (var claim in claims)
            if (InsideClaim(position, claim, radius))
                return true;
        return false;
    }

    public static bool InsideClaim(Vector3i position, Vector3i claim, int radius)
    {
        return Math.Abs((long)position.x - claim.x) <= radius && Math.Abs((long)position.z - claim.z) <= radius;
    }
}
