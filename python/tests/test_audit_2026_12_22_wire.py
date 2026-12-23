"""Regression tests for the wire findings (W-1 to W-13) of the audit of 1.0.0rc1, 22 December 2026.
Each test fails on 1.0.0rc1 and passes after the repair, unless it says otherwise."""
import errno
import gc
import itertools
import socket
import threading
import time

import pytest

from volmandaat import cbor
from volmandaat import message as m
from volmandaat.guard import act_hash
from volmandaat.legacy import LegacyError, LineDevice, ModbusRtu, _to_register, add_modbus_tools, crc16
from volmandaat.link import LinkError, Server, Tickets, connect, recv_frame
from volmandaat.noise import Handshake, KeyPair, NoiseError
from volmandaat.pico import Pico, PicoDevice, PicoLink, pair
from volmandaat.token import Signer, TokenError, _matches, _pattern_within, issue, verify_chain


# ---- W-1, W-5: one question at a time --------------------------------------------------------

class SlowLine:
    """A cable on which the answers come back in order, a moment later. It notes when a question
    is asked while the answer to another one is still under way."""

    def __init__(self, answer):
        self.answer, self.waiting, self.rx, self.mixed = answer, 0, b"", 0

    def write(self, data):
        self.mixed += self.waiting
        self.waiting += 1
        time.sleep(0.001)
        self.rx += self.answer(data)

    def read(self, n):
        time.sleep(0.0005)
        out, self.rx = self.rx[:n], self.rx[n:]
        if out and not self.rx:
            self.waiting -= 1
        return out


def _together(*jobs):
    errors = []

    def run(job):
        try:
            job()
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=run, args=(j,)) for j in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return errors


def test_W1_two_peers_never_get_each_others_register():
    def answer(frame):
        body = bytes([1, 3, 2]) + frame[2:4]  # each register holds its own number
        return body + crc16(body).to_bytes(2, "little")

    line = SlowLine(answer)
    bus = ModbusRtu(line, timeout=0.5)
    got = {7: set(), 9: set()}
    errors = _together(*(lambda a=a: [got[a].add(bus.read(a)[0]) for _ in range(20)] for a in got))
    assert not errors and got == {7: {7}, 9: {9}} and not line.mixed


def test_W1_two_peers_never_get_each_others_line():
    line = SlowLine(lambda command: b"re " + command)
    scale = LineDevice(line, timeout=0.5)
    got = {"A": set(), "B": set()}
    errors = _together(*(lambda c=c: [got[c].add(scale.ask(c)) for _ in range(10)] for c in got))
    assert not errors and got == {"A": {"re A"}, "B": {"re B"}} and not line.mixed


def test_W5_no_pico_counter_is_used_twice(monkeypatch):
    import volmandaat.pico as pico

    gateway, used = Pico.gateway(*pair()), []
    gateway.session = bytes(16)
    seal = pico.xchacha20poly1305_seal

    def slow(key, nonce, text, ad=b""):
        used.append(nonce)
        return seal(key, nonce, text, ad)

    monkeypatch.setattr(pico, "xchacha20poly1305_seal", slow)

    class Tx(int):  # makes the step between "add one" and "use it" long enough for another thread
        def __add__(self, other):
            time.sleep(0.0005)
            return Tx(int(self) + other)

    gateway.tx = Tx(0)
    heads = []
    assert not _together(*[lambda: [heads.append(gateway.seal(b"x")[1:5]) for _ in range(25)]] * 4)
    assert len(set(used)) == len(used) == 100 and len(set(heads)) == 100


def test_W5_two_callers_of_one_pico_link_each_get_their_answer():
    kid, key = pair()
    device = PicoDevice(kid, key, 1, {"echo": lambda args: {"n": args["n"]}})

    class Loop:
        def __init__(self):
            self.queue, self.open, self.mixed = [], 0, 0

        def send(self, packet):
            self.mixed += bool(self.queue)
            time.sleep(0.001)
            self.queue.append(device.handle(packet))

        def recv(self, timeout):
            time.sleep(0.001)
            return self.queue.pop(0) if self.queue else None

    loop = Loop()
    link = PicoLink(loop, kid, key, timeout=0.1)
    got = {1: set(), 2: set()}
    errors = _together(*(lambda n=n: [got[n].add(link.call("echo", {"n": n})["n"]) for _ in range(20)] for n in got))
    assert not errors and got == {1: {1}, 2: {2}} and not loop.mixed and link.sessions == 1


