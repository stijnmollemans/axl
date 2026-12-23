"""Volmandaat over TCP (and any other reliable byte stream): handshake, hello, request/reply.

Framing: 2-byte big-endian length before every Noise message (SPEC §7). A transport that keeps
messages apart by itself (volmandaat.ws) takes the place of the socket: see send_frames and recv_frame.

    conn = connect("127.0.0.1", 7400, signer, KeyPair(), pattern="XX")
    reply = conn.request({"v": 1, "op": "discover", "id": conn.next_id()})

    serve("127.0.0.1", 7400, signer, KeyPair(), handler)   # handler(conn, msg) -> reply or None

Security mode (SPEC §5.5): security="classic" (default), "hybrid" or "pq" picks the pattern
family. Both ends must be configured the same; there is no negotiation and so no downgrade.

    connect(host, port, signer, KeyPair(), security="hybrid")                  # X25519 + ML-KEM-768
    connect(host, port, signer, KemKeyPair(), security="pq", pq_signer=PQSigner(),
            expect_peer_pq=server_pq_id)                                      # ML-KEM-1024, ML-DSA-87

Pre-shared key (SPEC §5.5.3): psk=<32 bytes> on both ends adds a symmetric key to the classic
handshake. Nothing gets bigger, so it also fits the smallest chips; recorded traffic then stays
secret from a quantum computer as long as that key stays secret.

    connect(host, port, signer, KeyPair(), psk=shared_key)

Reopening a channel (SPEC §5.8): give both ends a Tickets() store. After one full handshake a
later connect() reopens the channel with three small messages (128 bytes in every mode, no
ML-KEM, no signatures); the peer's identity and the rights it has shown carry over. A ticket works
once and is replaced on every use; without a usable ticket the full handshake runs as before.

    tickets = Tickets()
    connect(host, port, signer, KeyPair(), security="hybrid", tickets=tickets)   # full: 2,756 bytes
    connect(host, port, signer, KeyPair(), security="hybrid", tickets=tickets)   # reopened: 128 bytes
"""
import collections
import hashlib
import os
import socket
import sys
import threading
import time

from . import message as m
from .noise import (RESUME_PATTERN, TICKET_IDLEN, Handshake, KemKeyPair, KeyPair, NoiseError, base_of, has_psk,
                    mode_of, pattern_for)
from .session import Session, frame

PATTERNS = ("XX", "IK", "KK", "NN",                 # classic: X25519
            "XXpsk3", "IKpsk2", "KKpsk0", "NNpsk0", # classic with a pre-shared key
            "XXhfs", "IKhfs", "KKhfs", "NNhfs",     # hybrid: X25519 + ML-KEM-768
            "pqXX", "pqIK", "pqKK", "pqNN")         # post-quantum: ML-KEM-1024 only
MAX_FRAME = 0xFFFF
MAX_CONNECTIONS = 256   # Server default: concurrent connections (each has one thread)
MAX_PER_ADDRESS = 32    # Server default: concurrent connections from one IP address
HANDSHAKE_TIMEOUT = 10  # seconds a client has to finish the handshake and its hello
ACCEPT_PAUSE = 0.05     # seconds between attempts while the system cannot give a new connection
IDLE_TIMEOUT = 300      # Server default: seconds without a message before a connection is closed
RESUME_LIFETIME = 12 * 3600  # Tickets default: seconds after a full handshake in which a channel may be reopened
MAX_RESUME_LIFETIME = 7 * 24 * 3600
MAX_TICKETS = 1024           # Tickets default: tickets kept (the oldest go first)
MAX_TICKETS_PER_PEER = 8     # ... of which for one peer identity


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


def send_frames(sock, *messages):
    """Send Noise messages, together. A WebSocket sends them as they are, a byte stream with a length."""
    whole = getattr(sock, "send_message", None)
    if whole is not None:
        whole(*messages)
    else:
        sock.sendall(b"".join(frame(x) for x in messages))


