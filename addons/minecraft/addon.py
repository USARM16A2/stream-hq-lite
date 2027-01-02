"""Minecraft (Java): rewards through the remote console (RCON) that every Minecraft server has. No mod is needed.

Port and password are read from the server's own server.properties, so they are never typed or kept twice. Which server
that is stands in options.txt, in the folder Minecraft next to Stream HQ Lite's settings. world.py makes and runs a private one.
"""
import importlib.util
import random
import re
import socket
import struct
import time
import unicodedata
from pathlib import Path

from addons import Failed, Hold, Uncertain

_spec = importlib.util.spec_from_file_location(__name__ + "_world", Path(__file__).with_name("world.py"))  # read again together with this file
world = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(world)
read_lines = world.read_lines

TAG = "streamhq"  # on everything this add-on spawns, so the limit counts only those
MONSTERS = ("zombie", "skeleton", "spider", "creeper")
WEATHER_SECONDS = 120
LINK = re.compile(r"https?://|www\.|\b[\w-]+\.(?:com|net|org|gg|tv|io|co|me|ly|link|shop|xyz|live|store|ru)\b", re.I)
WAVE = 5  # most spawns in one go; the rest stays waiting
NO_SERVER = "There is no Minecraft world yet. Press Make my world on the Live tab."


def quoted(text):
    """Viewer text as a quoted Minecraft string in plain ASCII. Nothing in it can end the string or start a command."""
    out = ""
    for c in "".join(c if c.isprintable() else " " for c in str(text)):
        out += c if c.isascii() and c not in '"\\' else f"\\u{ord(c):04x}" if ord(c) < 65536 else f"\\U{ord(c):08x}"
    return f'"{out}"'


def plain(text):
    """Fancy letters become normal ones and emoji go, because Minecraft's chat can't draw many of them."""
    kept = "".join(" " if unicodedata.category(c) == "Cc" else c for c in unicodedata.normalize("NFKC", str(text))
                   if ord(c) < 0x10000 and unicodedata.category(c) not in ("Cf", "Cs", "Co", "Cn", "So") and c not in "\ufe0e\ufe0f\u00a7")
    return " ".join(kept.split())


def chat_line(have, platform, name, text):
    """One message as the game's text, or nothing when it shouldn't be shown."""
    who, said = plain(name), plain(text)
    if not said or said.startswith("!") and have.get("chat_commands") != "on":
        return ""
    whole = f"{who} \n {said}".casefold()  # the filters see all of it, not only the part that fits
    if LINK.search(whole) or any(re.search(rf"(?<!\w){re.escape(word.strip())}(?!\w)", whole) for word in have.get("chat_hide", "").split(",") if word.strip()):
        return ""
    parts = [f'{{text:{quoted(f"[{platform}] ")},color:"gray"}}'] if platform else []
    return f'["",{",".join(parts + [f"{{text:{quoted((who[:24] or "Viewer") + ": ")},color:\"gold\"}}", f"{{text:{quoted(said[:160])},color:\"white\"}}"])}]'


class Console:
    """The server's remote console. Packets: length, id, type, text, two zero bytes; numbers are little-endian."""

    def __init__(self, host, port, password):
        self.number = 1
        try:
            self.sock = socket.create_connection((host, port), timeout=3)
        except OSError:
            raise Hold("Your Minecraft world isn't open. Start it first.") from None
        try:
            self.send(3, password)
            while True:
                number, kind, _ = self.receive()
                if kind == 2:
                    break
        except (OSError, struct.error, ValueError):
            self.close()
            raise Hold("The Minecraft server isn't answering yet.") from None
        if number == -1:
            self.close()
            raise Hold("The Minecraft server refused the password. Restart the server, so it uses what is in server.properties.")

    def send(self, kind, text):
        body = struct.pack("<ii", self.number, kind) + text.encode() + b"\0\0"
        self.sock.sendall(struct.pack("<i", len(body)) + body)

    def exactly(self, size):
        data = b""
        while len(data) < size:
            if time.monotonic() > self.deadline:
                raise TimeoutError("no answer in time")
            chunk = self.sock.recv(size - len(data))
            if not chunk:
                raise ConnectionError("the connection was closed")
            data += chunk
        return data

    def receive(self):
        self.sock.settimeout(5)
        self.deadline = time.monotonic() + 6
        size, = struct.unpack("<i", self.exactly(4))
        if not 10 <= size <= 8192:
            raise ValueError("not a Minecraft console")
        data = self.exactly(size)
        return *struct.unpack("<ii", data[:8]), data[8:-2].decode("utf-8", errors="replace")

    def command(self, text):
        self.number += 1
        self.send(2, text)
        while True:
            number, _, answer = self.receive()
            if number == self.number:
                return answer.strip()

    def close(self):
        self.sock.close()