# ---- W-2: a server that runs out of files or threads keeps listening --------------------------

def _server(**kw):
    return Server("127.0.0.1", 0, Signer(), KeyPair(), lambda conn, msg: None, **kw)


def test_W2_no_file_descriptors_left_does_not_end_the_listener():
    class Short:
        """The listening socket, on a machine that has no file descriptors left for a while."""

        def __init__(self, sock):
            self.sock, self.left = sock, 3

        def accept(self):
            if self.left:
                self.left -= 1
                raise OSError(errno.EMFILE, "too many open files")
            return self.sock.accept()

        def __getattr__(self, name):
            return getattr(self.sock, name)

    with _server() as s:
        connect(*s.address, Signer(), timeout=5).close()
        s.sock = Short(s.sock)
        for _ in range(2):  # the first one wakes the accept() that was already waiting
            connect(*s.address, Signer(), timeout=5).close()
        assert s._thread.is_alive() and s.sock.left == 0


def test_W2_no_threads_left_refuses_one_connection_only(monkeypatch):
    with _server(max_connections=2) as s:
        start, fail = threading.Thread.start, [3]

        def short(thread):
            if thread._target == s._serve and fail[0]:
                fail[0] -= 1
                raise RuntimeError("can't start new thread")
            start(thread)

        monkeypatch.setattr(threading.Thread, "start", short)
        for _ in range(3):  # more than there are places: each one is given back
            with pytest.raises((LinkError, NoiseError, OSError)):
                connect(*s.address, Signer(), timeout=5)
        connect(*s.address, Signer(), timeout=5).close()


def test_W2_close_still_ends_the_listener():
    s = _server()
    s.close()
    s._thread.join(5)
    assert not s._thread.is_alive()


# ---- W-3: only the last star is a wildcard -----------------------------------------------------

def test_W3_a_delegated_pattern_is_never_wider():
    """"a**" covers what starts with "a*"; "a*" also covers "ab", so it does not fit inside."""
    owner, agent, helper = Signer(), Signer(), Signer()
    end = time.time() + 60

    def allowed(parent, child, target):
        first = issue(owner, agent.public, parent, ["call", "delegate"], end)
        chain = [first, issue(agent, helper.public, child, ["call"], end, parent=first)]
        try:
            verify_chain(chain, owner.public, helper.public, "call", target)
        except TokenError as e:
            assert "widens target" in str(e)
            return False
        return True

    assert not allowed("**", "*", "door.open") and not allowed("files/**", "files/*", "files/secret")
    assert allowed("*", "**", "*x") and allowed("files/*", "files/**", "files/*x")
    assert allowed("files.*", "files.a.*", "files.a.b") and allowed("files.*", "files.*", "files.a")
    assert not allowed("files.*", "file*", "files.a") and not allowed("a", "a*", "a")


def test_W3_the_rule_is_exact_for_every_short_pattern():
    words = ["".join(w) for n in range(5) for w in itertools.product("ab*", repeat=n)]
    patterns = [w for w in words if 0 < len(w) < 4]
    covers = {p: {w for w in words if _matches(w, p)} for p in patterns}
    for parent in patterns:
        for child in patterns:
            assert _pattern_within(child, parent) == (covers[child] <= covers[parent]), (child, parent)


# ---- W-4: nothing is rounded behind the back of who asked -------------------------------------

def test_W4_a_value_between_two_steps_is_refused_before_anything_is_written():
    assert _to_register(4.5, {"scale": 0.1}) == 45 and _to_register(5.0, {}) == 5
    assert _to_register(-0.3, {"scale": 0.1, "signed": True}) == 0xFFFD
    for value, point in ((5.5, {}), (4.55, {"scale": 0.1}), (5.4, {"scale": 10}), (0.4, {})):
        with pytest.raises(LegacyError, match="multiple of"):
            _to_register(value, point)

    from volmandaat.bridge import ToolHost
    written = []

    class Bus:
        def write(self, addr, value):
            written.append((addr, value))

    owner, agent = Signer(), Signer()
    host = ToolHost(Signer(), owner.public)
    add_modbus_tools(host, Bus(), {"speed": {"addr": 1, "scale": 10, "min": 0, "max": 100}}, prefix="p")
    token = issue(owner, agent.public, "p.*", ["call"], time.time() + 60)

    class Conn:
        peer_key, peer_pq, require_pq = agent.public, None, False

    def ask(value, mid):
        return host.handle(Conn, {"v": 1, "op": "call", "id": mid, "to": "p.set.speed", "args": {"value": value},
                                  "cap": {"chain": ["b64:" + m.b64e(token)]}})

    assert ask(54, 1)["op"] == "error" and not written
    assert ask(50, 2)["op"] == "result" and written == [(1, 5)]


