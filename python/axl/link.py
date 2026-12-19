"""AXL over TCP (and any other reliable byte stream): handshake, hello, request/reply.

Framing: 2-byte big-endian length before every Noise message (SPEC §7).

    conn = connect("127.0.0.1", 7400, signer, KeyPair(), pattern="XX")
    reply = conn.request({"v": 1, "op": "discover", "id": conn.next_id()})

    serve("127.0.0.1", 7400, signer, KeyPair(), handler)   # handler(conn, msg) -> reply or None
"""
import socket
import sys
import threading
import time

from . import message as m
from .noise import Handshake, KeyPair, NoiseError
from .session import Session, frame

PATTERNS = ("XX", "IK", "KK", "NN", "XXhfs", "IKhfs", "KKhfs", "NNhfs")  # *hfs: post-quantum hybrid
MAX_FRAME = 0xFFFF
MAX_CONNECTIONS = 256   # Server default: concurrent connections (each has one thread)


class LinkError(Exception):
    pass


def _recv_exact(sock, n, deadline=None):
    buf = b""
    while len(buf) < n:
        if deadline is not None:  # one deadline for the whole exchange, not per recv() (audit P8)
            left = deadline - time.monotonic()
            if left <= 0:
                raise LinkError("timed out")
            sock.settimeout(left)
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise LinkError("connection closed")
        buf += chunk
    return buf


def recv_frame(sock, deadline=None):
    n = int.from_bytes(_recv_exact(sock, 2, deadline), "big")
    return _recv_exact(sock, n, deadline)


class Connection:
    """An authenticated AXL channel: Noise transport + verified peer identity."""

    def __init__(self, sock, session):
        self.sock = sock
        self.session = session
        self._send_lock = threading.Lock()
        self._recv_lock = threading.Lock()

    @property
    def peer_key(self):
        return self.session.peer_key

    @property
    def remote_static(self):
        return self.session.t.remote_static

    def next_id(self):
        return self.session.next_id()

    def send(self, msg):
        with self._send_lock:
            self.sock.sendall(frame(self.session.seal(msg)))

    def recv(self):
        with self._recv_lock:
            return self.session.open(recv_frame(self.sock))

    def request(self, msg, timeout=30):
        """Send one message and wait for the result or error with the same id."""
        self.sock.settimeout(timeout)
        self.send(msg)
        while True:
            reply = self.recv()
            if reply.get("id") == msg["id"] and reply["op"] in ("result", "error"):
                return reply

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def _handshake(sock, hs, deadline=None):
    while not hs.complete:
        if (hs.step % 2 == 0) == hs.initiator:
            sock.sendall(frame(hs.write(b"")))
        else:
            hs.read(recv_frame(sock, deadline))
    return hs.result


def connect(host, port, signer, static=None, pattern="XX", remote_static=None,
            expect_peer=None, profile="full", timeout=10):
    """Open an AXL channel as initiator. expect_peer pins the peer's Ed25519 key."""
    if pattern not in PATTERNS:
        raise LinkError(f"pattern must be one of {PATTERNS}")
    sock = socket.create_connection((host, port), timeout=timeout)
    try:
        static = static or KeyPair()
        base = pattern.removesuffix("hfs")
        hs = Handshake(pattern, True, s=None if base == "NN" else static,
                       rs=remote_static if base in ("IK", "KK") else None)
        sess = Session(_handshake(sock, hs), signer, profile)
        conn = Connection(sock, sess)
        conn.send(sess.hello())
        key = sess.accept_hello(conn.recv())
        if expect_peer is not None and key != expect_peer:
            raise LinkError("peer identity does not match the pinned key")
        return conn
    except BaseException:
        sock.close()
        raise


def accept(sock, signer, static, pattern="XX", remote_static=None, profile="full", timeout=10):
    """Run the responder side of a handshake on an accepted socket."""
    deadline = time.monotonic() + timeout  # handshake + hello must finish within `timeout`
    sock.settimeout(timeout)
    base = pattern.removesuffix("hfs")
    hs = Handshake(pattern, False, s=None if base == "NN" else static,
                   rs=remote_static if base == "KK" else None)
    sess = Session(_handshake(sock, hs, deadline), signer, profile)
    conn = Connection(sock, sess)
    sess.accept_hello(sess.open(recv_frame(sock, deadline)))
    conn.send(sess.hello())
    sock.settimeout(None)
    return conn


def serve_connection(sock, signer, static, handler, pattern="XX", profile="full", on_error=None,
                     idle_timeout=None):
    """Handle one client until it disconnects. handler(conn, msg) returns a reply or None.

    idle_timeout: seconds without a message before the connection is closed (None = never)."""
    try:
        conn = accept(sock, signer, static, pattern, profile=profile)
    except (LinkError, NoiseError, m.AXLError, OSError) as e:
        sock.close()
        if on_error:
            on_error(e)
        return
    if idle_timeout is not None:
        sock.settimeout(idle_timeout)
    try:
        while True:
            try:
                msg = conn.recv()
            except m.AXLError as e:  # authenticated but malformed: answer, keep going
                conn.send({"v": 1, "op": "error", "id": 0, "err": {"code": "bad_message", "msg": str(e)}})
                continue
            mid = msg.get("id", 0)
            try:
                reply = handler(conn, msg)
            except Exception as e:  # a handler bug must not kill the channel (audit P7)
                print(f"axl: handler failed: {type(e).__name__}: {e}", file=sys.stderr)
                reply = {"v": 1, "op": "error", "id": mid, "err": {"code": "internal", "msg": type(e).__name__}}
            if reply is not None:
                try:
                    conn.send(reply)
                except m.AXLError as e:  # e.g. result larger than the profile allows (audit P1)
                    conn.send({"v": 1, "op": "error", "id": mid, "err": {"code": "too_large", "msg": str(e)}})
    except (LinkError, NoiseError, OSError):
        pass  # closed, or a forged/broken frame: the channel is dead
    finally:
        conn.close()


class Server:
    """Threaded TCP server. Use as a context manager or call close()."""

    def __init__(self, host, port, signer, static, handler, pattern="XX", profile="full",
                 max_connections=MAX_CONNECTIONS, idle_timeout=None):
        self._slots = threading.BoundedSemaphore(max_connections)
        self.idle_timeout = idle_timeout
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((host, port))
        self.sock.listen()
        self.address = self.sock.getsockname()
        self.args = (signer, static, handler, pattern, profile)
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        while True:
            try:
                client, _ = self.sock.accept()
            except OSError:
                return
            if not self._slots.acquire(blocking=False):  # too many connections: refuse (audit P8)
                client.close()
                continue
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _serve(self, client):
        try:
            serve_connection(client, *self.args, idle_timeout=self.idle_timeout)
        finally:
            self._slots.release()

    def close(self):
        self.sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def serve(host, port, signer, static, handler, pattern="XX", profile="full", **kw):
    return Server(host, port, signer, static, handler, pattern, profile, **kw)
