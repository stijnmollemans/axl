"""The encrypted channel over a WebSocket (SPEC §7.3)."""
import base64
import os
import re
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time

import pytest

from volmandaat import link, ws
from volmandaat.link import LinkError, Tickets
from volmandaat.noise import KemKeyPair, KeyPair
from volmandaat.token import PQSigner, Signer, pq_signatures_available

HERE = os.path.dirname(os.path.abspath(__file__))
CALL = {"v": 1, "op": "call", "id": 1, "to": "echo", "args": {"n": 1}}


def handler(conn, msg):
    return {"v": 1, "op": "result", "id": msg["id"], "res": msg.get("args", {})}


@pytest.fixture
def door():
    """A device that listens for WebSockets; more of them with door(**options)."""
    open_ = []

    def make(static=None, **kw):
        me = Signer()
        srv = ws.serve("127.0.0.1", 0, me, static or KeyPair(), handler, **kw)
        srv.me, srv.url = me, f"ws://127.0.0.1:{srv.address[1]}"
        open_.append(srv)
        return srv
    yield make
    for srv in open_:
        srv.close()


def raw(srv, **change):
    """A plain socket on which a correct request was sent, with some headers changed (None: left out)."""
    s = socket.create_connection(srv.address, timeout=5)
    first = change.pop("first", f"GET {ws.PATH} HTTP/1.1")
    head = {"Host": "x", "Upgrade": "websocket", "Connection": "keep-alive, Upgrade",
            "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ==", "Sec-WebSocket-Version": "13",
            "Sec-WebSocket-Protocol": "chat, axl.v1", **{k.replace("_", "-"): v for k, v in change.items()}}
    s.sendall("\r\n".join([first] + [f"{k}: {v}" for k, v in head.items() if v is not None] + ["", ""]).encode("latin-1"))
    return s


def answer(s):
    data = b""
    while b"\r\n\r\n" not in data:
        got = s.recv(4096)
        if not got:
            break
        data += got
    return data


def ended(s, within=5):
    """What still came before the other side closed the connection. Fails if it stays open."""
    s.settimeout(within)
    out = b""
    try:
        while True:
            got = s.recv(65536)
            if not got:
                return out
            out += got
    except ConnectionError:
        return out


def client_frame(op, data, fin=True, mask=b"\x01\x02\x03\x04", rsv=0, n=None):
    head = bytes([(0x80 if fin else 0) | rsv | op])
    bit = 0x80 if mask else 0
    if n is not None:
        head += n
    elif len(data) < 126:
        head += bytes([bit | len(data)])
    else:
        head += bytes([bit | 126]) + struct.pack(">H", len(data))
    return head + mask + (ws._xor(data, mask) if mask else data)


# ---- the channel ------------------------------------------------------------------------------

@pytest.mark.parametrize("security", ["classic", "hybrid", "pq"])
def test_a_channel_in_every_mode_and_reopened(door, security):
    kw, ckw = {"security": security, "tickets": Tickets()}, {"security": security, "tickets": Tickets()}
    static = None
    if security != "classic":
        pytest.importorskip("cryptography.hazmat.primitives.asymmetric.mlkem")
    if security == "pq":
        if not pq_signatures_available():
            pytest.skip("no ML-DSA here")
        server_pq, static = PQSigner(), KemKeyPair()
        kw["pq_signer"], ckw["pq_signer"], ckw["expect_peer_pq"] = server_pq, PQSigner(), server_pq.id
    srv, me = door(static=static, **kw), Signer()
    for resumed in (False, True, True):
        conn = ws.connect(srv.url, me, expect_peer=srv.me.public, **ckw)
        assert conn.resumed is resumed and conn.peer_key == srv.me.public and conn.mode == security
        assert conn.request(CALL)["res"] == {"n": 1}
        conn.close()


def test_big_messages_and_a_pinned_key(door):
    srv = door()
    conn = ws.connect(srv.url + "/", Signer(), expect_peer=srv.me.public)
    for size in (0, 1, 80, 100, 126, 5000, 65000):  # around both border values of the length field
        assert conn.request(dict(CALL, args={"t": "x" * size}))["res"] == {"t": "x" * size}
    conn.close()
    with pytest.raises(LinkError, match="pinned"):
        ws.connect(srv.url, Signer(), expect_peer=Signer().public)