# ---- W-6, W-12: the two forms of a message say the same ---------------------------------------

def _call(args):
    return {"v": 1, "op": "call", "id": 1, "to": "pay", "args": args}


def test_W6_one_key_in_two_spellings_is_refused():
    both = _call({"amount": 1, "~amount": 900})
    for f in (m.to_binary, lambda msg: m.parse_text(m.dump_text(msg)), lambda msg: act_hash("pay", msg["args"])):
        with pytest.raises(ValueError, match="twice"):
            f(both)
    assert m.from_binary(m.to_binary(_call({"~$a": 1, "a": 2})))["args"] == {"~$a": 1, "a": 2}


def _nested(levels, inside):
    v = inside
    for i in range(levels):
        v = {"k": v} if i % 2 else [v]
    return v


@pytest.mark.parametrize("inside,wire", [(1, 1), ([], []), ("t:2026-12-22T00:00:00Z", cbor.Tag(1, 1797897600)),
                                         ({"$untrusted": "x"}, cbor.Tag(m.UNTRUSTED_TAG, "x"))])
def test_W12_what_one_form_carries_the_other_carries_too(inside, wire):
    allowed = []
    for levels in range(20):
        text = _call({"x": _nested(levels, inside)})
        data = cbor.encode({0: 1, 1: m.OP_CODE["call"], 2: 1, 3: "pay", 5: {"x": _nested(levels, wire)}})
        try:
            decoded = m.from_binary(data)
        except m.VolmandaatError:
            decoded = None
        try:
            encoded = m.to_binary(text)
        except m.VolmandaatError:
            encoded = None
        try:
            act_hash("pay", text["args"])
            hashed = True
        except ValueError:
            hashed = False
        assert (decoded is None) == (encoded is None) == (not hashed), levels
        if decoded is not None:
            assert decoded == text and encoded == data
            allowed.append(levels)
    # args is level 1 and x level 2, so 14 levels fit below it; the inside of a tag is a level too
    assert allowed == list(range(14 if isinstance(wire, cbor.Tag) else 15))


def test_W12_a_time_has_one_spelling_and_a_range():
    assert m.from_binary(m.to_binary(_call({"t": "t:1970-01-01T00:00:00Z"})))["args"] == {"t": "t:1970-01-01T00:00:00Z"}
    for text in ("t:1969-12-31T23:59:59Z", "t:0001-01-01T00:00:00Z", "t:2026-1-2T3:4:5Z", "t:2026-01-02T03:04:05",
                 "t:2026-01-02T03:04:05Z ", "t:2026-01-02 03:04:05Z", "t:٢٠٢٦-01-02T03:04:05Z", "t:2026-02-30T00:00:00Z"):
        with pytest.raises(m.VolmandaatError):
            m.to_binary(_call({"t": text}))


# ---- W-7: `timeout` bounds the whole connect ---------------------------------------------------

# the second peer goes silent instead: that one was always noticed
@pytest.mark.parametrize("start", [b"\xff\xff", b"\x00\x20" + b"\x09" * 31])
def test_W7_a_peer_that_drips_cannot_hold_connect(start):
    done = threading.Event()
    with socket.create_server(("127.0.0.1", 0)) as listener:
        def drip():
            client, _ = listener.accept()
            with client:
                try:
                    client.sendall(start)
                    while not done.wait(0.1):
                        if start == b"\xff\xff":
                            client.sendall(b"x")
                except OSError:
                    pass

        t = threading.Thread(target=drip, daemon=True)
        t.start()
        result = []

        def go():
            try:
                connect(*listener.getsockname(), Signer(), timeout=0.6)
            except Exception as e:
                result.append(e)

        c = threading.Thread(target=go, daemon=True)
        c.start()
        c.join(4)
        done.set()
        t.join(5)
        assert result and "timed out" in str(result[0])


def test_W7_the_socket_keeps_the_timeout_that_was_asked_for():
    """The deadline does not leave its last remainder on the socket (after a reopening it did)."""
    tickets = Tickets()
    with _server(tickets=Tickets()) as s:
        for resumed in (False, True):
            c = connect(*s.address, Signer() if not resumed else me, timeout=7, tickets=tickets) if resumed else None
            if c is None:
                me = Signer()
                c = connect(*s.address, me, timeout=7, tickets=tickets)
            assert c.sock.gettimeout() == 7 and c.resumed == resumed
            c.close()


