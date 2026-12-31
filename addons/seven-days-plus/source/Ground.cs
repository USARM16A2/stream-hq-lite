using System;
using System.Collections.Generic;
using UnityEngine;

// Repair ground: fills explosion holes around the player, so roads and open ground are flat again.
// It only covers a small area, so a basement or anything dug on purpose is not filled by accident.
//
// How it works: the game can rebuild any chunk's original ground from the world's seed and height map.
// This builds that original ground in a scratch chunk that never enters the world, then, around the
// player only, puts original dirt, stone or road back into empty cells. Safety rules, per column:
//   - skipped inside any land claim, the trader area, or a building lot (POI prefab);
//   - skipped if any non-ground block (anything built or placed, trees, loot, frames, ladders,
//     torches...) or water is between 6 below and 6 above the original ground there;
//   - only cells open from above are filled (nothing over them), so tunnels and covered basements stay;
//   - a hole deeper than 6 blocks is left alone (craters are shallower; a shaft is likely on purpose);
//   - a cell where the player or any creature stands is never filled;
//   - it never replaces a block that is there now, and never builds above the original ground.
// The last repair can be undone with "hqplus ground_undo" (cells still holding what was placed go back to air).
public static class PlusGround
{
    public const int DefaultRadius = 10;
    public const int MaxRadius = 12;
    private const int DepthLimit = 6;
    private const int Headroom = 6;
    private static System.Reflection.FieldInfo poiField;
    private static readonly List<KeyValuePair<Vector3i, int>> lastRepair = new List<KeyValuePair<Vector3i, int>>();

    public static string Repair(World world, EntityPlayerLocal player, int radius)
    {
        var provider = world.ChunkCache == null ? null : world.ChunkCache.ChunkProvider as ChunkProviderGenerateWorld;
        if (provider == null || provider.GetTerrainGenerator() == null)
            return "Ground repair unavailable: this world can't rebuild its original ground.";
        if (radius < 1 || radius > MaxRadius)
            radius = DefaultRadius;
        var generator = provider.GetTerrainGenerator();
        var prefabs = provider.GetDynamicPrefabDecorator();
        WorldDecoratorPOIFromImage roads = null;
        foreach (var decorator in provider.m_Decorators)
            if (decorator is WorldDecoratorPOIFromImage)
                roads = (WorldDecoratorPOIFromImage)decorator;

        Vector3i center = World.worldToBlockPos(player.position);
        var occupied = OccupiedCells(world, player.position, radius + 3);
        var originals = new Dictionary<long, Chunk>();
        var changes = new List<BlockChangeInfo>();
        var placed = new List<KeyValuePair<Vector3i, int>>();
        int columns = 0, protectedColumns = 0, builtColumns = 0, deepColumns = 0;

        for (int dx = -radius; dx <= radius; dx++)
            for (int dz = -radius; dz <= radius; dz++)
            {
                if (dx * dx + dz * dz > radius * radius)
                    continue;
                int x = center.x + dx, z = center.z + dz;
                if (world.GetChunkFromWorldPos(x, 0, z) == null)
                    continue;
                var ground = new Vector3i(x, center.y, z);
                if (Protected(world, ground) || (prefabs != null && prefabs.GetPrefabAtPosition(new Vector3(x + 0.5f, center.y, z + 0.5f)) != null))
                {
                    protectedColumns++;
                    continue;
                }
                Chunk original = Original(world, generator, originals, x, z);
                int lx = x & 15, lz = z & 15;
                int top = original.GetTerrainHeight(lx, lz);
                BlockValue roadTop = BlockValue.Air;
                int roadY = -1;
                RoadAt(world, roads, original, x, z, lx, lz, top, ref roadTop, ref roadY);

                int low = Math.Max(1, top - DepthLimit), high = Math.Min(253, top + Headroom);
                int highestSolid = -1;
                bool blocked = false;
                for (int y = low; y <= high; y++)
                {
                    BlockValue now = world.GetBlock(x, y, z);
                    if (world.GetWater(x, y, z).HasMass() || (!now.isair && !IsGround(now)))
                    {
                        blocked = true;
                        break;
                    }
                    if (!now.isair)
                        highestSolid = y;
                }
                if (blocked)
                {
                    builtColumns++;
                    continue;
                }
                if (highestSolid >= top)
                    continue; // no hole here
                if (highestSolid < 0)
                {
                    deepColumns++;
                    continue; // deeper than the limit: leave it
                }
                bool filled = false;
                for (int y = highestSolid + 1; y <= top; y++)
                {
                    if (occupied.Contains(new Vector3i(x, y, z)))
                        break; // never bury the player or a creature, and keep everything above them open
                    BlockValue want = y == roadY ? roadTop : original.GetBlock(lx, y, lz);
                    if (want.isair || !IsGround(want))
                        break;
                    sbyte density = original.GetDensity(lx, y, lz);
                    if (density >= 0)
                        density = -1; // a filled cell must be solid ground
                    var position = new Vector3i(x, y, z);
                    changes.Add(new BlockChangeInfo(position, want, density));
                    placed.Add(new KeyValuePair<Vector3i, int>(position, want.type));
                    filled = true;
                }
                if (filled)
                    columns++;
            }

        if (changes.Count == 0)
            return "Ground repair: no open holes to fill within " + radius + " m." + Skipped(protectedColumns, builtColumns, deepColumns);
        world.SetBlocksRPC(changes);
        lastRepair.Clear();
        lastRepair.AddRange(placed);
        return "Ground repair: filled " + changes.Count + " blocks in " + columns + " spots within " + radius + " m."
            + Skipped(protectedColumns, builtColumns, deepColumns);
    }