def test_a_ticket_of_the_websocket_does_not_serve_another_address(door):
    store, me, a, b = Tickets(), Signer(), door(tickets=Tickets()), door(tickets=Tickets())
    ws.connect(a.url, me, tickets=store).close()
    assert ws.connect(b.url, me, tickets=store, expect_peer=b.me.public).resumed is False


class Tap:
    """A line between two ends that counts what passes and keeps it."""

    def __init__(self, port):
        self.up, self.down = bytearray(), bytearray()
        self.lsock = socket.create_server(("127.0.0.1", 0))
        self.port = self.lsock.getsockname()[1]

        def run():
            a = self.lsock.accept()[0]
            b = socket.create_connection(("127.0.0.1", port))
            threading.Thread(target=self._pump, args=(b, a, self.down), daemon=True).start()
            self._pump(a, b, self.up)
        threading.Thread(target=run, daemon=True).start()

    @staticmethod
    def _pump(src, dst, log):
        try:
            while True:
                data = src.recv(65536)
                if not data:
                    break
                log += data
                dst.sendall(data)
        except OSError:
            pass
        for s in (src, dst):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def test_what_it_costs_and_that_nothing_is_readable(door):
    """The numbers of docs/websocket.md: bytes next to those of the same channel over TCP."""
    srv, me = door(), Signer()
    tcp = link.Server("127.0.0.1", 0, srv.me, KeyPair(), handler)
    sizes = {}
    for kind, port in (("ws", srv.address[1]), ("tcp", tcp.address[1])):
        tap = Tap(port)
        conn = ws.connect(f"ws://127.0.0.1:{tap.port}", me) if kind == "ws" else link.connect("127.0.0.1", tap.port, me)
        opened = len(tap.up) + len(tap.down)
        before = len(tap.up), len(tap.down)
        assert conn.request(dict(CALL, args={"word": "secretword"}))["res"] == {"word": "secretword"}
        sizes[kind] = opened, len(tap.up) - before[0], len(tap.down) - before[1]
        assert b"secretword" not in tap.up + tap.down
        conn.close()
    tcp.close()
    assert sizes["ws"][1] - sizes["tcp"][1] == 4 and sizes["ws"][2] - sizes["tcp"][2] == 0   # one short message each way
    # once, when it opens: the HTTP request and answer and five masked or short frames
    assert sizes["ws"][0] - sizes["tcp"][0] == 373 + len(str(tap.port))


# ---- the HTTP request -------------------------------------------------------------------------

def test_the_example_of_the_rfc(door):
    assert ws.accept_key("dGhlIHNhbXBsZSBub25jZQ==") == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="
    assert ws._xor(bytes.fromhex("7f9f4d5158"), bytes.fromhex("37fa213d")) == b"Hello"
    got = answer(raw(door())).decode()
    assert got.startswith("HTTP/1.1 101 Switching Protocols\r\n")
    assert "Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=\r\n" in got
    assert "Sec-WebSocket-Protocol: axl.v1\r\n" in got and "Extensions" not in got


@pytest.mark.parametrize("status, change", [
    (404, {"first": "GET / HTTP/1.1"}), (404, {"first": "GET /.well-known/axl?x=1 HTTP/1.1"}),
    (405, {"first": "POST /.well-known/axl HTTP/1.1"}), (400, {"first": "GET /.well-known/axl HTTP/1.0"}),
    (400, {"first": "hello"}), (400, {"Host": None}), (426, {"Upgrade": None}), (426, {"Upgrade": "h2c"}),
    (426, {"Connection": "keep-alive"}), (426, {"Sec-WebSocket-Version": "8"}), (400, {"Sec-WebSocket-Version": None}),
    (400, {"Sec-WebSocket-Key": None}), (400, {"Sec-WebSocket-Key": "c2hvcnQ="}),
    (400, {"Sec-WebSocket-Key": "not base64 at all!!!"}), (400, {"Sec-WebSocket-Protocol": None}),
    (400, {"Sec-WebSocket-Protocol": "chat"}), (400, {"Content-Length": "5"}), (400, {"Transfer-Encoding": "chunked"}),
    (400, {"X-Odd": "a\x00b"}), (400, {"X Y": "z"}), (400, {"X-Long": "a" * 9000}),
    (400, {f"X-{i}": "a" for i in range(70)}),
    (403, {"Origin": "https://evil.example"}), (403, {"Origin": "null"}), (403, {"Origin": "https://office.example.evil"}),
])
def test_a_request_that_does_not_fit_is_refused(door, status, change):
    s = raw(door(origins=["https://office.example"]), **change)
    got = ended(s)
    assert got.startswith(f"HTTP/1.1 {status} ".encode()) and got.endswith(b"\r\n\r\n")
    assert b"axl" not in got.lower() and b"evil" not in got   # no reason, nothing repeated