class Panel:
    """The world's own buttons on the Live tab. They work while rewards are off too."""

    def __init__(self, folder):
        self.link = Link(folder)
        self.world = world.World(folder.parents[1] / "Minecraft", self.ask)
        self.press, self.talk, self.name, self.again = self.world.press, Link(folder), "", 0  # talk: a line of its own, so chat and rewards don't wait for each other

    def state(self):
        try:
            have = self.link.choices()
        except Hold:
            have = {}
        return self.world.state() | dict(options=[
            dict(id="chat", label="Show viewers' chat in Minecraft's chat", value=have.get("chat") == "on"),
            *([dict(id="chat_commands", label="Also show !commands", value=have.get("chat_commands") == "on"),
               dict(id="chat_hide", label="Never show these words or names (commas between)", value=have.get("chat_hide", ""))] if have.get("chat") == "on" else [])])

    def set(self, option, value):
        if option not in ("chat", "chat_commands", "chat_hide"):
            raise Failed("That option isn't there.")
        if option == "chat_hide":
            value = ", ".join(sorted({" ".join(word.split()).casefold()[:60] for word in str(value).split(",")} - {""}))
        else:
            value = "on" if value is True else "off"
        self.link.options.parent.mkdir(parents=True, exist_ok=True)
        world.set_line(self.link.options, option, value)
        if option == "chat":
            self.talk.close()

    def chat(self, rows):
        """Viewers' messages in the game's own chat. Only the player sees them, and anyone watching the game's picture."""
        try:
            have = self.link.choices()
        except Hold:
            return
        lines = [x for x in (chat_line(have, *row) for row in rows) if x] if have.get("chat") == "on" else []
        if not lines or time.monotonic() < self.again:
            return
        try:
            self.name = self.name or self.talk.player()
            for text in lines:
                if "No player" in self.talk.do(f"tellraw {self.name} {text}"):
                    self.name = ""
                    break
        except (Hold, Uncertain):  # nobody is playing, so there is nobody to read it
            self.talk.close()
            self.name, self.again = "", time.monotonic() + 5

    def close(self):
        self.talk.close()
        self.world.close()

    def ask(self, text):
        try:
            return self.link.do(text)
        finally:
            self.link.close()


