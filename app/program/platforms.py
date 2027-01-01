"""What each streaming platform can do. Everything that is hidden or shown per platform is decided by these lists.

A platform the user didn't choose leaves no trace: its rows, counts, alerts and settings are left out of every page.
"""
NAMES = {"tiktok": "TikTok", "twitch": "Twitch", "youtube": "YouTube"}
TIKTOK, TWITCH, YOUTUBE = ("tiktok",), ("twitch",), ("youtube",)
EVERY = tuple(NAMES)

TRIGGERS = {
    "gift": TIKTOK, "coins": TIKTOK, "follow": EVERY, "share": TIKTOK, "likes": TIKTOK + YOUTUBE, "viewer_likes": TIKTOK,
    "bits": TWITCH, "sub": TWITCH, "giftsub": TWITCH, "raid": TWITCH, "redeem": TWITCH,
    "superchat": YOUTUBE, "jewels": YOUTUBE, "member": YOUTUBE, "giftmember": YOUTUBE,
}
FIRST = ("gift", "coins", "follow", "share", "likes", "viewer_likes")  # what versions before 1.9 know. They refuse the others.
NAMED = ("gift", "redeem")  # the row holds a name
AMOUNTS = {"coins": 10_000_000, "likes": 10_000_000, "viewer_likes": 10_000_000, "bits": 10_000_000, "raid": 10_000_000, "jewels": 10_000_000, "superchat": 11}

STATS = {"viewers": EVERY, "likes": TIKTOK + YOUTUBE, "followers": EVERY, "shares": TIKTOK, "gifts": TIKTOK, "coins": TIKTOK,
         "subs": TWITCH + YOUTUBE, "bits": TWITCH, "superchats": YOUTUBE}
SHOWS = {"likes": STATS["likes"], "subs": STATS["subs"], "bits": STATS["bits"]}  # other overlay pieces fit every platform
GOALS = {"likes": STATS["likes"], "followers": EVERY, "coins": TIKTOK, "subs": STATS["subs"], "bits": TWITCH}
ALERTS = {"follow": EVERY, "gift": TIKTOK, "share": TIKTOK, "sub": TWITCH, "giftsub": TWITCH, "bits": TWITCH, "raid": TWITCH,
          "superchat": YOUTUBE, "jewels": YOUTUBE, "member": YOUTUBE, "giftmember": YOUTUBE}

# YouTube's Super Chat levels. They mean the same in every currency, which an amount doesn't.
LEVELS = ("", "Blue", "Light blue", "Green", "Yellow", "Orange", "Pink", "Red")
# Roughly what each is worth in coins, only used to put the top supporters in order.
LEVEL_WORTH = (0, 100, 200, 500, 1000, 2000, 5000, 10000)
SUB_WORTH = {"1000": 500, "2000": 1000, "3000": 2500}


def chosen(settings):
    return [name for name in NAMES if settings["platforms"].get(name)]


def fits(table, key, settings):
    """Whether something is for at least one of the chosen platforms. What isn't in the table is for all of them."""
    return key not in table or any(settings["platforms"].get(name) for name in table[key])


def available(settings):
    return {name: [key for key in table if fits(table, key, settings)]
            for name, table in (("triggers", TRIGGERS), ("stats", STATS), ("goals", GOALS), ("alerts", ALERTS))} | {
                "hidden_shows": [key for key in SHOWS if not fits(SHOWS, key, settings)]}


def title(trigger, value, settings):
    """How a row is called on stream."""
    if trigger == "follow":
        return "Subscribe" if chosen(settings) == ["youtube"] else "Follow"
    if trigger in NAMED:
        return str(value)
    n = int(value) if str(value).isdigit() else 0
    return {"share": "Share", "coins": f"Any {n}+ coin gift", "likes": f"Every {n:,} likes", "viewer_likes": f"Your {n:,} likes",
            "bits": f"Cheer {n:,}+ Bits", "sub": "Subscribe", "giftsub": "Gift a sub", "raid": f"Raid with {n:,}+",
            "superchat": "Any Super Chat" if n < 2 else f"{LEVELS[min(n, 7)]} Super Chat or higher", "jewels": f"Gift worth {n:,}+ Jewels",
            "member": "Become a member", "giftmember": "Gift a membership"}[trigger]


def fit(settings):
    """After a change of platforms: nothing keeps counting something the user's platforms don't have."""
    if not fits(GOALS, settings["goal"]["kind"], settings):
        settings["goal"] = dict(kind="followers", target=50, label="Subscriber goal" if chosen(settings) == ["youtube"] else "Follower goal")
    strip, own = settings["gift_strip"], ("Gift effects", "What you can do")
    if strip["title"] in own:
        strip["title"] = own[not settings["platforms"]["tiktok"]]
