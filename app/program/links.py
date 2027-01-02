"""Opens outside links where the user wants them. The app's own window belongs to Edge or Chrome, so a link opened from
inside it would land in that browser, whatever the user's default is."""
import os
import re
import urllib.parse
import webbrowser

HOSTS = {"discord.gg", "discord.com", "github.com", "streamer.bot", "twitch.tv", "www.twitch.tv", "www.minecraft.net"}  # the only places the app links to


def discord_installed():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"discord\shell\open\command") as key:
            return bool(winreg.QueryValueEx(key, "")[0])
    except (ImportError, OSError):
        return False


def in_discord(url):
    """The same invite, for the Discord program itself."""
    invite = re.fullmatch(r"https://(?:discord\.gg|discord\.com/invite)/([\w-]+)", url)
    return f"discord://-/invite/{invite[1]}" if invite else ""


def show(url):
    parts = urllib.parse.urlsplit(str(url))
    if parts.scheme != "https" or parts.netloc not in HOSTS:
        raise ValueError("That link isn't one of the app's own.")
    app = in_discord(url)
    if app and discord_installed():
        try:
            return os.startfile(app)
        except OSError:
            pass  # removed, but still listed: the browser it is
    webbrowser.open(url)
