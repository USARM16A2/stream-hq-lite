using System;
using System.Collections.Generic;

// Heals. "cure" also clears every injury and illness: any active buff with a damage type (the same test the game's own
// RemoveAllNegativeBuffs uses), a few of the game's own that have none, and extra_cures from options.txt.
// Food, drink and other good buffs, and viewer effects (twitch_* and shqp_*), are kept.
public static class PlusHeal
{
    private static readonly HashSet<string> Extra = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
    {
        "buffBrokenLimbStatus", "buffLacerationBleedingStatus", "buffInjuryAbrasionTreated", "buffInjuryBleedingParticle",
        "buffFatigueGetsWorse", "buffInfectionGetsWorse", "buffInjuryConcussionGetsWorse", "buffInfectionCureDisplay",
        "buffDysenteryCureDisplay",
    };

    public static string Apply(EntityPlayerLocal player, string amount)
    {
        var health = player.Stats.Health;
        if (amount != "cure")
        {
            float before = health.Value;
            float wanted = amount == "full" ? health.ModifiedMax : before + int.Parse(amount);
            if (before < health.ModifiedMax)
                health.Value = Math.Min(health.ModifiedMax, wanted);
            return "Healed " + (health.Value - before).ToString("0") + " health";
        }
        var chosen = PlusOptions.List("extra_cures");
        var names = new List<string>();
        foreach (var buff in player.Buffs.ActiveBuffs)
        {
            if (buff == null || buff.BuffClass == null)
                continue;
            string name = buff.BuffName ?? "";
            if (name.StartsWith("shqp_") || name.StartsWith("twitch_") || names.Contains(name))
                continue;
            if (buff.BuffClass.DamageType != EnumDamageTypes.None || Extra.Contains(name) || chosen.Contains(name))
                names.Add(name);
        }
        foreach (string name in names)
            player.Buffs.RemoveBuff(name);
        player.Buffs.AddBuff("shqp_buffFullHeal");
        health.Value = health.ModifiedMax;
        player.Stats.Stamina.Value = player.Stats.Stamina.ModifiedMax;
        return "Full heal";
    }
}
