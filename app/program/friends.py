"""Rewards from friends who join the user's own 7 Days to Die world.

The friend's own app decides what a gift does. The game mod in the 7 Days to Die add-on carries it out, and checks who is
allowed and how much. This file hands the mod its rules and reads who is asking. Both are small files in the add-on's folder,
so the limits count even while this app's own rewards are off.
"""
import os
import re
import time

KINDS = {"spawn": "Zombies and animals", "item": "Items", "xp": "XP", "effect": "Heals and effects",
         "clear": "Clear zombies near them", "airdrop": "Air drops", "horde": "Wandering hordes"}
FRESH = 15  # seconds: the mod writes its file every 2


def defaults():
    return {"on": False, "max_alive": 25, "per_minute": 30, "allow": [k for k in KINDS if k != "horde"], "block": [], "players": {}}


def tidy(f, whole):
    """Checks settings in place. Raises ValueError with a sentence the person can act on."""
    f["on"] = f["on"] is True
    f["max_alive"] = whole(f["max_alive"], 1, 100, "Most zombies alive for each friend")
    f["per_minute"] = whole(f["per_minute"], 1, 200, "Spawns a minute for each friend")
    f["allow"] = [k for k in KINDS if isinstance(f["allow"], list) and k in f["allow"]]
    names = re.split(r"[,\s]+", f["block"]) if isinstance(f["block"], str) else f["block"] if isinstance(f["block"], list) else []
    names = list(dict.fromkeys(str(n) for n in names if n))
    if len(names) > 100 or not all(re.fullmatch(r"[A-Za-z0-9_]{1,80}", n) for n in names):
        raise ValueError("Creature names use only letters, numbers and _. Put a comma between them.")
    f["block"] = names
    f["players"] = {str(i): str(n)[:40] for i, n in f["players"].items() if re.fullmatch(r"\S{1,120}", str(i))} if isinstance(f["players"], dict) else {}


def _place(folder):
    return folder / "7 Days Plus"  # PlusOptions.Folder in the mod


def write(folder, settings, paused, usable):
    """Hands the rules to the mod. Nothing is written for people who never used this."""
    f, path = settings["friends"], _place(folder) / "friends.txt"
    on = f["on"] and usable
    if not on and not path.exists():
        return
    lines = [f"on={int(on)}", f"paused={int(paused)}", f"world_max={settings['game']['max_alive']}", f"max_alive={f['max_alive']}",
             f"per_minute={f['per_minute']}", *(f"allow={k}" for k in f["allow"]), *(f"block={n}" for n in f["block"]), *(f"player={i}" for i in f["players"])]
    text = "\n".join(lines) + "\n"
    try:
        if path.exists() and path.read_text(encoding="utf-8") == text:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(text, encoding="utf-8")
        for attempt in range(5):  # the game may be reading it right now
            try:
                return os.replace(temporary, path)
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.05)
    except OSError:
        raise ValueError("The game could not be told about your friends' rewards, so nothing was changed. Try again.") from None


def status(folder):
    """(the mod's version or "", [friends whose game is asking right now])"""
    path = _place(folder) / "friends-status.txt"
    try:
        if abs(time.time() - path.stat().st_mtime) > FRESH:
            return "", []
        rows = [line.split("\t") for line in path.read_text(encoding="utf-8-sig").splitlines()]
        mod = next((r[1] for r in rows if len(r) == 2 and r[0] == "mod"), "")
        return mod[:20], [dict(id=r[0], name=r[1], alive=int(r[3]), delivered=int(r[4])) for r in rows if len(r) == 5]
    except (OSError, ValueError):
        return "", []


def state(folder, settings):
    """What the app's page shows: everyone who is allowed, then everyone who asks."""
    mod, here = status(folder)
    now, allowed = {r["id"]: r for r in here}, settings["friends"]["players"]
    people = [dict(id=i, name=n, allowed=True, here=i in now, alive=now.get(i, {}).get("alive", 0), delivered=now.get(i, {}).get("delivered", 0)) for i, n in allowed.items()]
    people += [dict(id=r["id"], name=r["name"], allowed=False, here=True, alive=0, delivered=0) for r in here if r["id"] not in allowed]
    return dict(mod=mod, people=people, kinds=KINDS)