# ---- W-8: only a right that was shown keeps a ticket ------------------------------------------

def test_W8_a_worthless_right_does_not_push_out_a_known_peer():
    from volmandaat.bridge import ToolHost

    owner, device, known = Signer(), Signer(), Signer()
    host = ToolHost(device, owner.public)
    host.add_tool("t", "", "{}", lambda args: 1)
    store, mine = Tickets(max_tickets=4), Tickets()

    def ask(conn, issuer, peer):
        token = issue(issuer, peer.public, "t", ["call"], time.time() + 60)
        return conn.request({"v": 1, "op": "call", "id": conn.next_id(), "to": "t",
                             "cap": {"chain": ["b64:" + m.b64e(token)]}})["op"]

    with Server("127.0.0.1", 0, device, KeyPair(), host.handle, tickets=store) as s:
        c = connect(*s.address, known, tickets=mine)
        assert ask(c, owner, known) == "result"
        c.close()
        for _ in range(6):
            stranger = Signer()
            c = connect(*s.address, stranger, tickets=Tickets())
            assert ask(c, stranger, stranger) == "error"  # a right it gave itself
            c.close()
        c = connect(*s.address, known, tickets=mine)
        assert c.resumed
        c.close()


# ---- W-9: the answer to a bad message is never too long itself --------------------------------

def test_W9_a_very_long_bad_key_costs_one_error_not_the_channel():
    from volmandaat.bridge import ToolHost

    device = Signer()
    host = ToolHost(device, Signer().public)
    with Server("127.0.0.1", 0, device, KeyPair(), host.handle) as s:
        c = connect(*s.address, Signer(), timeout=5)
        c.sock.sendall(_frame(c.session.t.encrypt(cbor.encode({"\x00" * 20000: 1}))))
        reply = c.recv()
        assert reply["err"]["code"] == "bad_message" and len(reply["err"]["msg"]) <= 200
        assert c.request({"v": 1, "op": "discover", "id": c.next_id()})["op"] in ("result", "error")
        c.close()


def _frame(data):
    return len(data).to_bytes(2, "big") + data


# ---- W-10: what opens a recorded handshake does not stay in memory ----------------------------

def _keeps(hs, *secrets):
    """Is one of these still reachable from the finished handshake (its transport aside)?"""
    seen, todo = set(), [v for k, v in vars(hs).items() if k not in ("result", "s", "msgs")]
    while todo:
        o = todo.pop()
        if id(o) in seen or isinstance(o, type) or callable(o):
            continue
        seen.add(id(o))
        if any(o is x or (isinstance(o, bytes) and o == x) for x in secrets if x is not None):
            return True
        todo += gc.get_referents(o)
    return False


@pytest.mark.parametrize("pattern", ["XX", "XXpsk3", "NNpsk0"])
def test_W10_a_finished_or_failed_handshake_lets_go_of_its_secrets(pattern):
    psk = b"\x07" * 32 if "psk" in pattern else None

    def ends():
        s = (None, None) if pattern.startswith("NN") else (KeyPair(), KeyPair())
        return Handshake(pattern, True, s=s[0], psk=psk), Handshake(pattern, False, s=s[1], psk=psk)

    a, b = ends()
    chains = []
    while not a.complete:
        w, r = (a, b) if a.step % 2 == 0 else (b, a)
        r.read(w.write())
        chains += [h.ss.ck for h in (a, b) if h.ss.ck]
    for h in (a, b):
        assert h.e is None and not _keeps(h, psk, *chains)
    assert b.result.decrypt(a.result.encrypt(b"hi")) == b"hi"

    a, b = ends()
    b.read(a.write())
    answer, key, chain = b.write(), a.e, a.ss.ck
    with pytest.raises(NoiseError):
        a.read(answer[:-1] + bytes([answer[-1] ^ 1]))
    assert not _keeps(a, psk, key, chain)
    for again in (lambda: a.read(answer), a.write):
        with pytest.raises(NoiseError, match="failed earlier"):
            again()


# ---- W-11: a KK server can be made, or says why not --------------------------------------------

