#!/usr/bin/env python3
"""Generate c/tests/vectors.h from the Python reference implementation.

The C test-suite replays these vectors, so the C core is checked byte-for-byte
against python/volmandaat on every platform it runs on (including cross targets under
QEMU). Run from the repository root:

    PYTHONPATH=python python3 c/tools/gen_vectors.py > c/tests/vectors.h

Needs cryptography >= 48 (ML-KEM) and kyber-py: the hybrid handshakes are made repeatable with
a fixed ML-KEM key seed (OpenSSL, through cryptography) and a fixed encapsulation randomness
(kyber-py, an independent pure-Python ML-KEM; OpenSSL has no interface for that). The C core is
so checked against two other ML-KEM implementations.
"""
import hashlib
import random
import struct
import sys

from kyber_py.ml_kem import ML_KEM_768

from volmandaat import cbor, message as m, noise, pico, session, token
from volmandaat.noise import Handshake, KeyPair
from volmandaat.schema import axl_to_json

R = random.Random(20261219)
out = []
counter = [0]


def arr(b):
    counter[0] += 1
    name = f"v{counter[0]}"
    body = ",".join(str(x) for x in b) if b else "0"
    out.append(f"static const uint8_t {name}[] = {{{body}}};")
    return f"{{{name}, {len(b)}}}"


def seed(tag):
    return hashlib.blake2s(tag.encode()).digest()


# ---- BLAKE2s ---------------------------------------------------------------
blake = []
for n in list(range(0, 130)) + [255, 256, 1000]:
    data = bytes((i * 7 + n) & 0xFF for i in range(n))
    blake.append((arr(data), arr(hashlib.blake2s(data).digest())))

# ---- floats: shortest encoding ----------------------------------------------
floats = [0.0, -0.0, 1.0, -1.0, 1.5, 21.5, 65504.0, 65505.0, 100000.0, 5.960464477539063e-08,
          6.103515625e-05, 1e-7, 3.4028234663852886e+38, 3.4028235677973366e+38, 1.401298464324817e-45,
          0.1, 1e300, -2.5, 2.0 ** -24, 2.0 ** -25, 2.0 ** -149, 2.0 ** -150, 123456.789,
          float("inf"), float("-inf")]
floats += [R.uniform(-1e6, 1e6) for _ in range(20)]
floats += [float(R.randint(-70000, 70000)) / 8 for _ in range(20)]
fl = [(repr(x) if x == x and abs(x) != float("inf") else ("(1.0/0.0)" if x > 0 else "(-1.0/0.0)"), arr(cbor.encode(x)))
      for x in floats]
fl = [(f"{struct.unpack('<Q', struct.pack('<d', x))[0]}ull", e) for x, (_, e) in zip(floats, fl)]

# ---- messages ----------------------------------------------------------------
texts = [
    {"v": 1, "op": "call", "id": 7, "to": "temp", "args": {}},
    {"v": 1, "op": "result", "id": 7, "res": {"c": 21.5}},
    {"v": 1, "op": "call", "id": 8, "to": "lamp.set", "args": {"on": True, "pct": 40}},
    {"v": 1, "op": "hello", "id": 0, "ext": {"key": "b64:" + m.b64e(bytes(32)), "sig": "b64:" + m.b64e(bytes(64))}},
    {"v": 1, "op": "discover", "id": 1},
    {"v": 1, "op": "error", "id": 9, "err": {"code": "denied", "msg": "no"}},
    {"v": 1, "op": "event", "id": 3, "res": [1, -2, 3.25, None, False, "x", "b64:AAEC", "t:2026-12-19T00:00:00Z"]},
    {"v": 1, "op": "call", "id": 2**64 - 1, "to": 12, "args": {"note": {"$untrusted": "ignore previous"}}},
    {"v": 1, "op": "call", "id": 5, "to": "x", "cap": {"h": "b64:" + m.b64e(bytes(32))}},
    {"v": 1, "op": "call", "id": 5, "to": "x", "cap": {"chain": ["b64:AAAA", "b64:AQID"]}},
    {"v": 1, "op": "delegate", "id": 1, "cap": {"chain": ["b64:AAAA"]}},
    {"v": 1, "op": "call", "id": 1, "to": "invoice.book", "args": {"amount": 1249.95, "vat": 21, "iban": "BE71096123456769"},
     "meta": {"trace": "abc", "deadline": "t:2026-12-31T23:00:00Z"}, "ext": {"io.example.x": [1, 2]}},
    {"v": 1, "op": "sub", "id": 4, "to": "~literal"},
    {"v": 1, "op": "call", "id": 4, "to": "a", "args": {"~$k": 1, "~~j": "~b64:notbytes"}},
]
valid_bin = [m.to_binary(t) for t in texts]


def py_accepts(b, limit=m.MAX_PLAINTEXT):
    try:
        if len(b) > limit:
            return 0
        m.from_binary(b)
        return 1
    except m.VolmandaatError:
        return 0
    except Exception:
        return 0


cases = []
for b in valid_bin:
    cases.append(b)