    public static string Undo(World world)
    {
        if (lastRepair.Count == 0)
            return "Ground repair: nothing to undo.";
        var changes = new List<BlockChangeInfo>();
        foreach (var cell in lastRepair)
            if (world.GetChunkFromWorldPos(cell.Key) != null && world.GetBlock(cell.Key).type == cell.Value)
                changes.Add(new BlockChangeInfo(cell.Key, BlockValue.Air, MarchingCubes.DensityAir));
        int total = lastRepair.Count;
        lastRepair.Clear();
        if (changes.Count > 0)
            world.SetBlocksRPC(changes);
        return "Ground repair undone: removed " + changes.Count + " of " + total + " blocks it placed.";
    }

    private static string Skipped(int protectedColumns, int builtColumns, int deepColumns)
    {
        var parts = new List<string>();
        if (protectedColumns > 0) parts.Add(protectedColumns + " in a claim, trader area or building lot");
        if (builtColumns > 0) parts.Add(builtColumns + " next to built blocks or water");
        if (deepColumns > 0) parts.Add(deepColumns + " deeper than " + DepthLimit + " blocks");
        return parts.Count == 0 ? "" : " Left alone: " + string.Join(", ", parts.ToArray()) + ".";
    }

    public static bool IsGround(BlockValue value)
    {
        Block block = value.Block;
        return block != null && block.shape != null && block.shape.IsTerrain() && !value.ischild;
    }

    private static Chunk Original(World world, ITerrainGenerator generator, Dictionary<long, Chunk> cache, int x, int z)
    {
        int cx = World.toChunkXZ(x), cz = World.toChunkXZ(z);
        long key = WorldChunkCache.MakeChunkKey(cx, cz);
        Chunk chunk;
        if (cache.TryGetValue(key, out chunk))
            return chunk;
        chunk = new Chunk(cx, cz); // scratch copy: never added to the world
        GameRandom random = Utils.RandomFromSeedOnPos(cx, cz, world.Seed);
        try
        {
            generator.GenerateTerrain(world, chunk, random);
        }
        finally
        {
            GameRandomManager.Instance.FreeGameRandom(random);
        }
        cache[key] = chunk;
        return chunk;
    }

    // Roads and other painted ground come from the world's map, laid on the original ground the same way the game does.
    private static void RoadAt(World world, WorldDecoratorPOIFromImage roads, Chunk original, int x, int z, int lx, int lz, int top,
        ref BlockValue roadTop, ref int roadY)
    {
        if (roads == null || world.Biomes == null)
            return;
        // The road map's type (WorldGridCompressedData<byte>) can't be named by the C# 5 compiler that build.cmd uses,
        // so it is read through reflection. Contains(x, z) and GetData(x, z) are public.
        if (poiField == null)
            poiField = typeof(WorldDecoratorPOIFromImage).GetField("m_Poi");
        object grid = poiField == null ? null : poiField.GetValue(roads);
        if (grid == null)
            return;
        var args = new object[] { x, z };
        var contains = grid.GetType().GetMethod("Contains", new[] { typeof(int), typeof(int) });
        var getData = grid.GetType().GetMethod("GetData", new[] { typeof(int), typeof(int) });
        if (contains == null || getData == null || !(bool)contains.Invoke(grid, args))
            return;
        byte data = (byte)getData.Invoke(grid, args);
        if (data == 0 || data == byte.MaxValue)
            return;
        PoiMapElement element = world.Biomes.getPoiForColor(data);
        if (element == null || element.m_BlockValue.isair || element.m_BlockValue.isWater)
            return;
        int y = element.m_YPos < 0 ? top : element.m_YPos;
        if (y < 1 || y > 253)
            return;
        BlockValue there = original.GetBlock(lx, y, lz);
        BlockValue value = element.m_BlockValue;
        if (!(there.isair || (IsGround(there) && IsGround(value))))
            return;
        if (IsGround(there) && !element.m_BlockBelow.isair)
            value = element.m_BlockBelow;
        roadTop = value;
        roadY = y;
    }

    private static HashSet<Vector3i> OccupiedCells(World world, Vector3 around, float reach)
    {
        var cells = new HashSet<Vector3i>();
        foreach (var entity in world.Entities.list)
        {
            var alive = entity as EntityAlive;
            if (alive == null || alive.IsDead() || (alive.position - around).sqrMagnitude > reach * reach)
                continue;
            Vector3i feet = World.worldToBlockPos(alive.position);
            for (int ox = -1; ox <= 1; ox++)
                for (int oz = -1; oz <= 1; oz++)
                    for (int oy = -1; oy <= 2; oy++)
                        cells.Add(new Vector3i(feet.x + ox, feet.y + oy, feet.z + oz));
        }
        return cells;
    }

    private static bool Protected(World world, Vector3i position)
    {
        if (world.IsWithinTraderArea(position))
            return true;
        var manager = GameManager.Instance;
        int claimSize = GameStats.GetInt(EnumGameStats.LandClaimSize);
        if (manager == null || claimSize <= 0)
            return false;
        int radius = (claimSize - 1) / 2 + 1; // one extra block around each claim
        var everyone = new List<PersistentPlayerData>();
        var list = manager.GetPersistentPlayerList();
        if (list != null)
            everyone.AddRange(list.Players.Values);
        if (manager.GetPersistentLocalPlayer() != null)
            everyone.Add(manager.GetPersistentLocalPlayer());
        foreach (var owner in everyone)
        {
            if (owner == null)
                continue;
            var claims = owner.GetLandProtectionBlocks();
            if (claims == null)
                continue;
            foreach (var claim in claims)
                if (PlusClaims.InsideClaim(position, claim, radius))
                    return true;
        }
        return false;
    }
}
