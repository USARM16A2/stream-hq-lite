using System;
using System.Collections.Generic;
using HarmonyLib;
using UnityEngine;

// Kill credit. Each creature that carries a viewer's name is remembered. When you die within
// CreditWindowSeconds of being hurt by one (bleeding out included), the viewer's name goes on screen
// and in the game's log as "[Stream HQ Plus] KILL CREDIT: <viewer>", for other tools to read.
public static class PlusKillCredit
{
    private const string HarmonyId = "streamhqlite.sevendaysplus.killcredit";
    public const float CreditWindowSeconds = 120f;
    private static readonly Dictionary<int, string> Senders = new Dictionary<int, string>();
    private static string lastViewer;
    private static float lastViewerHit = -1000f;

    public static void Install()
    {
        try
        {
            var harmony = new Harmony(HarmonyId);
            var damage = AccessTools.Method(typeof(EntityPlayerLocal), "DamageEntity",
                new[] { typeof(DamageSource), typeof(int), typeof(bool), typeof(float) });
            var message = AccessTools.Method(typeof(GameManager), "GameMessage",
                new[] { typeof(EnumGameMessages), typeof(EntityAlive), typeof(EntityAlive) });
            if (damage == null || message == null)
                throw new InvalidOperationException("Player damage or game message method not found");
            harmony.Patch(damage, postfix: new HarmonyMethod(AccessTools.Method(typeof(PlusKillCredit), "AfterPlayerDamaged")));
            harmony.Patch(message, postfix: new HarmonyMethod(AccessTools.Method(typeof(PlusKillCredit), "AfterGameMessage")));
            Debug.Log("[Stream HQ Plus] Kill credit loaded.");
        }
        catch (Exception error)
        {
            Debug.LogError("[Stream HQ Plus] Kill credit unavailable: " + error.Message);
        }
    }

    public static void Register(EntityAlive creature, string sender)
    {
        if (creature == null || string.IsNullOrEmpty(sender))
            return;
        if (Senders.Count > 500)
            Senders.Clear(); // creatures from long ago; keeps the table small
        Senders[creature.entityId] = sender;
    }

    public static string SenderOf(int entityId)
    {
        string name;
        return Senders.TryGetValue(entityId, out name) ? name : null;
    }

    public static void AfterPlayerDamaged(DamageSource _damageSource, int __result)
    {
        try
        {
            if (__result <= 0 || _damageSource == null)
                return;
            string name = SenderOf(_damageSource.getEntityId());
            if (name == null)
                return;
            lastViewer = name;
            lastViewerHit = Time.realtimeSinceStartup;
        }
        catch (Exception error)
        {
            Debug.LogError("[Stream HQ Plus] Kill credit hit check failed: " + error.Message);
        }
    }

    public static void AfterGameMessage(EnumGameMessages _type, EntityAlive _mainEntity, EntityAlive _otherEntity)
    {
        try
        {
            if (_type != EnumGameMessages.EntityWasKilled || !(_mainEntity is EntityPlayerLocal))
                return;
            string name = _otherEntity != null ? SenderOf(_otherEntity.entityId) : null;
            if (name == null && lastViewer != null && Time.realtimeSinceStartup - lastViewerHit <= CreditWindowSeconds)
                name = lastViewer;
            lastViewer = null;
            if (name == null)
                return;
            Debug.Log("[Stream HQ Plus] KILL CREDIT: " + name);
            if (PlusOptions.On("kill_notice"))
                PlusScreen.Show(name + " got you!", 8f);
        }
        catch (Exception error)
        {
            Debug.LogError("[Stream HQ Plus] Kill credit death check failed: " + error.Message);
        }
    }
}
