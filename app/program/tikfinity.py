"""Listens to TikFinity Desktop's local event feed. Standard library only."""
import base64
import json
import os
import socket
import struct
import threading

HOST, PORT = "127.0.0.1", 21213
MAX_MESSAGE = 4_000_000


class Closed(OSError):
    pass


class WebSocket:
    def __init__(self, host, port, timeout=5):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.buffer = b""
        try:
            key = base64.b64encode(os.urandom(16)).decode()
            self.sock.sendall((f"GET / HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
            while b"\r\n\r\n" not in self.buffer:
                if len(self.buffer) > 65536:
                    raise Closed("Unexpected reply")
                self._fill()
            head, self.buffer = self.buffer.split(b"\r\n\r\n", 1)
            if b" 101 " not in head.split(b"\r\n", 1)[0] + b" ":
                raise Closed("That program is not TikFinity")
            # TikFinity can be silent for a long time, so quiet spells are answered with a ping.
            self.sock.settimeout(20)
        except BaseException:
            self.sock.close()
            raise

    def _fill(self):
        chunk = self.sock.recv(65536)
        if not chunk:
            raise Closed("Connection closed")
        self.buffer += chunk

    def _take(self, count):
        while len(self.buffer) < count:
            self._fill()
        data, self.buffer = self.buffer[:count], self.buffer[count:]
        return data

    def send(self, opcode, payload=b""):
        mask = os.urandom(4)
        body = bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload[:125]))
        self.sock.sendall(bytes((0x80 | opcode, 0x80 | len(body))) + mask + body)

    def messages(self):
        parts, waiting = [], False
        while True:
            if not self.buffer:
                try:
                    self._fill()
                except TimeoutError:
                    if waiting:
                        raise Closed("TikFinity stopped answering") from None
                    self.send(0x9)
                    waiting = True
                    continue
            waiting = False
            first, second = self._take(2)
            length = second & 0x7F
            if length == 126:
                length, = struct.unpack("!H", self._take(2))
            elif length == 127:
                length, = struct.unpack("!Q", self._take(8))
            if length > MAX_MESSAGE:
                raise Closed("Message too large")
            mask = self._take(4) if second & 0x80 else None
            payload = self._take(length)
            if mask:
                payload = bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))
            opcode = first & 0x0F
            if opcode == 0x8:
                raise Closed("TikFinity closed the connection")
            if opcode == 0x9:
                self.send(0xA, payload)
            elif opcode in (0x0, 0x1, 0x2):
                parts.append(payload)
                if first & 0x80:
                    data, parts = b"".join(parts), []
                    yield data.decode("utf-8", errors="replace")

    def close(self):
        self.sock.close()


class Listener(threading.Thread):
    """Calls on_event(kind, data) for each event and on_status(connected) when the link changes."""

    def __init__(self, on_event, on_status, host=HOST, port=PORT, retry=3):
        super().__init__(daemon=True, name="tikfinity")
        self.on_event, self.on_status = on_event, on_status
        self.host, self.port, self.retry = host, port, retry
        self.stopping = threading.Event()

    def run(self):
        while not self.stopping.is_set():
            link = None
            try:
                link = WebSocket(self.host, self.port)
                self.on_status(True)
                for text in link.messages():
                    if self.stopping.is_set():
                        return
                    try:
                        message = json.loads(text)
                    except ValueError:
                        continue
                    if isinstance(message, dict) and isinstance(message.get("data"), dict):
                        self.on_event(str(message.get("event", "")), message["data"])
            except OSError:
                pass
            finally:
                if link:
                    link.close()
                self.on_status(False)
            self.stopping.wait(self.retry)
