"""A pretend TikFinity and a pretend 7 Days to Die, answering the way the real ones do."""
import base64, hashlib, json, re, socketserver, struct, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class World:
    def __init__(self):
        self.entities, self.log, self.spot, self.health, self.next_id, self.loaded = {}, [], True, 100, 200, True
        self.known = ["zombieArlene", "zombieSteve", "zombieBoe", "zombieDarlene", "zombieBiker", "zombieDemolition", "animalZombieDog"]

    def run(self, command):
        self.log.append(command)
        word, *args = command.split(" ")
        if word == "listplayers":
            return (f"0. id=171, Tester, One, pos=(10.0, 60.0, 10.0), rot=(0.0, 90.0, 0.0), remote=False, health={self.health}, deaths=0, "
                    "zombies=0, players=0, score=0, level=1, pltfmid=x, crossid=y, ip=<unknown>, ping=0\nTotal of 1 in the game\n")
        if word == "listents":
            rows = [f"{n}. id={i}, [type=EntityZombie, name={name}, id={i}], pos=(12.0, 60.0, 12.0), rot=(0.0, 0.0, 0.0), lifetime=float.Max, remote=False, dead=False, health=100"
                    for n, (i, name) in enumerate(self.entities.items(), 1)]
            return "\n".join(rows + ["0. id=171, [type=EntityPlayerLocal, name=Tester, id=171], pos=(10.0, 60.0, 10.0), rot=(0, 0, 0), dead=False", f"Total of {len(rows) + 1} in the game\n"])
        if word == "spawnentity" and not args:
            return "help\nplayers:\n  171 - Tester\nentity numbers:\n" + "".join(f"  {i} - {n}\n" for i, n in enumerate(self.known, 1))
        if word == "spawnentity":
            if not self.spot:
                return "No spawn point found near player!\n"
            if args[1] not in self.known:
                return f"Entity '{args[1]}' not found\n"
            self.next_id += 1
            self.entities[self.next_id] = args[1]
            return f"Spawned {args[1]}\n"
        if word == "kill":
            self.entities.pop(int(args[0]), None)
            return "Gave 99999 damage to entity\n"
        if word == "giveself" and args[0] == "nope":
            return "Unknown itemname given\n"
        if word in ("giveself", "give", "givexp", "say", "spawnairdrop", "spawnwandering"):
            return ""
        return f"*** ERROR: unknown command '{word}'\n"


