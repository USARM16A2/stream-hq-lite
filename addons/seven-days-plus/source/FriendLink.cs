using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using HarmonyLib;
using UnityEngine;

// Lets Stream HQ Lite keep working after you join a friend's world.
//
// The game's own web service only runs on the PC that hosts, so a joined game has no link for Lite. While you are in
// someone else's world this answers the same address, port and key (POST http://127.0.0.1:<port>/api/command) and
// passes each reward to the host over the game's own connection, as the console command "hqguest". The host's game
// decides: nothing happens until the host allows you, and the host sets the limits. The host needs a mod that answers
// "hqguest", such as this one (FriendHost.cs); without one, rewards simply wait. When you host your own world this does nothing at all.
//
// Use: call FriendLink.Install() once from IModApi.InitMod. Protocol: see FriendHost.cs.
public static class FriendLink
{
    // Heals and timed effects from the mod this file is built into: gets the words after "hqplus" and returns its answer.
    // Called on the game's thread, only after the host said yes. Left empty, those rewards are refused.
    public static Func<string[], string> OwnEffect;

    // Shows a viewer's name above a creature on this PC's screen. The host's game shows it on the host's screen only.
    public static Action<EntityAlive, string> OwnName;

    public static void Install()
    {
        if (!string.Equals(GameUtils.GetLaunchArgument("WebDashboardEnabled"), "true", StringComparison.OrdinalIgnoreCase)
            || string.IsNullOrEmpty(GameUtils.GetLaunchArgument("webapitokensecret")))
            return; // Lite's launch options aren't in Steam, so there is no key to check
        new Harmony("streamhq.friendlink").Patch(
            AccessTools.Method(typeof(NetPackageConsoleCmdClient), "ProcessPackage"),
            prefix: new HarmonyMethod(AccessTools.Method(typeof(FriendLink), "BeforeConsoleLines")));
        var host = new GameObject("Stream HQ Friend Link");
        UnityEngine.Object.DontDestroyOnLoad(host);
        host.AddComponent<FriendLinkWorker>();
    }

    // The host's answers arrive as console lines. Ours are taken out, everything else goes to the console as usual.
    public static bool BeforeConsoleLines(NetPackageConsoleCmdClient __instance)
    {
        var lines = __instance.lines;
        if (lines == null || lines.Count != 1 || lines[0] == null)
            return true;
        return !FriendLinkWorker.Answer(lines[0]);
    }
}

public sealed class FriendLinkWorker : MonoBehaviour
{
    // Lite reads "HOLD: <reason>". The bracket makes Lite versions from before it knew that word wait as well.
    private const string HoldTail = " [can only be executed when a game is started]";
    private const string NoHostMod = "This world's host doesn't have friend rewards. Rewards are waiting.";

    private sealed class Job
    {
        public Func<string> Work;
        public string Result;
        public readonly ManualResetEvent Done = new ManualResetEvent(false);
    }

    private static readonly object Gate = new object();      // guards the four fields below
    private static readonly Queue<Job> Jobs = new Queue<Job>();
    private static int askNumber;
    private static string answer;
    private static AutoResetEvent answered = new AutoResetEvent(false);
    private static readonly object OneAtATime = new object();
    private static volatile bool joined;

    private TcpListener listener;
    private float nextTry;
    private float greeted = -100f;
    private string greeting = "";

    // Names for your viewers' creatures. Used on the game's thread only.
    private sealed class Sent
    {
        public int Id = -1;        // the creature, once known
        public string ClassName;
        public string Viewer;
        public float Until;        // stop looking for it then
        public HashSet<int> Before; // the creatures of this kind that were there already
        public EntityAlive Shown;
    }

    private readonly List<Sent> sent = new List<Sent>();
    private float nextNames;

    private static HashSet<int> OfKind(string className)
    {
        var found = new HashSet<int>();
        foreach (Entity entity in GameManager.Instance.World.Entities.list)
            if (IsKind(entity, className))
                found.Add(entity.entityId);
        return found;
    }

