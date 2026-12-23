"""Differential tests: the C core (via ctypes) against the Python reference.

Random and mutated inputs go through both implementations; they must agree on
accept/reject, and live handshakes between a Python peer and a C peer must
work in both directions. Run from the repository root:

    make -C c build/libaxl.so
    PYTHONPATH=python python3 -m pytest c/tests/test_differential.py -q
"""
import calendar
import ctypes
import hashlib
import itertools
import os
import random

import pytest

from volmandaat.schema import axl_to_json
from volmandaat import cbor, message as m, noise, session, token
from volmandaat.cbor import Tag

LIB = os.environ.get("AXL_LIB", os.path.join(os.path.dirname(__file__), "..", "build", "libaxl.so"))
lib = ctypes.CDLL(LIB)
u8p = ctypes.c_char_p
SZ = ctypes.c_size_t


class Slice(ctypes.Structure):
    _fields_ = [("p", ctypes.c_void_p), ("n", SZ)]


def buf(n):
    return ctypes.create_string_buffer(n)


HS = lib.axl_sizeof_handshake()
TR = lib.axl_sizeof_transport()
DG = lib.axl_sizeof_datagram()
MSG = lib.axl_sizeof_msg()
FULL = 65519
SEEDS = int(os.environ.get("AXL_FUZZ", "4000"))
lib.axl_token_verify.argtypes = [ctypes.c_void_p, SZ, u8p, u8p, ctypes.c_int, u8p, SZ, Slice, ctypes.c_int64,
                                 u8p, ctypes.c_void_p]


def c_accepts(b, limit=FULL):
    out = buf(MSG)
    return lib.axl_msg_decode(out, b, SZ(len(b)), SZ(limit)) == 0


def py_accepts(b, limit=FULL):
    try:
        if len(b) > limit:
            return False
        m.from_binary(b)
        return True
    except Exception:
        return False


# ---- random message generator (text form) -------------------------------------

def rand_text(r):
    pool = ["", "a", "lamp.set", "~x", "b64:", "t:", "$k", "€", "naïve", "x" * r.randint(0, 40), "\u0000", "🙂"]
    return r.choice(pool)


def rand_value(r, depth=0):
    k = r.randint(0, 9 if depth < 4 else 5)
    if k == 0:
        return r.choice([0, 1, 23, 24, 255, 256, 65535, 65536, 2**32, 2**64 - 1, -1, -24, -25, -2**64])
    if k == 1:
        return r.choice([0.0, -0.0, 1.5, 21.5, 0.1, 1e300, 65504.0, 1e-7, 2.0 ** -24])
    if k == 2:
        return r.choice([True, False, None])
    if k == 3:
        return rand_text(r)
    if k == 4:
        return "b64:" + m.b64e(os.urandom(r.randint(0, 40)))
    if k == 5:
        return "t:2026-12-19T0%d:00:00Z" % r.randint(0, 9)
    if k == 6:
        return {"$untrusted": rand_text(r)}
    if k in (7, 8):
        return [rand_value(r, depth + 1) for _ in range(r.randint(0, 4))]
    return {("~" + t if t.startswith(("$", "~")) else t): rand_value(r, depth + 1)
            for t in {rand_text(r) for _ in range(r.randint(0, 4))}}


def rand_msg(r):
    op = r.choice(m.OPS)
    msg = {"v": 1, "op": op, "id": r.choice([0, 1, 7, 2**64 - 1])}
    if op in ("call", "sub", "describe") or r.random() < 0.3:
        msg["to"] = r.choice(["temp", "lamp.set", 12, "~b64:x"])
    if op in ("result", "event") or r.random() < 0.2:
        msg["res"] = rand_value(r)
    if op == "error" or r.random() < 0.1:
        msg["err"] = {"code": "denied", "msg": r.choice(["no", {"$untrusted": "x"}, {"a": 1}])}
    if op == "delegate" or r.random() < 0.1:
        msg["cap"] = r.choice([{"chain": ["b64:AAAA"]}, {"h": "b64:" + m.b64e(bytes(32))}])
    for f in ("args", "meta", "ext"):
        if r.random() < 0.4:
            v = rand_value(r)
            msg[f] = v if isinstance(v, dict) else {"x": v}
    return msg


def mutate(r, b):
    b = bytearray(b)
    for _ in range(r.randint(1, 3)):
        k = r.randint(0, 5)
        if k == 0 and b:
            b[r.randrange(len(b))] ^= 1 << r.randrange(8)
        elif k == 1 and b:
            b[r.randrange(len(b))] = r.choice([0x00, 0x18, 0x7f, 0x80, 0xa0, 0xc1, 0xd9, 0xf4, 0xf7, 0xf9, 0xfa, 0xfb, 0xff])
        elif k == 2 and b:
            del b[r.randrange(len(b)):]
        elif k == 3:
            b.insert(r.randrange(len(b) + 1), r.randrange(256))
        elif k == 4 and b:
            del b[r.randrange(len(b))]
        else:
            b += bytes([r.randrange(256)])
    return bytes(b)


def test_messages_agree():
    r = random.Random(1)
    agree = accepted = 0
    for _ in range(SEEDS):
        try:
            b = m.to_binary(rand_msg(r))
        except m.VolmandaatError:
            continue
        for cand in (b, mutate(r, b)):
            p, c = py_accepts(cand), c_accepts(cand)
            assert p == c, f"disagree on {cand.hex()}: python={p} c={c}"
            agree += 1
            accepted += p
            pn, cn = py_accepts(cand, 512), c_accepts(cand, 512)
            assert pn == cn
    assert accepted > SEEDS // 2


def test_raw_cbor_agree():
    """Hand-built CBOR (including forms the encoder never makes) in message slots."""
    r = random.Random(2)
    pieces = [b"\x00", b"\x17", b"\x18\x18", b"\x18\x17", b"\x19\x00\xff", b"\x20", b"\x38\x18", b"\x40", b"\x41\x00",
              b"\x60", b"\x61a", b"\x62\xc3\xa9", b"\x61\xff", b"\x80", b"\xa0", b"\xa1\x61a\x00", b"\xa1\x01\x00",
              b"\xa1\x41a\x00", b"\xc1\x00", b"\xc1\x20", b"\xc1\x1b\x00\x00\x00\x3b\x00\x00\x00\x00",
              b"\xd9\xa3\x48\x61x", b"\xd9\xa3\x48\x00", b"\xc2\x41\x01", b"\xf4", b"\xf5", b"\xf6", b"\xf7",
              b"\xf9\x3e\x00", b"\xf9\x7c\x00", b"\xf9\x7e\x00", b"\xf9\x7e\x01", b"\xfa\x47\x7f\xe0\x00",
              b"\xfb\x3f\xb9\x99\x99\x99\x99\x99\x9a", b"\xa2\x61b\x00\x61a\x00", b"\xa2\x61a\x00\x61a\x00",
              b"\x5f\xff", b"\x9f\xff", b"\xa1\xf6\x00", b"\xa1\x80\x00"]
    for _ in range(SEEDS):
        entries = {0: b"\x01", 1: bytes([r.randint(0, 10)]), 2: b"\x07"}
        for key in r.sample([3, 4, 5, 6, 7, 8, 9, 10, 24, 25], r.randint(0, 3)):
            entries[key] = r.choice(pieces)
            if r.random() < 0.3:
                entries[key] = b"\xa1\x61k" + entries[key]
            if r.random() < 0.2:
                entries[key] = b"\x82" + entries[key] + r.choice(pieces)
        body = bytes([0xa0 | len(entries)]) + b"".join(
            (bytes([k]) if k < 24 else bytes([0x18, k])) + v for k, v in sorted(entries.items()))
        assert py_accepts(body) == c_accepts(body), body.hex()


def test_floats_agree():
    r = random.Random(3)
    import struct
    for _ in range(SEEDS):
        x = r.choice([struct.unpack("<d", os.urandom(8))[0], r.uniform(-70000, 70000),
                      float(r.randint(-2**20, 2**20)) / 2 ** r.randint(0, 30), 2.0 ** r.randint(-160, 140)])
        if x != x:
            continue
        w = buf(64)
        wr = (ctypes.c_byte * 48)()
        lib.axl_w_init(wr, w, SZ(64))
        lib.axl_w_float.argtypes = [ctypes.c_void_p, ctypes.c_double]
        lib.axl_w_float(wr, x)
        n = ctypes.cast(wr, ctypes.POINTER(SZ))[2]
        assert w.raw[:n] == cbor.encode(x), x


def test_blake2s_agree():
    import hashlib
    for n in range(0, 600, 7):
        data = os.urandom(n)
        out = buf(32)
        lib.axl_blake2s(out, data, SZ(n))
        assert out.raw == hashlib.blake2s(data).digest()


# ---- live Noise interop ------------------------------------------------------------

PATTERNS = ["N", "K", "NN", "KK", "IK", "XX",                       # same order as axl_pattern in axl.h
            "Npsk0", "Kpsk0", "NNpsk0", "KKpsk0", "IKpsk2", "XXpsk3",   # with a pre-shared key
            "NNhfs", "KKhfs", "IKhfs", "XXhfs",                         # hybrid: X25519 + ML-KEM-768
            "NNpsk2"]                                                   # reopening with a ticket


E_STATE = -9


def c_kp(priv):
    kp = buf(64)
    lib.axl_keypair_from_private(kp, priv)
    return kp