def test_a_header_sent_twice_is_refused(door):
    for name, value in (("Host", "y"), ("Sec-WebSocket-Key", "dGhlIHNhbXBsZSBub25jZQ=="), ("Origin", "https://office.example")):
        s = raw(door(origins=["https://office.example"]), Origin="https://office.example",
                X=f"1\r\n{name}: {value}")
        assert ended(s).startswith(b"HTTP/1.1 400 ")


def test_a_page_may_connect_only_from_a_site_on_the_list(door):
    assert answer(raw(door(origins=["https://office.example"]), Origin="https://office.example")).startswith(b"HTTP/1.1 101")
    assert ended(raw(door(), Origin="https://office.example")).startswith(b"HTTP/1.1 403")
    with pytest.raises(LinkError):
        ws.serve("127.0.0.1", 0, Signer(), KeyPair(), handler, origins="https://office.example")


@pytest.mark.parametrize("where", ["request", "handshake"])
def test_a_client_that_drips_bytes_is_cut_off(door, monkeypatch, where):
    monkeypatch.setattr(link, "HANDSHAKE_TIMEOUT", 0.6)
    srv = door()
    s = socket.create_connection(srv.address, timeout=5) if where == "request" else raw(srv)
    if where == "handshake":
        assert answer(s).startswith(b"HTTP/1.1 101")
    begin, ping = time.monotonic(), client_frame(9, b"")
    try:
        while time.monotonic() - begin < 4:
            s.sendall(b"G" if where == "request" else ping)
            time.sleep(0.1)
    except OSError:
        pass
    assert time.monotonic() - begin < 2.5


# ---- frames -----------------------------------------------------------------------------------

@pytest.mark.parametrize("name, data, code", [
    ("not masked", client_frame(2, b"x", mask=b""), 1002),
    ("reserved bit", client_frame(2, b"x", rsv=0x40), 1002),
    ("unknown type", client_frame(3, b"x"), 1002),
    ("unknown control type", client_frame(11, b""), 1002),
    ("text", client_frame(1, b"{}"), 1003),
    ("long length for a short message", client_frame(2, b"x" * 5, n=b"\xfe\x00\x05"), 1002),
    ("64-bit length", client_frame(2, b"", n=b"\xff" + (70000).to_bytes(8, "big")), 1009),
    ("control frame in pieces", client_frame(9, b"", fin=False), 1002),
    ("long control frame", client_frame(9, b"x" * 126), 1002),
    ("continuation of nothing", client_frame(0, b"x"), 1002),
    ("new message inside another", client_frame(2, b"x", fin=False) + client_frame(2, b"y"), 1002),
    ("too large in pieces", client_frame(2, b"x" * 65535, fin=False) + client_frame(0, b"y"), 1009),
    ("empty pieces without end", client_frame(2, b"", fin=False) + client_frame(0, b"", fin=False) * 300, 1008),
    ("a flood of pings", client_frame(9, b"") * 60, 1008),
])
def test_a_frame_that_breaks_the_rules_ends_the_connection(door, name, data, code):
    s = raw(door())
    assert answer(s).startswith(b"HTTP/1.1 101")
    try:
        s.sendall(data)
    except OSError:
        pass
    out = ended(s)
    # a reset may take the goodbye with it when unread bytes were left; when it arrives it says why
    assert not out or out[-4:] == b"\x88\x02" + code.to_bytes(2, "big") or out.endswith(b"\x8a\x00"), (name, out[-8:])