def recv_frame(sock, deadline=None):
    whole = getattr(sock, "recv_message", None)
    if whole is not None:
        return whole(deadline)
    n = int.from_bytes(_recv_exact(sock, 2, deadline), "big")
    return _recv_exact(sock, n, deadline)


class _Ticket:
    """One reopenable channel: the ticket (id, key) and everything the full handshake proved."""
    __slots__ = ("id", "key", "expires", "pattern", "mode", "psk", "profile", "local_key", "local_pq",
                 "local_static", "peer_key", "peer_pq_key", "peer_pq", "remote_static", "require_pq", "psk_id",
                 "door", "carry")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw[k])

    def renewed(self, tid, key):
        return _Ticket(**dict({k: getattr(self, k) for k in self.__slots__}, id=tid, key=key))

    def fits(self, signer, pq_signer, pattern, profile, psk, remote_static=None, require_pq=None, static=None,
             door=None):
        """Still the same configuration on our side? If not, the full handshake decides.
        A changed or withdrawn pre-shared key, another pinned or own static key, a stricter demand
        for post-quantum identities, or another listener (door) ends reopening too."""
        return (self.local_key == signer.public and self.pattern == pattern and self.profile == profile
                and self.local_pq == (pq_signer.id if pq_signer is not None else None)
                and self.psk_id == _psk_id(psk, self.remote_static)
                and remote_static in (None, self.remote_static)
                and self.require_pq == _wants_pq(self.mode, require_pq)
                and (static is None or base_of(pattern) == "NN" or static.public == self.local_static)
                and self.door == door)


def _wants_pq(mode, require_pq):
    """What Session does with require_pq: by default only the pq mode demands ML-DSA identities."""
    return mode == "pq" if require_pq is None else bool(require_pq)


def _psk_id(psk, remote_static):
    """A fingerprint of the pre-shared key in use (None without one), to notice that it changed."""
    if callable(psk):
        try:
            psk = psk(remote_static)
        except Exception:
            return False  # the caller's lookup no longer knows this peer: fits nothing
    if psk is None:
        return None
    if not isinstance(psk, (bytes, bytearray)):
        return False
    return hashlib.blake2s(bytes(psk), person=b"AXLpskid").digest()


def _check_psk(psk):
    if psk is not None and not callable(psk) and not (isinstance(psk, (bytes, bytearray)) and len(psk) == 32):
        raise LinkError("psk must be 32 bytes (or a function that returns the key for a peer)")


class Tickets:
    """What one end keeps to reopen channels without a new full handshake (SPEC §5.8).

    Give the same object to every connect() of a client, or to a Server. It lives in memory only:
    after a restart the full handshake runs again. A ticket is a secret for the two ends of one
    channel; it works once and each use replaces it, so an old ticket opens nothing.

    lifetime: seconds after the full handshake during which the channel may be reopened; after
    that the full handshake (fresh keys, fresh signatures) is required again.
    forget() drops all tickets, forget(peer_key) those of one identity (for example after its
    rights were withdrawn)."""

    def __init__(self, lifetime=RESUME_LIFETIME, max_tickets=MAX_TICKETS, clock=time.monotonic):
        if not (isinstance(lifetime, int) and 0 < lifetime <= MAX_RESUME_LIFETIME):
            raise LinkError(f"lifetime must be whole seconds, at most {MAX_RESUME_LIFETIME}")
        if not (isinstance(max_tickets, int) and max_tickets > 0):
            raise LinkError("max_tickets must be a positive whole number")
        self.lifetime, self.max_tickets, self._clock = lifetime, max_tickets, clock
        self._lock = threading.Lock()
        self._by_id = collections.OrderedDict()    # as responder: ticket id -> ticket
        self._by_name = collections.OrderedDict()  # as initiator: (host, port) -> ticket

    def __len__(self):
        with self._lock:
            return len(self._by_id) + len(self._by_name)

    def forget(self, peer_key=None):
        with self._lock:
            for d in (self._by_id, self._by_name):
                for k in [k for k, t in d.items() if peer_key is None or t.peer_key == peer_key]:
                    del d[k]

    def _put(self, d, key, ticket, replaces=None):
        """Keep a ticket. replaces: the id of the ticket it follows; if that one is gone (used by
        another connection in the meantime) nothing is kept and False is returned."""
        with self._lock:
            now = self._clock()
            for k in [k for k, t in d.items() if t.expires <= now]:  # expired secrets do not linger
                del d[k]
            if replaces is not None and d.pop(replaces, None) is None:
                return False
            if ticket.expires <= now:
                return True
            d.pop(key, None)
            if d is self._by_id:  # one identity cannot push out everyone else's tickets by itself
                mine = [k for k, t in d.items() if t.peer_key == ticket.peer_key]
                for k in mine[:max(0, len(mine) - MAX_TICKETS_PER_PEER + 1)]:
                    del d[k]
            d[key] = ticket
            while len(d) > self.max_tickets:
                # first those of peers that never showed a right: an identity costs nothing, so a
                # stranger must not be able to push out the tickets of known peers
                idle = next((k for k, t in d.items() if not t.carry.get("caps") and k != key), None)
                if idle is None:
                    d.popitem(last=False)
                else:
                    del d[idle]
            return True

    def _take(self, d, key, fits=None):
        """Remove and return a ticket: it is used once. With fits (a test on the ticket) one that
        does not pass stays where it is and None is returned."""
        with self._lock:
            ticket = d.get(key)
            if ticket is None:
                return None
            if ticket.expires <= self._clock():
                del d[key]
                return None
            if fits is not None and not fits(ticket):
                return None
            del d[key]
            return ticket

    def _peek(self, d, key):
        with self._lock:
            ticket = d.get(key)
            return ticket if ticket is not None and ticket.expires > self._clock() else None


