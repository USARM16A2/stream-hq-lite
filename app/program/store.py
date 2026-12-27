"""Settings and session files. Kept in the user's own AppData, so replacing the app folder never loses them."""
import json
import os
import secrets
import uuid
from pathlib import Path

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
    return {"icon": True, "viewers": True, "likes": True, "followers": False, "timer": True, "goal": False,
            "alerts": True, "reward_list": True}


def default_settings():
    brand = read_json(BASE / "brand.json") or {}
    return {
        "profile": "general",
        "profiles": [dict(id="general", name="General", kind="general"), dict(id="seven", name="7 Days to Die", kind="seven")],
        "stream_name": brand.get("stream_name", "My Stream"),
        "accent": brand.get("accent", "#39ff14"),
        # Each profile remembers its own choice of what is on screen.
        "overlay": {name: overlay_choices() for name in ("general", "seven")},
        "alerts": {
            "follow": {"on": True, "text": "{name} just followed!"},
            "gift": {"on": True, "text": "{name} sent {count} x {gift}!"},
            "share": {"on": True, "text": "{name} shared the stream!"},
            "min_coins": 1, "seconds": 5,
        },
        "goal": {"kind": "likes", "target": 10000, "label": "Like goal"},
        "auto_timer": True,
        "notice": {"on": False, "text": "Be right back"},
        "game": {
            "mode": "local", "port": 18777, "token": secrets.token_hex(16),
            "server_host": "127.0.0.1", "server_port": 8081, "server_password": "", "player": "",
            "max_alive": 40, "wave": 10, "gap": 4, "show_gifts": True, "show_chat": False, "backpack": True,
        },
        "prompts": [],  # the user's own saved prompts
        "profile_rules": {},  # rewards of every profile except 7 Days to Die, which uses "rules" below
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