class Pair:
    """A server-side and a client-side WebSocket joined by a socket pair."""

    def __init__(self):
        a, b = socket.socketpair()
        a.settimeout(5), b.settimeout(5)
        self.server, self.raw = ws.WebSocket(a, client=False), b


def test_pieces_and_pings_in_between():
    p = Pair()
    p.raw.sendall(client_frame(2, b"ab", fin=False) + client_frame(9, b"are you there") + client_frame(0, b"", fin=False)
                  + client_frame(10, b"") + client_frame(0, b"cd") + client_frame(2, b""))
    assert p.server.recv_message() == b"abcd" and p.server.recv_message() == b""
    assert p.raw.recv(100) == b"\x8a\x0dare you there"
    p.server.send_message(b"x" * 125, b"y" * 126)
    want = b"\x82\x7d" + b"x" * 125 + b"\x82\x7e\x00\x7e" + b"y" * 126
    got = b""
    while len(got) < len(want):
        got += p.raw.recv(4096)
    assert got == want
    p.raw.sendall(client_frame(8, b"\x03\xe8"))
    with pytest.raises(LinkError, match="closed"):
        p.server.recv_message()
    assert p.raw.recv(100) == b"\x88\x02\x03\xe8" and p.raw.recv(100) == b""


def test_a_client_refuses_a_masked_frame_and_masks_with_fresh_keys():
    a, b = socket.socketpair()
    c = ws.WebSocket(a, client=True)
    c.send_message(b"same", b"same")
    got = b.recv(100)
    assert len(got) == 20 and got[:2] == got[10:12] == b"\x82\x84" and got[2:6] != got[12:16]
    b.sendall(client_frame(2, b"x"))
    with pytest.raises(LinkError, match="masking"):
        c.recv_message()


def test_random_bytes_never_break_the_reader():
    import random
    r = random.Random(3)
    for _ in range(3000):
        a, b = socket.socketpair()
        a.settimeout(1), b.settimeout(1)
        client = r.random() < 0.5
        w = ws.WebSocket(a, client=client)
        data = b"".join(client_frame(r.choice([0, 1, 2, 2, 2, 8, 9, 10, r.randrange(16)]), os.urandom(r.randrange(9)),
                                     fin=r.random() < 0.7, mask=b"" if client else b"abcd") for _ in range(r.randrange(1, 6)))
        if r.random() < 0.5:
            data = bytearray(data)
            data[r.randrange(len(data))] ^= 1 << r.randrange(8)
        b.sendall(data)
        b.shutdown(socket.SHUT_WR)
        with pytest.raises((LinkError, OSError)):
            for _ in range(99):
                assert len(w.recv_message(time.monotonic() + 1)) <= ws.MAX_MESSAGE
        w.close(), b.close()


# ---- the client -------------------------------------------------------------------------------

@pytest.mark.parametrize("reply", [
    "HTTP/1.1 200 OK\r\n\r\n", "HTTP/1.1 301 Moved\r\nLocation: ws://127.0.0.1:1/\r\n\r\n", "SSH-2.0-x\r\n\r\n", "",
    "HTTP/1.1 101 x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: AAAA\r\nSec-WebSocket-Protocol: axl.v1\r\n\r\n",
    "HTTP/1.1 101 x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {}\r\n\r\n",
    "HTTP/1.1 101 x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {}\r\nSec-WebSocket-Protocol: chat\r\n\r\n",
    "HTTP/1.1 101 x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {}\r\nSec-WebSocket-Protocol: axl.v1\r\n"
    "Sec-WebSocket-Extensions: permessage-deflate\r\n\r\n",
])
def test_a_client_takes_only_the_right_answer(reply):
    srv = socket.create_server(("127.0.0.1", 0))

    def run():
        s = srv.accept()[0]
        key = re.search(r"Sec-WebSocket-Key: (\S+)", answer(s).decode()).group(1)
        assert len(base64.b64decode(key)) == 16
        s.sendall(reply.replace("{}", ws.accept_key(key)).encode())
        s.close()
    threading.Thread(target=run, daemon=True).start()
    with pytest.raises(LinkError):
        ws.dial(f"ws://127.0.0.1:{srv.getsockname()[1]}", timeout=5)
    srv.close()