class Connection:
    """An authenticated Volmandaat channel: Noise transport + verified peer identity.

    resumed: True if the channel was reopened with a ticket (the identity then comes from the
    channel it continues). carry: a dict that stays with the channel across reopening; the bridge
    keeps the rights a peer has shown there."""

    def __init__(self, sock, session):
        self.sock = sock
        self.session = session
        self.resumed = False
        self.carry = {}
        self._send_lock = threading.Lock()
        self._recv_lock = threading.Lock()

    @property
    def peer_key(self):
        return self.session.peer_key

    @property
    def peer_pq(self):
        """pq id (BLAKE2s of the ML-DSA-87 key) the peer proved in hello, or None."""
        return self.session.peer_pq

    @property
    def require_pq(self):
        return self.session.require_pq

    @property
    def mode(self):
        """'classic', 'hybrid' or 'pq'."""
        return self.session.t.mode

    @property
    def psk(self):
        """True if a pre-shared key was mixed into this channel."""
        return self.session.t.psk

    @property
    def remote_static(self):
        return self.session.t.remote_static

    def next_id(self):
        return self.session.next_id()

    def send(self, msg):
        with self._send_lock:
            send_frames(self.sock, self.session.seal(msg))

    def recv(self, deadline=None):
        with self._recv_lock:
            return self.session.open(recv_frame(self.sock, deadline))

    def request(self, msg, timeout=30):
        """Send one message and wait for the result or error with the same id.

        timeout covers the whole exchange. After a timeout the connection is closed: part of a
        frame may have been read, so the stream cannot be used again."""
        self.sock.settimeout(timeout)
        self.send(msg)
        return self.wait_reply(msg["id"], timeout)

    def wait_reply(self, msg_id, timeout=30):
        """Wait for the result or error with this id. One deadline for the whole wait, however
        many other messages the peer sends in between (audit round 2, R-P14)."""
        deadline = time.monotonic() + timeout
        try:
            while True:
                reply = self.recv(deadline)
                if reply.get("id") == msg_id and reply["op"] in ("result", "error"):
                    return reply
        except (LinkError, OSError):
            self.close()
            raise

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def _handshake(sock, hs, deadline=None, first=None):
    """Run a handshake over the socket. first: a message that was already read from it."""
    while not hs.complete:
        if (hs.step % 2 == 0) == hs.initiator:
            send_frames(sock, hs.write(b""))
        else:
            hs.read(recv_frame(sock, deadline) if first is None else first)
            first = None
    return hs.result


