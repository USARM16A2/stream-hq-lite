using System;
using HarmonyLib;
using UnityEngine;

// God mode. A buff alone only lowers damage, so stuns, knockdowns and broken limbs still come through.
// While the player has shqp_buffGod, this refuses every hit before the game works out any damage, the same way
// the game's own debug god mode does. Other creatures are not affected.
public static class PlusGodMode
{
    private const string HarmonyId = "streamhqlite.sevendaysplus.godmode";
    public const string BuffName = "shqp_buffGod";

    public static void Install()
    {
        try
        {
            var harmony = new Harmony(HarmonyId);
            var damage = AccessTools.Method(typeof(EntityAlive), "DamageEntity",
                new[] { typeof(DamageSource), typeof(int), typeof(bool), typeof(float) });
            if (damage == null)
                throw new InvalidOperationException("EntityAlive.DamageEntity not found");
            harmony.Patch(damage, prefix: new HarmonyMethod(AccessTools.Method(typeof(PlusGodMode), "BeforeDamage")));
            Debug.Log("[Stream HQ Plus] God mode protection loaded.");
        }
        catch (Exception error)
        {
            Debug.LogError("[Stream HQ Plus] God mode protection unavailable: " + error.Message);
        }
    }

    public static bool IsProtected(EntityAlive entity)
    {
        var player = entity as EntityPlayerLocal;
        return player != null && player.Buffs != null && player.Buffs.HasBuff(BuffName);
    }

    // Returning false skips the game's damage code; -1 is what the game itself returns for ignored damage.
    public static bool BeforeDamage(EntityAlive __instance, ref int __result)
    {
        try
        {
            if (!IsProtected(__instance))
                return true;
            __result = -1;
            return false;
        }
        catch (Exception)
        {
            return true; // never break normal damage because of this patch
        }
    }
}
