"""Reopening a channel with a ticket (SPEC §5.8): NNpsk2 keyed by what an earlier channel left."""
import socket
import threading
import time

import pytest

from volmandaat import link
from volmandaat import message as m
from volmandaat.bridge import Peer, ToolHost
from volmandaat.link import LinkError, Server, Tickets, connect, recv_frame
from volmandaat.noise import (RESUME_PATTERN, TICKET_IDLEN, Handshake, KemKeyPair, KeyPair, NoiseError, base_of, has_psk,
                       hybrid_available, mode_of)
from volmandaat.session import frame
from volmandaat.token import PQSigner, Signer, issue, pq_signatures_available, token_hash

needs_pq = pytest.mark.skipif(not (hybrid_available() and pq_signatures_available()),
                              reason="needs cryptography >= 48 with ML-KEM and ML-DSA")
MODES = ["classic", pytest.param("hybrid", marks=needs_pq), pytest.param("pq", marks=needs_pq)]
FULL = {"classic": 468, "hybrid": 2756, "pq": 24264}   # bytes of a full opening without framing


def echo(conn, msg):
    return {"v": 1, "op": "result", "id": msg["id"], "res": {"resumed": conn.resumed}}


class Counted:
    """A socket that counts the bytes it sends and receives."""

    def __init__(self, sock, tally):
        self._s, self._t = sock, tally

    def sendall(self, data):
        self._t["out"] += len(data)
        return self._s.sendall(data)

    def recv(self, n):
        data = self._s.recv(n)
        self._t["in"] += len(data)
        return data

    def __getattr__(self, name):
        return getattr(self._s, name)


@pytest.fixture
def tally(monkeypatch):
    t = {"out": 0, "in": 0, "connections": 0}
    real = socket.create_connection

    def counted(*a, **kw):
        t["connections"] += 1
        return Counted(real(*a, **kw), t)

    monkeypatch.setattr(link.socket, "create_connection", counted)
    return t


def parties(mode):
    """Keys and arguments of a server and a client in one security mode."""
    ss, cs = Signer(), Signer()
    skw, ckw = {"security": mode}, {"security": mode, "expect_peer": ss.public}
    if mode == "pq":
        spq, cpq = PQSigner(), PQSigner()
        skw["pq_signer"] = spq
        ckw.update(pq_signer=cpq, expect_peer_pq=spq.id)
        return ss, KemKeyPair(), skw, cs, KemKeyPair(), ckw
    return ss, KeyPair(), skw, cs, KeyPair(), ckw


def ask(conn):
    return conn.request({"v": 1, "op": "call", "id": conn.next_id(), "to": "x"})["res"]


# ---- the handshake itself ---------------------------------------------------------------------

def full(pattern="XX", **kw):
    i = Handshake(pattern, True, s=KeyPair(), resume=True, **kw)
    r = Handshake(pattern, False, s=KeyPair(), resume=True, **kw)
    for step in range(len(i.msgs)):
        a, b = (i, r) if step % 2 == 0 else (r, i)
        b.read(a.write(b""))
    return i.result, r.result


def reopen(tid, key_i, key_r, e=(None, None)):
    i = Handshake(RESUME_PATTERN, True, psk=key_i, resume=True, _e=e[0])
    found = {}
    r = Handshake(RESUME_PATTERN, False, psk=lambda rs: found.get("key"), resume=True, _e=e[1])
    m1 = i.write(tid)
    assert r.read(m1) == tid
    found["key"] = key_r
    m2 = r.write(b"")
    i.read(m2)
    return i.result, r.result, (m1, m2)


def test_pattern_is_a_classic_psk_pattern_of_two_small_messages():
    assert has_psk(RESUME_PATTERN) and mode_of(RESUME_PATTERN) == "classic" and base_of(RESUME_PATTERN) == "NN"
    ti, tr = full()
    tid, key = ti.take_ticket()
    _, _, (m1, m2) = reopen(tid, key, key)
    assert (len(m1), len(m2)) == (64, 48) and len(tid) == TICKET_IDLEN and len(key) == 32


def test_both_ends_derive_the_same_ticket_and_it_is_given_once():
    ti, tr = full()
    a, b = ti.take_ticket(), tr.take_ticket()
    assert a == b and ti.take_ticket() is None and tr.take_ticket() is None
    plain_i = Handshake("NN", True)
    plain_r = Handshake("NN", False)
    plain_r.read(plain_i.write(b""))
    plain_i.read(plain_r.write(b""))
    assert plain_i.result.take_ticket() is None  # only when asked for


def test_ticket_is_not_one_of_the_transport_keys():
    ti, tr = full()
    tid, key = ti.take_ticket()
    assert key not in (ti._send.k, ti._recv.k) and tid not in (ti._send.k[:16], ti._recv.k[:16])
    assert tid != ti.handshake_hash[:16]


def test_each_reopening_gives_a_new_ticket_and_the_old_one_opens_nothing():
    ti, tr = full("XXhfs" if hybrid_available() else "XX")
    tid, key = ti.take_ticket()
    seen = {(tid, key)}
    for _ in range(4):
        ri, rr, _ = reopen(tid, key, key)
        assert rr.decrypt(ri.encrypt(b"again")) == b"again"
        nxt = ri.take_ticket()
        assert nxt == rr.take_ticket() and nxt not in seen
        seen.add(nxt)
        old_key, (tid, key) = key, nxt
        with pytest.raises(NoiseError):  # the responder moved on to the new key
            reopen(tid, old_key, key)