# What connect() sees when the two ends are set to different security modes or patterns: which
# of the three depends on who has which. Nothing is negotiated on the wire (SPEC 5.5), so the
# initiator cannot know more than this.
_NOT_THE_SAME = ("truncated handshake message", "decryption failed", "connection closed")


def _explain_handshake(e, pattern):
    """The same error with a text that says what to check, when the cause may be a mode mismatch."""
    if str(e) not in _NOT_THE_SAME:
        return e
    return type(e)(f"{e}: the handshake did not complete. The usual cause is two ends set to different "
                   f"security modes or patterns: this end uses mode '{mode_of(pattern)}' (pattern {pattern}), the "
                   "other end must use the same, and nothing is negotiated on the wire. See docs/security-modes.md.")


def _new_ticket(tickets, lifetime, sess, signer, pq_signer, pattern, profile, psk, door=None):
    """The ticket of a finished full handshake, or None when the channel gives none."""
    got = sess.t.take_ticket()
    if got is None or lifetime <= 0:
        return None
    return _Ticket(id=got[0], key=got[1], expires=tickets._clock() + lifetime, pattern=pattern, mode=sess.t.mode,
                   psk=sess.t.psk, profile=profile, local_key=signer.public,
                   local_pq=pq_signer.id if pq_signer is not None else None, local_static=sess.t.local_static,
                   peer_key=sess.peer_key, peer_pq_key=sess.peer_pq_key, peer_pq=sess.peer_pq,
                   remote_static=sess.t.remote_static, require_pq=sess.require_pq,
                   psk_id=_psk_id(psk, sess.t.remote_static), door=door, carry={})


def _reopened(sock, transport, ticket, signer, pq_signer):
    """A Connection on a reopened channel: mode and identities are those of the channel it continues."""
    transport.mode, transport.psk = ticket.mode, ticket.psk
    transport.remote_static, transport.local_static = ticket.remote_static, ticket.local_static
    sess = Session(transport, signer, ticket.profile, pq_signer=pq_signer, require_pq=ticket.require_pq)
    sess.peer_key, sess.peer_pq_key, sess.peer_pq = ticket.peer_key, ticket.peer_pq_key, ticket.peer_pq
    conn = Connection(sock, sess)
    conn.resumed, conn.carry = True, ticket.carry
    tid, key = transport.take_ticket()
    return conn, ticket.renewed(tid, key)


def _resume(sock, ticket, signer, pq_signer, deadline):
    """Initiator: reopen with a ticket. Returns (Connection, next ticket), or None if the peer no
    longer has the ticket and waits for the full handshake on this connection."""
    hs = Handshake(RESUME_PATTERN, True, psk=ticket.key, resume=True)
    # an empty frame says "a reopening follows"; no first message of a full handshake is empty
    send_frames(sock, b"", hs.write(ticket.id))
    reply = recv_frame(sock, deadline)
    if not reply:
        return None
    if hs.read(reply):
        raise LinkError("unexpected data in the reopening reply")
    conn, nxt = _reopened(sock, hs.result, ticket, signer, pq_signer)
    # an empty message under the new keys shows the responder that we hold the ticket key; it
    # travels with our first request, so it costs 18 bytes and no waiting
    send_frames(sock, conn.session.t.encrypt(b""))
    return conn, nxt


def _resume_accept(sock, message, tickets, deadline, **ours):
    """Responder: answer a reopening request. Returns a Connection, or None when the request
    cannot be honoured (unknown, used or expired ticket, other configuration, damaged message).

    The ticket is used up, and the next one kept, only after the initiator has shown that it
    holds the key (an empty message under the new keys): until then nothing changes here, so a
    stranger who read a ticket id from the wire can neither use the ticket nor burn it."""
    if tickets is None:
        return None
    chosen = {}
    hs = Handshake(RESUME_PATTERN, False, psk=lambda rs: chosen.get("key"), resume=True)
    try:
        tid = hs.read(message)
    except NoiseError:
        return None
    ticket = tickets._peek(tickets._by_id, tid) if len(tid) == TICKET_IDLEN else None
    if ticket is None or not ticket.fits(**ours):
        return None
    chosen["key"] = ticket.key
    send_frames(sock, hs.write(b""))
    conn, nxt = _reopened(sock, hs.result, ticket, ours["signer"], ours["pq_signer"])
    if conn.session.t.decrypt(recv_frame(sock, deadline)):  # NoiseError without the key
        raise LinkError("the reopening must be confirmed with an empty message")
    if not tickets._put(tickets._by_id, nxt.id, nxt, replaces=ticket.id):
        raise LinkError("this ticket was used by another connection")
    return conn