class Link:
    def __init__(self, folder):
        self.options = folder.parents[1] / "Minecraft" / "options.txt"
        self.console = None

    def status(self):
        player = self.player()
        return f"Connected to Minecraft. Playing as {player}."

    def close(self):
        if self.console:
            self.console.close()
        self.console = None

    # ---------- the connection ----------
    def choices(self):
        try:
            return read_lines(self.options)
        except OSError:
            raise Hold(NO_SERVER) from None

    def connect(self):
        place = self.choices().get("server_folder", "")
        if not place:
            raise Hold(NO_SERVER)
        try:
            server = read_lines(self.options.parent / place / "server.properties")
        except OSError:
            raise Hold(f"There is no server.properties in {place}. Make the world again.") from None
        password = re.sub(r"\\(.)", r"\1", server.get("rcon.password", ""))
        if server.get("enable-rcon") != "true" or not password:
            raise Hold("The server's remote console is off. In server.properties set enable-rcon=true and a rcon.password, then restart the server.")
        host = server.get("server-ip", "")
        port = server.get("rcon.port", "25575")
        self.console = Console("127.0.0.1" if host in ("", "0.0.0.0") else host, int(port) if port.isdigit() else 25575, password)

    def do(self, text):
        """Something that changes the game. If the answer is lost, it may have happened."""
        if not self.console:
            self.connect()
        try:
            return self.console.command(text)
        except (OSError, ValueError, struct.error) as error:
            self.close()
            raise Uncertain(f"The Minecraft server's answer was lost: {error}") from None

    def ask(self, text):
        """A question that changes nothing, so a lost answer is simply asked again later."""
        try:
            return self.do(text)
        except Uncertain as error:
            raise Hold(str(error)) from None

    # ---------- the game ----------
    def player(self):
        answer = self.ask("list")
        names = re.search(r"players online:(.*)", answer, re.S)
        if not names:
            raise Hold("The Minecraft server is still starting.")
        online = [n.strip() for n in names[1].split(",") if re.fullmatch(r"\w{1,16}", n.strip(), re.A)]
        wanted = self.choices().get("player", "").casefold()
        if wanted:
            online = [n for n in online if n.casefold() == wanted]
        if not online:
            raise Hold("Waiting for you to join your Minecraft world.")
        if len(online) > 1:
            raise Hold(f"More than one player is on the server. Write player=YourName in {self.options}.")
        return online[0]

    def deliver(self, action, amount, sender=""):
        player = self.player()
        health = re.search(r"(-?[\d.]+)f\s*$", self.ask(f"data get entity {player} Health"))
        if not health:
            raise Hold("Waiting for you to join your Minecraft world.")
        if float(health[1]) <= 0:
            raise Hold("Waiting for you to respawn.")
        what, _, key = action.partition(":")
        if what == "spawn":
            return self.spawn(player, key, amount, sender)
        if what == "item":
            self.expect(self.do(f"give {player} minecraft:{key} {amount}"), "Gave ")
        elif what == "weather":
            self.expect(self.do(f"weather {key} {amount * WEATHER_SECONDS}s"), "Set the weather")
        else:
            raise Failed("Unknown reward.")
        return amount

    @staticmethod
    def expect(answer, good):
        if "No player was found" in answer or "No entity was found" in answer:
            raise Hold("Waiting for you to join your Minecraft world.")
        if good not in answer:
            raise Failed(answer.splitlines()[0][:200] if answer else "The game gave no answer.")

    def spawn(self, player, kind, amount, sender):
        count = re.search(r"count: (\d+)", self.ask(f"execute if entity @e[tag={TAG}]"), re.I)
        most = self.choices().get("most_mobs", "")
        room = (int(most) if most.isdigit() else 25) - (int(count[1]) if count else 0)
        if room < 1:
            raise Hold("Waiting for room: too many of the viewers' mobs are still alive.")
        name = " ".join(str(sender).split())[:40]
        data = f'{{Tags:["{TAG}"]' + (f",CustomName:{quoted(name)},CustomNameVisible:1b" if name else "") + "}"
        done, search = 0, True
        for _ in range(min(amount, room, WAVE)):
            mob = random.choice(MONSTERS) if kind == "random" else kind
            try:
                search = search and self.near(player, mob, data)
                if not search:  # no open spot found: where the player stands is always open
                    answer = self.do(f"execute at {player} run summon minecraft:{mob} ~ ~ ~ {data}")
                    if not answer and "Peaceful" in self.ask("difficulty"):  # the game stays silent about it
                        raise Hold("The world is set to Peaceful, so monsters can't spawn.")
                    self.expect(answer, "Summoned")
            except Uncertain:
                return done + 1  # it may have arrived: count it, never send it twice
            except (Hold, Failed):
                if done:
                    return done
                raise
            done += 1
        return done

    def near(self, player, mob, data):
        """Summon on open, solid ground a few blocks away. The game checks the spot and summons in one command."""
        free = "if block ~ {0} ~ #minecraft:replaceable unless block ~ {0} ~ minecraft:water unless block ~ {0} ~ minecraft:lava"
        for _ in range(6):
            x, z = (random.choice((-1, 1)) * random.randint(2, 6) for _ in "xz")
            for y in (0, 1, -1, 2, -2):
                answer = self.do(f"execute at {player} align xyz positioned ~{x + .5} ~{y} ~{z + .5} {free.format('~')} {free.format('~1')} "
                                 f"unless block ~ ~-1 ~ #minecraft:replaceable run summon minecraft:{mob} ~ ~ ~ {data}")
                if answer:  # empty means the spot was no good
                    self.expect(answer, "Summoned")
                    return True
        return False

    def say(self, message):
        self.do(f"tellraw {self.player()} {{text:{quoted(str(message)[:180])},color:\"gold\"}}")