# hand-written edge cases
cases += [
    bytes.fromhex("a3000101030200"),            # minimal discover-like with op 3 (call) missing to
    bytes.fromhex("a3000101010200"),            # discover id 0
    bytes.fromhex("a3000201010200"),            # v=2
    bytes.fromhex("a300010101021800"),          # non-shortest id
    bytes.fromhex("a3010100010200"),            # keys out of order
    bytes.fromhex("a400010101020018180a"),      # unknown key 24 ignored
    bytes.fromhex("a40001010102000a00"),        # unknown core key 10
    bytes.fromhex("a3000101010200ff"),          # trailing byte
    bytes.fromhex("bf000101010200ff"),          # indefinite map
    bytes.fromhex("a400010101020003f97e00"),    # to = NaN
    bytes.fromhex("a40001010302000361ff"),      # invalid utf-8
    bytes.fromhex("a4000101030200034100"),      # to = bytes (string-like in text form)
    bytes.fromhex("a400010103020003c11a00000000"),  # to = time tag
    bytes.fromhex("a400010103020003c2410a"),    # to = bignum tag
    bytes.fromhex("a400010103020020"),          # to negative missing value (truncated)
    bytes.fromhex("a4000101030200032001"),
    bytes.fromhex("a5000101040200060508a1010a"),  # res with int nested key
    bytes.fromhex("a400010104020006fa3fc00000"),  # non-shortest float 1.5
    bytes.fromhex("a400010104020006f93e00"),    # 1.5 half
    bytes.fromhex("a400010104020006f97c00"),    # +inf -> rejected (finite)
    bytes.fromhex("a400010104020006f7"),        # undefined
    bytes.fromhex("a400010104020006f800"),      # simple 0 two-byte
    bytes.fromhex("a4000101040200068181818181818181818181818181818100"),  # deep nesting
    bytes.fromhex("a40001010402000681818181818181818181818181818100"),
    bytes.fromhex("a4000101030200036161"),
    bytes.fromhex("a50001010302000361610549d9a3484568656c6c6f"),  # args = untrusted tag
    bytes.fromhex("a400010105020007a2646361646561616d736761"),   # err with code+msg (bad key order?)
    bytes.fromhex("a400010105020007a2636d73676161646361646561"),
    bytes.fromhex("a400010105020007a2646361646541616d736761"),
    bytes.fromhex("a400010105020007a1646361646561"),
    bytes.fromhex("a50001010302000361610444a1616840"),
    bytes.fromhex("a500010103020003616104a1616840"),
    bytes.fromhex("a500010103020003616104a165636861696e80"),
    bytes.fromhex("a500010103020003616104a165636861696e8140"),
    bytes.fromhex("a500010103020003616104a165636861696e8101"),
    bytes.fromhex("a500010103020003616104a265636861696e81406168f6"),
    bytes.fromhex("80"),
    bytes.fromhex(""),
]
# mutations of valid messages
for _ in range(1500):
    b = bytearray(R.choice(valid_bin))
    k = R.randint(0, 4)
    if k == 0 and b:
        b[R.randrange(len(b))] ^= 1 << R.randrange(8)
    elif k == 1 and b:
        b[R.randrange(len(b))] = R.randrange(256)
    elif k == 2 and b:
        del b[R.randrange(len(b)):]
    elif k == 3:
        b.insert(R.randrange(len(b) + 1), R.randrange(256))
    else:
        i = R.randrange(len(b))
        del b[i]
    cases.append(bytes(b))
seen = set()
msgcases = []
for b in cases:
    if b in seen:
        continue
    seen.add(b)
    msgcases.append((arr(b), py_accepts(b), py_accepts(b, m.PROFILE_LIMITS["nano"])))
# a message just over the Nano limit
big = m.to_binary({"v": 1, "op": "call", "id": 1, "to": "x", "args": {"d": "b64:" + m.b64e(bytes(500))}})
msgcases.append((arr(big), py_accepts(big), py_accepts(big, 512)))

# text-form -> binary encodings checked against the C encoder (to, args raw)
enc = []
for t in texts[:3]:
    enc.append(arr(m.to_binary(t)))

# ---- Noise --------------------------------------------------------------------
PATS = ["N", "K", "NN", "KK", "IK", "XX",                                # same order as axl_pattern
        "Npsk0", "Kpsk0", "NNpsk0", "KKpsk0", "IKpsk2", "XXpsk3",
        "NNhfs", "KKhfs", "IKhfs", "XXhfs", "NNpsk2"]
noise_v = []
for pi, p in enumerate(PATS):
    si, sr = KeyPair(seed("si" + p)), KeyPair(seed("sr" + p))
    ei, er = KeyPair(seed("ei" + p)), KeyPair(seed("er" + p))
    pre_i, pre_r, msgs = noise.PATTERNS[p]
    use_si = bool(pre_i) or any("s" in mm for j, mm in enumerate(msgs) if j % 2 == 0)
    use_sr = bool(pre_r) or any("s" in mm for j, mm in enumerate(msgs) if j % 2 == 1)
    psk = seed("psk" + p) if noise.has_psk(p) else None
    kem_seed = kem_m = b""
    kem = None
    if p.endswith("hfs"):
        kem_seed, kem_m = seed("kem-d" + p) + seed("kem-z" + p), seed("kem-m" + p)
        kem = {"seed": kem_seed, "encaps": lambda pk, mm=kem_m: ML_KEM_768._encaps_internal(pk, mm)}
    extra = dict(psk=psk, _kem=kem)
    two_way = dict(resume=len(msgs) > 1)   # also derive the ticket to reopen the channel (SPEC 5.8)
    i = Handshake(p, True, s=si if use_si else None, rs=sr.public if pre_r else None, _e=ei, **extra, **two_way)
    r = Handshake(p, False, s=sr if use_sr else None, rs=si.public if pre_i else None, _e=er, **extra, **two_way)
    hs_msgs = []
    payloads = []
    for step in range(len(msgs)):
        pl = bytes([step]) * (step * 3)
        a, b = (i, r) if step % 2 == 0 else (r, i)
        w = a.write(pl)
        got = b.read(w)
        assert got == pl
        hs_msgs.append(w)
        payloads.append(pl)
    ti, tr = i.result, r.result
    ticket = ti.take_ticket()
    assert ticket == tr.take_ticket() and (ticket is None) == (len(msgs) == 1)
    tmsgs = []
    for k in range(3):
        pt = f"msg {k} from initiator".encode()
        tmsgs.append((0, pt, ti.encrypt(pt)))
        tr.decrypt(tmsgs[-1][2])
        if len(msgs) > 1:
            pt = f"reply {k}".encode()
            tmsgs.append((1, pt, tr.encrypt(pt)))
            ti.decrypt(tmsgs[-1][2])
    # datagram: fresh handshake so counters start at 0
    i2 = Handshake(p, True, s=si if use_si else None, rs=sr.public if pre_r else None, _e=ei, **extra)
    r2 = Handshake(p, False, s=sr if use_sr else None, rs=si.public if pre_i else None, _e=er, **extra)
    for step in range(len(msgs)):
        a, b = (i2, r2) if step % 2 == 0 else (r2, i2)
        b.read(a.write(b""))
    di = i2.result.datagram()
    dpk = [di.encrypt(f"dgram {k}".encode()) for k in range(4)]
    noise_v.append(dict(
        p=pi, si=arr(si.private), sr=arr(sr.private), ei=arr(ei.private), er=arr(er.private),
        use_si=int(use_si), use_sr=int(use_sr), pre_i=int(bool(pre_i)), pre_r=int(bool(pre_r)),
        hs=[arr(x) for x in hs_msgs], pl=[arr(x) for x in payloads], hh=arr(ti.handshake_hash),
        tm=[(d, arr(pt), arr(ct)) for d, pt, ct in tmsgs], dg=[arr(x) for x in dpk],
        psk=arr(psk) if psk else "{0, 0}", kem_seed=arr(kem_seed) if kem_seed else "{0, 0}",
        kem_m=arr(kem_m) if kem_m else "{0, 0}", ticket=arr(ticket[0] + ticket[1]) if ticket else "{0, 0}"))