def test_wrong_ticket_key_is_refused_by_the_initiator():
    ti, tr = full()
    tid, key = ti.take_ticket()
    with pytest.raises(NoiseError):
        reopen(tid, key, bytes(32))


def test_responder_waits_for_the_initiators_first_message():
    ti, tr = full()
    tid, key = ti.take_ticket()
    ri, rr, _ = reopen(tid, key, key)
    assert rr.peer_confirmed is False
    with pytest.raises(NoiseError, match="holds the ticket"):
        rr.encrypt(b"too early")
    with pytest.raises(NoiseError, match="holds the ticket"):
        reopen(tid, key, key)[1].datagram().encrypt(b"too early")
    assert rr.decrypt(ri.encrypt(b"it is me")) == b"it is me" and rr.peer_confirmed
    assert ri.decrypt(rr.encrypt(b"welcome back")) == b"welcome back"


def test_someone_without_the_key_cannot_take_the_channel_over():
    """An attacker who saw the ticket id answers or opens with a key of their own: nothing decrypts."""
    ti, tr = full()
    tid, key = ti.take_ticket()
    stranger = Handshake(RESUME_PATTERN, True, psk=bytes([7]) * 32)
    found = {}
    r = Handshake(RESUME_PATTERN, False, psk=lambda rs: found.get("key"), resume=True)
    assert r.read(stranger.write(tid)) == tid
    found["key"] = key
    reply = r.write(b"")
    with pytest.raises(NoiseError):
        stranger.read(reply)
    with pytest.raises(NoiseError):  # and the responder never accepts what the stranger would send
        r.result.decrypt(b"\x00" * 40)
    assert r.result.peer_confirmed is False


def test_recorded_reopening_stays_closed_without_the_ticket_key():
    """All X25519 private keys of a recorded reopening, but not the ticket key: no plaintext.
    This is what keeps reopened hybrid and post-quantum channels secret from a quantum computer."""
    ti, tr = full()
    tid, key = ti.take_ticket()
    ei, er = KeyPair(), KeyPair()
    ri, rr, (m1, m2) = reopen(tid, key, key, e=(ei, er))
    secret = ri.encrypt(b"invoice 2026-118")
    for guess in (bytes(32), tid + tid, ti.handshake_hash):
        spy = Handshake(RESUME_PATTERN, False, psk=guess, _e=er)   # knows er and (through DH) the ee secret
        spy.read(m1)
        assert spy.write(b"") != m2
        with pytest.raises(NoiseError):
            spy.result._recv.decrypt(b"", secret)
    assert rr.decrypt(secret) == b"invoice 2026-118"


def test_later_ticket_does_not_open_an_earlier_recording():
    """Stealing today's ticket does not open yesterday's traffic: every use replaces the key one-way."""
    ti, tr = full()
    tid, key = ti.take_ticket()
    ei, er = KeyPair(), KeyPair()
    ri, rr, (m1, m2) = reopen(tid, key, key, e=(ei, er))
    secret = ri.encrypt(b"yesterday")
    stolen_id, stolen_key = ri.take_ticket()
    spy = Handshake(RESUME_PATTERN, False, psk=stolen_key, _e=er)
    spy.read(m1)
    spy.write(b"")
    with pytest.raises(NoiseError):
        spy.result._recv.decrypt(b"", secret)


def test_one_way_patterns_have_nothing_to_reopen():
    with pytest.raises(NoiseError, match="one-way"):
        Handshake("K", True, s=KeyPair(), rs=KeyPair().public, resume=True)
    with pytest.raises(NoiseError, match="one-way"):
        Handshake("Npsk0", False, s=KeyPair(), psk=bytes(32), resume=True)


def test_reopening_pattern_agrees_with_another_noise_library():
    noise_lib = pytest.importorskip("noise.connection")
    key = bytes(range(32, 64))
    for we_initiate in (True, False):
        other = noise_lib.NoiseConnection.from_name(b"Noise_NNpsk2_25519_ChaChaPoly_BLAKE2s")
        (other.set_as_responder if we_initiate else other.set_as_initiator)()
        other.set_psks(key)
        other.set_prologue(b"AXL/1")
        other.start_handshake()
        us = Handshake(RESUME_PATTERN, we_initiate, psk=key)
        if we_initiate:
            assert bytes(other.read_message(us.write(b"0123456789abcdef"))) == b"0123456789abcdef"
            us.read(bytes(other.write_message(b"")))
            assert bytes(other.decrypt(us.result.encrypt(b"ping"))) == b"ping"
        else:
            assert us.read(bytes(other.write_message(b"0123456789abcdef"))) == b"0123456789abcdef"
            other.read_message(us.write(b""))
            assert us.result.decrypt(bytes(other.encrypt(b"ping"))) == b"ping"
        assert us.result.handshake_hash == other.get_handshake_hash()


# ---- over TCP ---------------------------------------------------------------------------------

@pytest.mark.parametrize("mode", MODES)
def test_reopened_channel_costs_136_bytes_in_every_mode(mode, tally):
    ss, sst, skw, cs, cst, ckw = parties(mode)
    server_tickets, client_tickets = Tickets(), Tickets()
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=server_tickets, **skw) as srv:
        host, port = srv.address
        first = connect(host, port, cs, cst, tickets=client_tickets, **ckw)
        opened = tally["out"] + tally["in"]
        assert not first.resumed and ask(first) == {"resumed": False}
        # a full opening: the handshake and two hellos (with the wish for a ticket), plus framing
        assert FULL[mode] < opened < FULL[mode] + 40
        first.close()
        for _ in range(3):
            tally.update(out=0, **{"in": 0})
            again = connect(host, port, cs, cst, tickets=client_tickets, **ckw)
            # 64 + 48 bytes of handshake, 16 of confirmation, 8 of framing
            assert (tally["out"], tally["in"]) == (86, 50)
            assert again.resumed and again.mode == mode and again.peer_key == ss.public
            assert again.remote_static == first.remote_static and again.require_pq == first.require_pq
            assert again.peer_pq == first.peer_pq and again.psk == first.psk
            assert ask(again) == {"resumed": True}
            again.close()
    assert len(server_tickets) == 1 and len(client_tickets) == 1


