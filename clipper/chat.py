"""Anonymous read-only Twitch chat reader (IRC over TLS, justinfan login — no account, no posting)."""
import random
import socket
import ssl
import threading
import time


class TwitchChat(threading.Thread):
    HOST, PORT = "irc.chat.twitch.tv", 6697

    def __init__(self, channel, on_msg):
        super().__init__(daemon=True)
        self.channel = channel.lower()
        self.on_msg = on_msg
        self.connected = False
        self.stop_flag = False
        self.total = 0

    def run(self):
        while not self.stop_flag:
            try:
                raw = socket.create_connection((self.HOST, self.PORT), timeout=60)
                s = ssl.create_default_context().wrap_socket(raw, server_hostname=self.HOST)
                nick = f"justinfan{random.randint(10000, 99999)}"
                s.sendall(f"CAP REQ :twitch.tv/tags\r\nPASS SCHMOOPIIE\r\nNICK {nick}\r\nJOIN #{self.channel}\r\n".encode())
                self.connected = True
                buf = b""
                while not self.stop_flag:
                    data = s.recv(65536)
                    if not data:
                        break
                    buf += data
                    *lines, buf = buf.split(b"\r\n")
                    for ln in lines:
                        self._line(s, ln.decode("utf-8", "replace"))
            except (OSError, ssl.SSLError):
                pass
            self.connected = False
            time.sleep(5)

    def _line(self, s, ln):
        if ln.startswith("PING"):
            s.sendall(b"PONG :tmi.twitch.tv\r\n")
            return
        tags = {}
        if ln.startswith("@"):
            t, _, ln = ln.partition(" ")
            for kv in t[1:].split(";"):
                k, _, v = kv.partition("=")
                tags[k] = v
        if " PRIVMSG #" not in ln:
            return
        prefix, _, rest = ln.partition(" PRIVMSG #")
        _, _, text = rest.partition(" :")
        user = tags.get("display-name") or prefix.lstrip(":").split("!")[0]
        self.total += 1
        self.on_msg(time.time(), user, text)