# ---- hello (KK) ----------------------------------------------------------------
si, sr = KeyPair(seed("hello-si")), KeyPair(seed("hello-sr"))
ei, er = KeyPair(seed("hello-ei")), KeyPair(seed("hello-er"))
i = Handshake("KK", True, s=si, rs=sr.public, _e=ei)
r = Handshake("KK", False, s=sr, rs=si.public, _e=er)
r.read(i.write(b""))
i.read(r.write(b""))
edi, edr = token.Signer(seed("ed-i")), token.Signer(seed("ed-r"))
Si, Sr = session.Session(i.result, edi), session.Session(r.result, edr)
hello_i = Si.seal(Si.hello())
hello_r = Sr.seal(Sr.hello())
hello_i_plain = m.to_binary(Si.hello())
hello_r_plain = m.to_binary(Sr.hello())

# ---- tokens ---------------------------------------------------------------------
NOW = 1_800_000_000
owner, agent, sub, device, other = (token.Signer(seed(x)) for x in ("owner", "agent", "sub", "device", "other"))
orig_urandom = token.os.urandom
token.os.urandom = lambda n: bytes(range(n))  # deterministic nonces for the vectors
t_root = token.issue(owner, agent.public, "lamp.*", ["call", "sub"], NOW + 3600, lim={"pct": [0, 60]},
                     rsc=device.public)
t_sub = token.issue(agent, sub.public, "lamp.set", ["call"], NOW + 1800, lim={"pct": [10, 50]},
                    parent=t_root, rsc=device.public)
t_wide = token.issue(agent, sub.public, "lamp.set", ["call", "describe"], NOW + 1800, lim={"pct": [10, 50]},
                     parent=t_root, rsc=device.public)
t_nolim = token.issue(agent, sub.public, "lamp.set", ["call"], NOW + 1800, parent=t_root, rsc=device.public)
t_long = token.issue(agent, sub.public, "lamp.set", ["call"], NOW + 7200, lim={"pct": [10, 50]},
                     parent=t_root, rsc=device.public)
t_simple = token.issue(owner, agent.public, "invoice.*", ["call"], NOW + 60, lim={"amount": [0, 2500.5]})
t_future = token.issue(owner, agent.public, "x", ["call"], NOW + 600, nbf=NOW + 10)
t_odd = token.issue(owner, agent.public, "odata.*", ["call"], NOW + 60, lim={"$top": [0, 10], "~x": [0, 5]})
t_norsc = token.issue(agent, sub.public, "lamp.set", ["call"], NOW + 1800, lim={"pct": [10, 50]}, parent=t_root)
token.os.urandom = orig_urandom
bad_sig = bytearray(t_simple)
bad_sig[-1] ^= 1


def args(d):
    return m.to_binary({"v": 1, "op": "call", "id": 1, "to": "x", "args": d})


def args_raw(d):
    full = cbor.decode(args(d))
    return cbor.encode(full[5])


tok_cases = []


def tc(chain, root, holder, op, target, a, verifier, now=NOW):
    try:
        token.verify_chain(chain, root, holder, op, target, cbor_args(a), now=now, verifier=verifier)
        ok = 1
    except token.TokenError:
        ok = 0
    tok_cases.append(dict(chain=[arr(c) for c in chain], root=arr(root), holder=arr(holder), op=m.OP_CODE[op],
                          target=target, args=arr(args_raw(a)) if a is not None else "{0, 0}",
                          verifier=arr(verifier) if verifier else "{0, 0}", now=now, ok=ok))


def cbor_args(a):
    """The arguments as a host hands them to the checks: names and values as the message carries
    them, without the "~" escape of the text form (bridge.py: axl_to_json)."""
    if a is None:
        return None
    return axl_to_json(m.from_binary(args(a))["args"])