def test_a_ticket_works_once(tally):
    ss, sst, skw, cs, cst, ckw = parties("classic")
    st, ct = Tickets(), Tickets()
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as srv:
        host, port = srv.address
        connect(host, port, cs, cst, tickets=ct, **ckw).close()
        used = ct._by_name[(host, port)]
        second = connect(host, port, cs, cst, tickets=ct, **ckw)
        assert second.resumed and ask(second) == {"resumed": True}  # the answer proves that the server used it up
        ct._put(ct._by_name, (host, port), used)      # a copy of the ticket that was just used
        tally["connections"] = 0
        conn = connect(host, port, cs, cst, tickets=ct, **ckw)
        assert not conn.resumed and ask(conn) == {"resumed": False}
        assert tally["connections"] == 1               # "no" came back and the full handshake followed
        assert connect(host, port, cs, cst, tickets=ct, **ckw).resumed  # the new channel gave a new ticket


def test_wrong_key_falls_back_to_the_full_handshake(tally):
    ss, sst, skw, cs, cst, ckw = parties("classic")
    st, ct = Tickets(), Tickets()
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as srv:
        host, port = srv.address
        connect(host, port, cs, cst, tickets=ct, **ckw).close()
        good = ct._by_name[(host, port)]
        ct._put(ct._by_name, (host, port), good.renewed(good.id, bytes(32)))
        tally["connections"] = 0
        conn = connect(host, port, cs, cst, tickets=ct, **ckw)
        assert not conn.resumed and conn.peer_key == ss.public and tally["connections"] == 2
        assert ask(conn) == {"resumed": False}


def test_server_that_forgot_or_never_kept_tickets():
    ss, sst, skw, cs, cst, ckw = parties("classic")
    st, ct = Tickets(), Tickets()
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as srv:
        host, port = srv.address
        connect(host, port, cs, cst, tickets=ct, **ckw).close()
        st.forget()                                    # as after a restart
        conn = connect(host, port, cs, cst, tickets=ct, **ckw)
        assert not conn.resumed and ask(conn) == {"resumed": False}
    with Server("127.0.0.1", 0, ss, sst, echo, **skw) as srv:  # a server without a store
        host, port = srv.address
        ct2 = Tickets()
        connect(host, port, cs, cst, tickets=ct2, **ckw).close()
        assert len(ct2) == 0                            # it offered none, so none is kept
        assert not connect(host, port, cs, cst, tickets=ct2, **ckw).resumed
        # and a client that arrives with a ticket from elsewhere is sent to the full handshake
        ct._put(ct._by_name, (host, port), _spare(cs, ss, cst.public))
        assert not connect(host, port, cs, cst, tickets=ct, **ckw).resumed


def _spare(cs, ss, static=None):
    return link._Ticket(id=bytes(16), key=bytes(32), expires=time.monotonic() + 60, pattern="XX", mode="classic",
                        psk=False, profile="full", local_key=cs.public, local_pq=None, local_static=static,
                        peer_key=ss.public, peer_pq_key=None, peer_pq=None, remote_static=None, require_pq=False,
                        psk_id=None, door=None, carry={})


def test_client_without_a_store_gets_no_ticket():
    ss, sst, skw, cs, cst, ckw = parties("classic")
    st = Tickets()
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as srv:
        host, port = srv.address
        conn = connect(host, port, cs, cst, **ckw)
        assert ask(conn) == {"resumed": False} and len(st) == 0


def test_tickets_expire():
    now = [1000.0]
    ss, sst, skw, cs, cst, ckw = parties("classic")
    st, ct = Tickets(lifetime=600, clock=lambda: now[0]), Tickets(clock=lambda: now[0])
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as srv:
        host, port = srv.address
        connect(host, port, cs, cst, tickets=ct, **ckw).close()
        assert ct._by_name[(host, port)].expires == 1600.0   # the shorter of the two lifetimes
        now[0] += 500
        assert connect(host, port, cs, cst, tickets=ct, **ckw).resumed
        assert ct._by_name[(host, port)].expires == 1600.0   # reopening does not extend it
        now[0] += 101
        conn = connect(host, port, cs, cst, tickets=ct, **ckw)
        assert not conn.resumed                               # the full handshake is due again
        assert ct._by_name[(host, port)].expires == now[0] + 600


def test_pins_are_checked_when_reopening():
    ss, sst, skw, cs, cst, ckw = parties("classic")
    st, ct = Tickets(), Tickets()
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as srv:
        host, port = srv.address
        conn = connect(host, port, cs, cst, tickets=ct, **ckw)
        static = conn.remote_static
        conn.close()
        other = Signer().public
        with pytest.raises(LinkError, match="pinned"):   # no reopening, and the full handshake says no
            connect(host, port, cs, cst, tickets=ct, **dict(ckw, expect_peer=other))
        connect(host, port, cs, cst, tickets=ct, **ckw).close()
        assert connect(host, port, cs, cst, tickets=ct, remote_static=static, **ckw).resumed
        with pytest.raises((LinkError, NoiseError)):
            connect(host, port, cs, cst, tickets=ct, remote_static=KeyPair().public, **ckw)


