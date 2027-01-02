"""Settings and session files. Kept in the user's own AppData, so replacing the app folder never loses them."""
import json
import os
import secrets
import shutil
import uuid
from pathlib import Path

import colors
import friends

# The installed app folder: icon, name and color. Updates never touch it.
BASE = Path(os.environ.get("STREAMHQ_LITE_BASE") or Path(__file__).resolve().parent.parent)


def data_folder():
    override = os.environ.get("STREAMHQ_LITE_DATA")
    if override:
        return Path(override)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Stream HQ Lite"


def rule(trigger, value, action, amount, enabled=True):
    return dict(id=uuid.uuid4().hex[:8], enabled=enabled, trigger=trigger, value=value, action=action, amount=amount)


def overlay_choices():
    return {"icon": True, "name": False, "socials": True, "viewers": True, "likes": True, "followers": False, "subs": False, "bits": False, "timer": True, "goal": False,
            "alerts": True, "reward_list": True, "gift_strip": False}


# The 7 Days to Die profile. Its add-on brings it in, and people from before version 1.8 already have it.
SEVEN = dict(id="seven", name="7 Days to Die", kind="seven")


def default_settings():
    brand = read_json(BASE / "brand.json") or {}
    look = colors.find(brand.get("template")) or dict(accent=brand.get("accent", "#e4e7ec"), second="", face=colors.FACE, text=colors.TEXT)
    return {
        "profile": "general",
        "profiles": [dict(id="general", name="General", kind="general")],  # games come with their add-on, see SEVEN
        "stream_name": brand.get("stream_name", "My Stream"),
        "handle": brand.get("handle", ""),  # the TikTok username, with @
        "platforms": {"tiktok": True, "twitch": False, "youtube": False},  # everything about the others stays hidden, see platforms.py
        "youtube": {"channel": "", "port": 8080, "password": ""},  # the channel with @, and Streamer.bot on this computer
        "accent": look["accent"],
        "colors": {k: look[k] for k in ("second", "face", "text")},
        # Each profile remembers its own choice of what is on screen.
        "overlay": {name: overlay_choices() for name in ("general", "seven")},
        "alerts": {
            "follow": {"on": True, "text": "{name} just followed!"},
            "gift": {"on": True, "text": "{name} sent {count} x {gift}!"},
            "share": {"on": True, "text": "{name} shared the stream!"},
            "sub": {"on": True, "text": "{name} just subscribed!"},
            "giftsub": {"on": True, "text": "{name} gifted {count} x a sub!"},
            "bits": {"on": True, "text": "{name} cheered {count} Bits!"},
            "raid": {"on": True, "text": "{name} is raiding with {count} viewers!"},
            "superchat": {"on": True, "text": "{name} sent {amount}!"},
            "jewels": {"on": True, "text": "{name} sent a gift worth {count} Jewels!"},
            "member": {"on": True, "text": "{name} is a member!"},
            "giftmember": {"on": True, "text": "{name} gifted {count} x a membership!"},
            "min_coins": 1, "min_bits": 1, "seconds": 5,
        },
        "goal": {"kind": "likes", "target": 10000, "label": "Like goal"},
        "auto_timer": True,
        "notice": {"on": False, "text": "Be right back"},
        "game": {
            "mode": "local", "port": 18777, "token": secrets.token_hex(16),
            "server_host": "127.0.0.1", "server_port": 8081, "server_password": "", "player": "",
            "max_alive": 40, "wave": 10, "gap": 4, "show_gifts": True, "show_chat": False, "backpack": True,
            "max_waiting": 500,
            "save_when_off": False,  # rewards that come in while rewards are off go to Saved for later
        },
        "friends": friends.defaults(),  # rewards from friends who join the user's own world
        "gift_strip": {"title": "Gift effects", "style": "one", "seconds": 6, "wide": 92, "tall": 66},  # wide, tall: how far down, in percent
        "gift_pictures": True,  # fetch missing pictures from TikTok when a gift arrives
        "socials": {"seconds": 8, "rest": 30, "list": []},
        "points": {"on": False, "chat": 5, "wait": 60, "coin": 1, "follow": 25, "share": 25, "bit": 1, "support": 250},
        "commands": [
            dict(id="points", enabled=True, command="!points", action="@message", text="{name} has {points} points", amount=1, cost=0,
                 all_wait=5, each_wait=60, viewer="", profile=""),
        ],
        "designs": {}, "looks": {}, "designs_moved": False,  # own overlay designs, and which profile uses which
        "welcomed": not brand.get("generic", False),
        "first_steps": {"live": False, "overlay": False, "tested": False, "actions": False, "hidden": False},  # the list on the Live tab
        "prompts": [],  # the user's own saved prompts
        "extras": {},  # what people set up in add-ons for the stream itself: {add-on: {profile: ...}}, see extras.py
        "profile_rules": {},  # rewards of every profile except 7 Days to Die, which uses "rules" below
        # Rows for Twitch and YouTube, for every profile. Apart from the others, because versions before 1.9 refuse them.
        "platform_rules": {"seven": [
            rule("bits", 100, "spawn:random", 3),
            rule("sub", "", "weapon", 1),
            rule("giftsub", "", "spawn:random", 3),
            rule("raid", 5, "horde", 1),
            rule("superchat", 1, "spawn:random", 5),
            rule("member", "", "weapon", 1),
        ]},
        "rules": [
            rule("gift", "Rose", "item:medicalFirstAidBandage", 1),
            rule("gift", "Finger Heart", "weapon", 1),
            rule("gift", "Rosa", "xp", 1000),
            rule("gift", "Perfume", "spawn:animalZombieDog", 2),
            rule("gift", "Doughnut", "spawn:random", 6),
            rule("coins", 10, "spawn:random", 3),
            rule("coins", 100, "spawn:random", 15),
            rule("follow", "", "spawn:random", 1),
            rule("share", "", "item:medicalFirstAidBandage", 1, False),
            rule("viewer_likes", 500, "spawn:random", 3),
            rule("likes", 5000, "spawn:zombieDemolition", 1),
        ],
    }


