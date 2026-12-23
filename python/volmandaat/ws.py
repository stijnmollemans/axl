"""Volmandaat over a WebSocket (RFC 6455): the same encrypted channel, where only web traffic gets through.

    from volmandaat import ws
    conn = ws.connect("wss://office.example/.well-known/axl", signer, expect_peer=device_key)
    ws.serve("127.0.0.1", 7401, signer, KeyPair(), handler)

One binary WebSocket message holds what one frame holds on TCP, without the 2-byte length. The
handshake, hello, tickets, security modes and rights are those of volmandaat.link (SPEC §7.3): the
WebSocket carries the channel and is not trusted with anything. A reverse proxy in between, or
whoever ends the TLS of wss, sees sizes and times and no content, and cannot change a message.

serve() speaks plain HTTP. Keep it on the loopback address behind a web server that does TLS, or
let it face the network as it is: what matters is protected by the channel inside.

Standard library only. Not here: compression, the HTTP POST binding, Volmandaat inside a web page.

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import base64
import binascii
import functools
import hashlib
import hmac
import os
import re
import socket
import ssl
import threading
import time
import urllib.parse

from . import link
from .link import LinkError

PATH = "/.well-known/axl"
PROTOCOL = "axl.v1"
MAX_HEAD = 8192        # bytes of an HTTP request or answer, up to the empty line
MAX_HEADERS = 64
MAX_MESSAGE = link.MAX_FRAME
MAX_FRAGMENTS = 256    # pieces one message may arrive in (a proxy may cut it up)
MAX_CONTROL = 50       # ping, pong and close frames accepted in CONTROL_WINDOW seconds
CONTROL_WINDOW = 10
_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_TOKEN = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+\Z")
_REASON = {400: "Bad Request", 403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed", 426: "Upgrade Required"}


def accept_key(key):
    """Sec-WebSocket-Accept for a Sec-WebSocket-Key."""
    return base64.b64encode(hashlib.sha1(key.encode("ascii") + _GUID, usedforsecurity=False).digest()).decode("ascii")


def _xor(data, mask):
    n = len(data)
    key = (mask * (n // 4 + 1))[:n]
    return (int.from_bytes(data, "big") ^ int.from_bytes(key, "big")).to_bytes(n, "big")


class WebSocket:
    """An open WebSocket in the place of a TCP socket: volmandaat.link sends and receives whole messages
    with send_message and recv_message, and uses settimeout and close as on a socket.

    client: True on the side that opened it (which masks what it sends). rest: bytes that came in
    together with the end of the HTTP exchange."""

    def __init__(self, sock, client, rest=b""):
        self.sock, self.client = sock, client
        self._buf = bytearray(rest)
        self._lock = threading.Lock()  # a pong must not land inside a message of another thread
        self._pong = None              # the ping that still has to be answered
        self._control, self._since = 0, 0.0
        self._closed = False

    def settimeout(self, seconds):
        self.sock.settimeout(seconds)

    # ---- sending ----------------------------------------------------------------------------

    def _frame(self, op, data):
        bit, n = 0x80 if self.client else 0, len(data)
        head = bytes([0x80 | op, bit | n]) if n < 126 else bytes([0x80 | op, bit | 126]) + n.to_bytes(2, "big")
        if not self.client:
            return head + data
        mask = os.urandom(4)
        return head + mask + _xor(data, mask)

    def send_message(self, *messages):
        for data in messages:
            if len(data) > MAX_MESSAGE:
                raise LinkError("message too large for one WebSocket message")
        with self._lock:
            self.sock.sendall(b"".join(self._frame(2, data) for data in messages))
        self._answer_ping()

    def _answer_ping(self):
        """Answer the last ping, unless another thread is sending: that one does it when it is done, so
        that whoever receives never waits for a peer that does not read."""
        while self._pong is not None and self._lock.acquire(blocking=False):
            try:
                data, self._pong = self._pong, None
                if data is not None:
                    self.sock.sendall(self._frame(10, data))
            finally:
                self._lock.release()

    # ---- receiving --------------------------------------------------------------------------

    def _take(self, n, deadline):
        while len(self._buf) < n:
            self._buf += _read(self.sock, deadline)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def _fail(self, code, text):
        """A peer that breaks the protocol: say so with a close code and end the connection."""
        self.close(code)
        raise LinkError(f"WebSocket: {text}")

    def alive(self):
        """Is the connection still open, as far as can be seen without waiting? Answers pings and sees
        a goodbye that came in meanwhile. Only for a moment in which no other thread receives."""
        if self._closed:
            return False
        try:
            before = self.sock.gettimeout()
            self.sock.settimeout(0)
            try:
                while len(self._buf) <= MAX_MESSAGE:
                    chunk = self.sock.recv(65536)
                    if not chunk:
                        return False
                    self._buf += chunk
            except (BlockingIOError, ssl.SSLWantReadError):
                pass
            finally:
                self.sock.settimeout(before)
            # control frames that are complete; a message stays where it is for recv_message
            while len(self._buf) >= 2 and self._buf[0] & 0x08 \
                    and len(self._buf) >= 2 + (self._buf[1] & 0x7F) + (0 if self.client else 4):
                self._on_control(*self._read_frame(None, 0)[1:])
        except (OSError, ValueError, LinkError):
            return False
        return True

    def recv_message(self, deadline=None):
        """The next binary message. Pings are answered on the way."""
        message, started, pieces = bytearray(), False, 0
        while True:
            fin, op, data = self._read_frame(deadline, len(message))
            if op >= 8:
                self._on_control(op, data)
                continue
            if op == 1:
                self._fail(1003, "text message")
            if (op == 2) == started:
                self._fail(1002, "message pieces out of order")
            started, pieces = True, pieces + 1
            message += data
            if fin:
                return bytes(message)
            if pieces >= MAX_FRAGMENTS:
                self._fail(1008, "message in too many pieces")

    def _read_frame(self, deadline, had):
        """(last piece?, type, content) of the next frame. had: bytes of its message that came before."""
        b0, b1 = self._take(2, deadline)
        fin, op, n = b0 & 0x80, b0 & 0x0F, b1 & 0x7F
        if b0 & 0x70:
            self._fail(1002, "reserved bits are set")
        if bool(b1 & 0x80) == self.client:  # a client masks every frame, a server none
            self._fail(1002, "frame with the wrong masking")
        if op >= 8 and (not fin or n > 125):
            self._fail(1002, "malformed control frame")
        if op not in (0, 1, 2, 8, 9, 10):
            self._fail(1002, "unknown frame type")
        if n == 127:  # more than 16 bits of length: more than any Volmandaat message
            self._fail(1009, "message too large")
        if n == 126:
            n = int.from_bytes(self._take(2, deadline), "big")
            if n < 126:
                self._fail(1002, "length not in its shortest form")
        if had + n > MAX_MESSAGE and op < 8:
            self._fail(1009, "message too large")
        mask = b"" if self.client else self._take(4, deadline)
        data = self._take(n, deadline)
        if mask:
            data = _xor(data, mask)
        return bool(fin), op, data

    def _on_control(self, op, data):
        now = time.monotonic()
        if now - self._since > CONTROL_WINDOW:
            self._control, self._since = 0, now
        self._control += 1
        if self._control > MAX_CONTROL:
            self._fail(1008, "too many control frames")
        if op == 8:
            self.close()
            raise LinkError("connection closed")
        if op == 9:
            self._pong = data
            self._answer_ping()

    def close(self, code=1000):
        """Say goodbye if that is possible at once, then close."""
        if self._closed:
            return
        self._closed = True
        if self._lock.acquire(blocking=False):
            try:
                self.sock.settimeout(1)
                self.sock.sendall(self._frame(8, code.to_bytes(2, "big")))
            except (OSError, ValueError):
                pass
            finally:
                self._lock.release()
        self.sock.close()


# ---- the HTTP exchange before it ------------------------------------------------------------

def _read(sock, deadline):
    if deadline is not None:  # one deadline for the whole exchange, not per read
        left = deadline - time.monotonic()
        if left <= 0:
            raise LinkError("timed out")
        sock.settimeout(left)
    chunk = sock.recv(65536)
    if not chunk:
        raise LinkError("connection closed")
    return chunk


class _Refused(Exception):
    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.status = status


def _head(sock, deadline):
    """Read an HTTP head. Returns (first line, {name: [values]}, bytes that came after it)."""
    buf = bytearray()
    while True:
        end = buf.find(b"\r\n\r\n")
        if end >= 0:
            break
        if len(buf) > MAX_HEAD:
            raise _Refused(400)
        buf += _read(sock, deadline)
    lines = bytes(buf[:end]).decode("latin-1").split("\r\n")
    if end > MAX_HEAD or len(lines) > MAX_HEADERS + 1:
        raise _Refused(400)
    headers = {}
    for line in lines[1:]:
        name, colon, value = line.partition(":")
        if not colon or not _TOKEN.match(name) or re.search(r"[\x00-\x08\x0a-\x1f\x7f]", value):
            raise _Refused(400)
        headers.setdefault(name.lower(), []).append(value.strip(" \t"))
    return lines[0], headers, bytes(buf[end + 4:])


def _tokens(headers, name):
    return [t.strip() for v in headers.get(name, []) for t in v.split(",")]


def _one(headers, name):
    """The value of a header that must be there exactly once."""
    values = headers.get(name, [])
    if len(values) != 1:
        raise _Refused(400)
    return values[0]


def upgrade(sock, deadline, origins=(), path=PATH):
    """Server side: read the HTTP request on a new connection and turn it into a WebSocket.

    A browser names the page's site in Origin. Such a request is refused unless that site is in
    `origins`: a page somewhere on the web must not use its visitor's place in the network. What
    does not fit gets a status code without a reason, and the connection ends."""
    try:
        line, headers, rest = _head(sock, deadline)
        method, _, target = line.partition(" ")
        target, _, version = target.partition(" ")
        if version != "HTTP/1.1":
            raise _Refused(400)
        if method != "GET":
            raise _Refused(405)
        if target != path:
            raise _Refused(404)
        if "origin" in headers and _one(headers, "origin") not in origins:
            raise _Refused(403)
        if not _one(headers, "host") or "content-length" in headers or "transfer-encoding" in headers:
            raise _Refused(400)
        if "websocket" not in [t.lower() for t in _tokens(headers, "upgrade")] \
                or "upgrade" not in [t.lower() for t in _tokens(headers, "connection")]:
            raise _Refused(426)
        if _one(headers, "sec-websocket-version") != "13":
            raise _Refused(426)
        key = _one(headers, "sec-websocket-key")
        try:
            if len(base64.b64decode(key, validate=True)) != 16:
                raise _Refused(400)
        except (binascii.Error, ValueError):
            raise _Refused(400) from None
        if PROTOCOL not in _tokens(headers, "sec-websocket-protocol"):
            raise _Refused(400)
    except _Refused as e:
        more = "Upgrade: websocket\r\nSec-WebSocket-Version: 13\r\n" if e.status == 426 else ""
        try:
            sock.sendall(f"HTTP/1.1 {e.status} {_REASON[e.status]}\r\n{more}Connection: close\r\n"
                         "Content-Length: 0\r\n\r\n".encode("ascii"))
        except OSError:
            pass
        raise LinkError(f"WebSocket request refused with {e}") from None
    sock.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Accept: {accept_key(key)}\r\nSec-WebSocket-Protocol: {PROTOCOL}\r\n\r\n"
                  ).encode("ascii"))
    return WebSocket(sock, client=False, rest=rest)


def parse_url(url):
    """(tls, host, port, path) of a ws:// or wss:// address. Raises LinkError."""
    try:
        if not re.match(r"[!-~]+\Z", url):
            raise ValueError("characters that do not belong in an address")
        u = urllib.parse.urlsplit(url)
        port = u.port
        if u.scheme not in ("ws", "wss") or not u.hostname:
            raise ValueError("write ws://host[:port][/path] or wss://...")
        if port == 0:
            raise ValueError("port 0")
        if u.username is not None or u.password is not None or u.query or u.fragment:
            raise ValueError("no user name, query or fragment here")
    except ValueError as e:
        raise LinkError(f"not a WebSocket address: {e}") from None
    tls = u.scheme == "wss"
    return tls, u.hostname, port or (443 if tls else 80), PATH if u.path in ("", "/") else u.path