def test_another_identity_or_configuration_does_not_reopen():
    ss, sst, skw, cs, cst, ckw = parties("classic")
    st, ct = Tickets(), Tickets()
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as srv:
        host, port = srv.address
        connect(host, port, cs, cst, tickets=ct, **ckw).close()
        assert not connect(host, port, Signer(), cst, tickets=ct, **ckw).resumed      # another identity
        connect(host, port, cs, cst, tickets=ct, **ckw).close()
        assert not connect(host, port, cs, KeyPair(), tickets=ct, **ckw).resumed      # another static key
        connect(host, port, cs, cst, tickets=ct, **ckw).close()
        assert not connect(host, port, cs, cst, tickets=ct, profile="core", **ckw).resumed
    # the same store behind a server with another identity: its tickets are not honoured
    connect_to = {}
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as srv:
        connect_to["a"] = srv.address
        connect(*srv.address, cs, cst, tickets=ct, **ckw).close()
        ticket = ct._by_name[srv.address]
    s2 = Signer()
    with Server("127.0.0.1", 0, s2, sst, echo, tickets=st, **skw) as srv:
        ct._put(ct._by_name, srv.address, ticket)
        with pytest.raises(LinkError, match="pinned"):
            connect(*srv.address, cs, cst, tickets=ct, **ckw)


def test_pre_shared_key_stays_required():
    """With a pre-shared key the ticket only works while both ends still hold that same key."""
    ss, sst, skw, cs, cst, ckw = parties("classic")
    key = bytes(range(32))
    st, ct = Tickets(), Tickets()
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, psk=key, **skw) as srv:
        host, port = srv.address
        connect(host, port, cs, cst, tickets=ct, psk=key, **ckw).close()
        conn = connect(host, port, cs, cst, tickets=ct, psk=key, **ckw)
        assert conn.resumed and conn.psk and conn.mode == "classic"
        conn.close()
        with pytest.raises((LinkError, NoiseError, OSError)):   # the client lost or changed the key
            connect(host, port, cs, cst, tickets=ct, psk=bytes(32), **ckw)
        connect(host, port, cs, cst, tickets=ct, psk=key, **ckw).close()
        ticket = ct._by_name[(host, port)]
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, psk=bytes([9]) * 32, **skw) as srv:  # the server changed it
        ct._put(ct._by_name, srv.address, ticket)
        with pytest.raises((LinkError, NoiseError, OSError)):
            connect(*srv.address, cs, cst, tickets=ct, psk=key, **ckw)


def test_damaged_or_unknown_request_is_answered_with_no_and_the_full_handshake_still_works():
    ss, sst, skw, cs, cst, ckw = parties("classic")
    st = Tickets()
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as srv:
        for junk in (b"", b"\x00" * 10, b"\x01" * 64, b"\x02" * 200):
            sock = socket.create_connection(srv.address, timeout=5)
            sock.sendall(frame(b"") + frame(junk))
            assert recv_frame(sock) == b""             # "no": go on with the full handshake
            hs = Handshake("XX", True, s=KeyPair())
            sock.sendall(frame(hs.write(b"")))
            hs.read(recv_frame(sock))                  # the server answers the full handshake
            sock.close()
        sock = socket.create_connection(srv.address, timeout=5)
        sock.sendall(frame(b"") + frame(b"\x01" * 64))
        assert recv_frame(sock) == b""
        sock.sendall(frame(b""))                       # asking twice is not a handshake: closed
        with pytest.raises(LinkError):
            recv_frame(sock)


def test_older_server_that_closes_on_the_request(tally):
    """A peer from before reopening existed drops the connection; the client starts again in full."""
    ss, sst, skw, cs, cst, ckw = parties("classic")
    lsock = socket.socket()
    lsock.bind(("127.0.0.1", 0))
    lsock.listen()

    def old_server():
        for _ in range(2):
            c, _addr = lsock.accept()
            first = recv_frame(c)
            if not first:
                c.close()                              # "not a handshake message"
                continue
            c.sendall(b"")                             # the full handshake would go on from here
            c.close()

    threading.Thread(target=old_server, daemon=True).start()
    ct = Tickets()
    ct._put(ct._by_name, lsock.getsockname(), _spare(cs, ss, cst.public))
    with pytest.raises((LinkError, NoiseError, OSError)):   # the stand-in answers nothing useful
        connect(*lsock.getsockname(), cs, cst, tickets=ct, **ckw)
    assert tally["connections"] == 2 and len(ct) == 0       # the second connection was a full attempt
    lsock.close()


def test_store_limits_and_forget():
    with pytest.raises(LinkError):
        Tickets(lifetime=0)
    with pytest.raises(LinkError):
        Tickets(lifetime=8 * 24 * 3600)
    with pytest.raises(LinkError):
        Tickets(max_tickets=0)
    with pytest.raises(LinkError):
        Server("127.0.0.1", 0, Signer(), KeyPair(), echo, tickets=True)
    st = Tickets(max_tickets=20)
    a, b = Signer().public, Signer().public

    def put(peer, n):
        t = _spare(Signer(), Signer())
        t.peer_key, t.id = peer, bytes([n]) * 16
        st._put(st._by_id, t.id, t)

    for n in range(12):
        put(a, n)
    assert len(st) == link.MAX_TICKETS_PER_PEER           # one identity keeps only a few
    assert st._take(st._by_id, bytes([3]) * 16) is None and st._take(st._by_id, bytes([11]) * 16) is not None
    for n in range(100, 130):
        put(Signer().public, n)
    assert len(st) == 20                                   # the oldest go first
    put(b, 200)
    st.forget(b)
    assert st._take(st._by_id, bytes([200]) * 16) is None and len(st) == 19
    st.forget()
    assert len(st) == 0