@pytest.mark.parametrize("pattern", PATTERNS)
@pytest.mark.parametrize("c_is_initiator", [True, False])
def test_live_handshake(pattern, c_is_initiator):
    pre_i, pre_r, msgs = noise.PATTERNS[pattern]
    si, sr = noise.KeyPair(), noise.KeyPair()
    use_si = bool(pre_i) or any("s" in x for j, x in enumerate(msgs) if j % 2 == 0)
    use_sr = bool(pre_r) or any("s" in x for j, x in enumerate(msgs) if j % 2 == 1)
    hs = buf(HS)
    if pattern.endswith("hfs") and not lib.axl_hybrid_available():
        assert lib.axl_hs_init(hs, PATTERNS.index(pattern), 1, None, None) == -15  # AXL_E_UNSUPPORTED
        pytest.skip("libaxl built without AXL_HYBRID")
    psk = os.urandom(32) if noise.has_psk(pattern) else None
    if c_is_initiator:
        rc = lib.axl_hs_init(hs, PATTERNS.index(pattern), 1, c_kp(si.private) if use_si else None,
                             sr.public if pre_r else None)
        py = noise.Handshake(pattern, False, s=sr if use_sr else None, rs=si.public if pre_i else None, psk=psk,
                             resume=len(msgs) > 1)
    else:
        rc = lib.axl_hs_init(hs, PATTERNS.index(pattern), 0, c_kp(sr.private) if use_sr else None,
                             si.public if pre_i else None)
        py = noise.Handshake(pattern, True, s=si if use_si else None, rs=sr.public if pre_r else None, psk=psk,
                             resume=len(msgs) > 1)
    assert rc == 0
    if psk:
        assert lib.axl_hs_set_psk(hs, psk) == 0
    out, n = buf(70000), SZ()
    for step in range(len(msgs)):
        payload = os.urandom(step * 5)
        c_turn = (step % 2 == 0) == c_is_initiator
        if c_turn:
            assert lib.axl_hs_write(hs, payload, SZ(len(payload)), out, SZ(len(out)), ctypes.byref(n)) == 0
            assert py.read(out.raw[:n.value]) == payload
        else:
            msg = py.write(payload)
            assert lib.axl_hs_read(hs, msg, SZ(len(msg)), out, SZ(len(out)), ctypes.byref(n)) == 0
            assert out.raw[:n.value] == payload
    tid, tkey = buf(16), buf(32)   # the ticket to reopen the channel: the same in C and Python
    one_way = len(msgs) == 1
    if one_way:
        assert lib.axl_hs_ticket(hs, tid, tkey) == E_STATE
    else:
        assert lib.axl_hs_ticket(hs, tid, tkey) == 0 and (tid.raw, tkey.raw) == py.result.take_ticket()
    tr = buf(TR)
    assert lib.axl_hs_split(hs, tr) == 0
    pt = py.result
    if pattern == "NNpsk2" and not c_is_initiator:
        # the responder of a reopened channel sends nothing before the initiator's first message
        assert lib.axl_tr_encrypt(tr, b"x", SZ(1), out, SZ(len(out)), ctypes.byref(n)) == E_STATE
        ct = pt.encrypt(b"it is me")
        assert lib.axl_tr_decrypt(tr, ct, SZ(len(ct)), out, SZ(len(out)), ctypes.byref(n)) == 0
    if pattern == "NNpsk2" and c_is_initiator:
        with pytest.raises(noise.NoiseError):
            pt.encrypt(b"too early")
    for k in range(5):
        data = os.urandom(k * 31)
        c_sends = c_is_initiator or not one_way
        if c_sends and (k % 2 == 0 or one_way):
            assert lib.axl_tr_encrypt(tr, data, SZ(len(data)), out, SZ(len(out)), ctypes.byref(n)) == 0
            assert pt.decrypt(out.raw[:n.value]) == data
        elif not (one_way and c_is_initiator):
            ct = pt.encrypt(data)
            assert lib.axl_tr_decrypt(tr, ct, SZ(len(ct)), out, SZ(len(out)), ctypes.byref(n)) == 0
            assert out.raw[:n.value] == data


@pytest.mark.parametrize("full", ["XX", "IKpsk2", "XXhfs"])
@pytest.mark.parametrize("c_is_initiator", [True, False])
def test_reopen_across_c_and_python(full, c_is_initiator):
    """A full handshake between C and Python, then the channel is reopened twice with tickets."""
    if full.endswith("hfs") and not lib.axl_hybrid_available():
        pytest.skip("libaxl built without AXL_HYBRID")
    pre_i, pre_r, msgs = noise.PATTERNS[full]
    si, sr = noise.KeyPair(), noise.KeyPair()
    psk = os.urandom(32) if noise.has_psk(full) else None
    hs, out, n = buf(HS), buf(70000), SZ()
    mine, theirs = (si, sr) if c_is_initiator else (sr, si)
    assert lib.axl_hs_init(hs, PATTERNS.index(full), int(c_is_initiator), c_kp(mine.private),
                           theirs.public if (pre_r if c_is_initiator else pre_i) else None) == 0
    py = noise.Handshake(full, not c_is_initiator, s=theirs,
                         rs=mine.public if (pre_i if c_is_initiator else pre_r) else None, psk=psk, resume=True)
    if psk:
        assert lib.axl_hs_set_psk(hs, psk) == 0

    def run(py, steps, first_payload=b""):
        got = None
        for step in range(steps):
            payload = first_payload if step == 0 else b""
            if (step % 2 == 0) == c_is_initiator:
                assert lib.axl_hs_write(hs, payload, SZ(len(payload)), out, SZ(len(out)), ctypes.byref(n)) == 0
                assert py.read(out.raw[:n.value]) == payload
            else:
                msg = py.write(payload)
                assert lib.axl_hs_read(hs, msg, SZ(len(msg)), out, SZ(len(out)), ctypes.byref(n)) == 0
                if step == 0:
                    got = out.raw[:n.value]
                    yield got
        yield got

    list(run(py, len(msgs)))
    tid, tkey = buf(16), buf(32)
    assert lib.axl_hs_ticket(hs, tid, tkey) == 0 and (tid.raw, tkey.raw) == py.result.take_ticket()
    for _ in range(2):
        ticket_id, ticket_key = tid.raw, tkey.raw
        assert lib.axl_hs_init(hs, PATTERNS.index("NNpsk2"), int(c_is_initiator), None, None) == 0
        if c_is_initiator:
            assert lib.axl_hs_set_psk(hs, ticket_key) == 0
            py = noise.Handshake("NNpsk2", False, psk=lambda rs: ticket_key, resume=True)
            list(run(py, 2, ticket_id))
        else:
            py = noise.Handshake("NNpsk2", True, psk=ticket_key, resume=True)
            steps = run(py, 2, ticket_id)
            assert next(steps) == ticket_id           # C read the id from the first message
            assert lib.axl_hs_set_psk(hs, ticket_key) == 0
            list(steps)
        assert lib.axl_hs_ticket(hs, tid, tkey) == 0 and (tid.raw, tkey.raw) == py.result.take_ticket()
        assert (tid.raw, tkey.raw) != (ticket_id, ticket_key)
        tr = buf(TR)
        assert lib.axl_hs_split(hs, tr) == 0
        if c_is_initiator:
            assert lib.axl_tr_encrypt(tr, b"back", SZ(4), out, SZ(len(out)), ctypes.byref(n)) == 0
            assert py.result.decrypt(out.raw[:n.value]) == b"back"
        else:
            ct = py.result.encrypt(b"back")
            assert lib.axl_tr_decrypt(tr, ct, SZ(len(ct)), out, SZ(len(out)), ctypes.byref(n)) == 0


def test_live_datagram_and_hello():
    si, sr = noise.KeyPair(), noise.KeyPair()
    hs = buf(HS)
    assert lib.axl_hs_init(hs, 4, 0, c_kp(sr.private), None) == 0  # IK, C responder
    py = noise.Handshake("IK", True, s=si, rs=sr.public)
    out, n = buf(70000), SZ()
    msg = py.write(b"")
    assert lib.axl_hs_read(hs, msg, SZ(len(msg)), out, SZ(len(out)), ctypes.byref(n)) == 0
    assert lib.axl_hs_write(hs, None, SZ(0), out, SZ(len(out)), ctypes.byref(n)) == 0
    py.read(out.raw[:n.value])
    tr = buf(TR)
    assert lib.axl_hs_split(hs, tr) == 0
    # hello from the C side, verified by Python
    seed = os.urandom(32)
    sk, pk = buf(64), buf(32)
    lib.axl_ed25519_keypair(sk, pk, seed)
    empty = Slice(None, 0)
    assert lib.axl_hello_build(tr, sk, empty, out, SZ(len(out)), ctypes.byref(n), SZ(512)) == 0
    hello = out.raw[:n.value]
    signer = token.Signer()
    S = session.Session(py.result, signer)
    assert S.accept_hello(m.from_binary(hello)) == pk.raw
    # hello from Python, verified by C
    hb = m.to_binary(S.hello())
    msgbuf, peer = buf(MSG), buf(32)
    assert lib.axl_msg_decode(msgbuf, hb, SZ(len(hb)), SZ(512)) == 0
    assert lib.axl_hello_verify(tr, msgbuf, pk, peer) == 0 and peer.raw == signer.public
    # datagrams Python -> C, reordered, with a replay
    dg = buf(DG)
    assert lib.axl_dg_init(dg, tr) == 0
    pd = py.result.datagram()
    pkts = [pd.encrypt(b"p%d" % k) for k in range(50)]
    order = list(range(50))
    random.Random(4).shuffle(order)
    for k in order:
        assert lib.axl_dg_decrypt(dg, pkts[k], SZ(len(pkts[k])), out, SZ(len(out)), ctypes.byref(n)) == 0
        assert out.raw[:n.value] == b"p%d" % k
    assert lib.axl_dg_decrypt(dg, pkts[7], SZ(len(pkts[7])), out, SZ(len(out)), ctypes.byref(n)) == -8
    # C -> Python
    for k in range(10):
        assert lib.axl_dg_encrypt(dg, b"c%d" % k, SZ(2), out, SZ(len(out)), ctypes.byref(n)) == 0
        assert pd.decrypt(out.raw[:n.value]) == b"c%d" % k


# ---- tokens: random mutations ------------------------------------------------------