def resolve_pattern(pattern="XX", security=None, psk=None):
    """The pattern to use: `pattern` as given, or its base moved to the family of `security`
    ('classic', 'hybrid' or 'pq'). With a pre-shared key the classic pattern becomes its psk form
    (XX -> XXpsk3)."""
    if pattern not in PATTERNS:
        raise LinkError(f"pattern must be one of {PATTERNS}")
    try:
        if security is not None:
            pattern = pattern_for(base_of(pattern), security, psk=has_psk(pattern))
        if psk is not None and not has_psk(pattern):
            pattern = pattern_for(base_of(pattern), mode_of(pattern), psk=True)
    except NoiseError as e:
        raise LinkError(str(e)) from e
    if has_psk(pattern) and psk is None:
        raise LinkError(f"pattern {pattern} needs psk (a 32-byte pre-shared key)")
    return pattern


def connect(host, port, signer, static=None, pattern="XX", remote_static=None,
            expect_peer=None, profile="full", timeout=10, security=None, pq_signer=None,
            expect_peer_pq=None, require_pq=None, psk=None, tickets=None, dial=None):
    """Open a Volmandaat channel as initiator.

    dial: a function of the timeout that opens the connection in place of TCP (volmandaat.ws uses it);
    host and port are then only the name under which a ticket is kept.

    tickets: a Tickets store. With it, a channel to the same host and port is reopened with two
    small messages when the peer kept its ticket too (conn.resumed is then True); otherwise the
    full handshake runs. Pins (expect_peer, expect_peer_pq, remote_static) are checked either way.

    psk: a 32-byte key both ends hold (classic mode only). The channel then also stays secret from
    a quantum computer as long as that key stays secret; sizes do not change (SPEC §5.5.3).

    expect_peer pins the peer's Ed25519 key; expect_peer_pq pins its pq id (token.pq_id of its
    ML-DSA-87 key). security: 'classic', 'hybrid' or 'pq' (see the module text). The pq mode
    needs a KemKeyPair as static key and a PQSigner as pq_signer.
    """
    _check_psk(psk)
    pattern = resolve_pattern(pattern, security, psk)
    base, mode = base_of(pattern), mode_of(pattern)
    if tickets is not None and not isinstance(tickets, Tickets):
        raise LinkError("tickets must be a Tickets store")
    if mode == "pq" and pq_signer is None:
        raise LinkError("the post-quantum mode needs pq_signer (an ML-DSA-87 identity, token.PQSigner)")
    if mode == "pq" and expect_peer is not None and expect_peer_pq is None \
            and not (base in ("IK", "KK") and remote_static is not None):
        raise LinkError("in the post-quantum mode pin the peer with expect_peer_pq (its pq id) or with its "
                        "static ML-KEM key (pqIK, pqKK): an Ed25519 pin alone is not quantum-safe")
    if expect_peer_pq is not None and require_pq is None:
        require_pq = True
    name = (host, port)
    # `timeout` covers everything below: a peer that sends one byte now and then cannot hold us
    deadline = None if timeout is None else time.monotonic() + timeout
    dial = dial or (lambda seconds: socket.create_connection((host, port), timeout=seconds))

    def left():
        seconds = None if deadline is None else deadline - time.monotonic()
        if seconds is not None and seconds <= 0:
            raise LinkError("timed out")
        return seconds

    def usable(t):  # anything else on our side than when the ticket was made: the full handshake decides
        return (t.fits(signer, pq_signer, pattern, profile, psk, remote_static, require_pq, static)
                and expect_peer in (None, t.peer_key) and expect_peer_pq in (None, t.peer_pq))

    ticket = tickets._take(tickets._by_name, name, usable) if tickets is not None else None
    try:
        sock = dial(left())
    except BaseException:
        if ticket is not None:  # nothing was sent: the ticket is still good
            tickets._put(tickets._by_name, name, ticket)
        raise
    try:
        if ticket is not None:
            try:
                done = _resume(sock, ticket, signer, pq_signer, deadline)
            except (LinkError, NoiseError, OSError):
                # a peer that does not know reopening closes the connection; a wrong answer is
                # treated the same way: start again with the full handshake, which proves everything anew
                sock.close()
                sock, done = dial(left()), None
            if done is not None:
                tickets._put(tickets._by_name, name, done[1])
                sock.settimeout(timeout)
                return done[0]
        static = static or (KemKeyPair() if mode == "pq" else KeyPair())
        hs = Handshake(pattern, True, s=None if base == "NN" else static,
                       rs=remote_static if base != "NN" else None, psk=psk,  # for XX a given key is a pin
                       resume=tickets is not None)
        try:
            result = _handshake(sock, hs, deadline)
        except (LinkError, NoiseError) as e:
            better = _explain_handshake(e, pattern)
            if better is e:
                raise
            raise better from e
        sess = Session(result, signer, profile, pq_signer=pq_signer, require_pq=require_pq)
        conn = Connection(sock, sess)
        conn.send(sess.hello({"resume": 1} if tickets is not None else None))
        reply = conn.recv(deadline)
        key = sess.accept_hello(reply)
        if expect_peer is not None and key != expect_peer:
            raise LinkError("peer identity does not match the pinned key")
        if expect_peer_pq is not None and sess.peer_pq != expect_peer_pq:
            raise LinkError("peer identity does not match the pinned post-quantum key")
        if tickets is not None:
            offered = _resume_seconds(reply)  # the peer keeps a ticket for this long, or 0
            new = _new_ticket(tickets, min(offered, tickets.lifetime), sess, signer, pq_signer, pattern, profile,
                              psk)
            if new is not None:
                conn.carry = new.carry
                tickets._put(tickets._by_name, name, new)
        sock.settimeout(timeout)
        return conn
    except BaseException:
        sock.close()
        raise


