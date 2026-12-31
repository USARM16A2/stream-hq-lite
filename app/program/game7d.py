"""Talks to an unmodded 7 Days to Die.

Local world: the game's own built-in web service, switched on with Steam launch options.
Dedicated server: the server's Telnet console.
"""
import json
import math
import random
import re
import socket
import time
import urllib.error
import urllib.request

from addons import Failed, Hold, Uncertain

TOKEN_NAME = "streamhqlite"
RANDOM_ZOMBIES = ("zombieArlene", "zombieSteve", "zombieBoe", "zombieDarlene", "zombieBiker")
WEAPONS = (
    ("gunHandgunT1Pistol", "ammo9mmBulletBall"), ("gunHandgunT3SMG5", "ammo9mmBulletBall"),
    ("gunHandgunT2Magnum44", "ammo44MagnumBulletBall"), ("gunHandgunT3DesertVulture", "ammo44MagnumBulletBall"),
    ("gunShotgunT1DoubleBarrel", "ammoShotgunShell"), ("gunShotgunT2PumpShotgun", "ammoShotgunShell"),
    ("gunShotgunT3AutoShotgun", "ammoShotgunShell"), ("gunRifleT1HuntingRifle", "ammo762mmBulletBall"),
    ("gunRifleT2LeverActionRifle", "ammo762mmBulletBall"), ("gunRifleT3SniperRifle", "ammo762mmBulletBall"),
    ("gunMGT1AK47", "ammo762mmBulletBall"), ("gunMGT2TacticalAR", "ammo762mmBulletBall"),
    ("gunMGT3M60", "ammo762mmBulletBall"),
)
ACTIONS = {
    "spawn:random": "Random zombies", "spawn:animalZombieDog": "Zombie dogs",
    "spawn:zombieDemolition": "Demolisher", "spawn:animalDireWolf": "Dire wolf",
    "spawn:zombieArlene": "Arlene zombies", "spawn:zombieSteve": "Steve zombies", "spawn:zombieBiker": "Biker zombies",
    "horde": "Wandering horde", "airdrop": "Air drop", "weapon": "Random weapon + 100 ammo",
    "item:medicalFirstAidBandage": "First aid bandage", "item:ammo9mmBulletBall": "9mm rounds",
    "item:ammo762mmBulletBall": "7.62mm rounds", "item:ammoShotgunShell": "Shotgun shells",
    "xp": "Bonus XP", "clear": "Clear nearby zombies",
}
NAME = re.compile(r"[A-Za-z0-9_]{1,80}")
MAX_AMOUNT = {"xp": 100000, "weapon": 3, "horde": 3, "airdrop": 3, "clear": 1}


def valid_action(action):
    return action in ACTIONS or bool(re.fullmatch(r"(?:spawn|item):[A-Za-z0-9_]{1,80}", action))


def label(action, amount=1):
    text = ACTIONS.get(action) or action.split(":", 1)[-1]
    if action == "xp":
        return f"{amount:,} bonus XP"
    return f"{amount} x {text}" if amount > 1 else text


def launch_options(settings):
    return (f"-WebDashboardEnabled=true -WebDashboardPort={settings['port']} "
            f"-webapitokenname={TOKEN_NAME} -webapitokensecret={settings['token']}")


class LocalWorld:
    dedicated = False

    def __init__(self, settings):
        self.url = f"http://127.0.0.1:{settings['port']}/api/command"
        self.token = settings["token"]
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def command(self, text):
        request = urllib.request.Request(
            self.url, json.dumps({"command": text, "format": "raw"}).encode(),
            {"Content-Type": "application/json", "X-SDTD-API-TOKENNAME": TOKEN_NAME, "X-SDTD-API-SECRET": self.token})
        try:
            with self.opener.open(request, timeout=8) as reply:
                output = reply.read(2_000_000).decode("utf-8", errors="replace")
        except urllib.error.HTTPError as error:
            error.close()
            if error.code == 503:
                raise Hold("The world is still loading.") from None
            if error.code in (401, 403):
                raise Hold("The game refused the link. Copy the launch options into Steam again, then restart the game.") from None
            raise Hold(f"Something else is answering on the game's port (code {error.code}).") from None
        except urllib.error.URLError as error:
            if isinstance(error.reason, ConnectionRefusedError):
                raise Hold("Waiting for the game. Start 7 Days to Die and load your world.") from None
            if isinstance(error.reason, TimeoutError):
                raise Uncertain("The game did not answer in time.") from None
            raise Hold(f"Can't reach the game: {error.reason}") from None
        except (OSError, ValueError) as error:
            raise Uncertain(f"The game's answer was cut off: {error or type(error).__name__}") from None
        return check(output)

    def close(self):
        pass