def test_only_a_sensible_lifetime_is_accepted_from_the_peer():
    for bad in (None, {}, {"resume": True}, {"resume": -5}, {"resume": 0}, {"resume": 1.5}, {"resume": "1"},
                {"resume": link.MAX_RESUME_LIFETIME + 1}):
        assert link._resume_seconds({"op": "hello", "meta": bad} if bad is not None else {"op": "hello"}) == 0
    assert link._resume_seconds({"meta": {"resume": 3600}}) == 3600


# ---- rights carry over ------------------------------------------------------------------------

def test_rights_shown_before_stay_known_after_reopening():
    """The device remembers the chains a peer has shown on this channel; after reopening the peer
    names them by hash again (32 bytes instead of the whole chain). Every use is still checked."""
    owner, device, agent = Signer(), Signer(), Signer()
    host = ToolHost(device, owner.public)
    done = []
    host.add_tool("lamp.set", "Switch the lamp.", "{on: bool}", lambda a: done.append(a) or {"ok": True})
    tok = issue(owner, agent.public, "lamp.*", ["call"], int(time.time()) + 600, rsc=device.public)
    full_cap = {"chain": ["b64:" + m.b64e(tok)]}
    short = {"h": "b64:" + m.b64e(token_hash(tok))}
    st, ct = Tickets(), Tickets()

    def call(conn, cap):
        return conn.request({"v": 1, "op": "call", "id": conn.next_id(), "to": "lamp.set", "args": {"on": True},
                             "cap": cap})

    with Server("127.0.0.1", 0, device, KeyPair(), host.handle, tickets=st) as srv:
        a = connect(*srv.address, agent, tickets=ct, expect_peer=device.public)
        assert call(a, short)["op"] == "error"               # never shown
        assert call(a, full_cap)["op"] == "result" and call(a, short)["op"] == "result"
        a.close()
        b = connect(*srv.address, agent, tickets=ct, expect_peer=device.public)
        assert b.resumed and call(b, short)["op"] == "result"
        b.close()
        c = connect(*srv.address, agent, expect_peer=device.public)     # a new channel knows nothing
        assert not c.resumed and call(c, short)["op"] == "error"
        c.close()
        # another identity cannot reopen the agent's channel, so it cannot use the remembered chain
        thief = Signer()
        d = connect(*srv.address, thief, tickets=ct, expect_peer=device.public)
        assert not d.resumed and call(d, short)["op"] == "error"
    assert len(done) == 3


def test_bridge_peer_keeps_its_short_form_across_reopening():
    owner, device, agent = Signer(), Signer(), Signer()
    host = ToolHost(device, owner.public)
    host.add_tool("lamp.set", "Switch the lamp.", "{on: bool}", lambda a: {"ok": True})
    st, ct = Tickets(), Tickets()
    with Server("127.0.0.1", 0, device, KeyPair(), host.handle, tickets=st) as srv:
        peer = Peer("lamp", lambda: connect(*srv.address, agent, tickets=ct, expect_peer=device.public))
        assert peer.request({"v": 1, "op": "discover", "id": 0})["op"] in ("result", "error")
        peer.sent_full.add(b"h" * 32)
        peer.conn.close()
        peer.conn = None
        assert peer.request({"v": 1, "op": "discover", "id": 0})["op"] in ("result", "error")
        assert peer.conn.resumed and b"h" * 32 in peer.sent_full
        st.forget()
        peer.conn.close()
        peer.conn = None
        peer.request({"v": 1, "op": "discover", "id": 0})
        assert not peer.conn.resumed and not peer.sent_full   # a new channel: show the chains again


# ---- classic stays available next to the stronger modes ----------------------------------------

@needs_pq
def test_one_service_two_doors_classic_for_devices_that_cannot_do_more():
    """A gateway serves hybrid, and classic on a second listener for a small or older device.
    Each door speaks one mode only, so nothing is negotiated and nobody is moved down."""
    owner, device = Signer(), Signer()
    host = ToolHost(device, owner.public)
    host.add_tool("meter.read", "Read the meter.", "{}", lambda a: {"kwh": 1234})
    new, old = Signer(), Signer()
    cap = {}
    for who in (new, old):
        tok = issue(owner, who.public, "meter.*", ["call"], int(time.time()) + 600, rsc=device.public)
        cap[who.public] = {"chain": ["b64:" + m.b64e(tok)]}
    static = KeyPair()

    def read(conn, who):
        r = conn.request({"v": 1, "op": "call", "id": conn.next_id(), "to": "meter.read", "args": {},
                          "cap": cap[who.public]})
        return r["op"], conn.mode

    with Server("127.0.0.1", 0, device, static, host.handle, security="hybrid") as strong, \
            Server("127.0.0.1", 0, device, static, host.handle, security="classic") as plain:
        assert read(connect(*strong.address, new, security="hybrid", expect_peer=device.public), new) == \
            ("result", "hybrid")
        assert read(connect(*plain.address, old, expect_peer=device.public), old) == ("result", "classic")
        with pytest.raises((LinkError, NoiseError, OSError)):   # the strong door does not speak classic
            connect(*strong.address, old, expect_peer=device.public, timeout=3)
        with pytest.raises((LinkError, NoiseError, OSError)):   # and the plain door does not speak hybrid
            connect(*plain.address, new, security="hybrid", expect_peer=device.public, timeout=3)
        # the old device's right is its own: it does not work for the other identity
        conn = connect(*plain.address, new, expect_peer=device.public)
        r = conn.request({"v": 1, "op": "call", "id": 1, "to": "meter.read", "args": {}, "cap": cap[old.public]})
        assert r["op"] == "error"