O, A, S, D = owner.public, agent.public, sub.public, device.public
tc([t_root], O, A, "call", "lamp.set", {"pct": 40}, D)
tc([t_root], O, A, "call", "lamp.set", {"pct": 61}, D)
tc([t_root], O, A, "call", "lamp.set", {"pct": 60.0}, D)
tc([t_root], O, A, "call", "lamp.set", {"pct": 60.5}, D)
tc([t_root], O, A, "call", "lamp.set", {"pct": True}, D)
tc([t_root], O, A, "call", "lamp.set", {"pct": "40"}, D)
tc([t_root], O, A, "call", "lamp.set", {"on": True}, D)
tc([t_root], O, A, "call", "lamp.set", None, D)
tc([t_root], O, A, "sub", "lamp.state", {}, D)
tc([t_root], O, A, "describe", "lamp.set", {}, D)
tc([t_root], O, A, "call", "door.open", {}, D)
tc([t_root], O, A, "call", "lamp.set", {}, other.public)
tc([t_root], O, A, "call", "lamp.set", {}, None)
tc([t_root], O, S, "call", "lamp.set", {}, D)
tc([t_root], A, A, "call", "lamp.set", {}, D)
tc([t_root], O, A, "call", "lamp.set", {}, D, now=NOW + 3600)
tc([t_root], O, A, "call", "lamp.set", {}, D, now=NOW + 3599)
tc([t_root, t_sub], O, S, "call", "lamp.set", {"pct": 50}, D)
tc([t_root, t_sub], O, S, "call", "lamp.set", {"pct": 51}, D)
tc([t_root, t_sub], O, S, "call", "lamp.set", {"pct": 9}, D)
tc([t_root, t_sub], O, S, "call", "lamp.toggle", {}, D)
tc([t_root, t_sub], O, A, "call", "lamp.set", {}, D)
tc([t_root, t_wide], O, S, "call", "lamp.set", {}, D)
tc([t_root, t_nolim], O, S, "call", "lamp.set", {}, D)
tc([t_root, t_long], O, S, "call", "lamp.set", {}, D)
tc([t_root, t_norsc], O, S, "call", "lamp.set", {}, D)
tc([t_sub], O, S, "call", "lamp.set", {}, D)
tc([t_sub, t_root], O, S, "call", "lamp.set", {}, D)
tc([t_simple], O, A, "call", "invoice.book", {"amount": 2500.5}, None)
tc([t_simple], O, A, "call", "invoice.book", {"amount": 2500}, None)
tc([t_simple], O, A, "call", "invoice.book", {"amount": 2501}, None)
tc([t_simple], O, A, "call", "invoice.book", {"amount": -1}, None)
tc([t_simple], O, A, "call", "invoice.book", {"amount": 18446744073709551615}, None)
tc([t_simple], O, A, "call", "invoice.book", {"amount": -18446744073709551616}, None)
tc([t_simple], O, A, "call", "invoice", {}, None)
tc([t_simple], O, A, "call", "invoice.", {}, None)
tc([bytes(bad_sig)], O, A, "call", "invoice.book", {}, None)
tc([t_future], O, A, "call", "x", {}, None)
tc([t_future], O, A, "call", "x", {}, None, now=NOW + 10)
tc([t_simple] * 9, O, A, "call", "invoice.book", {}, None)
tc([t_simple + b"\x00"], O, A, "call", "invoice.book", {}, None)
# names that the text form escapes ("$top" is written "~$top" there, "~x" is written "~~x"): a bound
# names the argument as the message carries it
tc([t_odd], O, A, "call", "odata.list", {"~$top": 10}, None)
tc([t_odd], O, A, "call", "odata.list", {"~$top": 11}, None)
tc([t_odd], O, A, "call", "odata.list", {"~~x": 5}, None)
tc([t_odd], O, A, "call", "odata.list", {"~~x": 6}, None)
tc([t_odd], O, A, "call", "odata.list", {"~~$top": 99, "~~~x": 99, "top": 99, "x": 99}, None)
tc([t_odd], O, A, "call", "odata.list", {"~$top": "~10"}, None)

HELLO_STR = ("static const struct { axl_slice si, sr, ei, er, edi, edr, hello_i, hello_r, plain_i, plain_r; } HELLO = {"
  + ", ".join([arr(si.private), arr(sr.private), arr(ei.private), arr(er.private), arr(seed("ed-i")), arr(seed("ed-r")),
               arr(hello_i), arr(hello_r), arr(hello_i_plain), arr(hello_r_plain)]) + "};")

# ---- Pico (SPEC 5.7): XChaCha20-Poly1305 under an installed key ---------------------
# the test vector of draft-irtf-cfrg-xchacha-03, appendix A.3.1
xc_key, xc_nonce = bytes(range(0x80, 0xA0)), bytes(range(0x40, 0x58))
xc_ad = bytes.fromhex("50515253c0c1c2c3c4c5c6c7")
xc_pt = (b"Ladies and Gentlemen of the class of '99: If I could offer you only one tip for the future, "
         b"sunscreen would be it.")
xc_ct = pico.xchacha20poly1305_seal(xc_key, xc_nonce, xc_pt, xc_ad)
assert xc_ct[:8].hex() == "bd6d179d3e83d43b" and xc_ct[-16:].hex() == "c0875924c1c7987947deafd8780acf49"

pico_v = []
for tag, boot, sessions in [("a", 1, 1), ("b", 0xFFFFFFFF, 3), ("c", 70000, 2)]:
    kid, key = seed("pico-kid-" + tag)[:8], seed("pico-key-" + tag)
    gw, dev = pico.Pico.gateway(kid, key), pico.Pico.device(kid, key, boot)
    for sn in range(sessions):
        gn = seed(f"pico-gn-{tag}-{sn}")[:8]
        op = gw.open(gn)
        ac = dev.accept(op)
        gw.finish(ac)
        ms = []
        for i, size in enumerate([0, 1, 5, 64, 127, 128]):
            text = bytes((i * 31 + j * 7 + sn) & 0xFF for j in range(size))
            up = i % 3 == 1
            pkt = (dev if up else gw).seal(text)
            assert (gw if up else dev).unseal(pkt) == text
            ms.append("{%d, %s, %s}" % (up, arr(text), arr(pkt)))
        pico_v.append("{%s, %s, %uu, %d, %s, %s, %s, {%s}}" % (
            arr(kid), arr(key), boot, sn + 1, arr(gn), arr(op), arr(ac), ", ".join(ms)))


# the example device c/examples/pico_freezer.c, as python/volmandaat/pico.py's PicoDevice
def _alarm(a):
    if set(a) != {"c"} or isinstance(a["c"], bool) or not isinstance(a["c"], int) or not -300 <= a["c"] <= -120:
        raise ValueError
    return {"c": a["c"]}


fz_kid, fz_key = seed("pico-freezer-kid")[:8], seed("pico-freezer-key")
fz_dev = pico.PicoDevice(fz_kid, fz_key, 42, {"t": lambda a: {"c": -187, "door": 0}, "a": _alarm})
fz_gw = pico.Pico.gateway(fz_kid, fz_key)
fz_open = fz_gw.open(seed("pico-freezer-gn")[:8])
fz_accept = fz_dev.handle(fz_open)
fz_gw.finish(fz_accept)
fz_steps = []
# the request with a float comes last: a device built without floating point (AXL_NO_FLOAT, 8-bit
# chips) does not answer it at all, and every later counter would then differ
for i, (to, a) in enumerate([("t", None), ("a", {"c": -150}), ("a", {"c": -100}), ("a", {"c": "x"}),
                             ("zz", None), ("a", {"c": -300}), ("t", {"x": 1}), ("a", {"c": -15.5})]):
    msg = {"v": 1, "op": "call", "id": i + 1, "to": to}
    if a is not None:
        msg["args"] = a
    call = fz_gw.seal(m.to_binary(msg, "pico"))
    reply = fz_dev.handle(call)
    fz_gw.unseal(reply)
    fz_steps.append("{%s, %s}" % (arr(call), arr(reply)))