class Server:
    dedicated = True

    def __init__(self, settings):
        self.settings = settings
        self.sock = None

    def _read(self, quiet, limit, until=None):
        data, deadline = b"", time.monotonic() + limit
        while time.monotonic() < deadline and len(data) < 2_000_000:
            self.sock.settimeout(max(0.05, min(quiet, deadline - time.monotonic())))
            try:
                chunk = self.sock.recv(65536)
            except TimeoutError:
                if until is None:
                    break
                continue
            if not chunk:
                break
            data += chunk
            if until and any(mark in data for mark in until):
                break
        return data.decode("utf-8", errors="replace")

    def _open(self):
        host, port = self.settings["server_host"], int(self.settings["server_port"])
        try:
            self.sock = socket.create_connection((host, port), timeout=3)
            ready, ask = b"to end session.", b"enter password:"
            banner = self._read(1, 4, (ready, ask))
            if ask.decode() in banner:
                self.sock.sendall((self.settings["server_password"] + "\r\n").encode())
                banner = self._read(1, 4, (ready, b"incorrect"))
            if ready.decode() not in banner:
                self.close()
                raise Hold("The server refused the console password." if "incorrect" in banner or not banner
                           else "That is not a 7 Days to Die server console.")
        except OSError as error:
            self.close()
            raise Hold(f"Can't reach the server console: {error}") from None

    def command(self, text):
        if self.sock is None:
            self._open()
        try:
            self.sock.sendall((text + "\r\n").encode())
            output = self._read(0.4, 6)
        except OSError as error:
            self.close()
            raise Uncertain(f"The server link dropped: {error}") from None
        if not output:
            self.close()
            raise Uncertain("The server did not answer.")
        return check(output)

    def close(self):
        if self.sock:
            self.sock.close()
        self.sock = None


def check(output):
    held = re.match(r"HOLD: ([^\[\r\n]{1,200})", output)  # joined a friend's world: their game says wait, and why
    if held:
        raise Hold(held[1].strip())
    if "*** ERROR: unknown command" in output:
        raise Failed("This version of the game doesn't have that command.")
    if "can only be executed when a game is started" in output:
        raise Hold("Load a world first.")
    if "*** ERROR" in output:
        raise Failed(output[output.index("*** ERROR"):].splitlines()[0][:200])
    return output