# ---- findings of the audit of 2026-12-19 (docs/audits/2026-12-19-compaction-audit.md) ----------

def _reopen_request(ticket):
    hs = Handshake(RESUME_PATTERN, True, psk=ticket.key, resume=True)
    return hs, frame(b"") + frame(hs.write(ticket.id))


def test_tp5_a_stranger_who_read_the_ticket_id_cannot_use_or_burn_the_ticket():
    ss, sst, skw, cs, cst, ckw = parties("classic")
    st, ct = Tickets(), Tickets()
    errors = []
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as srv:
        host, port = srv.address
        connect(host, port, cs, cst, tickets=ct, **ckw).close()
        ticket = ct._by_name[(host, port)]
        before = dict(st._by_id)
        # the stranger knows the id (it can be read from the wire) but not the key
        stranger = Handshake(RESUME_PATTERN, True, psk=bytes([3]) * 32)
        sock = socket.create_connection((host, port), timeout=5)
        sock.sendall(frame(b"") + frame(stranger.write(ticket.id)))
        assert len(recv_frame(sock)) == 48               # the server answers ...
        sock.sendall(frame(b"\x00" * 16))                # ... but the confirmation cannot be made
        with pytest.raises(LinkError):
            recv_frame(sock)                              # closed
        sock.close()
        assert dict(st._by_id) == before                  # nothing was used up or added
        conn = connect(host, port, cs, cst, tickets=ct, **ckw)
        assert conn.resumed and ask(conn) == {"resumed": True}
    assert not errors


def test_tp5_no_confirmation_means_no_channel_and_the_handshake_deadline_applies():
    ss, sst, skw, cs, cst, ckw = parties("classic")
    st, ct = Tickets(), Tickets()
    lsock = socket.socket()
    lsock.bind(("127.0.0.1", 0))
    lsock.listen()
    outcome = []

    def one():
        c, _ = lsock.accept()
        try:
            link.accept(c, ss, sst, tickets=st, timeout=1)
            outcome.append("channel")
        except (LinkError, NoiseError, OSError) as e:
            outcome.append(type(e).__name__)
        c.close()

    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as srv:
        connect(*srv.address, cs, cst, tickets=ct, **ckw).close()
        ticket = ct._by_name[srv.address]
    for t in st._by_id.values():
        t.door = None                                     # as kept by a bare accept()
    threading.Thread(target=one, daemon=True).start()
    hs, request = _reopen_request(ticket)
    sock = socket.create_connection(lsock.getsockname(), timeout=5)
    sock.sendall(request)
    hs.read(recv_frame(sock))                             # message 2, and then silence
    time.sleep(1.5)
    assert outcome in (["LinkError"], ["TimeoutError"])   # timed out within the handshake deadline
    assert len(st._by_id) == 1 and ticket.id in st._by_id
    lsock.close()


def test_tp5_a_ticket_confirmed_twice_at_the_same_time_opens_one_channel():
    ss, sst, skw, cs, cst, ckw = parties("classic")
    st, ct = Tickets(), Tickets()
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as srv:
        host, port = srv.address
        connect(host, port, cs, cst, tickets=ct, **ckw).close()
        ticket = ct._by_name[(host, port)]
        socks = []
        for _ in range(2):                                # two requests with the same ticket, both answered
            hs, request = _reopen_request(ticket)
            sock = socket.create_connection((host, port), timeout=5)
            sock.sendall(request)
            hs.read(recv_frame(sock))
            socks.append((sock, hs.result))
        results = []
        for sock, tr in socks:                            # both confirm; only the first gets a channel
            sock.sendall(frame(tr.encrypt(b"")))
            sock.sendall(frame(tr.encrypt(m.to_binary({"v": 1, "op": "call", "id": 1, "to": "x"}))))
            try:
                results.append(m.from_binary(tr.decrypt(recv_frame(sock)))["op"])
            except (LinkError, NoiseError, OSError):
                results.append("closed")
        assert sorted(results) == ["closed", "result"] and len(st._by_id) == 1


def test_tp3_a_ticket_reopens_only_at_the_listener_that_gave_it():
    """Two servers share one store: the second is stricter, so the first one's ticket must not open it."""
    ss, sst, skw, cs, cst, ckw = parties("classic")
    st, ct = Tickets(), Tickets()
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as a, \
            Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as b:
        connect(*a.address, cs, cst, tickets=ct, **ckw).close()
        ct._put(ct._by_name, b.address, ct._by_name[a.address])
        conn = connect(*b.address, cs, cst, tickets=ct, **ckw)
        assert not conn.resumed                            # full handshake at b, by b's rules
        assert connect(*a.address, cs, cst, tickets=ct, **ckw).resumed


@needs_pq
def test_tp3_a_stricter_demand_for_post_quantum_identities_is_not_skipped():
    ss, sst, skw, cs, cst, ckw = parties("hybrid")
    spq, cpq = PQSigner(), PQSigner()
    st, ct = Tickets(), Tickets()
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, pq_signer=spq, **skw) as srv:
        host, port = srv.address
        first = connect(host, port, cs, cst, tickets=ct, pq_signer=cpq, **ckw)
        assert first.require_pq is False and first.peer_pq == spq.id
        first.close()
        strict = connect(host, port, cs, cst, tickets=ct, pq_signer=cpq, require_pq=True, **ckw)
        assert strict.require_pq is True and not strict.resumed   # asked for more: proven in full
        strict.close()
        again = connect(host, port, cs, cst, tickets=ct, pq_signer=cpq, require_pq=True, **ckw)
        assert again.resumed and again.require_pq is True