def game(world, token, port=0):
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            code, out = 200, b""
            if not world.loaded:
                code = 503
            elif self.path != "/api/command" or self.headers.get("X-SDTD-API-SECRET") != token or self.headers.get("X-SDTD-API-TOKENNAME") != "streamhqlite":
                code = 403
            else:
                out = world.run(body["command"]).encode()
            self.send_response(code); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)

        def log_message(self, *a):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class TikFinity(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True

    def __init__(self, port=0):
        self.clients = []
        super().__init__(("127.0.0.1", port), self.Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            head = b""
            while b"\r\n\r\n" not in head:
                head += self.request.recv(4096)
            key = re.search(rb"Sec-WebSocket-Key: (\S+)", head)[1]
            accept = base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
            self.request.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + accept + b"\r\n\r\n")
            self.server.clients.append(self.request)
            try:
                while self.request.recv(4096):
                    pass
            except OSError:
                pass

    def send(self, event, split=False, **data):
        raw = json.dumps(dict(event=event, data=data)).encode()
        def frame(op, body, fin=True):
            size = bytes([len(body)]) if len(body) < 126 else b"\x7e" + struct.pack("!H", len(body)) if len(body) < 65536 else b"\x7f" + struct.pack("!Q", len(body))
            return bytes([(0x80 if fin else 0) | op]) + size + body
        out = frame(1, raw[:20], False) + frame(9, b"hi") + frame(0, raw[20:]) if split else frame(1, raw)
        for client in self.clients:
            client.sendall(out)


def frame(text):
    body = text.encode()
    return b"\x81" + (bytes([len(body)]) if len(body) < 126 else b"\x7e" + struct.pack("!H", len(body))) + body


class Talker(socketserver.ThreadingTCPServer):
    """A WebSocket server that also hears what the app says. `greet` and `answer` decide what it sends back."""
    allow_reuse_address = daemon_threads = True

    def __init__(self, greet, answer=None, port=0):
        self.greet, self.answer, self.clients, self.heard = greet, answer, [], []
        super().__init__(("127.0.0.1", port), self.Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            head = b""
            while not head.endswith(b"\r\n\r\n"):
                head += self.rfile.readline()
            key = re.search(rb"Sec-WebSocket-Key: (\S+)", head)[1]
            accept = base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
            self.connection.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + accept + b"\r\n\r\n")
            self.server.clients.append(self.connection)
            self.connection.sendall(frame(json.dumps(self.server.greet())))
            try:
                while head := self.rfile.read(2):
                    size = head[1] & 127
                    if size == 126:
                        size, = struct.unpack("!H", self.rfile.read(2))
                    mask = self.rfile.read(4)
                    body = bytes(b ^ mask[i % 4] for i, b in enumerate(self.rfile.read(size)))
                    self.server.heard.append((head[0] & 15, body))
                    reply = self.server.answer and head[0] & 15 == 1 and self.server.answer(json.loads(body))
                    if reply:
                        self.connection.sendall(frame(json.dumps(reply)))
            except OSError:
                pass

    def send(self, message, client=-1):
        self.clients[client].sendall(frame(json.dumps(message)))


class Twitch:
    """Twitch's sign-in, API and event feed, as its documentation describes them."""
    def __init__(self):
        self.approved, self.access, self.refresh_code, self.stream, self.refused = False, "access-one", "refresh-one", None, ()
        self.asked, self.numbers, self.revoked = [], 0, []
        self.feed = Talker(lambda: dict(metadata=dict(message_type="session_welcome"), payload=dict(session=dict(id=f"s{len(self.feed.clients)}"))))
        fake = self

        class H(BaseHTTPRequestHandler):
            def answer(self, code, **body):
                raw = json.dumps(body).encode()
                self.send_response(code); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"])).decode()
                form = {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}
                if self.path == "/id/device":
                    return self.answer(200, device_code="dev", user_code="ABCD-EFGH", verification_uri="https://www.twitch.tv/activate?device-code=ABCDEFGH", interval=1, expires_in=1800) if form["client_id"] == "public" else self.answer(400, message="invalid client")
                if self.path == "/id/token" and "device_code" in form:
                    return self.answer(200, access_token=fake.access, refresh_token=fake.refresh_code) if fake.approved else self.answer(400, message="authorization_pending")
                if self.path == "/id/token":
                    if form["refresh_token"] != fake.refresh_code:
                        return self.answer(400, message="Invalid refresh token")
                    fake.numbers += 1
                    fake.access, fake.refresh_code = f"access-new{fake.numbers}", f"refresh-new{fake.numbers}"
                    return self.answer(200, access_token=fake.access, refresh_token=fake.refresh_code)
                if self.path == "/id/revoke":
                    fake.revoked.append(form["token"])
                    return self.answer(200)
                if self.headers["Authorization"] != f"Bearer {fake.access}":
                    return self.answer(401)
                body = json.loads(raw)
                fake.asked.append(body)
                self.answer(403 if body["type"] in fake.refused else 202)

            def do_GET(self):
                if self.path == "/id/validate":
                    good = self.headers["Authorization"] == f"OAuth {fake.access}"
                    return self.answer(200, user_id="42", login="nova_live") if good else self.answer(401)
                if self.headers["Authorization"] != f"Bearer {fake.access}":
                    return self.answer(401)
                self.answer(200, data=[fake.stream] if fake.stream else [])

            def log_message(self, *a):
                pass
        self.web = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.web.serve_forever, daemon=True).start()

    def event(self, kind, key=None, **event):
        self.numbers += 1
        self.feed.send(dict(metadata=dict(message_type="notification", message_id=key or f"m{self.numbers}"), payload=dict(subscription=dict(type=kind), event=event)))

    def close(self):
        for server in (self.web, self.feed):
            server.shutdown(); server.server_close()