    private static bool IsKind(Entity entity, string className)
    {
        return entity is EntityAlive && EntityClass.list.ContainsKey(entity.entityClass) && EntityClass.list[entity.entityClass].entityClassName == className;
    }

    // The creature reaches this PC a moment after the host's answer. It can also leave your area and come back later.
    private void ShowNames()
    {
        float now = Time.realtimeSinceStartup;
        if (sent.Count == 0 || now < nextNames)
            return;
        nextNames = now + 0.25f;
        World world = GameManager.Instance.World;
        for (int i = 0; i < sent.Count; i++)
        {
            Sent one = sent[i];
            if (one.Id < 0) // the host's mod didn't say which one it was: the first new one of that kind
                foreach (Entity entity in world.Entities.list)
                    if (IsKind(entity, one.ClassName) && !one.Before.Contains(entity.entityId) && (one.Id < 0 || entity.entityId < one.Id)
                        && !sent.Exists(delegate (Sent other) { return other.Id == entity.entityId; }))
                        one.Id = entity.entityId;
            Entity creature;
            if (one.Id >= 0 && world.Entities.dict.TryGetValue(one.Id, out creature) && creature is EntityAlive)
            {
                if (creature.IsDead())
                    one.Until = 0f;
                else if (!ReferenceEquals(one.Shown, creature))
                {
                    one.Shown = (EntityAlive)creature;
                    one.Until = float.MaxValue;
                    FriendLink.OwnName(one.Shown, one.Viewer);
                }
            }
        }
        sent.RemoveAll(delegate (Sent one) { return now > one.Until; });
        if (sent.Count > 300)
            sent.RemoveRange(0, sent.Count - 300);
    }

    private string Spawn(string className, string code)
    {
        string viewer = Viewer(code);
        HashSet<int> before = null;
        if (viewer.Length > 0 && FriendLink.OwnName != null)
            OnGame(delegate { before = OfKind(className); return ""; });
        string reply = Ask("spawn " + className + (code.Length > 0 ? " " + code : ""));
        if (before != null && reply != null && reply.StartsWith("OK", StringComparison.Ordinal))
            OnGame(delegate
            {
                var one = new Sent { ClassName = className, Viewer = viewer, Before = before, Until = Time.realtimeSinceStartup + 10f };
                var number = Regex.Match(reply, @" (\d{1,9})\z");
                if (number.Success)
                    one.Id = int.Parse(number.Groups[1].Value, CultureInfo.InvariantCulture);
                sent.Add(one);
                return "";
            });
        return Said(reply);
    }

    private static string Viewer(string code)
    {
        try
        {
            string padded = code.Replace('-', '+').Replace('_', '/');
            padded += new string('=', (4 - padded.Length % 4) % 4);
            string name = Regex.Replace(Encoding.UTF8.GetString(Convert.FromBase64String(padded)).TrimEnd('\uFFFD'), @"[\p{C}\s]+", " ").Trim();
            return name.Length > 32 ? name.Substring(0, 32) : name;
        }
        catch (FormatException) { return ""; } // "-" = no name
    }

    private static bool InFriendsWorld()
    {
        return SingletonMonoBehaviour<ConnectionManager>.Instance != null && SingletonMonoBehaviour<ConnectionManager>.Instance.IsClient
            && GameManager.Instance != null && GameManager.Instance.World != null;
    }

    public void Update()
    {
        joined = InFriendsWorld();
        if (joined && listener == null && Time.realtimeSinceStartup >= nextTry)
            Listen();
        else if (!joined && listener != null)
            Close();
        if (!joined)
            sent.Clear();
        else
        {
            try { ShowNames(); }
            catch (Exception error)
            {
                sent.Clear();
                Debug.Log("[Stream HQ] Viewers' names: " + error.Message);
            }
        }
        for (int i = 0; i < 20; i++)
        {
            Job job;
            lock (Gate)
            {
                if (Jobs.Count == 0)
                    return;
                job = Jobs.Dequeue();
            }
            try { job.Result = joined ? job.Work() : null; }
            catch (Exception error)
            {
                Debug.LogException(error);
                job.Result = null;
            }
            job.Done.Set();
        }
    }

