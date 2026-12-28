"""Tells a Discord channel about a new version. Run by .github/workflows/discord.yml.

The channel's address is a secret: it is never printed, not even in an error.
"""
import http.client
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = "https://github.com/" + os.environ.get("GITHUB_REPOSITORY", "USARM16A2/stream-hq-lite")
FEED = os.environ.get("FEED") or REPO.replace("github.com", "raw.githubusercontent.com") + "/main/updates/latest.json"
AGENT = {"User-Agent": f"DiscordBot ({REPO}, 1.0)"}


def before(commit):
    """The version that was out before this push, or an empty text."""
    shown = subprocess.run(["git", "show", f"{commit}:updates/latest.json"], capture_output=True, text=True)
    return json.loads(shown.stdout).get("version", "") if shown.returncode == 0 else ""


def message(info, test):
    icon = REPO.replace("github.com", "raw.githubusercontent.com") + "/main/generic/icon.png"
    # Each note is "Where in the app: what is new". The place is bold, so people know where to look.
    news = "\n".join("• " + (f"**{place}:** {what}" if colon else note) for note in info["notes"] for place, colon, what in [note.partition(": ")])
    how = "In Stream HQ Lite, open **Setup**, press **Check for updates**, then **Update now**. Do it while you're not live and rewards are off. Your settings and designs stay."
    return {"username": "Stream HQ Lite", "avatar_url": icon, "allowed_mentions": {"parse": []}, "embeds": [{
        "title": ("Test: " if test else "") + f"Stream HQ Lite {info['version']} is out", "url": REPO, "color": 0xE6BD67, "description": "**What to look for**\n" + news[:3500],
        "thumbnail": {"url": icon},
        "fields": [{"name": "How to update", "value": how},
                   {"name": "New here?", "value": f"[Download the app]({REPO}/raw/main/download/Stream-HQ-Lite.zip)"}]}]}


def wait_until_out(version, minutes=10):
    """GitHub shows the old version for a few minutes after a push. Post once people can really get the new one."""
    end = time.time() + minutes * 60
    while time.time() < end:
        try:
            with urllib.request.urlopen(FEED, timeout=20) as reply:
                if json.load(reply).get("version") == version:
                    return
        except (OSError, ValueError):
            pass
        time.sleep(20)


def send(address, body):
    for _ in range(5):
        try:
            request = urllib.request.Request(address, json.dumps(body).encode(), {"Content-Type": "application/json", **AGENT})
            urllib.request.urlopen(request, timeout=20).close()
            return
        except urllib.error.HTTPError as error:
            if error.code != 429:  # 429 means wait a moment
                sys.exit(f"Discord refused the post (code {error.code}). Check the DISCORD_WEBHOOK secret.")
            time.sleep(min(60, float(error.headers.get("Retry-After") or 5)))
        except (OSError, ValueError, http.client.HTTPException):  # not sent again: it may have arrived, and one post too few beats two
            sys.exit("Discord could not be reached. Check the DISCORD_WEBHOOK secret.")
    sys.exit("Discord is too busy.")


def main():
    address, test = os.environ.get("DISCORD_WEBHOOK", "").strip(), os.environ.get("TEST") == "true"
    if not address:
        return print("No DISCORD_WEBHOOK secret yet, so nothing was sent.")
    with open("updates/latest.json", encoding="utf-8") as file:
        info = json.load(file)
    if not test:
        if before(os.environ.get("BEFORE", "")) == info["version"]:
            return print("The version did not change, so nothing was sent.")
        wait_until_out(info["version"])
    send(address, message(info, test))
    print("Posted.")


if __name__ == "__main__":
    main()