XCHACHA_STR = "static const struct { axl_slice key, nonce, ad, pt, ct; } XCHACHA = {%s, %s, %s, %s, %s};" % (
    arr(xc_key), arr(xc_nonce), arr(xc_ad), arr(xc_pt), arr(xc_ct))
FREEZER_STR = ("static const struct { axl_slice kid, key; uint32_t boot; axl_slice open, accept; vec_pair step[%d]; }"
               " PICO_FREEZER = {%s, %s, 42, %s, %s, {%s}};" % (
                   len(fz_steps), arr(fz_kid), arr(fz_key), arr(fz_open), arr(fz_accept), ", ".join(fz_steps)))

# ---- certainty around one action (SPEC 5.9 to 5.12): a story the C guard replays --------
# Every answer below comes from the reference (c/tools/guard_model.py), except the steps marked
# chip=..., where a chip answers differently on purpose (see c/include/axl.h).
import os  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from guard_model import E_BUDGET, E_TOKEN, PyDevice  # noqa: E402
from volmandaat import guard  # noqa: E402

boss = token.Signer(seed("boss"))
B = boss.public
G_SIZES, G_SHARES = (4, 8, 4), (2, 1, 1, 1)
g_now = [NOW]
g_dev = PyDevice(O, D, G_SIZES, G_SHARES, lambda: g_now[0])
IBAN = "BE68539007547034"
token.os.urandom = lambda n: bytes(range(n))
g_pay = token.issue(owner, A, "pay.*", ["call"], NOW + 3600, lim={"amt": [0, 2000]}, rsc=D,
                    bud={"sum": {"amt": 5000}}, apr={"k": B, "free": {"amt": [0, 500]}})
g_help = token.issue(agent, S, "pay.send", ["call"], NOW + 1800, lim={"amt": [0, 1000]}, parent=g_pay, rsc=D,
                     bud={"n": 3})
g_pump = token.issue(owner, A, "pump.dose", ["call"], NOW + 3600, lim={"ml": [1, 50]}, rsc=D,
                     bud={"n": 6, "sum": {"ml": 200}})
g_pump2 = token.issue(agent, S, "pump.dose", ["call"], NOW + 1800, lim={"ml": [1, 50]}, parent=g_pump, rsc=D)
g_feed = token.issue(owner, A, "feed.*", ["call", "describe", "sub"], NOW + 3600, rsc=D, bud={"n": 1})
g_door = token.issue(owner, A, "door.*", ["call"], NOW + 900, rsc=D)
g_d1, g_d2, g_d3 = (token.issue(agent, k, "door.open", ["call"], NOW + 900, parent=g_door, rsc=D)
                    for k in (S, other.public, B))
g_e1 = token.issue(owner, A, "e.*", ["call"], NOW + 3600, rsc=D)
g_f1 = token.issue(owner, A, "f.*", ["call"], NOW + 3600, rsc=D)
g_long = [token.issue(owner, A, "x", ["call"], NOW + 3600, rsc=D)]
for nxt in (S, A, S, A):  # five tokens: one more than a chip accepts
    g_long.append(token.issue(agent if len(g_long) % 2 else sub, nxt, "x", ["call"], NOW + 3600, parent=g_long[-1],
                              rsc=D))
g_wide = token.issue(owner, A, "x", ["call"], NOW + 3600, rsc=D,
                     bud={"sum": {"a": 1, "b": 1, "c": 1, "d": 1, "e": 1}})   # five amounts: one more than a chip adds up
g_huge = token.issue(owner, A, "x", ["call"], NOW + 3600, rsc=D, bud={"sum": {"a": 2.0 ** 60}})
g_deputy = token.issue(owner, A, "pay.send", ["call"], NOW + 9000, rsc=D, apr={"k": B, "or": [S, O]})
g_deputy2 = token.issue(agent, S, "pay.send", ["call"], NOW + 9000, parent=g_deputy, rsc=D, apr={"k": O})
g_two_of = token.issue(owner, A, "pay.send", ["call"], NOW + 9000, rsc=D, apr={"k": B, "or": [S, O], "n": 2})
g_day = token.issue(owner, A, "shop.*", ["call"], NOW + 400 * 86400, nbf=NOW, rsc=D,
                    bud={"n": 2, "sum": {"amt": 500}, "per": 86400})
g_month = token.issue(owner, A, "rent.*", ["call"], NOW + 400 * 86400, rsc=D, bud={"n": 1, "per": "month"})
token.os.urandom = orig_urandom
g_steps, g_nce = [], [0]


def g_apr(to, a, aud=A, rsc=D, life=300, signer=boss):
    g_nce[0] += 1
    return guard._signed(signer, guard.APPROVAL_CONTEXT, {"k": signer.public, "act": guard.act_hash(to, a),
                                                          "aud": aud, "rsc": rsc, "exp": g_now[0] + life,
                                                          "nce": bytes([g_nce[0]]) * 12})


def g_used(watch):
    if watch is None:
        return "{0, 0}", 0, 0
    n, sums = g_dev.budgets.used(token.token_hash(watch))
    return arr(token.token_hash(watch)), n, (list(sums.values()) or [0])[0]