def _resume_seconds(hello):
    """meta.resume of a hello: 1 from an initiator that asks for a ticket, the lifetime in
    seconds from a responder that keeps one. 0 when absent or not a sensible number."""
    meta = hello.get("meta")
    n = meta.get("resume") if isinstance(meta, dict) else None
    return n if type(n) is int and 0 < n <= MAX_RESUME_LIFETIME else 0


def accept(sock, signer, static, pattern="XX", remote_static=None, profile="full", timeout=10,
           pq_signer=None, require_pq=None, psk=None, tickets=None, door=None):
    """Run the responder side of a handshake on an accepted socket.

    In the pq patterns the initiator's static key is confirmed by its first transport message,
    so the responder reads and checks the initiator's hello before it sends anything.

    tickets: a Tickets store; channels made here can then be reopened (SPEC §5.8). A reopening
    request that cannot be honoured is answered with an empty frame, after which the initiator
    runs the full handshake on the same connection."""
    deadline = time.monotonic() + timeout  # handshake + hello must finish within `timeout`
    sock.settimeout(timeout)
    base = base_of(pattern)
    first = recv_frame(sock, deadline)
    if not first:  # an empty frame: the next one asks to reopen a channel
        conn = _resume_accept(sock, recv_frame(sock, deadline), tickets, deadline, signer=signer,
                              pq_signer=pq_signer, pattern=pattern, profile=profile, psk=psk,
                              remote_static=remote_static, require_pq=require_pq, static=static, door=door)
        if conn is not None:
            sock.settimeout(None)
            return conn
        send_frames(sock, b"")
        first = recv_frame(sock, deadline)
    hs = Handshake(pattern, False, s=None if base == "NN" else static,
                   rs=remote_static if base != "NN" else None, psk=psk, resume=tickets is not None)
    sess = Session(_handshake(sock, hs, deadline, first), signer, profile, pq_signer=pq_signer,
                   require_pq=require_pq)
    conn = Connection(sock, sess)
    hello = sess.open(recv_frame(sock, deadline))
    sess.accept_hello(hello)
    new = None
    if tickets is not None and _resume_seconds(hello):  # the initiator asked for a ticket
        new = _new_ticket(tickets, tickets.lifetime, sess, signer, pq_signer, pattern, profile, psk, door)
    else:
        sess.t.take_ticket()  # not wanted: forget it
    conn.send(sess.hello({"resume": tickets.lifetime} if new is not None else None))
    if new is not None:
        conn.carry = new.carry
        tickets._put(tickets._by_id, new.id, new)
    sock.settimeout(None)
    return conn


