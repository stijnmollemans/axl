"""Differential tests: the C core (via ctypes) against the Python reference.

Random and mutated inputs go through both implementations; they must agree on
accept/reject, and live handshakes between a Python peer and a C peer must
work in both directions. Run from the repository root:

    make -C c build/libaxl.so
    PYTHONPATH=python python3 -m pytest c/tests/test_differential.py -q
"""
import ctypes
import os
import random

import pytest

from axl import cbor, message as m, noise, session, token
from axl.cbor import Tag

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
        except m.AXLError:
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
    lib.axl_token_verify.argtypes = [ctypes.c_void_p, SZ, u8p, u8p, ctypes.c_int, u8p, SZ, Slice, ctypes.c_int64,
                                     u8p, ctypes.c_void_p]

    def both(chain, holder, op, target, args, verifier, t=now):
        try:
            token.verify_chain(chain, owner.public, holder, op, target,
                               m.from_binary(args)["args"] if args else None, now=t, verifier=verifier)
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
    # v0.7: the C core does not count budgets or check approvals, so it refuses a right that asks for
    # them; so does the Python verifier unless its caller says that it enforces them (SPEC 5.2)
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
    from axl.pico import PicoError
    try:
        return call(*a)
    except PicoError:
        return None


@pytest.mark.parametrize("c_is_device", [True, False])
def test_pico_live_sessions(c_is_device):
    """A Python end and a C end talk; every packet a listener could damage or replay is judged
    the same way by both implementations."""
    from axl.pico import Pico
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
    from axl.pico import Pico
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