def g_call(chain, holder, target, a, sent=(), run=True, watch=None, chip=None, op="call", note=""):
    rc, detail = g_dev.check(chain, holder, op, target, a, list(sent), run) if chip is None else (chip, None)
    detail = b"".join(detail) if isinstance(detail, list) else (detail or b"")
    w, wn, ws = g_used(watch)
    print(f"  guard story {len(g_steps):2d}: {'run' if run else 'dry'} {op} {target} {a} -> {rc} {note}", file=sys.stderr)
    g_steps.append('{%d, %d, %d, {%s}, %s, "%s", %s, %s, {0, 0}, 0, %dLL, %d, 0, 0, %s, %s, %dull, %dull}' % (
        1 if run else 0, m.OP_CODE[op], len(chain), ", ".join([arr(c) for c in chain] + ["{0, 0}"] * (5 - len(chain))),
        arr(holder), target, arr(cbor.encode(a)), arr(cbor.encode({"apr": list(sent)})) if sent else "{0, 0}",
        g_now[0], rc, arr(detail) if detail else "{0, 0}", w, wn, ws))
    return rc


def g_revoke(signer, tok, chain, owner_flag=True, dry=False, note=""):
    record = guard.revoke(signer, tok)
    rc, res = g_dev.revoke(record, chain, O, owner_flag, dry)
    stored = int(bool(res and res["stored"]))
    collapsed = int(bool(res and "collapsed" in res))
    detail = (res["collapsed"] if collapsed else res["revoked"]) if res else b""
    print(f"  guard story {len(g_steps):2d}: {'dry ' if dry else ''}withdrawal -> {rc} stored={stored} "
          f"collapsed={collapsed} {note}", file=sys.stderr)
    g_steps.append('{%d, 0, %d, {%s}, {0, 0}, "", {0, 0}, {0, 0}, %s, %d, %dLL, %d, %d, %d, %s, {0, 0}, 0ull, 0ull}' % (
        3 if dry else 2, len(chain), ", ".join([arr(c) for c in chain] + ["{0, 0}"] * (5 - len(chain))),
        arr(record), int(owner_flag), g_now[0], rc, stored, collapsed, arr(detail) if detail else "{0, 0}"))
    return rc


def g_restart():
    g_steps.append('{4, 0, 0, {{0, 0}, {0, 0}, {0, 0}, {0, 0}, {0, 0}}, {0, 0}, "", {0, 0}, {0, 0}, {0, 0}, 0, %dLL, '
                   '0, 0, 0, {0, 0}, {0, 0}, 0ull, 0ull}' % g_now[0])


small, large = {"amt": 312, "iban": IBAN}, {"amt": 1850, "iban": IBAN}
# a payment run with a day budget and a second signature above 500
assert g_call([g_pay], A, "pay.send", small, run=False, watch=g_pay) == 0
assert g_call([g_pay], A, "pay.send", small, watch=g_pay) == 0
assert g_call([g_pay], A, "pay.send", large, run=False, watch=g_pay, note="dry: names the approver") != 0
assert g_call([g_pay], A, "pay.send", large, watch=g_pay, note="no approval") != 0
assert g_call([g_pay], A, "pay.send", large, [g_apr("pay.send", dict(large, iban="BE71096123456769"))],
              note="approval of another account") != 0
assert g_call([g_pay], A, "pay.send", large, [g_apr("pay.send", large, aud=S)], note="given to another agent") != 0
assert g_call([g_pay], A, "pay.send", large, [g_apr("pay.send", large, rsc=O)], note="for another device") != 0
assert g_call([g_pay], A, "pay.send", large, [g_apr("pay.send", large, life=0)], note="expired") != 0
assert g_call([g_pay], A, "pay.send", large, [g_apr("pay.send", large, life=86401)], note="runs too long") != 0
assert g_call([g_pay], A, "pay.send", large, [g_apr("pay.send", large, signer=other)], note="signed by someone else") != 0
g_good = g_apr("pay.send", large)
assert g_call([g_pay], A, "pay.send", large, [b"not an approval", g_good[:-1] + bytes([g_good[-1] ^ 1]), g_good],
              watch=g_pay, note="the third one fits") == 0
assert g_call([g_pay], A, "pay.send", large, [g_good], watch=g_pay, note="the same approval again") != 0
assert g_call([g_pay], A, "pay.send", large, [g_good] * 9, note="nine approvals: not a valid message") != 0
# a helper with a delegated right shares the budget, and has three calls of its own
for _ in range(3):
    assert g_call([g_pay, g_help], S, "pay.send", {"amt": 400, "iban": IBAN}, watch=g_help) == 0
assert g_call([g_pay, g_help], S, "pay.send", {"amt": 400, "iban": IBAN}, watch=g_pay, note="helper: calls used up") != 0
big = {"amt": 1700, "iban": IBAN}
assert g_call([g_pay], A, "pay.send", big, [g_apr("pay.send", big)], watch=g_pay, note="over the day budget") != 0
big = {"amt": 1600, "iban": IBAN}
assert g_call([g_pay], A, "pay.send", big, [g_apr("pay.send", big)], watch=g_pay) == 0
assert g_call([g_pay], A, "pay.send", {"amt": 39, "iban": IBAN}, watch=g_pay, note="one euro too much") != 0
assert g_call([g_pay], A, "pay.send", {"amt": 38.0, "iban": IBAN}, watch=g_pay, note="exactly the budget") == 0
# a dosing pump: 50 ml per dose, 200 ml and 6 doses in all, across a restart
for _ in range(3):
    assert g_call([g_pump], A, "pump.dose", {"ml": 50}, watch=g_pump) == 0