def merge(defaults, saved):
    """Saved values win; settings added by a newer version get their default."""
    result = dict(defaults)
    for key, value in (saved or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = value
    return result


def read_json(path):
    for candidate in (path, path.with_suffix(".bak")):
        try:
            value = json.loads(candidate.read_text(encoding="utf-8"))
            if isinstance(value, dict):
                return value
        except (OSError, ValueError):
            continue
    return None


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    if path.exists():
        os.replace(path, path.with_suffix(".bak"))
    os.replace(temporary, path)


def icon(folder):
    """The user's own icon if they chose one, or the one that came with the app."""
    own = folder / "icon.png"
    return (own if own.exists() else BASE / "icon.png").read_bytes()


def logo(folder):
    """The user's picture in its own shape, for the overlay. The icon is the same picture made square."""
    own = folder / "logo.png"
    return own.read_bytes() if own.exists() else icon(folder)


def picture_stamp(folder):
    """Changes when the logo or icon does."""
    return "-".join(format(f.stat().st_mtime_ns, "x") for f in (folder / "logo.png", folder / "icon.png") if f.exists()) or "app"


def has_logo(folder):
    """False in a general copy until the user adds a picture, so the app's own icon never ends up on their stream."""
    return (folder / "icon.png").exists() or not (read_json(BASE / "brand.json") or {}).get("generic", False)


def set_icon(folder, data, name="icon"):
    if name == "icon":  # a new picture, or none: the old logo goes with it
        (folder / "logo.png").unlink(missing_ok=True)
    if not data:
        (folder / "icon.png").unlink(missing_ok=True)
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        temporary = folder / f"{name}.tmp"
        temporary.write_bytes(data)
        os.replace(temporary, folder / f"{name}.png")
    else:
        raise ValueError("Choose a PNG or JPG picture.")


def back_up(folder, name):
    """A copy of everything the user made, kept before each update. The newest five stay."""
    place = folder / "backups"
    target = place / name
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    for part in ("settings.json", "session.json", "saved.json", "points.json", "icon.png", "logo.png", "overlay-custom.html", "designs"):
        if (folder / part).is_dir():
            shutil.copytree(folder / part, target / part)
        elif (folder / part).exists():
            shutil.copy2(folder / part, target / part)
    for own in folder.glob("shortcut-*.ico"):
        shutil.copy2(own, target)
    for old in sorted((p for p in place.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime)[:-5]:
        shutil.rmtree(old, ignore_errors=True)