def test_tp4_strangers_do_not_push_out_the_tickets_of_peers_that_showed_a_right():
    st = Tickets(max_tickets=10)

    def put(n, shown):
        t = _spare(Signer(), Signer())
        t.id = n.to_bytes(16, "big")
        if shown:
            t.carry["caps"] = {b"h": [b"token"]}
        st._put(st._by_id, t.id, t)
        return t.id

    known = [put(n, True) for n in range(4)]
    for n in range(100, 160):                              # sixty throw-away identities
        put(n, False)
    assert len(st) == 10 and all(k in st._by_id for k in known)
    more = [put(n, True) for n in range(200, 210)]         # only known peers: the oldest go
    assert len(st) == 10 and all(k in st._by_id for k in more)


def test_tp6_a_key_lookup_that_fails_is_a_refusal_not_a_crash(capsys):
    table = {}
    errors = []
    ss, sst, cs, cst = Signer(), KeyPair(), Signer(), KeyPair()
    with Server("127.0.0.1", 0, ss, sst, echo, pattern="IKpsk2", psk=lambda rs: table[rs],
                tickets=Tickets()) as srv:
        with pytest.raises((LinkError, NoiseError, OSError)):
            connect(*srv.address, cs, cst, pattern="IKpsk2", remote_static=sst.public, psk=bytes(32), timeout=3)
        table[cst.public] = bytes(range(32))
        conn = connect(*srv.address, cs, cst, pattern="IKpsk2", remote_static=sst.public, psk=bytes(range(32)))
        assert ask(conn) == {"resumed": False}
    assert "Traceback" not in capsys.readouterr().err and not errors
    with pytest.raises(NoiseError):
        h = Handshake("NNpsk0", True, psk=lambda rs: 1 / 0)
        h.write(b"")
    assert link._psk_id(lambda rs: table["missing"], b"x") is False


def test_tp7_a_ticket_survives_a_connection_that_could_not_be_made():
    ss, sst, skw, cs, cst, ckw = parties("classic")
    st, ct = Tickets(), Tickets()
    with Server("127.0.0.1", 0, ss, sst, echo, tickets=st, **skw) as srv:
        host, port = srv.address
        connect(host, port, cs, cst, tickets=ct, **ckw).close()
        ticket = ct._by_name[(host, port)]
        real = link.socket.create_connection
        link.socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(ConnectionRefusedError())
        try:
            with pytest.raises(ConnectionRefusedError):
                connect(host, port, cs, cst, tickets=ct, **ckw)
        finally:
            link.socket.create_connection = real
        assert ct._by_name[(host, port)] is ticket
        # an attempt that does not fit the ticket (another pin) fails in full and leaves the ticket alone
        with pytest.raises(LinkError, match="pinned"):
            connect(host, port, cs, cst, tickets=ct, **dict(ckw, expect_peer=Signer().public))
        assert ct._by_name[(host, port)] is ticket
        assert connect(host, port, cs, cst, tickets=ct, **ckw).resumed


def test_tp9_expired_tickets_are_dropped_when_the_store_is_used():
    now = [0.0]
    st = Tickets(lifetime=60, clock=lambda: now[0])
    for n in range(5):
        t = _spare(Signer(), Signer())
        t.id, t.expires = bytes([n]) * 16, 60.0
        st._put(st._by_id, t.id, t)
    assert len(st) == 5
    now[0] = 61.0
    t = _spare(Signer(), Signer())
    t.id, t.expires = b"n" * 16, 120.0
    st._put(st._by_id, t.id, t)
    assert list(st._by_id) == [b"n" * 16]


def test_tp10_a_wrong_pre_shared_key_argument_is_refused_at_once():
    for bad in (b"short", "a" * 32, 7):
        with pytest.raises(LinkError, match="32 bytes"):
            Server("127.0.0.1", 0, Signer(), KeyPair(), echo, psk=bad)
        with pytest.raises(LinkError, match="32 bytes"):
            connect("127.0.0.1", 1, Signer(), KeyPair(), psk=bad)
    with pytest.raises(LinkError, match="Tickets"):
        connect("127.0.0.1", 1, Signer(), KeyPair(), tickets={})