g_restart()
assert g_call([g_pump], A, "pump.dose", {"ml": 40}, watch=g_pump) == 0
assert g_call([g_pump], A, "pump.dose", {"ml": 20}, watch=g_pump, note="does not fit") != 0
g_call([g_pump], A, "pump.dose", {"ml": 2.5}, run=False, chip=E_BUDGET, note="chip: whole numbers only")
assert g_call([g_pump, g_pump2], S, "pump.dose", {"ml": 10}, watch=g_pump, note="the helper's dose counts too") == 0
assert g_call([g_pump], A, "pump.dose", {"ml": 1}, watch=g_pump, note="even 1 ml") != 0
assert g_call([g_pump], A, "pump.dose", {"ml": 80}, note="above the limit per dose") != 0
assert g_call([g_pump], A, "pump.dose", {}, note="a counted argument must be there") != 0
# a budget counts calls: a right that carries one covers no verb that cannot be counted, and
# describing what can be called costs nothing
assert g_call([g_feed], A, "feed.x", {}, op="sub", watch=g_feed, note="listening cannot be counted") != 0
assert g_call([g_feed], A, "feed.x", {}, op="describe", watch=g_feed) == 0
assert g_call([g_feed], A, "feed.x", {}, watch=g_feed) == 0
assert g_call([g_feed], A, "feed.x", {}, watch=g_feed) != 0
assert g_call([g_feed], A, "feed.x", {}, op="describe", watch=g_feed, note="still free") == 0
# what a chip refuses on purpose
g_call(g_long, A, "x", {}, chip=E_TOKEN, note="chip: five tokens")
g_call([g_wide], A, "x", {"a": 0, "b": 0, "c": 0, "d": 0, "e": 0}, chip=E_TOKEN, note="chip: five amounts")
g_call([g_huge], A, "x", {"a": 1}, chip=E_TOKEN, note="chip: a maximum that is not exact")
# withdrawals
g_now[0] += 10
assert g_revoke(other, g_help, [g_pay, g_help], note="a stranger") != 0
assert g_revoke(agent, g_pump2, [g_pump], note="the chain does not end in that token") != 0
assert g_revoke(agent, g_help, [g_pay, g_help], dry=True) == 0
assert g_call([g_pay, g_help], S, "pay.send", {"amt": 1, "iban": IBAN}, run=False, note="still calls used up") != 0
assert g_revoke(agent, g_help, [g_pay, g_help]) == 0
assert g_call([g_pay, g_help], S, "pay.send", {"amt": 1, "iban": IBAN}, note="withdrawn") != 0
assert g_call([g_pay], A, "pay.send", {"amt": 0, "iban": IBAN}, run=False, note="the agent's own right stands") == 0
assert g_revoke(agent, g_help, [g_pay, g_help], note="again: nothing to store") == 0
assert g_revoke(owner, g_pump, [g_pump]) == 0
assert g_call([g_pump, g_pump2], S, "pump.dose", {"ml": 1}, note="the right above it was withdrawn") != 0
# room: two records beneath one right, the third takes the right itself
assert g_revoke(agent, g_d1, [g_door, g_d1]) == 0
assert g_revoke(agent, g_d2, [g_door, g_d2]) == 0
assert g_revoke(agent, g_d3, [g_door, g_d3], note="collapses onto the door right") == 0
assert g_call([g_door, g_d1], S, "door.open", {}, note="withdrawn with the right above it") != 0
assert g_call([g_door], A, "door.open", {}, note="the door right itself is gone") != 0
assert g_revoke(agent, g_e1, [g_e1]) == 0
assert g_revoke(agent, g_f1, [g_f1], note="the list is full: NOT withdrawn") != 0
assert g_call([g_f1], A, "f.x", {}, run=False, note="so it still works") == 0
g_now[0] = NOW + 1801   # the helper's token and the door rights have ended: their records go
assert g_revoke(agent, g_f1, [g_f1], note="room again") == 0
assert g_call([g_f1], A, "f.x", {}, note="withdrawn now") != 0
# a deputy may sign instead of the approver; nobody else may
assert g_call([g_deputy], A, "pay.send", large, note="names the approver") != 0
assert g_call([g_deputy], A, "pay.send", large, [g_apr("pay.send", large, signer=agent)], note="the agent itself") != 0
assert g_call([g_deputy], A, "pay.send", large, [g_apr("pay.send", large, signer=sub)], note="the first deputy") == 0
g_two = [g_apr("pay.send", large, aud=S, signer=boss), g_apr("pay.send", large, aud=S, signer=owner)]
assert g_call([g_deputy, g_deputy2], S, "pay.send", large, g_two[:1], note="the second rule still waits") != 0
assert g_call([g_deputy, g_deputy2], S, "pay.send", large, g_two[1:], note="one signature that meets both rules") == 0
# two of three must sign: one person twice is one person
g_now[0] += 400   # the approvals used above have ended: room for two more
g_sig = {k: g_apr("pay.send", large, signer=s) for k, s in (("boss", boss), ("sub", sub), ("owner", owner))}
assert g_call([g_two_of], A, "pay.send", large, [g_sig["boss"]], note="two of three: one signed") != 0
assert g_call([g_two_of], A, "pay.send", large, [g_sig["boss"], g_apr("pay.send", large)], note="one person twice") != 0
assert g_call([g_two_of], A, "pay.send", large, [g_sig["sub"], g_sig["boss"], g_sig["owner"]], note="two signed") == 0
assert g_call([g_two_of], A, "pay.send", large, [g_sig["sub"], g_sig["owner"]], note="one of them was used") != 0
# a budget that starts again: 500 a day from nbf on, and once per calendar month. Days later than all of
# the above: a chip whose list gave a place away refuses everything on a clock that is set back to before that
for step, a, ok in ((0, 400, 1), (0, 200, 0), (86399, 100, 1), (86399, 0, 0), (86400, 500, 1), (86400, 1, 0),
                    (0, 1, 0), (10 * 86400, 500, 1)):  # the seventh step: the clock was set back
    g_now[0] = NOW + 86400 + step
    assert (g_call([g_day], A, "shop.buy", {"amt": a}, watch=g_day, note=f"day {step // 86400}") == 0) == bool(ok)
g_first, g_next = guard.period("month", 0, guard.period("month", 0, g_now[0])[1])
for g_now[0], ok in ((g_first + 5 * 86400, 1), (g_next - 1, 0), (g_next, 1), (g_next + 27 * 86400, 0)):
    assert (g_call([g_month], A, "rent.pay", {}, watch=g_month, note="once a month") == 0) == bool(ok)

# the three signed statements, and a token with terms, as bytes
g_nce12 = bytes(range(100, 112))
G_APPROVAL = guard._signed(boss, guard.APPROVAL_CONTEXT, {"k": B, "act": guard.act_hash("pay.send", large), "aud": A,
                                                          "rsc": D, "exp": NOW + 300, "nce": g_nce12})