def test_W11_a_kk_server_knows_its_peer_or_is_refused():
    a, b = KeyPair(), KeyPair()
    with pytest.raises(LinkError, match="remote_static"):
        Server("127.0.0.1", 0, Signer(), b, lambda conn, msg: None, pattern="KK")
    with Server("127.0.0.1", 0, Signer(), b, lambda conn, msg: None, pattern="KK", remote_static=a.public) as s:
        c = connect(*s.address, Signer(), a, pattern="KK", remote_static=b.public, timeout=5)
        assert c.peer_key
        c.close()
        with pytest.raises((LinkError, NoiseError, OSError)):
            connect(*s.address, Signer(), KeyPair(), pattern="KK", remote_static=b.public, timeout=5)


def test_W11_a_given_static_key_is_a_pin_for_xx_too():
    a, b = KeyPair(), KeyPair()
    with Server("127.0.0.1", 0, Signer(), b, lambda conn, msg: None, remote_static=a.public) as s:
        connect(*s.address, Signer(), a, timeout=5).close()
        with pytest.raises((LinkError, NoiseError, OSError)):
            connect(*s.address, Signer(), KeyPair(), timeout=5)


# ---- W-13: the replay window on sound is the one of SPEC 5.1 -----------------------------------

def test_W13_sound_uses_the_window_of_the_specification():
    from volmandaat.sound import SoundPeer

    class Modem:
        volume = 25

        def encode(self, payload, volume=None):
            return payload

        def seconds(self, pcm):
            return 0.0

        def feed(self, pcm):
            return [pcm]

    a, b = SoundPeer(Signer(), initiator=True, modem=Modem()), SoundPeer(Signer(), modem=Modem())
    a.start()
    for _ in range(3):
        for x, y in ((a, b), (b, a)):
            while x.outbox:
                y._packet(x.outbox.pop(0))
    assert a.ready and b.ready and a.session.t.window >= 2048 and b.session.t.window >= 2048


def test_seq_counters_end_where_the_c_core_ends_them():
    """C keeps the next counter in 64 bits, so the last value has no next: both refuse it."""
    from volmandaat.session import accept_seq

    report = {"v": 1, "op": "status", "id": 0, "meta": {"seq": 2**64 - 2}}
    assert accept_seq(0, report) == 2**64 - 1
    report["meta"]["seq"] += 1
    with pytest.raises(m.VolmandaatError):
        accept_seq(0, report)


def test_W1_the_car_adapter_answers_one_question_at_a_time():
    from volmandaat.car import Elm327

    class Port:
        """An adapter that mixes up two questions when they come through each other."""
        def __init__(self):
            self.asked = b""

        def write(self, data):
            self.asked = data

        def read(self, n):
            time.sleep(0.001)
            return self.asked.rstrip(b"\r") + b"=\r>"
    elm, wrong = Elm327(Port()), []

    def ask(text):
        wrong.extend(a for a in (elm.command(text) for _ in range(20)) if a != [text + "="])
    threads = [threading.Thread(target=ask, args=(t,)) for t in ("010C", "0105")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not wrong


# ---- found by a second look at the repairs themselves (R-*) ------------------------------------

@pytest.mark.parametrize("scale", [1 / 128, 1 / 256, 1 / 3, 0.1])
def test_R15_a_value_that_was_read_can_be_written_back(scale):
    from volmandaat.legacy import _from_register
    point = {"scale": scale, "signed": True}
    for raw in range(-0x8000, 0x8000, 7):
        assert _to_register(_from_register(raw & 0xFFFF, point), point) == raw & 0xFFFF
    with pytest.raises(LegacyError, match="multiple"):
        _to_register(1.4 * scale, point)


def test_R16_one_answer_opens_one_pico_session(monkeypatch):
    from volmandaat import pico
    kid, key = pair()
    device, gate = Pico.device(kid, key, 1), Pico.gateway(kid, key)
    answer = device.accept(gate.open())
    real, both = pico.xchacha20poly1305_open, threading.Barrier(2)

    def slow(*a, **kw):
        text = real(*a, **kw)
        try:
            both.wait(0.3)      # two threads that both got this far would both go on
        except threading.BrokenBarrierError:
            pass
        return text
    monkeypatch.setattr(pico, "xchacha20poly1305_open", slow)
    done = []

    def finish():
        try:
            gate.finish(answer)
            done.append("ok")
        except pico.PicoError as e:
            done.append(e.why)
    ts = [threading.Thread(target=finish) for _ in range(2)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert sorted(done) == ["ok", "order"]
