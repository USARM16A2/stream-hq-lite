using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

// The streamer's own choices, in %LOCALAPPDATA%\Stream HQ Lite\7 Days Plus\options.txt.
// The file is written with its defaults the first time, is read again when it changes, and is never replaced by an update.
public static class PlusOptions
{
    public static readonly string Folder = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Stream HQ Lite", "7 Days Plus");

    private const string Defaults =
@"# 7 Days to Die Plus: your options. Save the file and the game uses it within a few seconds.

# The viewer's name above each creature they spawn, and its color.
names = on
name_color = #FFD459

# Short messages at the top of the game screen: who sent what, and whose creature got you.
notices = on
kill_notice = on

# Spawns wait while you are inside your own land claim or at a trader. Off: they also appear near your base.
hold_in_base = on

# Explosions can't damage blocks inside any land claim. This changes the game even when you aren't streaming.
claim_protection = off

# /set home, /home, /homes, /delhome, /trader and /back, typed in the game's chat in a world you host.
teleports = off

# Creatures 'Clear the zombies' leaves alive, such as a boss. Names with commas between them.
keep_alive =

# Extra effects that Full heal should clear, for modded games. Buff names with commas between them.
extra_cures =
";

    private static readonly Dictionary<string, string> values = Read(Defaults);
    private static float nextCheck = -1f;
    private static DateTime stamp;

    private static Dictionary<string, string> Read(string text)
    {
        var found = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (string raw in text.Split('\n'))
        {
            string line = raw.Trim();
            int split = line.IndexOf('=');
            if (split > 0 && line[0] != '#')
                found[line.Substring(0, split).Trim()] = line.Substring(split + 1).Trim();
        }
        return found;
    }

    private static void Refresh()
    {
        if (Time.realtimeSinceStartup < nextCheck)
            return;
        nextCheck = Time.realtimeSinceStartup + 3f;
        try
        {
            string path = Path.Combine(Folder, "options.txt");
            if (!File.Exists(path))
            {
                Directory.CreateDirectory(Folder);
                File.WriteAllText(path, Defaults.Replace("\r\n", "\n").Replace("\n", "\r\n"));
            }
            DateTime now = File.GetLastWriteTimeUtc(path);
            if (now == stamp)
                return;
            var chosen = Read(File.ReadAllText(path));
            stamp = now;
            foreach (var row in Read(Defaults)) // a line that was deleted goes back to its default
                values[row.Key] = row.Value;
            foreach (var row in chosen)
                values[row.Key] = row.Value;
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }

    public static string Text(string key)
    {
        Refresh();
        string value;
        return values.TryGetValue(key, out value) ? value : "";
    }

    public static bool On(string key)
    {
        return string.Equals(Text(key), "on", StringComparison.OrdinalIgnoreCase);
    }

    public static HashSet<string> List(string key)
    {
        var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (string part in Text(key).Split(','))
            if (part.Trim().Length > 0)
                names.Add(part.Trim());
        return names;
    }
}