    public void OnDestroy() { Close(); }

    private void Listen()
    {
        nextTry = Time.realtimeSinceStartup + 5f;
        greeted = -100f;
        try
        {
            var fresh = new TcpListener(IPAddress.Loopback, Port()); // this PC only
            fresh.Start();
            listener = fresh;
            var thread = new Thread(delegate () { Accept(fresh); });
            thread.IsBackground = true;
            thread.Start();
            Debug.Log("[Stream HQ] Joined a friend's world: rewards go through the host.");
        }
        catch (SocketException error) { Debug.Log("[Stream HQ] Friend link is waiting for its port: " + error.Message); }
    }

    private static int Port()
    {
        int port;
        return int.TryParse(GameUtils.GetLaunchArgument("WebDashboardPort"), out port) ? port : GamePrefs.GetInt(EnumGamePrefs.WebDashboardPort);
    }

    private void Close()
    {
        if (listener != null)
            listener.Stop();
        listener = null;
    }

    private void Accept(TcpListener from)
    {
        while (true)
        {
            TcpClient client;
            try { client = from.AcceptTcpClient(); }
            catch (Exception) { return; } // closed
            ThreadPool.QueueUserWorkItem(delegate
            {
                try { using (client) Serve(client); }
                catch (Exception) { } // Lite went away, or sent nonsense
            });
        }
    }

    // ---------- the small part of HTTP that Lite uses ----------
    private void Serve(TcpClient client)
    {
        client.ReceiveTimeout = client.SendTimeout = 5000;
        var stream = client.GetStream();
        var head = new StringBuilder();
        while (head.Length < 16384 && !(head.Length > 3 && head[head.Length - 1] == '\n' && head[head.Length - 3] == '\n'))
        {
            int one = stream.ReadByte();
            if (one < 0)
                return;
            head.Append((char)one);
        }
        string[] lines = head.ToString().Split(new[] { "\r\n" }, StringSplitOptions.None);
        var headers = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        for (int i = 1; i < lines.Length; i++)
        {
            int colon = lines[i].IndexOf(':');
            if (colon > 0)
                headers[lines[i].Substring(0, colon).Trim()] = lines[i].Substring(colon + 1).Trim();
        }
        int length;
        if (!lines[0].StartsWith("POST /api/command ", StringComparison.Ordinal)
            || Header(headers, "X-SDTD-API-TOKENNAME") != GameUtils.GetLaunchArgument("webapitokenname")
            || Header(headers, "X-SDTD-API-SECRET") != GameUtils.GetLaunchArgument("webapitokensecret"))
        {
            Send(stream, "403 Forbidden", "");
            return;
        }
        if (!int.TryParse(Header(headers, "Content-Length"), out length) || length < 1 || length > 65536)
        {
            Send(stream, "400 Bad Request", "");
            return;
        }
        var body = new byte[length];
        for (int got = 0; got < length;)
        {
            int more = stream.Read(body, got, length - got);
            if (more <= 0)
                return;
            got += more;
        }
        string command = CommandFrom(Encoding.UTF8.GetString(body));
        if (command == null)
        {
            Send(stream, "400 Bad Request", "");
            return;
        }
        string result;
        lock (OneAtATime)
            result = Run(command);
        if (result == null)
            return; // hang up without an answer: Lite takes that as "maybe delivered" and never sends it twice
        Send(stream, "200 OK", result);
    }

    private static string Header(Dictionary<string, string> headers, string name)
    {
        string value;
        return headers.TryGetValue(name, out value) ? value : "";
    }