def test_addresses():
    assert ws.parse_url("ws://box") == (False, "box", 80, ws.PATH)
    assert ws.parse_url("wss://box:8443/axl/pump") == (True, "box", 8443, "/axl/pump")
    assert ws.parse_url("wss://[::1]/") == (True, "::1", 443, ws.PATH)
    for bad in ("http://box", "ws://", "box:80", "ws://u:p@box", "ws://box/?q=1", "ws://box/#x", "ws://box:99999", "ws://box:0",
                "ws://box/a b", "ws://box/\r\nX: y", "ws://b\u00f6x"):
        with pytest.raises(LinkError):
            ws.parse_url(bad)


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    """A certificate for 'localhost' that no computer trusts by itself."""
    import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), True).sign(key, hashes.SHA256()))
    f = tmp_path_factory.mktemp("tls") / "cert.pem"
    f.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return str(f)


class Front:
    """A small reverse proxy that ends the TLS, as a web server would, and passes the bytes on."""

    def __init__(self, srv, certificate):
        inside = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        inside.load_cert_chain(certificate)
        self.sock, self.seen = socket.create_server(("127.0.0.1", 0)), bytearray()
        self.url, self.close = f"wss://localhost:{self.sock.getsockname()[1]}", self.sock.close

        def run():
            while True:
                try:
                    raw_ = self.sock.accept()[0]
                except OSError:
                    return
                try:
                    a = inside.wrap_socket(raw_, server_side=True)
                except (ssl.SSLError, OSError):
                    continue
                b = socket.create_connection(srv.address)
                threading.Thread(target=Tap._pump, args=(b, a, self.seen), daemon=True).start()
                threading.Thread(target=Tap._pump, args=(a, b, self.seen), daemon=True).start()
        threading.Thread(target=run, daemon=True).start()


def test_wss_checks_certificates_and_takes_no_old_tls():
    mine = ws._tls()
    assert mine.verify_mode == ssl.CERT_REQUIRED and mine.check_hostname
    assert mine.minimum_version >= ssl.TLSVersion.TLSv1_2


def test_wss_through_a_server_that_does_the_tls(door, certificate):
    srv = door()
    front = Front(srv, certificate)
    url, seen = front.url, front.seen
    with pytest.raises((LinkError, OSError)):
        ws.connect(url, Signer())                             # nobody vouches for this certificate
    trust = ssl.create_default_context(cafile=certificate)
    conn = ws.connect(url, Signer(), context=trust, expect_peer=srv.me.public)
    assert conn.request(dict(CALL, args={"word": "secretword"}))["res"] == {"word": "secretword"}
    conn.close()
    assert b"GET /.well-known/axl" in seen and b"secretword" not in seen   # the proxy reads the request and no message
    with pytest.raises((LinkError, OSError)):
        ws.connect(url.replace("localhost", "127.0.0.1"), Signer(), context=trust)   # a name it does not carry
    off = ssl.create_default_context(cafile=certificate)
    off.check_hostname = False
    for blind in (off, ssl._create_unverified_context()):
        with pytest.raises(LinkError, match="does not check"):
            ws.connect(url, Signer(), context=blind)
    front.close()


# ---- the same limits as on TCP ----------------------------------------------------------------

def test_limits_on_connections_apply(door):
    srv = door(max_connections=4, max_per_address=2)
    held = [raw(srv) for _ in range(2)]
    for s in held:
        assert answer(s).startswith(b"HTTP/1.1 101")
    assert ended(raw(srv)) == b""
    held[0].close()
    for _ in range(50):
        time.sleep(0.05)
        try:
            ws.connect(srv.url, Signer(), timeout=2).close()
            break
        except (LinkError, OSError):
            pass
    else:
        raise AssertionError("a place that came free was not given out")


def test_a_silent_channel_is_closed_and_tcp_is_unchanged(door):
    conn = ws.connect(door(idle_timeout=0.3).url, Signer())
    conn.sock.settimeout(5)
    with pytest.raises(LinkError, match="closed"):
        conn.recv()
    a, b = socket.socketpair()
    link.send_frames(a, b"", b"abc")
    assert b.recv(100) == b"\x00\x00\x00\x03abc"