class Game:
    """One rewards link. Every reward goes through deliver()."""

    def __init__(self, settings, sleep=time.sleep):
        self.settings = settings
        self.link = (Server if settings["mode"] == "server" else LocalWorld)(settings)
        self.sleep = sleep

    def close(self):
        self.link.close()

    def ask(self, text):
        """A question that changes nothing, so a lost answer is simply asked again later."""
        try:
            return self.link.command(text)
        except Uncertain as error:
            raise Hold(str(error)) from None

    def player(self):
        rows = re.findall(r"(?m)^\d+\. id=(-?\d+), (.*?), pos=\(([^)]*)\), rot=.*?remote=(\w+), health=(-?\d+)",
                          self.ask("listplayers"))
        if self.link.dedicated:
            wanted = self.settings["player"].strip().casefold()
            row = next((r for r in rows if r[1].casefold() == wanted), None)
            missing = f"{self.settings['player'] or 'Your player'} is not on the server."
        else:
            row = next((r for r in rows if r[3].casefold() == "false"), None)
            missing = "Waiting for you to spawn into the world."
        if not row:
            raise Hold(missing)
        position = tuple(float(value) for value in row[2].split(","))
        return dict(id=int(row[0]), name=row[1], position=position, health=int(row[4]))

    def hostiles(self):
        found = []
        for line in re.findall(r"(?m)^\d+\. id=-?\d+,.*$", self.ask("listents")):
            if "dead=true" in line.casefold() or not re.search(
                    r"type=Entity(?:Zombie|Enemy|Vulture)|name=(?:zombie|animalZombie|animalDireWolf)", line, re.I):
                continue
            pose = re.search(r"pos=\(([^)]*)\)", line)
            identity = int(re.search(r"id=(-?\d+)", line)[1])
            found.append((identity, tuple(float(v) for v in pose[1].split(",")) if pose else None))
        return found

    def creatures(self):
        """Every creature this copy of the game can spawn."""
        _, marker, tail = self.ask("spawnentity").partition("entity numbers:")
        return re.findall(r"(?m)^\s*\d+ - ([A-Za-z0-9_]+)", tail) if marker else []

    def deliver(self, action, amount, _sender=""):
        """Send one reward. Returns how many of `amount` are done; the caller keeps the rest waiting."""
        player = self.player()
        if player["health"] <= 0:
            raise Hold("Waiting for you to respawn.")
        if action.startswith("spawn:"):
            return self.spawn(action.split(":", 1)[1], amount, player)
        if action == "weapon":
            steps = []
            for _ in range(amount):
                weapon, ammo = random.choice(WEAPONS)
                steps += [lambda w=weapon: self.give(player, w, 1), lambda a=ammo: self.give(player, a, 100)]
            self.all_of(steps)
        elif action.startswith("item:"):
            self.give(player, action.split(":", 1)[1], amount)
        elif action == "xp":
            self.expect(self.link.command(f"givexp {player['id']} {amount}"), "not found", "must be")
        elif action in ("airdrop", "horde"):
            text = "spawnairdrop" if action == "airdrop" else "spawnwandering h"
            self.all_of([lambda: self.link.command(text)] * amount)
        elif action == "clear":
            near = [i for i, spot in self.hostiles() if spot and math.dist(spot, player["position"]) <= 100]
            self.all_of([lambda i=i: self.link.command(f"kill {i}") for i in near])
        else:
            raise Failed("Unknown reward.")
        return amount

    @staticmethod
    def all_of(steps):
        """Once the first step has happened, a hold-up must not cause the whole reward to be sent again."""
        for number, step in enumerate(steps):
            try:
                step()
            except Hold as error:
                if number:
                    raise Uncertain(f"Only part of it was sent. {error}") from None
                raise

    @staticmethod
    def expect(output, *problems):
        for problem in problems:
            if problem in output:
                raise Failed(output.strip().splitlines()[-1][:200])

    def give(self, player, item, count):
        if self.link.dedicated:
            output = self.link.command(f"give {player['id']} {item} {count}")
        else:
            # Dropping makes one bag per item, so bigger stacks always go into the backpack.
            backpack = self.settings.get("backpack", True) or count > 5
            output = self.link.command(f"giveself {item} 3 {count} {'true' if backpack else 'false'}")
        self.expect(output, "Unknown itemname", "Item not found", "not found")

    def spawn(self, kind, amount, player):
        room = int(self.settings["max_alive"]) - len(self.hostiles())
        if room < 1:
            raise Hold("Waiting for room: the zombie limit is reached.")
        done = 0
        target = player["id"] if self.link.dedicated else 0
        # One at a time, so the count stays right if the game runs out of room part-way.
        for _ in range(min(amount, room, int(self.settings["wave"]))):
            try:
                output = self.link.command(f"spawnentity {target} "
                                           f"{random.choice(RANDOM_ZOMBIES) if kind == 'random' else kind} 1")
            except Uncertain:
                return done + 1  # it may have arrived: count it, never send it twice
            except Hold:
                if done:
                    return done
                raise
            if "No spawn point" in output:
                if done:
                    return done
                raise Hold("No open ground near you (base or trader). Rewards are waiting until you step outside.")
            if "Spawned" not in output:
                raise Failed(output.strip().splitlines()[-1][:200] if output.strip() else "The game gave no answer.")
            done += 1
        return done

    def say(self, message):
        message = re.sub(r'["\[\]\x00-\x1f\x7f]', "", message)[:180]
        if message.strip():
            self.link.command(f'say "{message}"')