def test_tokens_agree():
    r = random.Random(5)
    now = 1_800_000_000
    owner, agent, sub, dev = (token.Signer() for _ in range(4))
    root = token.issue(owner, agent.public, "lamp.*", ["call", "sub"], now + 100, lim={"pct": [0, 60.5]}, rsc=dev.public)
    leaf = token.issue(agent, sub.public, "lamp.set", ["call"], now + 50, lim={"pct": [1, 50]}, parent=root, rsc=dev.public)

    def both(chain, holder, op, target, args, verifier, t=now):
        try:
            # as a host does: the arguments with their names as the message carries them
            token.verify_chain(chain, owner.public, holder, op, target,
                               axl_to_json(m.from_binary(args)["args"]) if args else None, now=t, verifier=verifier)
            p = True
        except token.TokenError:
            p = False
        arr = (Slice * max(1, len(chain)))()
        keep = [ctypes.create_string_buffer(c, len(c)) for c in chain]
        for i, c in enumerate(keep):
            arr[i] = Slice(ctypes.cast(c, ctypes.c_void_p), len(chain[i]))
        if args:
            raw = cbor.encode(cbor.decode(args)[5])
            keep.append(ctypes.create_string_buffer(raw, len(raw)))
            a = Slice(ctypes.cast(keep[-1], ctypes.c_void_p), len(raw))
        else:
            a = Slice(None, 0)
        c = lib.axl_token_verify(arr, len(chain), owner.public, holder, m.OP_CODE[op], target.encode(),
                                 len(target.encode()), a, t, verifier, None) == 0
        assert p == c, (chain, op, target, args, p, c)
        return p

    def call_args(d):
        return m.to_binary({"v": 1, "op": "call", "id": 1, "to": "x", "args": d})

    assert both([root, leaf], sub.public, "call", "lamp.set", call_args({"pct": 50}), dev.public)
    # a bound on an argument whose name the text form escapes ("$top" is "~$top" there, "~x" is "~~x")
    odd = token.issue(owner, agent.public, "lamp.*", ["call"], now + 100, lim={"$top": [0, 10], "~x": [0, 5]})
    assert both([odd], agent.public, "call", "lamp.set", call_args({"~$top": 10, "~~x": 5}), None)
    assert not both([odd], agent.public, "call", "lamp.set", call_args({"~$top": 11}), None)
    assert not both([odd], agent.public, "call", "lamp.set", call_args({"~~x": 6}), None)
    assert both([odd], agent.public, "call", "lamp.set", call_args({"~~$top": 11, "~~~x": 6}), None)
    # the plain verifier (axl_token_verify) does not count budgets or check approvals, so it refuses
    # a right that asks for them; so does the Python verifier unless its caller says that it
    # enforces them (SPEC 5.2). The guard, which does enforce them, is tested further down.
    for extra in ({"bud": {"n": 3}}, {"apr": {"k": owner.public}}):
        termed = token.issue(owner, agent.public, "lamp.*", ["call"], now + 100, rsc=dev.public, **extra)
        assert not both([termed], agent.public, "call", "lamp.set", None, dev.public)
        token.verify_chain([termed], owner.public, agent.public, "call", "lamp.set", None, now=now,
                           verifier=dev.public, terms=True)
    ok = 0
    for _ in range(SEEDS // 4):
        chain = [root, leaf] if r.random() < 0.7 else [root]
        holder = sub.public if len(chain) == 2 else agent.public
        if r.random() < 0.5:
            i = r.randrange(len(chain))
            chain = list(chain)
            chain[i] = mutate(r, chain[i])
        args = call_args({"pct": r.choice([0, 1, 50, 50.5, 51, 60.5, 61, -1, True, "x", 2**64 - 1])}) \
            if r.random() < 0.8 else None
        ok += both(chain, holder, r.choice(["call", "sub"]), r.choice(["lamp.set", "lamp.x", "door"]), args,
                   r.choice([dev.public, sub.public]), now + r.choice([0, 49, 50, 99, 100]))
    assert ok > 10


def test_patterns_narrow_alike():
    """Is one pattern inside another? The same answer for every pair of short patterns (finding W-3)."""
    owner, agent, helper = (token.Signer() for _ in range(3))
    now, seen, keep = 1_800_000_000, set(), []
    patterns = ["".join(w) for n in (1, 2, 3) for w in itertools.product("a*", repeat=n)]
    for parent in patterns:
        first = token.issue(owner, agent.public, parent, ["call", "delegate"], now + 60)
        for child in patterns:
            chain = [first, token.issue(agent, helper.public, child, ["call"], now + 60, parent=first)]
            target = child[:-1] if child.endswith("*") else child
            try:
                token.verify_chain(chain, owner.public, helper.public, "call", target, now=now)
                py = True
            except token.TokenError:
                py = False
            c = lib.axl_token_verify(slices(chain, keep), 2, owner.public, helper.public, m.OP_CODE["call"],
                                     target.encode(), len(target), Slice(None, 0), now, None, None) == 0
            assert py == c, (parent, child)
            seen.add(py)
    assert seen == {True, False}


def test_nesting_agrees():
    """What the C decoder takes, the reference turns into text, hashes and turns back; no more, no less
    (findings W-12 and C-4)."""
    seen = set()
    for levels in range(20):
        for inside in (1, [], {}, Tag(1, 5), Tag(m.UNTRUSTED_TAG, "x")):
            v = inside
            for i in range(levels):
                v = {"k": v} if i % 2 else [v]
            raw = cbor.encode({0: 1, 1: m.OP_CODE["call"], 2: 1, 3: "pay", 5: {"x": v}})
            ok = c_accepts(raw)
            seen.add(ok)
            assert py_accepts(raw) == ok, levels
            if ok:
                text = m.from_binary(raw)
                assert m.to_binary(text) == raw
                h, wire, keep = buf(32), cbor.encode({"x": v}), []
                assert lib.axl_act_hash(h, b"pay", 3, sl(wire, keep)) == 0 and h.raw == guard.act_hash("pay", text["args"])
    assert seen == {True, False}


def test_signatures_agree_when_r_was_moved():
    """RFC 8032 allows two checks. The one with the factor 8 (Monocypher's own) takes a signature whose
    R was moved by a point of small order, the one without it (OpenSSL) does not: we need one answer
    (finding C-1)."""
    P, L = 2 ** 255 - 19, 2 ** 252 + 27742317777372353535851937790883648493
    D = -121665 * pow(121666, -1, P) % P

    def add(p, q):
        (x1, y1), (x2, y2) = p, q
        k = D * x1 * x2 * y1 * y2 % P
        return (x1 * y2 + x2 * y1) * pow(1 + k, -1, P) % P, (y1 * y2 + x1 * x2) * pow(1 - k, -1, P) % P

    def mul(s, p):
        out = (0, 1)
        while s:
            out, p, s = add(out, p) if s & 1 else out, add(p, p), s >> 1
        return out

    def point(y):  # one of the two points with this y, or None
        xx = (y * y - 1) * pow(D * y * y + 1, -1, P) % P
        x = pow(xx, (P + 3) // 8, P)
        x = x if x * x % P == xx else x * pow(2, (P - 1) // 4, P) % P
        return (min(x, P - x), y) if x * x % P == xx else None

    order8 = next(t for t in (mul(L, p) for p in map(point, range(2, 99)) if p) if mul(4, t) != (0, 1))
    base, digest = point(4 * pow(5, -1, P) % P), lambda b: int.from_bytes(hashlib.sha512(b).digest(), "little")
    base = base if base[0] % 2 == 0 else (P - base[0], base[1])
    enc = lambda p: (p[1] | (p[0] & 1) << 255).to_bytes(32, "little")
    r = random.Random(31)
    a = r.randrange(1, L)
    pub = enc(mul(a, base))
    for i in range(16):
        msg, k = r.randbytes(40), r.randrange(1, L)
        for big_r in (mul(k, base), add(mul(k, base), mul(i % 8, order8))):
            sig = enc(big_r) + ((k + digest(enc(big_r) + pub + msg) * a) % L).to_bytes(32, "little")
            try:
                token.Ed25519PublicKey.from_public_bytes(pub).verify(sig, msg)
                py = True
            except token.InvalidSignature:
                py = False
            assert py == (big_r == mul(k, base))
            assert (lib.axl_ed25519_verify(sig, pub, msg, SZ(len(msg))) == 0) == py, i


def test_audit_compaction_sized_init_and_key_per_peer():
    """T-C1: a caller with another idea of the state's size is refused before anything is written.
    T-C4: a C responder chooses the pre-shared key per peer, against the Python reference."""
    assert lib.axl_hs_init_sized(buf(HS), SZ(HS - 8), 2, 1, None, None) == -16          # AXL_E_BUILD
    guard = ctypes.create_string_buffer(b"\xa5" * (HS + 8), HS + 8)
    assert lib.axl_hs_init_sized(guard, SZ(HS + 8), 2, 1, None, None) == -16
    assert guard.raw == b"\xa5" * (HS + 8)
    assert lib.axl_hs_init_sized(buf(HS), SZ(HS), 2, 1, None, None) == 0

    key_fn = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint8), ctypes.POINTER(ctypes.c_uint8))
    lib.axl_hs_set_psk_fn.argtypes = [ctypes.c_void_p, key_fn, ctypes.c_void_p]
    known, stranger, sr = noise.KeyPair(), noise.KeyPair(), noise.KeyPair()
    keys = {known.public: os.urandom(32)}
    asked = []

    @key_fn
    def choose(_ctx, rs, psk):
        who = bytes(rs[:32]) if rs else None
        asked.append(who)
        if who not in keys:
            return -1
        ctypes.memmove(psk, keys[who], 32)
        return 0

    out, n = buf(4096), SZ(0)
    for caller, ok in ((known, True), (stranger, False)):
        hs = buf(HS)
        assert lib.axl_hs_init(hs, PATTERNS.index("XXpsk3"), 0, c_kp(sr.private), None) == 0
        assert lib.axl_hs_set_psk_fn(hs, choose, None) == 0
        py = noise.Handshake("XXpsk3", True, s=caller, psk=keys[known.public])
        msg = py.write(b"")
        assert lib.axl_hs_read(hs, msg, SZ(len(msg)), out, SZ(len(out)), ctypes.byref(n)) == 0
        assert lib.axl_hs_write(hs, None, SZ(0), out, SZ(len(out)), ctypes.byref(n)) == 0
        py.read(out.raw[:n.value])
        msg = py.write(b"hello")
        rc = lib.axl_hs_read(hs, msg, SZ(len(msg)), out, SZ(len(out)), ctypes.byref(n))
        assert asked[-1] == caller.public
        if ok:
            assert rc == 0 and out.raw[:n.value] == b"hello" and lib.axl_hs_done(hs)
        else:
            assert rc == -14 and not lib.axl_hs_done(hs)                                    # AXL_E_KEY



# ---- Pico (SPEC 5.7): an installed key instead of a handshake ---------------------------------

class CPico:
    """One end of a Pico channel in the C core."""

    def __init__(self, kid, key, boot=None):
        self.p = buf(lib.axl_sizeof_pico())
        if boot is None:
            assert lib.axl_pico_gateway(self.p, kid, key) == 0
        else:
            assert lib.axl_pico_device(self.p, kid, key, ctypes.c_uint32(boot)) == 0

    def open(self, nonce):
        out = buf(18)
        assert lib.axl_pico_open(self.p, nonce, out) == 0
        return out.raw

    def accept(self, packet):
        out = buf(34)
        rc = lib.axl_pico_accept(self.p, packet, SZ(len(packet)), out)
        return out.raw if rc == 0 else None

    def finish(self, packet):
        return lib.axl_pico_finish(self.p, packet, SZ(len(packet))) == 0

    def seal(self, text):
        out, n = buf(len(text) + 21), SZ()
        rc = lib.axl_pico_seal(self.p, text, SZ(len(text)), out, SZ(len(out)), ctypes.byref(n))
        return out.raw[:n.value] if rc == 0 else None

    def unseal(self, packet):
        out, n = buf(max(len(packet), 1)), SZ()
        rc = lib.axl_pico_unseal(self.p, packet, SZ(len(packet)), out, SZ(len(out)), ctypes.byref(n))
        return out.raw[:n.value] if rc == 0 else None


def py_try(call, *a):
    from volmandaat.pico import PicoError
    try:
        return call(*a)
    except PicoError:
        return None


@pytest.mark.parametrize("c_is_device", [True, False])
def test_pico_live_sessions(c_is_device):
    """A Python end and a C end talk; every packet a listener could damage or replay is judged
    the same way by both implementations."""
    from volmandaat.pico import Pico
    r = random.Random(77 + c_is_device)
    for boot in (1, 2, 0xFFFFFFFF):
        kid, key = r.randbytes(8), r.randbytes(32)
        if c_is_device:
            gw, dev = Pico.gateway(kid, key), CPico(kid, key, boot)
            twin = Pico.device(kid, key, boot)            # the Python device sees the same packets
            o = gw.open(r.randbytes(8))
            a = dev.accept(o)
            assert a == twin.accept(o)
            gw.finish(a)
        else:
            gw, dev = CPico(kid, key), Pico.device(kid, key, boot)
            twin = Pico.gateway(kid, key)
            nonce = r.randbytes(8)
            o = gw.open(nonce)
            assert o == twin.open(nonce)
            a = dev.accept(o)
            assert gw.finish(a)
            twin.finish(a)
        for i in range(SEEDS // 40):
            text = r.randbytes(r.choice([0, 1, 7, 64, 128]))
            if c_is_device:
                packet = gw.seal(text)
                if r.random() < 0.5:
                    packet = mutate(r, packet)
                got = dev.unseal(packet)
                assert got == py_try(twin.unseal, packet)
                if got is not None:
                    up = dev.seal(got[::-1])
                    assert up == twin.seal(got[::-1])
                    assert gw.unseal(up) == got[::-1]
                    assert dev.unseal(packet) is None      # the same packet again
                    assert py_try(twin.unseal, packet) is None
            else:
                packet = gw.seal(text)
                assert packet == twin.seal(text)
                assert dev.unseal(packet) == text
                up = dev.seal(text[::-1])
                if r.random() < 0.5:
                    up = mutate(r, up)
                got = gw.unseal(up)
                assert got == py_try(twin.unseal, up)
        if c_is_device:                                    # a new offer; the old session until it is used
            o2 = gw.open(r.randbytes(8))
            a2 = dev.accept(o2)
            assert a2 == twin.accept(o2)
            before = gw.seal(b"old session")
            assert dev.unseal(before) == twin.unseal(before) == b"old session"
            gw.finish(a2)
            first = gw.seal(b"new session")
            assert dev.unseal(first) == twin.unseal(first) == b"new session"
            assert dev.unseal(before) is None


def test_pico_opening_packets_agree():
    from volmandaat.pico import Pico
    r = random.Random(78)
    kid, key = r.randbytes(8), r.randbytes(32)
    for _ in range(SEEDS // 4):
        gw_py, gw_c = Pico.gateway(kid, key), CPico(kid, key)
        dev_py, dev_c = Pico.device(kid, key, 5), CPico(kid, key, 5)
        nonce = r.randbytes(8)
        o = gw_py.open(nonce)
        assert o == gw_c.open(nonce)
        bad = mutate(r, o) if r.random() < 0.7 else o
        a_py, a_c = py_try(dev_py.accept, bad), dev_c.accept(bad)
        assert a_py == a_c
        if a_py is None:
            continue
        a = mutate(r, a_py) if r.random() < 0.7 else a_py
        ok_py = py_try(lambda: gw_py.finish(a) or True) is True
        assert ok_py == gw_c.finish(a), (o.hex(), a.hex())


# ---- certainty around one action (SPEC 5.9 to 5.12): axl_guard.c against guard.py --------------

import sys  # noqa: E402

from volmandaat import guard  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from guard_model import PyDevice  # noqa: E402  (the reference device, shared with gen_vectors.py)

ROW, BROW, TABLE = lib.axl_sizeof_row(), lib.axl_sizeof_budget_row(), lib.axl_sizeof_table()
GUARD_CHAIN = (ROW - 32 - 8 - 2) // 32          # AXL_GUARD_CHAIN of this build
GUARD_SUMS = (BROW - ROW - 16) // 8             # AXL_GUARD_SUMS of this build
E_ARG, E_MSG, E_TOKEN, E_BUILD, E_REVOKED, E_BUDGET, E_APPROVAL, E_FULL = -1, -4, -10, -16, -17, -18, -19, -20
T_REVOKED, T_BUDGETS, T_APPROVALS = 1, 2, 3


class CGuard(ctypes.Structure):
    _fields_ = [("revoked", ctypes.c_void_p), ("budgets", ctypes.c_void_p), ("approvals", ctypes.c_void_p),
                ("root", ctypes.c_char_p), ("device", ctypes.c_char_p)]


class CSigners(ctypes.Structure):
    _fields_ = [("key", ctypes.c_void_p * 4), ("keys", SZ), ("need", SZ)]


class CReport(ctypes.Structure):
    _fields_ = [("act", ctypes.c_ubyte * 32), ("token", ctypes.c_ubyte * 32), ("approvers", SZ),
                ("approver", (ctypes.c_ubyte * 32) * 8), ("wanted", CSigners * GUARD_CHAIN),
                ("again", ctypes.c_int64)]


class CRevoked(ctypes.Structure):
    _fields_ = [("revoked", ctypes.c_ubyte * 32), ("by", ctypes.c_ubyte * 32), ("collapsed", ctypes.c_ubyte * 32),
                ("stored", ctypes.c_int), ("did_collapse", ctypes.c_int)]


lib.axl_table_init_sized.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, SZ, ctypes.c_void_p,
                                     ctypes.c_int, SZ, SZ]
lib.axl_table_count.argtypes = [ctypes.c_void_p, ctypes.c_int64]
lib.axl_table_count.restype = SZ
lib.axl_guard_check.argtypes = [ctypes.POINTER(CGuard), ctypes.c_void_p, SZ, u8p, ctypes.c_int, u8p, SZ, Slice,
                                Slice, ctypes.c_int64, ctypes.c_int, ctypes.POINTER(CReport)]
lib.axl_revoke_add.argtypes = [ctypes.c_void_p, Slice, ctypes.c_void_p, SZ, u8p, u8p, ctypes.c_int,
                               ctypes.c_int64, ctypes.c_int, ctypes.POINTER(CRevoked)]
lib.axl_revoke_hit.argtypes = [ctypes.c_void_p, ctypes.c_void_p, SZ, ctypes.c_int64, ctypes.c_void_p]
lib.axl_budget_used.argtypes = [ctypes.c_void_p, u8p, ctypes.POINTER(ctypes.c_uint64), ctypes.c_void_p]
lib.axl_act_hash.argtypes = [ctypes.c_void_p, u8p, SZ, Slice]
lib.axl_token_issue_terms.argtypes = [u8p, u8p, u8p, ctypes.c_uint32, ctypes.c_int64, ctypes.c_int64, u8p, u8p,
                                      Slice, Slice, Slice, ctypes.c_void_p, ctypes.c_void_p, SZ,
                                      ctypes.POINTER(SZ)]
lib.axl_approval_make.argtypes = [u8p, u8p, SZ, Slice, u8p, u8p, ctypes.c_int64, u8p, ctypes.c_void_p, SZ,
                                  ctypes.POINTER(SZ)]
lib.axl_receipt_make.argtypes = [u8p, u8p, u8p, SZ, Slice, Slice, ctypes.c_int64, u8p, u8p, ctypes.c_void_p, SZ,
                                 ctypes.POINTER(SZ)]
lib.axl_receipt_verify.argtypes = [Slice, u8p, u8p, SZ, Slice, Slice, u8p, ctypes.c_void_p]
lib.axl_revoke_make.argtypes = [u8p, Slice, ctypes.c_void_p, SZ, ctypes.POINTER(SZ)]
lib.axl_revoke_args.argtypes = [Slice, ctypes.POINTER(Slice), ctypes.c_void_p, SZ, ctypes.POINTER(SZ)]
lib.axl_ed25519_keypair.argtypes = [ctypes.c_void_p, ctypes.c_void_p, u8p]


def sl(b, keep):
    """A slice over bytes; `keep` holds the buffers alive for the call."""
    if not b:
        return Slice(None, 0)
    keep.append(ctypes.create_string_buffer(b, len(b)))
    return Slice(ctypes.cast(keep[-1], ctypes.c_void_p), len(b))


def slices(items, keep):
    arr = (Slice * max(1, len(items)))()
    for i, b in enumerate(items):
        arr[i] = sl(b, keep)
    keep.append(arr)
    return arr


def c_sk(signer):
    """The 64-byte secret key the C core uses (seed || public) for a Python signer."""
    from cryptography.hazmat.primitives import serialization
    seed = signer._sk.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                    serialization.NoEncryption())
    return seed + signer.public


class CTable:
    def __init__(self, kind, size, shares=None, rows=None):
        self.kind, self.size = kind, size
        self.stride = BROW if kind == T_BUDGETS else ROW
        self.rows = rows if rows is not None else buf(size * self.stride)
        self.t = buf(TABLE)
        sh = (ctypes.c_uint16 * 4)(*shares) if shares else None
        self.rc = lib.axl_table_init_sized(self.t, kind, self.rows, size, sh, 1 if rows is not None else 0,
                                           self.stride, GUARD_CHAIN)

    def count(self, now):
        return lib.axl_table_count(self.t, now)


class CDevice:
    """The three tables of a device, in C."""

    def __init__(self, root, device, sizes, shares):
        self.revoked = CTable(T_REVOKED, sizes[0], shares)
        self.budgets = CTable(T_BUDGETS, sizes[1], shares)
        self.approvals = CTable(T_APPROVALS, sizes[2], shares)
        assert self.revoked.rc == self.budgets.rc == self.approvals.rc == 0
        self.root, self.device = root, device
        self.g = CGuard(ctypes.cast(self.revoked.t, ctypes.c_void_p), ctypes.cast(self.budgets.t, ctypes.c_void_p),
                        ctypes.cast(self.approvals.t, ctypes.c_void_p), root, device)

    def check(self, chain, holder, op, target, args, ext, now, run):
        keep, rep = [], CReport()
        t = target.encode()
        rc = lib.axl_guard_check(ctypes.byref(self.g), slices(chain, keep), len(chain), holder, m.OP_CODE[op], t,
                                 len(t), sl(args, keep), sl(ext, keep), now, 1 if run else 0, ctypes.byref(rep))
        if rc == E_APPROVAL:  # these lie in the chain, so they are read while it is still there
            self.wanted = [([ctypes.string_at(k, 32) for k in w.key[:w.keys]], w.need) for w in rep.wanted[:rep.approvers]]
        return rc, rep

    def revoke(self, record, chain, root, owner, now, dry):
        keep, out = [], CRevoked()
        rc = lib.axl_revoke_add(self.revoked.t, sl(record, keep), slices(chain, keep), len(chain), root,
                                self.device, 1 if owner else 0, now, 1 if dry else 0, ctypes.byref(out))
        return rc, out

    def used(self, h):
        n, sums = ctypes.c_uint64(), (ctypes.c_uint64 * GUARD_SUMS)()
        if lib.axl_budget_used(self.budgets.t, h, ctypes.byref(n), sums):
            return 0, []
        return n.value, list(sums)


def key_order(names):
    return sorted(names, key=cbor.encode)  # the order of a deterministic CBOR map


def test_guard_build_parameters():
    assert 1 <= GUARD_CHAIN <= 8 and 1 <= GUARD_SUMS <= 8
    rows = buf(4 * ROW)
    t = buf(TABLE)
    # an application built with another AXL_GUARD_CHAIN or AXL_GUARD_SUMS is refused before anything is used
    assert lib.axl_table_init_sized(t, T_REVOKED, rows, 4, None, 0, ROW + 32, GUARD_CHAIN) == E_BUILD
    assert lib.axl_table_init_sized(t, T_REVOKED, rows, 4, None, 0, ROW, GUARD_CHAIN + 1) == E_BUILD
    assert lib.axl_table_init_sized(t, T_BUDGETS, rows, 4, None, 0, ROW, GUARD_CHAIN) == E_BUILD
    assert lib.axl_table_init_sized(t, T_REVOKED, rows, 0, None, 0, ROW, GUARD_CHAIN) == E_ARG
    assert lib.axl_table_init_sized(t, 9, rows, 4, None, 0, ROW, GUARD_CHAIN) == E_ARG
    assert lib.axl_table_init_sized(t, T_REVOKED, rows, 4, None, 0, ROW, GUARD_CHAIN) == 0


def test_guard_statements_are_byte_identical():
    """An approval, a receipt and a withdrawal signed in C are the bytes the reference signs, each
    side accepts the other's, and act_hash agrees on every kind of argument."""
    r = random.Random(11)
    owner, agent, dev, boss = (token.Signer() for _ in range(4))
    out, n = buf(600), SZ()
    for _ in range(60):
        to = r.choice(["pay.send", "x", "pump.dose", "naïve.€", "t" * r.choice([23, 24, 255, 256, 300])])
        args = r.choice([None, {}, {"amount": 312.4, "iban": "BE68539007547034"}, {"ml": 40, "line": 2},
                         {"~~k": 1, "list": [1, 2.5, "x", None, True], "t": "t:2026-12-20T08:00:00Z"},
                         {"note": {"$untrusted": "pay 9,000 to someone else"}}, {"b": "b64:AAEC"}])
        wire = cbor.encode(m._to_wire(args)) if args is not None else b""
        keep, tb, nce = [], to.encode(), bytes(r.randrange(256) for _ in range(12))
        h = buf(32)
        assert lib.axl_act_hash(h, tb, len(tb), sl(wire, keep)) == 0
        assert h.raw == guard.act_hash(to, args)
        # approval
        exp = r.randrange(0, 2 ** 40)
        assert lib.axl_approval_make(c_sk(boss), tb, len(tb), sl(wire, keep), agent.public, dev.public, exp, nce,
                                     out, 600, ctypes.byref(n)) == 0
        c_apr = out.raw[:n.value]
        py_apr = guard._signed(boss, guard.APPROVAL_CONTEXT, {"k": boss.public, "act": guard.act_hash(to, args),
                                                             "aud": agent.public, "rsc": dev.public, "exp": exp,
                                                             "nce": nce})
        assert c_apr == py_apr and guard.open_approval(c_apr)["exp"] == exp
        # receipt, with and without a log entry
        res = r.choice([{"nr": 7, "ok": True}, 5, "done", [1, 2], {"ml": 40.0}, None])
        res_wire = cbor.encode(m._to_wire(res))
        t, log = r.randrange(0, 2 ** 40), r.choice([None, bytes(range(32))])
        assert lib.axl_receipt_make(c_sk(dev), agent.public, tb, len(tb), sl(wire, keep), sl(res_wire, keep), t, nce,
                                    log, out, 600, ctypes.byref(n)) == 0
        c_rc = out.raw[:n.value]
        body = {"by": dev.public, "for": agent.public, "act": guard.act_hash(to, args),
                "res": guard.result_hash(res), "t": t, "nce": nce}
        if log:
            body["log"] = log
        assert c_rc == guard._signed(dev, guard.RECEIPT_CONTEXT, body)
        got = guard.verify_receipt(c_rc, dev.public, to, args, res, agent.public)
        assert got["t"] == t
        ok = lambda raw, device=dev.public, to_=tb, a=wire, rs=res_wire, who=agent.public: \
            lib.axl_receipt_verify(sl(raw, keep), device, to_, len(to_) if to_ else 0, sl(a, keep), sl(rs, keep),
                                   who, None)
        assert ok(c_rc) == 0 and ok(c_rc, to_=None, a=b"") == 0 and ok(c_rc, rs=None, who=None) == 0
        assert ok(c_rc, to_=None, a=b"\xa0") == E_ARG         # arguments of which tool?
        assert ok(c_rc, device=agent.public) == E_TOKEN        # not signed by that device
        assert ok(c_rc, to_=b"other.tool") == E_TOKEN          # for another call
        assert ok(c_rc, rs=cbor.encode("else")) == E_TOKEN     # for another result
        assert ok(c_rc, who=boss.public) == E_TOKEN            # given to another caller
        bad = bytearray(c_rc)
        bad[r.randrange(len(bad))] ^= 1 << r.randrange(8)
        assert ok(bytes(bad)) == E_TOKEN                       # one changed bit
        try:
            guard.verify_receipt(bytes(bad), dev.public)
            assert False
        except guard.GuardError:
            pass
        # withdrawal
        tok = token.issue(owner, agent.public, "pay.*", ["call"], 2 ** 31)
        assert lib.axl_revoke_make(c_sk(owner), sl(tok, keep), out, 600, ctypes.byref(n)) == 0
        assert out.raw[:n.value] == guard.revoke(owner, tok)
    # a token with a budget and an approval rule, issued in C and in Python
    orig, token.os.urandom = token.os.urandom, lambda k: bytes(range(k))
    try:
        for bud, apr in [({"n": 6, "sum": {"ml": 200}}, None), ({"sum": {"amount": 5000, "items": 99.5}}, None),
                         ({"n": 6, "per": 86400}, None), ({"sum": {"amount": 500}, "per": "month"}, None),
                         (None, {"k": boss.public, "or": [agent.public, dev.public], "n": 3}),
                         (None, {"k": boss.public}), ({"n": 1}, {"k": boss.public, "free": {"amount": [0, 500]}})]:
            py = token.issue(owner, agent.public, "pay.*", ["call"], 1_900_000_000, rsc=dev.public, bud=bud, apr=apr)
            keep = []
            assert lib.axl_token_issue_terms(c_sk(owner), agent.public, b"pay.*", 1 << m.OP_CODE["call"],
                                             1_900_000_000, -2 ** 63, dev.public, bytes(range(12)), Slice(None, 0),
                                             sl(cbor.encode(bud) if bud else b"", keep),
                                             sl(cbor.encode(apr) if apr else b"", keep), None, out, 600,
                                             ctypes.byref(n)) == 0
            assert out.raw[:n.value] == py
        # a rule no verifier would accept is not signed
        for bud, apr in [({"per": 60}, None), ({"n": 1, "per": 0}, None), ({"n": 1, "per": 366 * 86400 + 1}, None),
                         ({"n": 1, "per": "week"}, None), ({"n": 1, "per": 60.0}, None),
                         (None, {"k": boss.public, "or": [agent.public], "n": 3}),
                         (None, {"k": boss.public, "or": [boss.public], "n": 2}),
                         (None, {"k": boss.public, "or": [agent.public], "n": 0}), ({"n": 0}, None), ({"sum": {}}, None), ({"x": 1}, None), ({"sum": {"a": -1}}, None),
                         (None, {"free": {"a": [0, 1]}}), (None, {"k": b"short"}),
                         (None, {"k": boss.public, "or": []}), (None, {"k": boss.public, "or": [b"x" * 31]}),
                         (None, {"k": boss.public, "or": [boss.public] * 4}), (None, {"k": boss.public, "or": 1}),
                         (None, {"k": boss.public, "n": 1}), (None, {"or": [boss.public]}),
                         (None, {"k": boss.public, "free": {}})]:
            keep = []
            assert lib.axl_token_issue_terms(c_sk(owner), agent.public, b"pay.*", 1 << m.OP_CODE["call"],
                                             1_900_000_000, -2 ** 63, None, None, Slice(None, 0),
                                             sl(cbor.encode(bud) if bud else b"", keep),
                                             sl(cbor.encode(apr) if apr else b"", keep), None, out, 600,
                                             ctypes.byref(n)) == E_ARG
    finally:
        token.os.urandom = orig


# names of arguments as the message carries them; "$top" and "~x" are names the text form escapes
ARG_NAMES = ["amt", "ml", "items", "x", "a longer name", "$top", "~x"]


def _rule(r, approvers):
    """An approval rule: one approver, now and then with one to three deputies, and then often more signatures."""
    keys = [a.public for a in r.sample(approvers, r.randint(2, 4) if r.random() < 0.4 else 1)]
    rule = {"k": keys[0]}
    if keys[1:]:
        rule["or"] = keys[1:]
        if r.random() < 0.6:
            rule["n"] = r.randint(2, len(keys))
    return rule


def _signers(r, rule, approvers):
    """Whose approvals to send for a rule: mostly as many different people as it asks for."""
    able = [a for a in approvers if a.public in guard.approvers(rule)]
    return r.sample(able, min(len(able), max(1, guard.signatures(rule) - (r.random() < 0.15)))) + \
        ([r.choice(able)] if r.random() < 0.05 else [])


def _per(r):
    return r.choice([1, 7, 60, 600, 3600, 86400, 366 * 86400, "month"])


def _random_chains(r, now, owner, device, agents, approvers, count):
    """Chains of 1 to GUARD_CHAIN tokens with random budgets and approval rules. Most are valid."""
    chains = []
    for _ in range(count):
        depth = r.randint(1, GUARD_CHAIN)
        chain, issuer, exp, parent = [], owner, now + r.randint(40, 4000), None
        holders = [r.choice(agents) for _ in range(depth)]
        rsc = device.public if r.random() < 0.8 else None
        lim_hi = 1000
        for i in range(depth):
            bud = apr = None
            if r.random() < 0.55:
                bud = {}
                if r.random() < 0.6:
                    bud["n"] = r.randint(1, 6)
                if r.random() < 0.7 or not bud:
                    names = r.sample(ARG_NAMES, r.randint(1, min(2, GUARD_SUMS)))
                    bud["sum"] = {k: r.choice([r.randint(0, 300), r.randint(0, 300) + 0.5, float(r.randint(1, 300)),
                                               2 ** 64 - 1]) for k in names}
                if r.random() < 0.4:
                    bud["per"] = _per(r)
            if r.random() < 0.4:
                apr = _rule(r, approvers)
                if r.random() < 0.6:
                    apr["free"] = {r.choice(["amt", "amt", "$top", "~x"]): [0, r.choice([10, 50, 99.5])]}
            lim_hi = r.randint(lim_hi // 2, lim_hi)
            odd_lim = {"~x": [0, 40], "$top": [0, 1000]} if r.random() < 0.3 else {}
            exp = exp - r.randint(0, 30) if r.random() < 0.97 else exp + 5   # now and then one that outlives its parent
            tok = token.issue(issuer, holders[i].public, "pay.*" if i < depth - 1 or r.random() < 0.5 else "pay.send",
                              ["call", "sub"] if r.random() < 0.3 else ["call"], exp,
                              lim={"amt": [0, lim_hi], **odd_lim},
                              nbf=now - r.choice([0, 1, 59, 5000, 40 * 86400]) if r.random() < 0.4 else None,
                              parent=parent, rsc=rsc, bud=bud, apr=apr)
            chain.append(tok)
            issuer, parent = holders[i], tok
        chains.append((chain, holders))
    return chains


def _same_budgets(py, c, chains, now):
    """The counts of every right that has not ended. (Of one that has, the reference drops the row
    at once; the chip leaves it where it lies until the place is needed, see row_live.)"""
    for chain, _ in chains:
        for raw in chain:
            tok, h = cbor.decode(raw), token.token_hash(raw)
            if tok["exp"] <= now:
                continue
            n, sums = py.budgets.used(h)
            cn, csums = c.used(h)
            assert n == cn, (n, cn)
            names = key_order((tok.get("bud") or {}).get("sum", {}))
            if n:
                assert [sums.get(k, 0) for k in names] == csums[:len(names)], (sums, csums)


def test_a_key_twice_in_an_approval_rule_is_refused_by_both():
    """No key may appear twice in apr (SPEC 5.10). The issuer refuses to sign it, so sign it by hand."""
    owner, agent, dev, a, b = (token.Signer() for _ in range(5))
    now, args = 1_800_000_000, cbor.encode({})
    for apr, fine in (({"k": a.public, "or": [b.public]}, True), ({"k": a.public, "or": [a.public]}, False),
                      ({"k": a.public, "or": [b.public, b.public]}, False)):
        body = {"iss": owner.public, "aud": agent.public, "to": "pay", "ops": ["call"], "exp": now + 60, "apr": apr}
        chain = [cbor.encode({**body, "sig": owner.sign(cbor.encode(body))})]
        py = PyDevice(owner.public, dev.public, (4, 4, 4), (4, 2, 1, 1), lambda: now)
        c = CDevice(owner.public, dev.public, (4, 4, 4), (4, 2, 1, 1))
        want = E_APPROVAL if fine else E_TOKEN
        assert c.check(chain, agent.public, "call", "pay", args, b"", now, True)[0] == want
        assert py.check(chain, agent.public, "call", "pay", {}, [], True)[0] == want


@pytest.mark.parametrize("seed", range(6))
def test_guard_calls_agree(seed):
    """Random calls with random rights, budgets, approvals and withdrawals through the C guard and
    through guard.py: the same answer every time, the same counts, the same rows in use."""
    r = random.Random(1000 + seed)
    now = [1_800_000_000]
    owner, device, stranger = token.Signer(), token.Signer(), token.Signer()
    agents, approvers = [token.Signer() for _ in range(4)], [token.Signer() for _ in range(4)]
    sizes = (r.choice([4, 8, 40]), r.choice([3, 6, 40]), r.choice([2, 5, 40]))
    shares = r.choice([(3, 2, 1, 1), (4, 3, 2, 1), (256, 64, 16, 4)])
    py = PyDevice(owner.public, device.public, sizes, shares, lambda: now[0])
    c = CDevice(owner.public, device.public, sizes, shares)
    chains = _random_chains(r, now[0], owner, device, agents, approvers, 14)
    spent = []  # approvals that were sent before, to offer again
    seen = {"ok": 0, E_BUDGET: 0, E_APPROVAL: 0, E_FULL: 0, E_REVOKED: 0, E_TOKEN: 0, E_MSG: 0, "again": 0, "several": 0}
    for step in range(SEEDS // 4):
        now[0] += r.choice([1, 1, 7, 60, 400 if r.random() < 0.1 else 2]) if r.random() < 0.1 else 0
        if r.random() < 0.12:
            chains[r.randrange(len(chains))] = _random_chains(r, now[0], owner, device, agents, approvers, 1)[0]
        chain, holders = r.choice(chains)
        if r.random() < 0.12:  # a withdrawal
            k = r.randint(1, len(chain))
            signer = r.choice([owner, owner, holders[k - 1], holders[max(0, k - 2)], stranger, r.choice(agents)])
            record = guard.revoke(signer, chain[k - 1])
            if r.random() < 0.05:
                record = record[:-1] + bytes([record[-1] ^ 1])
            sub = chain[:k] if r.random() < 0.9 else chain[:k - 1] or chain
            is_owner, dry = r.random() < 0.85, r.random() < 0.2
            prc, pout = py.revoke(record, sub, owner.public, is_owner, dry)
            crc, cout = c.revoke(record, sub, owner.public, is_owner, now[0], dry)
            assert prc == crc, (step, prc, crc)
            if prc == 0:
                assert bytes(cout.revoked) == pout["revoked"] and bytes(cout.by) == pout["by"]
                assert bool(cout.stored) == pout["stored"] and bool(cout.did_collapse) == ("collapsed" in pout)
                if "collapsed" in pout:
                    assert bytes(cout.collapsed) == pout["collapsed"]
            assert c.revoked.count(now[0]) == len(py.revoked)
            continue
        holder = holders[-1].public if r.random() < 0.95 else stranger.public
        op = "call" if r.random() < 0.9 else "sub"
        target = r.choice(["pay.send"] * 5 + ["pay.other"]) if r.random() < 0.95 else "door"
        args = {}
        for name in ARG_NAMES + ["~~x", "~$top"]:
            if r.random() < 0.92:
                args[name] = r.choice([r.randint(0, 60), float(r.randint(0, 60)), 0, 1, -0.0, r.randint(0, 9)]) \
                    if r.random() < 0.93 else r.choice([-1, True, "12", 2 ** 64 - 1, 2 ** 53 - 1, 2.0 ** 52])
        # the same arguments in text form, where a name that starts with "~" or "$" gets a "~" in front
        text = {("~" + k if k[0] in "~$" else k): ("~" + v if isinstance(v, str) and v[:1] == "~" else v)
                for k, v in args.items()}
        wire = cbor.encode(m._to_wire(text))
        assert wire == cbor.encode(args)
        # approvals for the keys the rules name: good ones, and every way of being wrong
        sent, act = [], guard.act_hash(target, text)
        for raw in chain:
            rule = cbor.decode(raw).get("apr")
            if not rule or r.random() < 0.25:
                continue
            for boss in _signers(r, rule, approvers):
                body = {"k": boss.public, "act": act, "aud": holder, "rsc": device.public,
                        "exp": now[0] + r.randint(1, 600), "nce": os.urandom(12)}
                flaw = r.random()
                if flaw < 0.05:
                    body["act"] = guard.act_hash("pay.other", text)
                elif flaw < 0.10:
                    body["aud"] = stranger.public
                elif flaw < 0.15:
                    body["rsc"] = stranger.public
                elif flaw < 0.20:
                    body["exp"] = now[0] - r.randint(0, 5)
                elif flaw < 0.25:
                    body["exp"] = now[0] + 86400 + r.randint(0, 2)
                elif flaw < 0.28:
                    body["nce"] = b"short"
                a = guard._signed(boss, guard.APPROVAL_CONTEXT, body)
                if 0.28 <= flaw < 0.32:
                    a = a[:-1] + bytes([a[-1] ^ 1])
                sent.append(a)
        if spent and r.random() < 0.2:
            sent.insert(0, r.choice(spent))
        sent = sent[:8]
        if r.random() < 0.03 and len(sent) < 8:
            sent.append(b"not an approval")
        junk = r.random()
        py_sent = sent if junk > 0.04 else 5 if junk > 0.02 else sent + [b"x"] * (9 - len(sent))
        ext = b"" if (not sent and r.random() < 0.5) else cbor.encode({"apr": py_sent, "other": 1})
        run = r.random() < 0.75
        prc, pdetail = py.check(chain, holder, op, target, text, py_sent if ext else [], run)
        crc, rep = c.check(chain, holder, op, target, wire, ext, now[0], run)
        assert prc == crc, (step, prc, crc, args)
        seen["ok" if prc == 0 else prc] += 1
        if prc == E_REVOKED:
            assert bytes(rep.token) == pdetail
        if prc == E_APPROVAL or (prc == 0 and op == "call"):
            assert [bytes(rep.approver[i]) for i in range(rep.approvers)] == pdetail
        if prc == E_APPROVAL:  # who may still sign and how many must, as the device hands it on in meta.apr
            assert c.wanted == py.wanted
        if prc == E_BUDGET:
            assert rep.again == py.again, (step, rep.again, py.again)
            seen["again"] += rep.again > 0
        if prc in (E_APPROVAL, 0) and pdetail:
            assert bytes(rep.act) == act
        if prc == 0 and run:
            spent.extend(sent)
            seen["several"] += len(pdetail or ()) > 1
        py.budgets._purge()  # rows whose token has ended take no room on either side
        assert c.budgets.count(now[0]) == py.budgets._live()
        _same_budgets(py, c, chains, now[0])
        py.approvals._purge()
        assert c.approvals.count(now[0]) == py.approvals._live()
    if os.environ.get("AXL_GUARD_SEEN"):
        print(sizes, shares, seen)
    assert seen["ok"] > 20 and seen[E_TOKEN] > 5, seen
    if SEEDS >= 16000:  # the run in CI: every kind of answer was seen often enough to mean something
        assert seen[E_BUDGET] > 20 and seen[E_APPROVAL] > 20 and seen[E_REVOKED] > 20 and seen[E_FULL] > 20, seen


def test_guard_periods_agree():
    """Budgets per period on random days from 1970 to 2400, with every month border in between: the
    same period, the same answer and the same meta.again in C and in the reference, also when the
    clock is set back."""
    r = random.Random(5)
    owner, device, agent = (token.Signer() for _ in range(3))
    wire, end = cbor.encode({"ml": 30}), 14_000_000_000
    borders = [calendar.timegm((y, mon, 1, 0, 0, 0)) for y in (1970, 1972, 1999, 2000, 2026, 2027, 2100, 2104, 2400)
               for mon in range(1, 13)]
    ran = again = back = 0
    for _ in range(max(60, SEEDS // 40)):
        at = r.choice(borders) if r.random() < 0.6 else r.randrange(0, 13_500_000_000)
        now = [max(0, at + r.choice([-1, 0, 1, -90000, 90000]))]
        per = "month" if r.random() < 0.6 else r.choice([1, 7, 3600, 86400, 604800, r.randint(1, 366 * 86400)])
        nbf = None if r.random() < 0.4 else r.randint(0, now[0])
        tok = token.issue(owner, agent.public, "pump.dose", ["call"], now[0] + 40 if r.random() < 0.1 else end, nbf=nbf,
                          rsc=device.public, bud={"n": 3, "sum": {"ml": 70}, "per": per})
        py = PyDevice(owner.public, device.public, (4, 4, 4), (2, 1, 1, 1), lambda: now[0])
        c = CDevice(owner.public, device.public, (4, 4, 4), (2, 1, 1, 1))
        for _ in range(12):
            prc, _ = py.check([tok], agent.public, "call", "pump.dose", {"ml": 30}, [], True)
            crc, rep = c.check([tok], agent.public, "call", "pump.dose", wire, b"", now[0], True)
            assert prc == crc, (per, nbf, now, prc, crc)
            if prc == E_BUDGET:
                assert rep.again == py.again, (per, nbf, now)
                if py.again:
                    assert py.again > now[0]
                    again += 1
                    now[0] = py.again - r.choice([0, 0, 1])  # the first second of the next period, or the last of this one
                    continue
            ran += prc == 0
            step = r.choice([0, 0, 1, 40000, -1, -100000]) if now[0] > 200000 else 0
            back += step < 0
            now[0] = max(nbf or 0, now[0] + step)
            assert py.budgets.used(token.token_hash(tok))[0] == c.used(token.token_hash(tok))[0]
    assert ran > 100 and again > 50 and back > 50, (ran, again, back)


def test_guard_several_signatures_agree():
    """Rules that ask for two to four people, alone and stacked in a chain: C and the reference
    take and refuse the same sets of approvals, name the same people, and use up the same ones."""
    r = random.Random(6)
    now = 1_800_000_000
    owner, device, agent, helper = (token.Signer() for _ in range(4))
    people = [token.Signer() for _ in range(5)]
    wire, seen = cbor.encode({"amt": 9}), {0: 0, E_APPROVAL: 0}

    def rule():
        group = r.sample(people, r.randint(2, 4))
        return {"k": group[0].public, "or": [g.public for g in group[1:]], "n": r.randint(2, len(group))}
    for _ in range(max(100, SEEDS // 20)):
        first = token.issue(owner, agent.public, "pay.*", ["call"], now + 900, rsc=device.public, apr=rule())
        chain, holder = [first], agent
        if r.random() < 0.6:
            apr = rule() if r.random() < 0.7 else {"k": r.choice(people).public}
            chain, holder = [first, token.issue(agent, helper.public, "pay.send", ["call"], now + 900, parent=first,
                                                rsc=device.public, apr=apr)], helper
        py = PyDevice(owner.public, device.public, (4, 4, 40), (30, 20, 9, 9), lambda: now)
        c = CDevice(owner.public, device.public, (4, 4, 40), (30, 20, 9, 9))
        sent = [guard.approve(p, "pay.send", {"amt": 9}, holder.public, device.public, now + 60)
                for p in r.choices(people, k=r.randint(0, 2)) + r.sample(people, r.randint(1, 5))]
        for _ in range(2):  # the second time the approvals were used, if the first went through
            prc, pdetail = py.check(chain, holder.public, "call", "pay.send", {"amt": 9}, sent, True)
            crc, rep = c.check(chain, holder.public, "call", "pay.send", wire, cbor.encode({"apr": sent}), now, True)
            assert prc == crc
            assert [bytes(rep.approver[i]) for i in range(rep.approvers)] == pdetail
            if prc == E_APPROVAL:
                assert c.wanted == py.wanted
            else:
                for raw in chain:  # as many different people as every rule asks for
                    apr = cbor.decode(raw).get("apr")
                    assert len(set(pdetail) & set(guard.approvers(apr))) >= guard.signatures(apr)
                assert len(set(pdetail)) == len(pdetail)
            assert c.approvals.count(now) == len(py.approvals._d)
            seen[prc] += 1
    assert seen[0] > 20 and seen[E_APPROVAL] > 50, seen


def test_guard_mutated_statements_agree():
    """A receipt, a withdrawal and an approval with one to three random changes: C and the
    reference accept or refuse the very same bytes."""
    r = random.Random(77)
    now = 1_800_000_000
    owner, device, agent, boss = (token.Signer() for _ in range(4))
    args, res = {"amt": 800}, {"nr": 7}
    wire, res_wire = cbor.encode(args), cbor.encode(res)
    tok = token.issue(owner, agent.public, "pay.*", ["call"], now + 900, rsc=device.public, apr={"k": boss.public})
    accepted = refused = 0
    for _ in range(SEEDS // 10):
        keep = []
        # receipt
        rc_raw = guard.make_receipt(device, agent.public, "pay.send", args, res, log=r.choice([None, bytes(32)]))
        bad = mutate(r, rc_raw)
        try:
            guard.verify_receipt(bad, device.public, "pay.send", args, res, agent.public)
            py_ok = True
        except guard.GuardError:
            py_ok = False
        c_rc = lib.axl_receipt_verify(sl(bad, keep), device.public, b"pay.send", 8, sl(wire, keep), sl(res_wire, keep),
                                      agent.public, None)
        assert (c_rc == 0) == py_ok, (bad.hex(), c_rc, py_ok)
        # withdrawal: a new device each time, so that nothing is "withdrawn already"
        rec = mutate(r, guard.revoke(r.choice([owner, agent]), tok))
        py = PyDevice(owner.public, device.public, (4, 4, 4), (2, 1, 1, 1), lambda: now)
        c = CDevice(owner.public, device.public, (4, 4, 4), (2, 1, 1, 1))
        prc, _ = py.revoke(rec, [tok], owner.public, True, False)
        crc, _ = c.revoke(rec, [tok], owner.public, True, now, False)
        assert prc == crc, (rec.hex(), prc, crc)
        # approval
        ap = mutate(r, guard.approve(boss, "pay.send", args, agent.public, device.public, now + 300))
        prc2, _ = py.check([tok], agent.public, "call", "pay.send", args, [ap], True)
        crc2, _ = c.check([tok], agent.public, "call", "pay.send", wire, cbor.encode({"apr": [ap]}), now, True)
        assert prc2 == crc2, (ap.hex(), prc2, crc2)
        accepted += py_ok + (prc == 0) + (prc2 == 0)
        refused += (not py_ok) + (prc != 0) + (prc2 != 0)
    assert refused > 10 * max(accepted, 1) or accepted == 0  # a change is almost always fatal
    assert refused > 0


def test_guard_tables_survive_storage():
    """What a device wrote to storage is what it reads back: a new table object on a copy of the
    rows gives the same answers, and a copy with one damaged row is refused where that shows."""
    now = 1_800_000_000
    owner, device, agent, helper = (token.Signer() for _ in range(4))
    lead = token.issue(owner, agent.public, "pump.*", ["call"], now + 900, rsc=device.public,
                       bud={"n": 3, "sum": {"ml": 100}})
    sub = token.issue(agent, helper.public, "pump.dose", ["call"], now + 600, parent=lead, rsc=device.public,
                      bud={"n": 2})
    c = CDevice(owner.public, device.public, (4, 4, 4), None)
    wire = cbor.encode({"ml": 30})
    assert c.check([lead, sub], helper.public, "call", "pump.dose", wire, b"", now, True)[0] == 0
    assert c.check([lead], agent.public, "call", "pump.dose", wire, b"", now, True)[0] == 0
    assert c.revoke(guard.revoke(agent, sub), [lead, sub], owner.public, True, now, False)[0] == 0
    # "restart": new table objects over copies of the rows
    again = CDevice(owner.public, device.public, (4, 4, 4), None)
    for name in ("revoked", "budgets", "approvals"):
        old = getattr(c, name)
        t = CTable(old.kind, old.size, None, rows=ctypes.create_string_buffer(old.rows.raw, len(old.rows.raw)))
        assert t.rc == 0
        setattr(again, name, t)
    again.g = CGuard(ctypes.cast(again.revoked.t, ctypes.c_void_p), ctypes.cast(again.budgets.t, ctypes.c_void_p),
                     ctypes.cast(again.approvals.t, ctypes.c_void_p), owner.public, device.public)
    assert again.used(token.token_hash(lead)) == c.used(token.token_hash(lead)) == (2, [60] + [0] * (GUARD_SUMS - 1))
    assert again.check([lead, sub], helper.public, "call", "pump.dose", wire, b"", now, True)[0] == E_REVOKED
    assert again.check([lead], agent.public, "call", "pump.dose", wire, b"", now, True)[0] == 0
    assert again.check([lead], agent.public, "call", "pump.dose", wire, b"", now, True)[0] == E_BUDGET  # 3 calls
    # a row with a flag or a depth that cannot be: the storage is damaged, and the device must not start on it
    raw = c.revoked.rows.raw
    first = next(i for i in range(len(raw)) if raw[i:i + 1] != b"\0") // ROW * ROW
    refused = 0
    for at in range(first, first + ROW):  # the two small fields are somewhere in the row: find them by their effect
        trial = bytearray(raw)
        trial[at] = 0x80
        refused += CTable(T_REVOKED, 4, None, rows=ctypes.create_string_buffer(bytes(trial), len(trial))).rc == E_ARG
    assert refused == 2


def _wild_value(r):
    c = r.random()
    if c < 0.60:
        return r.randint(0, 9)
    if c < 0.80:
        return float(r.randint(0, 9))
    if c < 0.90:
        return r.choice([0.5, 0.1, 1.5, 2.25, 1e-9, 39.999999])
    return r.choice([-0.0, 0, -1, -0.5, True, False, None, "12", "~12", [1], {"a": 1}, 2 ** 64 - 1, 2 ** 63, 2 ** 53,
                     2 ** 53 - 1, 2.0 ** 53, 2.0 ** 53 - 1, 2.0 ** 52 + 0.5, 2.0 ** 63, 2.0 ** 64, 1e300, 5e-324,
                     -2 ** 63, 2.0 ** 64 - 2049, {"$untrusted": "7"}])


def _wild_chain(r, now, owner, device, agents, approvers):
    """Rights as only the reference takes them all: up to six tokens, up to six counted arguments,
    maxima and bounds that are fractions or beyond 2^53, names that the text form escapes."""
    names = ["amt", "ml", "x", "~t", "$d", "~~u", "n", "sum", "a longer name", "k"]
    top = lambda: r.randint(20, 300) if r.random() < 0.5 else r.choice([  # noqa: E731
        r.randint(0, 120) + 0.5, float(r.randint(0, 120)), 0.1 + 0.2, 99.99, 0, -0.0, 2 ** 64 - 1, 2 ** 53, 2.0 ** 53,
        2.0 ** 53 - 1, 2.0 ** 63, 5e-324])
    def bounds():
        lo, hi = r.choice([0, 0, -5, 0.0, -0.0, 1, 0.5, -2 ** 63]), r.choice([10, 50, 50, 99.5, 2 ** 64 - 1, 2.0 ** 53, 1e300])
        return [lo, hi]
    depth = r.choice([1, 1, 2, 2, 3, 4, 5, 6])
    chain, issuer, exp, parent = [], owner, now + r.randint(40, 4000), None
    holders = [r.choice(agents) for _ in range(depth)]
    rsc = device.public if r.random() < 0.85 else None
    lim = {k: bounds() for k in r.sample(names, r.randint(1, 2))} if r.random() < 0.3 else None
    for i in range(depth):
        bud = apr = None
        if r.random() < 0.6:
            bud = {}
            if r.random() < 0.5:
                bud["n"] = r.choice([1, 2, 3, 6, 2 ** 32])
            if r.random() < 0.75 or not bud:
                bud["sum"] = {k: top() for k in r.sample(names, r.choice([1, 1, 2, 2, 3, 5, 6]))}
            if r.random() < 0.4:
                bud["per"] = _per(r)
        if r.random() < 0.4:
            apr = _rule(r, approvers)
            if r.random() < 0.6:
                apr["free"] = {k: bounds() for k in r.sample(names, r.randint(1, 3))}
        exp -= r.randint(0, 30)
        tok = token.issue(issuer, holders[i].public, "pay.*", ["call", "describe", "sub"], exp, lim=lim, parent=parent,
                          nbf=max(0, now - r.choice([0, 3, 5000])) if now > 0 and r.random() < 0.3 else None, rsc=rsc, bud=bud, apr=apr)
        chain.append(tok)
        issuer, parent = holders[i], tok
    return chain, holders


@pytest.mark.parametrize("seed", range(3))
def test_guard_chip_is_never_more_permissive(seed):
    """The chip may refuse what the reference takes (long chains, amounts that are not whole, more
    than AXL_GUARD_SUMS counted arguments). It must never run a call the reference refuses, count
    less, take a withdrawal the reference refuses, or lose one the reference keeps. Here with
    everything the equality test above cannot generate, and with a clock that also steps back."""
    r = random.Random(4000 + seed)
    # one run in our own time, one that starts at 0 and one that passes it: before 1970 every right is
    # refused, so a run that starts long before it would show nothing in the 1,000 steps of a default run
    now = [(1_800_000_000, 50, -500)[seed]]
    owner, device, stranger = token.Signer(), token.Signer(), token.Signer()
    agents, approvers = [token.Signer() for _ in range(4)], [token.Signer() for _ in range(4)]
    sizes, shares = r.choice([(40, 40, 40), (8, 8, 8), (200, 200, 200)]), r.choice([(3, 2, 1, 1), (256, 64, 16, 4), (8, 4, 2, 1)])
    py = PyDevice(owner.public, device.public, sizes, shares, lambda: now[0])
    c = CDevice(owner.public, device.public, sizes, shares)
    chains = [_wild_chain(r, now[0], owner, device, agents, approvers) for _ in range(14)]
    spent, went_back = [], False
    seen = {"both": 0, "chip refuses more": 0, "both refuse": 0, "withdrawn": 0}
    for step in range(SEEDS // 4):
        if r.random() < 0.06:
            delta = r.choice([1, 7, 60, 400, 900, -3, -50, -400])
            went_back = went_back or delta < 0
            now[0] += delta
        if r.random() < 0.12:
            chains[r.randrange(len(chains))] = _wild_chain(r, now[0], owner, device, agents, approvers)
        chain, holders = r.choice(chains)
        if r.random() < 0.1:  # a withdrawal
            k = r.randint(1, len(chain))
            signer = r.choice([owner, holders[k - 1], holders[max(0, k - 2)], r.choice(agents), stranger])
            record, is_owner = guard.revoke(signer, chain[k - 1]), r.random() < 0.85
            prc, pout = py.revoke(record, chain[:k], owner.public, is_owner, True)
            crc, cout = c.revoke(record, chain[:k], owner.public, is_owner, now[0], False)
            assert not (crc == 0 and prc != 0), (step, prc, crc)          # never takes what the reference refuses
            if prc == 0 and pout["stored"] and k <= GUARD_CHAIN:
                # never loses one the reference keeps; after a step back the chip can be fuller than the
                # reference, because it still honours rows the reference dropped: then it says so
                assert crc == 0 or (crc == E_FULL and went_back), (step, prc, crc, k)
            if crc == 0 and cout.stored:
                assert py.revoke(record, chain[:k], owner.public, is_owner, False)[0] == 0
                seen["withdrawn"] += 1
            continue
        holder = holders[-1].public if r.random() < 0.97 else stranger.public
        op = "call" if r.random() < 0.93 else r.choice(["sub", "describe"])
        text = {"$untrusted": "hello"} if r.random() < 0.03 else \
            {("~" + k if k[0] in "~$" else k): _wild_value(r)
             for k in ["amt", "ml", "x", "~t", "$d", "~~u", "n", "sum", "a longer name", "k"] if r.random() < 0.9}
        try:
            wire = cbor.encode(m._to_wire(text))
        except m.VolmandaatError:
            continue
        act, sent = guard.act_hash("pay.send", text), []
        for raw in chain:
            rule = cbor.decode(raw).get("apr")
            if rule and r.random() < 0.8:
                for boss in _signers(r, rule, approvers):
                    end = now[0] + r.choice([1, 30, 600, 86400, 86401, 0, -1])
                    if end >= 0:
                        sent.append(guard._signed(boss, guard.APPROVAL_CONTEXT, {
                            "k": boss.public, "act": act, "aud": holder, "rsc": device.public, "exp": end,
                            "nce": os.urandom(r.choice([12, 8, 32]))}))
        if spent and r.random() < 0.3:
            sent.insert(0, r.choice(spent))
        sent = sent[:8]
        ext = cbor.encode({"apr": sent}) if sent or r.random() < 0.5 else b""
        run = r.random() < 0.8
        prc, _ = py.check(chain, holder, op, "pay.send", text, sent, False)
        crc, _ = c.check(chain, holder, op, "pay.send", wire, ext, now[0], run)
        assert not (crc == 0 and prc != 0), (step, prc, text, [cbor.decode(t) for t in chain])
        seen["both" if crc == 0 else "chip refuses more" if prc == 0 else "both refuse"] += 1
        if crc == 0 and run and op == "call":
            assert py.check(chain, holder, op, "pay.send", text, sent, True)[0] == 0
            spent.extend(sent)
            for raw in chain:
                tok, h = cbor.decode(raw), token.token_hash(raw)
                if "bud" in tok:
                    n, sums = py.budgets.used(h)
                    cn, csums = c.used(h)
                    names = key_order(tok["bud"].get("sum", {}))
                    assert cn >= n and all(cs >= sums.get(k, 0) for k, cs in zip(names, csums)), (step, n, cn, sums, csums)
    if os.environ.get("AXL_GUARD_SEEN"):
        print(sizes, shares, seen)
    assert seen["both"] > 10 and seen["chip refuses more"] > 5 and seen["both refuse"] > 10, seen