    private static void Send(Stream stream, string status, string text)
    {
        byte[] body = Encoding.UTF8.GetBytes(text);
        byte[] head = Encoding.ASCII.GetBytes("HTTP/1.1 " + status + "\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: "
            + body.Length + "\r\nConnection: close\r\n\r\n");
        stream.Write(head, 0, head.Length);
        stream.Write(body, 0, body.Length);
    }

    // The "command" text out of {"command": "...", "format": "raw"}.
    private static string CommandFrom(string json)
    {
        var match = Regex.Match(json, "\"command\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.)*)\"");
        if (!match.Success)
            return null;
        return Regex.Replace(match.Groups[1].Value, @"\\(u([0-9a-fA-F]{4})|.)", delegate (Match m)
        {
            if (m.Groups[2].Success)
                return ((char)int.Parse(m.Groups[2].Value, NumberStyles.HexNumber)).ToString();
            char c = m.Value[1];
            return c == 'n' ? "\n" : c == 't' ? "\t" : c == 'r' ? "\r" : c == 'b' || c == 'f' ? " " : c.ToString();
        });
    }

    // ---------- what Lite can ask ----------
    // null = unknown whether it happened. Runs on a background thread; game calls go through OnGame.
    private string Run(string command)
    {
        string[] words = command.Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
        if (words.Length == 0)
            return "";
        string verb = words[0].ToLowerInvariant();
        if (verb == "listplayers")
        {
            string waiting = Greet();
            return waiting.Length > 0 ? waiting : Local(command) ?? Hold("The world is still loading.");
        }
        if (verb == "help" || (verb == "hqplus" && words.Length == 2 && words[1].ToLowerInvariant() == "hello"))
            return Local(command) ?? Hold("The world is still loading.");
        if (verb == "listents" || (verb == "spawnentity" && words.Length == 1))
            return Local(command) ?? Hold("The world is still loading."); // only looks, changes nothing
        if (verb == "say")
            return OnGame(delegate { ShowChat(command); return ""; }) ?? "";
        // Never run these on this PC without the host: a creature made here wouldn't really exist.
        if (verb == "spawnentity" && words.Length >= 3)
            return Said(Ask("spawn " + words[2]));
        if (verb == "hqplus" && words.Length >= 3 && words[1].ToLowerInvariant() == "spawn")
            return Spawn(words[2], words.Length > 3 ? ShortName(words[3]) : "");
        if (verb == "kill" && words.Length == 2)
            return Said(Ask("kill " + words[1]));
        if (verb == "spawnairdrop")
            return Said(Ask("airdrop"));
        if (verb == "spawnwandering")
            return Said(Ask("horde"));
        if (verb == "giveself" && words.Length >= 2)
            return AfterYes("item " + words[1] + " " + (words.Length > 3 ? words[3] : "1"), command);
        if (verb == "givexp" && words.Length == 3)
            return AfterYes("xp " + words[2], command);
        if (verb == "hqplus" && words.Length >= 2 && words[1].ToLowerInvariant() == "clear")
        {
            string reply = Ask("clear");
            return reply != null && reply.StartsWith("OK", StringComparison.Ordinal) ? "OK Cleared" : Said(reply); // hqplus answers start with OK
        }
        if (verb == "hqplus" && words.Length >= 3 && FriendLink.OwnEffect != null && Regex.IsMatch(words[1], @"\A(?i:heal|effect)\z"))
        {
            string reply = Ask("effect " + words[1] + " " + words[2]);
            if (reply == null || !reply.StartsWith("OK", StringComparison.Ordinal))
                return Said(reply);
            return OnGame(delegate { return FriendLink.OwnEffect(command.Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries)); });
        }
        return "*** ERROR: That reward doesn't work in a friend's world.";
    }

    // The game drops commands over 300 characters, and a long name in emoji or Chinese could get there. 120 = 90 bytes of name.
    private static string ShortName(string name) { return name.Length > 120 ? name.Substring(0, 120) : name; }

    private static string Hold(string reason) { return "HOLD: " + reason + HoldTail; }

    // The host's answer as the text Lite expects from the game.
    private static string Said(string reply)
    {
        if (reply == null)
            return null;
        if (reply.StartsWith("OK", StringComparison.Ordinal))
            return reply.Length > 3 ? reply.Substring(3) : "";
        if (reply.StartsWith("HOLD ", StringComparison.Ordinal))
            return Hold(reply.Substring(5));
        return "*** ERROR: " + (reply.StartsWith("NO ", StringComparison.Ordinal) ? reply.Substring(3) : reply);
    }

    // Items, XP and heals only touch your own character, which lives on your PC. The host says yes first.
    private string AfterYes(string question, string command)
    {
        string reply = Ask(question);
        if (reply == null || !reply.StartsWith("OK", StringComparison.Ordinal))
            return Said(reply);
        return Local(command);
    }

    // "" when the host lets rewards through, else the hold line. Asked at most every 4 seconds.
    private string Greet()
    {
        float now = 0f;
        if (OnGame(delegate { now = Time.realtimeSinceStartup; return ""; }) == null)
            return Hold("The world is still loading.");
        if (now - greeted >= 4f)
        {
            string reply = Ask("hello");
            greeting = reply == null ? Hold("The host's game isn't answering.") : reply.StartsWith("OK", StringComparison.Ordinal) ? "" : Said(reply);
            greeted = now;
        }
        return greeting;
    }

    private static string Local(string command)
    {
        return OnGame(delegate
        {
            var lines = SingletonMonoBehaviour<SdtdConsole>.Instance.ExecuteSync(command, null);
            return lines == null ? "" : string.Join("\n", lines.ToArray()) + "\n";
        });
    }

    private static void ShowChat(string command)
    {
        // Your viewers' chat shows on your screen only, never in the host's chat.
        string text = command.Substring(4).Trim().Trim('"');
        EntityPlayerLocal player = GameManager.Instance.World.GetPrimaryPlayer();
        if (player != null && text.Length > 0)
            XUiC_ChatOutput.AddMessage(player.PlayerUI.xui, EnumGameMessages.PlainTextLocal, text);
    }

    private static string OnGame(Func<string> work)
    {
        if (!joined)
            return null;
        var job = new Job { Work = work };
        lock (Gate)
            Jobs.Enqueue(job);
        return job.Done.WaitOne(3000) ? job.Result : null;
    }

    // Ask the host and wait for its line. null = no answer. Only one question is ever open (OneAtATime).
    private static string Ask(string question)
    {
        if (!Regex.IsMatch(question, @"\A[A-Za-z0-9_\- ]{1,270}\z"))
            return "NO That reward has a name that can't be sent.";
        int number;
        lock (Gate)
        {
            number = ++askNumber;
            answer = null;
            answered.Reset();
        }
        string sent = OnGame(delegate
        {
            SingletonMonoBehaviour<ConnectionManager>.Instance.SendToServer(
                NetPackageManager.GetPackage<NetPackageConsoleCmdServer>().Setup("hqguest " + number + " " + question));
            return "";
        });
        if (sent == null || !answered.WaitOne(3500))
            return null;
        lock (Gate)
            return answer;
    }

    // Called on the game's thread for each console line from the host. True = it was ours.
    public static bool Answer(string line)
    {
        lock (Gate)
        {
            if (line == "Unknown command" && askNumber > 0 && answer == null)
            {
                answer = "HOLD " + NoHostMod;
                answered.Set();
                return true;
            }
            var match = Regex.Match(line, @"\A\[HQGUEST\] (\d+) (.*)\z", RegexOptions.Singleline);
            if (!match.Success)
                return false;
            if (answer == null && match.Groups[1].Value == askNumber.ToString(CultureInfo.InvariantCulture))
            {
                answer = match.Groups[2].Value;
                answered.Set();
            }
            return true; // a late answer is dropped, not shown
        }
    }
}