def serve_connection(sock, signer, static, handler, pattern="XX", profile="full", on_error=None,
                     idle_timeout=IDLE_TIMEOUT, pq_signer=None, require_pq=None, psk=None, tickets=None,
                     door=None, upgrade=None, remote_static=None):
    """Handle one client until it disconnects. handler(conn, msg) returns a reply or None.

    idle_timeout: seconds without a message before the connection is closed (None = never).
    upgrade: a function (sock, deadline) that first makes another transport of the connection
    (volmandaat.ws); its time counts toward the time the peer has to say who it is."""
    try:
        end = time.monotonic() + HANDSHAKE_TIMEOUT
        if upgrade is not None:
            sock = upgrade(sock, end)
        conn = accept(sock, signer, static, pattern, remote_static, profile, pq_signer=pq_signer,
                      timeout=max(0.001, end - time.monotonic()),
                      require_pq=require_pq, psk=psk, tickets=tickets, door=door)
    except Exception as e:  # whatever went wrong before the peer was known: close, never leave it open
        sock.close()
        if on_error:
            on_error(e)
        if not isinstance(e, (LinkError, NoiseError, m.VolmandaatError, OSError)):
            print(f"volmandaat: handshake failed: {type(e).__name__}: {e}", file=sys.stderr)
        return
    if idle_timeout is not None:
        sock.settimeout(idle_timeout)
    try:
        while True:
            try:
                try:
                    # a deadline and not a wait per read: pings and dripped bytes are not messages
                    msg = conn.recv(None if idle_timeout is None else time.monotonic() + idle_timeout)
                finally:
                    sock.settimeout(idle_timeout)  # the answer gets the full time again
            except m.VolmandaatError as e:  # authenticated but malformed: answer, keep going
                # it can quote the message, which may be as long as the largest one
                conn.send({"v": 1, "op": "error", "id": 0, "err": {"code": "bad_message", "msg": str(e)[:200]}})
                continue
            mid = msg.get("id", 0)
            try:
                reply = handler(conn, msg)
            except Exception as e:  # a handler bug must not kill the channel (audit P7)
                print(f"volmandaat: handler failed: {type(e).__name__}: {e}", file=sys.stderr)
                reply = {"v": 1, "op": "error", "id": mid, "err": {"code": "internal", "msg": type(e).__name__}}
            if reply is not None:
                try:
                    conn.send(reply)
                except m.VolmandaatError as e:  # e.g. result larger than the profile allows (audit P1)
                    ran = "the call ran, but its answer cannot be sent: " if reply.get("op") == "result" else ""
                    conn.send({"v": 1, "op": "error", "id": mid,
                               "err": {"code": "too_large", "msg": ran + str(e)[:200]}})
    except (LinkError, NoiseError, OSError):
        pass  # closed, or a forged/broken frame: the channel is dead
    finally:
        conn.close()