class Hand:
    """A server that does the HTTP exchange and leaves the frames to the test."""

    def __init__(self, then):
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.url = f"ws://127.0.0.1:{self.sock.getsockname()[1]}"

        def run():
            s = self.sock.accept()[0]
            try:
                then(s, ws.upgrade(s, time.monotonic() + 5))
            except (OSError, LinkError):
                pass
        threading.Thread(target=run, daemon=True).start()


def test_a_server_that_only_talks_cannot_hold_a_client():
    def chatter(s, _):
        while True:
            s.sendall(b"\x89\x00")
            time.sleep(0.25)   # slow enough for the limit on control frames
    start = time.monotonic()
    with pytest.raises((LinkError, OSError), match="timed out|too many"):
        ws.connect(Hand(chatter).url, Signer(), timeout=1)
    assert time.monotonic() - start < 3


@pytest.mark.parametrize("over", ["ws", "tcp"])
def test_pings_and_dripped_bytes_do_not_keep_a_channel_open(door, over):
    if over == "ws":
        srv = door(idle_timeout=0.6)
        conn = ws.connect(srv.url, Signer())
        say = lambda: conn.sock.sock.sendall(client_frame(9, b""))   # noqa: E731
    else:
        srv = link.serve("127.0.0.1", 0, Signer(), KeyPair(), handler, idle_timeout=0.6)
        conn = link.connect(*srv.address, Signer())
        say = lambda: conn.sock.sendall(b"\x01")                    # noqa: E731
    assert conn.request(CALL)["op"] == "result"
    start = time.monotonic()
    with pytest.raises((LinkError, OSError)):
        while time.monotonic() - start < 5:
            say()
            time.sleep(0.25)
    assert time.monotonic() - start < 3
    srv.close()


def test_a_listener_survives_a_moment_without_file_descriptors(door):
    srv = door()
    real, failed = srv.sock, []

    class Out:
        def accept(self):
            if len(failed) < 3:
                failed.append(1)
                raise OSError(24, "Too many open files")
            return real.accept()

        def __getattr__(self, name):
            return getattr(real, name)
    srv.sock = Out()
    for _ in range(3):
        ws.connect(srv.url, Signer()).close()
    assert len(failed) == 3


def test_who_receives_does_not_wait_for_who_sends():
    a, b = socket.socketpair()
    one = ws.WebSocket(a, client=True)
    a.settimeout(6)

    def fill():
        try:
            for _ in range(200):
                one.send_message(bytes(60000))                       # the other side reads nothing: this blocks
        except (OSError, LinkError):
            pass
    t = threading.Thread(target=fill, daemon=True)
    t.start()
    time.sleep(0.3)
    b.sendall(b"\x89\x02hi")
    start = time.monotonic()
    with pytest.raises((LinkError, OSError)):
        one.recv_message(time.monotonic() + 0.5)
    assert time.monotonic() - start < 2 and t.is_alive()
    got = bytearray()
    b.settimeout(3)
    try:
        while True:
            got += b.recv(1 << 20)
    except OSError:
        pass
    other, other_in = socket.socketpair()
    reader, sizes = ws.WebSocket(other, client=False, rest=bytes(got)), []
    real = reader._on_control
    reader._on_control = lambda op, data: sizes.append((op, data)) if op == 10 else real(op, data)
    other_in.close()
    with pytest.raises((LinkError, OSError)):
        while True:
            reader.recv_message()
    assert sizes == [(10, b"hi")]                                    # the sender gave the answer when it was done
    b.close()


def test_a_look_at_the_connection_sees_a_goodbye_and_answers_pings(door, certificate):
    a, b = socket.socketpair()
    one = ws.WebSocket(a, client=True)
    a.settimeout(7)
    assert one.alive() and a.gettimeout() == 7
    b.sendall(b"\x89\x01x" + b"\x82\x03abc" + b"\x88\x00")
    time.sleep(0.05)
    assert one.alive() and one.recv_message() == b"abc"              # a message is left for whoever reads it
    assert b.recv(100)[:2] == b"\x8a\x81"
    assert not one.alive() and not one.alive()
    a, b = socket.socketpair()
    one = ws.WebSocket(a, client=True)
    b.sendall(b"\x89")                                               # half a frame is no reason to give up
    time.sleep(0.05)
    assert one.alive()
    b.close()
    time.sleep(0.05)
    assert not one.alive()


