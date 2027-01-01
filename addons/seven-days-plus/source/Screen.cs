using System.Globalization;
using UnityEngine;

// What the mod draws in the game: the short message at the top, and the viewer's name above a creature.
public sealed class PlusScreen : MonoBehaviour
{
    private static string text;
    private static float until;
    private GUIStyle style;

    public static void Show(string message, float seconds)
    {
        text = message;
        until = Time.realtimeSinceStartup + seconds;
    }

    public void Update()
    {
        try
        {
            var world = GameManager.Instance == null ? null : GameManager.Instance.World;
            PlusTeleport.Tick(world, world == null ? null : world.GetPrimaryPlayer());
        }
        catch (System.Exception error) { Debug.Log("[Stream HQ Plus] Teleport finish failed: " + error.Message); }
        try { PlusFriends.Tick(GameManager.Instance == null ? null : GameManager.Instance.World); }
        catch (System.Exception error) { Debug.Log("[Stream HQ Plus] Friends' status failed: " + error.Message); }
    }

    public void OnGUI()
    {
        if (string.IsNullOrEmpty(text) || Time.realtimeSinceStartup >= until)
            return;
        var world = GameManager.Instance == null ? null : GameManager.Instance.World;
        if (world == null || world.GetPrimaryPlayer() == null)
            return;
        if (style == null)
        {
            style = new GUIStyle(GUI.skin.box);
            style.alignment = TextAnchor.MiddleCenter;
            style.fontSize = 20;
            style.wordWrap = true;
            style.richText = false; // a viewer's name is only ever shown as plain text
        }
        float width = Mathf.Min(620f, Screen.width - 32f);
        GUI.Box(new Rect((Screen.width - width) / 2f, 48f, width, 54f), text, style);
    }
}

public sealed class PlusNameLabel : MonoBehaviour
{
    private EntityAlive creature;
    private TextMesh label;

    public static void Attach(EntityAlive target, string name)
    {
        new GameObject("Stream HQ Plus name").AddComponent<PlusNameLabel>().Begin(target, name);
    }

    private void Begin(EntityAlive target, string name)
    {
        creature = target;
        label = gameObject.AddComponent<TextMesh>();
        label.text = name;
        label.richText = false;
        label.anchor = TextAnchor.LowerCenter;
        label.alignment = TextAlignment.Center;
        label.fontSize = 48;
        label.characterSize = 0.075f;
        label.color = Chosen(PlusOptions.Text("name_color"));
    }

    private static Color Chosen(string code)
    {
        int value;
        if (code.Length == 7 && code[0] == '#' && int.TryParse(code.Substring(1), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out value))
            return new Color(((value >> 16) & 255) / 255f, ((value >> 8) & 255) / 255f, (value & 255) / 255f);
        return new Color(1f, 0.83f, 0.35f);
    }

    public void LateUpdate()
    {
        if (creature == null || creature.IsDead())
        {
            Destroy(gameObject);
            return;
        }
        var camera = Camera.main;
        transform.position = creature.transform.position + Vector3.up * 2.2f;
        bool visible = camera != null && (camera.transform.position - transform.position).sqrMagnitude <= 1600f; // 40 m
        label.GetComponent<MeshRenderer>().enabled = visible;
        if (visible)
            transform.rotation = camera.transform.rotation;
    }
}