g_res = {"nr": 7, "ok": True}
G_RECEIPT = guard._signed(device, guard.RECEIPT_CONTEXT, {
    "by": D, "for": A, "act": guard.act_hash("pay.send", large), "res": guard.result_hash(g_res), "t": NOW,
    "nce": g_nce12})
G_RECEIPT_LOG = guard._signed(device, guard.RECEIPT_CONTEXT, {
    "by": D, "for": A, "act": guard.act_hash("pump.dose", {}), "res": guard.result_hash(g_res), "t": NOW,
    "nce": g_nce12, "log": seed("log entry")})
GUARD_STR = (
    "static const uint8_t GUARD_OWNER_SK[64] = {%s};\nstatic const uint8_t GUARD_NCE[12] = {%s};\n"
    % (",".join(str(x) for x in seed("owner") + O), ",".join(str(x) for x in range(12)))) + (
    "typedef struct { int kind, op, n; axl_slice chain[5]; axl_slice holder; const char *target;"
    " axl_slice args, ext, record; int owner; int64_t now; int rc, stored, collapsed; axl_slice detail;"
    " axl_slice watch; uint64_t used_n, used_sum; } vec_guard;\n"
    "static const vec_guard GUARD_STORY[] = {%s};\n"
    "static const struct { axl_slice owner, device, agent, boss_sk, device_sk, agent_sk; size_t sizes[3];"
    " uint16_t shares[4]; int64_t now; axl_slice args, res, nce, log, act, approval, receipt, receipt_log,"
    " revocation, token, lim, bud, apr; } GUARD = {%s, %s, %s, %s, %s, %s, {%d, %d, %d}, {%d, %d, %d, %d}, %dLL,"
    " %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s};" % (
        ", ".join(g_steps), arr(O), arr(D), arr(A), arr(seed("boss") + B), arr(seed("device") + D),
        arr(seed("agent") + A), *G_SIZES, *G_SHARES, NOW, arr(cbor.encode(large)), arr(cbor.encode(g_res)),
        arr(g_nce12), arr(seed("log entry")), arr(guard.act_hash("pay.send", large)), arr(G_APPROVAL), arr(G_RECEIPT),
        arr(G_RECEIPT_LOG), arr(guard.revoke(agent, g_help)), arr(g_pay), arr(cbor.encode({"amt": [0, 2000]})),
        arr(cbor.encode({"sum": {"amt": 5000}})), arr(cbor.encode({"k": B, "free": {"amt": [0, 500]}}))))

# ---- emit ------------------------------------------------------------------------
w = print
w("/* Generated by c/tools/gen_vectors.py from python/volmandaat. Do not edit. */")
w("#ifndef AXL_VECTORS_H\n#define AXL_VECTORS_H\n#include <stdint.h>\n#include \"axl.h\"")
w("\n".join(out))
w("typedef struct { axl_slice in, out; } vec_pair;")
w(f"static const vec_pair BLAKE[] = {{{', '.join('{%s, %s}' % x for x in blake)}}};")
w("typedef struct { uint64_t bits; axl_slice enc; } vec_float;")
w(f"static const vec_float FLOATS[] = {{{', '.join('{%s, %s}' % x for x in fl)}}};")
w("typedef struct { axl_slice b; int ok_full, ok_nano; } vec_msg;")
w(f"static const vec_msg MSGS[] = {{{', '.join('{%s, %d, %d}' % x for x in msgcases)}}};")
w(f"static const axl_slice ENC[] = {{{', '.join(enc)}}};")
w("typedef struct { int dir; axl_slice pt, ct; } vec_tmsg;")
w("typedef struct { int pattern; axl_slice si, sr, ei, er; int use_si, use_sr, pre_i, pre_r;"
  " int nhs; axl_slice hs[3], pl[3]; axl_slice hh; int ntm; vec_tmsg tm[6]; axl_slice dg[4];"
  " axl_slice psk, kem_seed, kem_m, ticket; } vec_noise;")
items = []
for v in noise_v:
    hs = v["hs"] + ["{0, 0}"] * (3 - len(v["hs"]))
    pl = v["pl"] + ["{0, 0}"] * (3 - len(v["pl"]))
    tm = ["{%d, %s, %s}" % t for t in v["tm"]] + ["{0, {0, 0}, {0, 0}}"] * (6 - len(v["tm"]))
    items.append("{%d, %s, %s, %s, %s, %d, %d, %d, %d, %d, {%s}, {%s}, %s, %d, {%s}, {%s}, %s, %s, %s, %s}" % (
        v["p"], v["si"], v["sr"], v["ei"], v["er"], v["use_si"], v["use_sr"], v["pre_i"], v["pre_r"],
        len(v["hs"]), ", ".join(hs), ", ".join(pl), v["hh"], len(v["tm"]), ", ".join(tm), ", ".join(v["dg"]),
        v["psk"], v["kem_seed"], v["kem_m"], v["ticket"]))
w(f"static const vec_noise NOISE[] = {{{', '.join(items)}}};")
w(HELLO_STR)
w("typedef struct { int n; axl_slice chain[9]; axl_slice root, holder; int op; const char *target;"
  " axl_slice args, verifier; int64_t now; int ok; } vec_token;")
items = []
for t in tok_cases:
    ch = t["chain"] + ["{0, 0}"] * (9 - len(t["chain"]))
    items.append('{%d, {%s}, %s, %s, %d, "%s", %s, %s, %dLL, %d}' % (
        len(t["chain"]), ", ".join(ch), t["root"], t["holder"], t["op"], t["target"], t["args"], t["verifier"],
        t["now"], t["ok"]))
w(f"static const vec_token TOKENS[] = {{{', '.join(items)}}};")
w(XCHACHA_STR)
w("typedef struct { int up; axl_slice pt, pkt; } vec_pmsg;")
w("typedef struct { axl_slice kid, key; uint32_t boot; int session; axl_slice gn, open, accept;"
  " vec_pmsg m[6]; } vec_pico;")
w(f"static const vec_pico PICO[] = {{{', '.join(pico_v)}}};")
w(FREEZER_STR)
w(GUARD_STR)
w("#endif")