@pytest.mark.parametrize("over", ["ws", "wss"])
def test_a_peer_of_the_bridge_goes_on_and_reconnects(door, certificate, over):
    """Many requests on one channel, with pings in between; after the device closed a silent channel the
    next call opens a new one and is not reported as lost."""
    from volmandaat.bridge import Peer
    srv, opened = door(idle_timeout=0.8), []
    url, trust, front = srv.url, None, None
    if over == "wss":
        front = Front(srv, certificate)
        url, trust = front.url, ssl.create_default_context(cafile=certificate)

    def dial():
        opened.append(ws.connect(url, Signer(), context=trust, expect_peer=srv.me.public))
        return opened[-1]
    peer = Peer("box", dial)
    for _ in range(5):
        assert peer.request(CALL)["res"] == {"n": 1}
    assert len(opened) == 1
    time.sleep(1.3)
    assert peer.request(CALL)["res"] == {"n": 1} and len(opened) == 2
    if front:
        front.close()


def test_a_ticket_that_was_lost_leads_to_a_full_handshake(door):
    mine, theirs, me = Tickets(), Tickets(), Signer()
    srv = door(tickets=theirs)
    ws.connect(srv.url, me, tickets=mine).close()
    theirs._by_id.clear()
    conn = ws.connect(srv.url, me, tickets=mine, expect_peer=srv.me.public)
    assert conn.resumed is False and conn.request(CALL)["op"] == "result"


# ---- the command line -------------------------------------------------------------------------

def test_the_bridge_over_a_websocket(tmp_path):
    from volmandaat.bridge import _peers_from_args, main
    import argparse
    import json
    for who in ("owner", "gw", "agent"):
        main(["keygen", str(tmp_path / f"{who}.json")])
    keys = {w: json.loads((tmp_path / f"{w}.json").read_text()) for w in ("owner", "gw", "agent")}
    server = [sys.executable, os.path.join(HERE, "..", "examples", "finance_mcp_server.py")]
    tok = subprocess.run([sys.executable, "-m", "volmandaat.bridge", "issue", "--owner", str(tmp_path / "owner.json"),
                          "--holder", keys["agent"]["ed25519_pub"], "--target", "*", "--ops", "call,discover"],
                         capture_output=True, text=True, check=True).stdout
    (tmp_path / "tok").write_text(tok)
    p = subprocess.Popen([sys.executable, "-m", "volmandaat.bridge", "expose-mcp", "--key", str(tmp_path / "gw.json"), "--owner-pub",
                          keys["owner"]["ed25519_pub"], "--listen", "127.0.0.1:0", "--ws-listen", "127.0.0.1:0",
                          "--ws-origin", "https://office.example", "--tofu",
                          "--pins", str(tmp_path / "p.json"), "--", *server], stderr=subprocess.PIPE, text=True,
                         stdin=subprocess.DEVNULL)
    try:
        url = None
        for line in p.stderr:
            found = re.search(r"also on (ws://\S+)", line)
            if found:
                url = found.group(1)
                break
        assert url
        a = argparse.Namespace(peer=[f"box={url}@{keys['gw']['ed25519_pub']}"], key=str(tmp_path / "agent.json"),
                               token=[f"box={tmp_path / 'tok'}"], pattern="XX", security=None, psk=None, resume=False)
        peer = _peers_from_args(a)[0]
        for _ in range(3):
            r = peer.request({"v": 1, "op": "discover", "id": 0, "cap": {"chain": ["b64:" + tok.strip()]}})
            assert r["op"] == "result" and r["res"]["items"]
        at = argparse.Namespace(address=("127.0.0.1", int(url.split(":")[2].split("/")[0])))
        for site, status in (("https://office.example", b"101"), ("https://other.example", b"403")):
            with raw(at, Origin=site) as page:
                assert answer(page).split()[1] == status
    finally:
        p.terminate()
        p.wait(10)
        p.stderr.close()
    with pytest.raises(SystemExit):
        _peers_from_args(argparse.Namespace(**{**vars(a), "peer": [f"box=ws://a/?x@{keys['gw']['ed25519_pub']}"]}))