def _tls():
    """What wss uses unless the caller gives a context: certificates checked, TLS 1.2 or newer."""
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def dial(url, timeout=10, context=None):
    """Client side: connect to a ws:// or wss:// address. Returns a WebSocket.

    wss checks the server's certificate as a browser does. context: an ssl.SSLContext to use in
    place of the default one, for example with the certificate authority of a company; one that
    does not check certificates is refused. Redirects and proxy settings are not followed."""
    tls, host, port, path = parse_url(url)
    if context is not None and (context.verify_mode != ssl.CERT_REQUIRED or not context.check_hostname):
        raise LinkError("this TLS context does not check the server's certificate and name")
    deadline = time.monotonic() + timeout
    sock = socket.create_connection((host, port), timeout=timeout)
    try:
        if tls:
            sock.settimeout(max(0.001, deadline - time.monotonic()))
            sock = (context or _tls()).wrap_socket(sock, server_hostname=host)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        name = f"[{host}]" if ":" in host else host
        at = name if port == (443 if tls else 80) else f"{name}:{port}"
        sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {at}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                      f"Sec-WebSocket-Protocol: {PROTOCOL}\r\n\r\n").encode("ascii"))
        try:
            line, headers, rest = _head(sock, deadline)
            status = line.split(" ")[1:2]
            if not line.startswith("HTTP/1.1 ") or status != ["101"]:
                shown = status[0] if status and re.match(r"[0-9]{3}\Z", status[0]) else "no HTTP answer"
                raise LinkError(f"no Volmandaat WebSocket at this address ({shown})")
            good = (_one(headers, "upgrade").lower() == "websocket"
                    and "upgrade" in [t.lower() for t in _tokens(headers, "connection")]
                    and hmac.compare_digest(_one(headers, "sec-websocket-accept").encode("latin-1"),
                                            accept_key(key).encode("ascii"))
                    and _one(headers, "sec-websocket-protocol") == PROTOCOL
                    and "sec-websocket-extensions" not in headers)
        except _Refused:
            good = False
        if not good:
            raise LinkError("the answer is not that of a Volmandaat WebSocket")
        return WebSocket(sock, client=True, rest=rest)
    except BaseException:
        sock.close()
        raise


def connect(url, signer, static=None, context=None, **kw):
    """Open a Volmandaat channel over a WebSocket. Everything else as in volmandaat.link.connect: pin the peer
    (expect_peer), for a certificate says who runs the web server and not who the device is."""
    _, _, port, _ = parse_url(url)
    return link.connect(url, port, signer, static, dial=lambda timeout: dial(url, timeout, context), **kw)


def serve(host, port, signer, static, handler, origins=(), path=PATH, **kw):
    """An volmandaat.link.Server that listens for WebSockets, with the same limits on connections.

    Behind a reverse proxy every client has the proxy's address, so max_per_address then counts
    all of them together; raise it there. X-Forwarded-For is not read: anyone can write it."""
    if isinstance(origins, str):
        raise LinkError("origins is a list of sites, for example ['https://office.example']")
    return link.Server(host, port, signer, static, handler,
                       upgrade=functools.partial(upgrade, origins=tuple(origins), path=path), **kw)