class Server:
    """Threaded TCP server. Use as a context manager or call close()."""

    """A handshake needs no permission, so anyone who can reach the port can hold connections.
    Three limits keep that from locking everyone else out (audit round 2, R-P4): a total
    (max_connections), a share per IP address (max_per_address), and idle_timeout, after which
    a silent connection is closed (None = never; clients reconnect on their next request).
    Many senders can still fill the total: put a firewall or allow-list in front of a host
    that must stay reachable.

    remote_static: the static key of the one peer this server is for. KK needs it; with XX and IK
    it is a pin, and any other key is refused."""

    def __init__(self, host, port, signer, static, handler, pattern="XX", profile="full",
                 max_connections=MAX_CONNECTIONS, idle_timeout=IDLE_TIMEOUT, security=None, pq_signer=None,
                 require_pq=None, max_per_address=None, psk=None, tickets=None, upgrade=None, remote_static=None):
        _check_psk(psk)
        pattern = resolve_pattern(pattern, security, psk)
        if tickets is not None and not isinstance(tickets, Tickets):
            raise LinkError("tickets must be a Tickets store")
        mode = mode_of(pattern)
        if mode == "pq" and pq_signer is None:
            raise LinkError("the post-quantum mode needs pq_signer (an ML-DSA-87 identity, token.PQSigner)")
        if base_of(pattern) != "NN" and not isinstance(static, KemKeyPair if mode == "pq" else KeyPair):
            raise LinkError("the post-quantum mode needs an ML-KEM static key (KemKeyPair)" if mode == "pq"
                            else f"pattern {pattern} needs an X25519 static key (KeyPair)")
        if base_of(pattern) == "KK" and remote_static is None:
            raise LinkError(f"pattern {pattern} needs remote_static (the static key of the one peer it serves)")
        self.pattern, self.mode = pattern, mode
        # door: tickets made at this listener reopen at this listener only, also when another
        # server (another mode, other rules) shares the store
        self._pq = {"pq_signer": pq_signer, "require_pq": require_pq, "psk": psk, "tickets": tickets,
                    "door": os.urandom(8), "upgrade": upgrade, "remote_static": remote_static}
        self.tickets = tickets
        self._slots = threading.BoundedSemaphore(max_connections)
        self.idle_timeout = idle_timeout
        self.max_per_address = max_per_address or min(MAX_PER_ADDRESS, max(1, max_connections // 2))
        self._per_address, self._count_lock = {}, threading.Lock()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((host, port))
        self.sock.listen()
        self.address = self.sock.getsockname()
        self.args = (signer, static, handler, pattern, profile)
        self._closed = False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        while True:
            try:
                client, addr = self.sock.accept()
            except OSError:
                if self._closed:
                    return
                # out of file descriptors, or a client that was gone already: the next one may succeed
                time.sleep(ACCEPT_PAUSE)
                continue
            if self._closed:  # close() does not wake a thread that waits in accept() on every system
                client.close()
                return
            ip = addr[0]
            with self._count_lock:
                over = self._per_address.get(ip, 0) >= self.max_per_address
                if not over:
                    self._per_address[ip] = self._per_address.get(ip, 0) + 1
            if over:
                client.close()
                continue
            if not self._slots.acquire(blocking=False):  # too many connections: refuse (audit P8)
                self._leave(ip)
                client.close()
                continue
            try:
                threading.Thread(target=self._serve, args=(client, ip), daemon=True).start()
            except RuntimeError:  # the system gives no more threads: refuse this one, keep listening
                self._slots.release()
                self._leave(ip)
                client.close()

    def _leave(self, ip):
        with self._count_lock:
            n = self._per_address.get(ip, 1) - 1
            if n > 0:
                self._per_address[ip] = n
            else:
                self._per_address.pop(ip, None)

    def _serve(self, client, ip):
        try:
            serve_connection(client, *self.args, idle_timeout=self.idle_timeout, **self._pq)
        finally:
            self._slots.release()
            self._leave(ip)

    def close(self):
        """Stop listening. Channels that are open stay open until their client leaves."""
        self._closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)  # wakes the thread that waits in accept()
        except OSError:
            pass
        self.sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def serve(host, port, signer, static, handler, pattern="XX", profile="full", **kw):
    return Server(host, port, signer, static, handler, pattern, profile, **kw)