@needs_pq
def test_tp1_classic_listener_of_a_post_quantum_gateway_is_limited():
    """A pq gateway with a classic listener for an old meter: that listener offers the meter's
    tools only, takes no right that belongs to a post-quantum identity, and has its own owner key."""
    from volmandaat.bridge import Door
    owner, owner_pq, old_owner = Signer(), PQSigner(), Signer()
    device, device_pq = Signer(), PQSigner()
    host = ToolHost(device, owner.public, root_pq=owner_pq.id)
    host.add_tool("meter.read", "Read the meter.", "{}", lambda a: {"kwh": 1234})
    host.add_tool("pay.run", "Pay the open invoices.", "{}", lambda a: {"paid": True})
    agent, agent_pq, meter = Signer(), PQSigner(), Signer()
    exp = int(time.time()) + 600
    strong = issue(owner, agent.public, "*", ["call", "discover"], exp, pq=owner_pq, aud_pq=agent_pq.id)
    plain_all = issue(owner, meter.public, "*", ["call", "discover"], exp)          # main owner, Ed25519 only
    for_agent_plain = issue(owner, agent.public, "*", ["call"], exp)
    meter_right = issue(old_owner, meter.public, "*", ["call", "discover"], exp)    # the meters' own owner

    def cap(t):
        return {"chain": ["b64:" + m.b64e(t)]}

    def call(conn, tool, token):
        r = conn.request({"v": 1, "op": "call", "id": conn.next_id(), "to": tool, "args": {}, "cap": cap(token)})
        return r["op"] if r["op"] == "result" else r["err"]["msg"]

    door = Door(allow=["meter.*"], root=old_owner.public, pq_tokens=False)
    with Server("127.0.0.1", 0, device, KemKeyPair(), host.handle, security="pq", pq_signer=device_pq) as main, \
            Server("127.0.0.1", 0, device, KeyPair(), door.serve(host.handle)) as classic:
        pq = connect(*main.address, agent, KemKeyPair(), security="pq", pq_signer=agent_pq,
                     expect_peer_pq=device_pq.id)
        assert call(pq, "pay.run", strong) == "result"
        assert "post-quantum" in call(pq, "pay.run", for_agent_plain)        # the main door wants ML-DSA
        old = connect(*classic.address, meter, expect_peer=device.public)
        assert call(old, "meter.read", meter_right) == "result"
        assert "not offered" in call(old, "pay.run", meter_right)            # not through this door
        assert "trusted key" in call(old, "meter.read", plain_all)           # the main owner's key does not count here
        # someone who has the agent's Ed25519 key (say, forged by a quantum computer) and its pq-bound right
        thief = connect(*classic.address, agent, expect_peer=device.public)
        assert "post-quantum signature is not accepted" in call(thief, "meter.read", strong)
        assert "not offered" in call(thief, "pay.run", strong)
        # discover through the classic door lists the meter's tools only
        r = old.request({"v": 1, "op": "discover", "id": old.next_id(), "cap": cap(meter_right)})
        assert [i["name"] for i in r["res"]["items"]] == ["meter.read"]
    with pytest.raises(ValueError):
        Door(allow=[])
    with pytest.raises(ValueError):
        Door(root=b"short")


def test_tp1_command_line_asks_for_the_tools_of_the_classic_listener(tmp_path):
    from volmandaat.bridge import main as bridge_main
    key = str(tmp_path / "k.json")
    bridge_main(["keygen", key])
    owner = m.b64e(Signer().public)
    with pytest.raises(SystemExit, match="classic-allow"):
        bridge_main(["expose-mcp", "--key", key, "--owner-pub", owner, "--security", "hybrid", "--listen",
                     "127.0.0.1:0", "--classic-listen", "127.0.0.1:0", "--", "python3", "-c",
                     "import sys; [sys.stdout.write('') for _ in sys.stdin]"])


def test_tp2_remembered_rights_are_bounded_in_size_and_a_token_cannot_be_padded():
    from volmandaat.bridge import MAX_CACHED_CAP_BYTES
    from volmandaat.cbor import decode, encode
    from volmandaat.token import TokenError, verify_chain
    owner, device, agent = Signer(), Signer(), Signer()
    host = ToolHost(device, owner.public)
    host.add_tool("lamp.set", "Switch the lamp.", "{on?: bool}", lambda a: {})
    exp = int(time.time()) + 600
    root = issue(owner, agent.public, "*", ["call", "discover"], exp)
    padded = decode(root)
    del padded["sig"]
    padded["nce"] = bytes(40000)
    padded["sig"] = owner.sign(encode(padded))
    with pytest.raises(TokenError, match="nce"):
        verify_chain([encode(padded)], owner.public, agent.public, "call", "lamp.set")

    class Conn:
        peer_key, carry = agent.public, {}

    conn = Conn()
    # long chains of delegations to itself: each one valid, together larger than the bound
    for n in range(40):
        chain = [root]
        for _ in range(7):
            chain.append(issue(agent, agent.public, "*", ["call", "discover"], exp, parent=chain[-1]))
        r = host.handle(conn, {"v": 1, "op": "discover", "id": n,
                               "cap": {"chain": ["b64:" + m.b64e(t) for t in chain]}})
        assert r["op"] == "result"
    kept = conn.carry["caps"]
    assert 0 < sum(len(t) for ch in kept.values() for t in ch) <= MAX_CACHED_CAP_BYTES
    assert len(kept) < 40


def test_tp8_audit_log_says_how_the_caller_came_in(tmp_path):
    import json
    from volmandaat.bridge import AuditLog, Door
    owner, device, agent = Signer(), Signer(), Signer()
    path = str(tmp_path / "audit.jsonl")
    host = ToolHost(device, owner.public, audit=AuditLog(path))
    host.add_tool("meter.read", "Read the meter.", "{}", lambda a: {"kwh": 1})
    tok = issue(owner, agent.public, "meter.*", ["call"], int(time.time()) + 600)
    cap = {"chain": ["b64:" + m.b64e(tok)]}
    st, ct = Tickets(), Tickets()
    door = Door(allow=["meter.*"], name="classic")
    with Server("127.0.0.1", 0, device, KeyPair(), door.serve(host.handle), tickets=st) as srv:
        for _ in range(2):
            c = connect(*srv.address, agent, tickets=ct, expect_peer=device.public)
            assert c.request({"v": 1, "op": "call", "id": c.next_id(), "to": "meter.read", "args": {},
                              "cap": cap})["op"] == "result"
            c.close()
    entries = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    calls = [e for e in entries if e.get("tool") == "meter.read"]
    assert [e.get("resumed", False) for e in calls] == [False, True]
    assert all(e.get("door") == "classic" and "mode" not in e for e in calls)
