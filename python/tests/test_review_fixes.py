"""Regression tests for the findings of the 2026-12-19 security review."""
import pytest
from volmandaat import message as m
from volmandaat.cbor import CBORError, decode, encode, Tag
from volmandaat.message import VolmandaatError, from_binary, parse_text, to_binary
from volmandaat.noise import Handshake, KeyPair, NoiseError
from volmandaat.session import Session, accept_early
from volmandaat.token import Signer, TokenError, issue, verify_chain

NOW = 1_800_000_000


def channel(pattern="XX"):
    si, sr = KeyPair(), KeyPair()
    rs_i = sr.public if pattern in ("IK", "KK") else None
    i = Handshake(pattern, True, s=si if pattern != "NN" else None, rs=rs_i)
    r = Handshake(pattern, False, s=sr if pattern != "NN" else None,
                  rs=si.public if pattern == "KK" else None)
    turn = 0
    while not (i.complete and r.complete):
        a, b = (i, r) if turn % 2 == 0 else (r, i)
        b.read(a.write())
        turn += 1
    return i.result, r.result


# 1. hello reflection
def test_hello_cannot_be_reflected():
    ti, tr = channel()
    a = Session(ti, Signer())
    with pytest.raises(VolmandaatError):
        a.accept_hello(a.hello())


def test_hello_mutual_ok_and_bound_to_noise_static():
    ti, tr = channel("IK")
    a, b = Session(ti, Signer()), Session(tr, Signer())
    assert b.accept_hello(a.hello()) == a.signer.public
    assert a.accept_hello(b.hello()) == b.signer.public


# 2. UDP loss and reordering
def test_datagram_survives_loss_and_reorder_but_rejects_replay():
    ti, tr = channel()
    di, dr = ti.datagram(), tr.datagram()
    p = [di.encrypt(b"m%d" % k) for k in range(5)]
    assert dr.decrypt(p[2]) == b"m2"          # m0, m1 lost/late
    assert dr.decrypt(p[0]) == b"m0"          # late packet still accepted
    assert dr.decrypt(p[4]) == b"m4"
    for old in (p[2], p[0]):
        with pytest.raises(NoiseError, match="replay"):
            dr.decrypt(old)


def test_datagram_window_rejects_too_old():
    ti, tr = channel()
    di, dr = ti.datagram(window=64), tr.datagram(window=64)
    first = di.encrypt(b"x")
    for _ in range(100):
        last = di.encrypt(b"y")
    dr.decrypt(last)
    with pytest.raises(NoiseError):
        dr.decrypt(first)


def test_forged_datagram_does_not_move_window():
    ti, tr = channel()
    di, dr = ti.datagram(), tr.datagram()
    good = di.encrypt(b"ok")
    forged = (2**40).to_bytes(8, "big") + bytes(30)
    with pytest.raises(NoiseError):
        dr.decrypt(forged)
    assert dr.decrypt(good) == b"ok"


# 3. 0-RTT replay
def test_early_data_only_safe_ops():
    assert accept_early(to_binary({"v": 1, "op": "discover", "id": 1}))["op"] == "discover"
    with pytest.raises(VolmandaatError, match="early data"):
        accept_early(to_binary({"v": 1, "op": "call", "id": 1, "to": "lamp.set"}))


# 4 + 10. token crash paths all become TokenError
@pytest.mark.parametrize("args", [{"pct": "90"}, {"pct": True}, {"pct": None}])
def test_limit_type_confusion(args):
    owner, agent = Signer(), Signer()
    t = issue(owner, agent.public, "lamp.*", ["call"], NOW + 60, lim={"pct": [0, 60]})
    with pytest.raises(TokenError):
        verify_chain([t], owner.public, agent.public, "call", "lamp.set", args, now=NOW)


@pytest.mark.parametrize("chain", [[b"garbage"], [encode({"iss": 1})], [encode([1, 2])], []])
def test_malformed_tokens(chain):
    with pytest.raises(TokenError):
        verify_chain(chain, b"\x00" * 32, b"\x00" * 32, "call", "x", now=NOW)


def test_integer_target_rejected_cleanly():
    owner, agent = Signer(), Signer()
    t = issue(owner, agent.public, "lamp.*", ["call"], NOW + 60)
    with pytest.raises(TokenError):
        verify_chain([t], owner.public, agent.public, "call", 5, now=NOW)


# 11. confused deputy: rsc binds a token to one device
def test_rsc_binds_token_to_device():
    owner, agent, lamp1, lamp2 = Signer(), Signer(), Signer(), Signer()
    t = issue(owner, agent.public, "lamp.*", ["call"], NOW + 60, rsc=lamp1.public)
    verify_chain([t], owner.public, agent.public, "call", "lamp.set", now=NOW, verifier=lamp1.public)
    with pytest.raises(TokenError, match="another device"):
        verify_chain([t], owner.public, agent.public, "call", "lamp.set", now=NOW, verifier=lamp2.public)


def test_tokens_are_unique():
    owner, agent = Signer(), Signer()
    assert issue(owner, agent.public, "x", ["call"], NOW) != issue(owner, agent.public, "x", ["call"], NOW)


# 5. CBOR key collisions
def test_cbor_rejects_bool_and_float_keys():
    with pytest.raises(CBORError):
        decode(bytes.fromhex("a2016161f56162"))
    with pytest.raises(CBORError):
        encode({True: 1})


# 6. strict types
@pytest.mark.parametrize("bad", [
    {"v": True, "op": "discover", "id": 1},
    {"v": 1.0, "op": "discover", "id": 1},
    {"v": 1, "op": "discover", "id": True},
])
def test_strict_types(bad):
    with pytest.raises(VolmandaatError):
        to_binary(bad)


@pytest.mark.parametrize("wire", [{0: 1, 1: -1, 2: 1}, {0: 1, 1: True, 2: 1}, {0: True, 1: 1, 2: 1}])
def test_bad_op_codes_on_wire(wire):
    with pytest.raises(VolmandaatError):
        from_binary(encode(wire))


# 7. lossless text form
@pytest.mark.parametrize("res", [
    {"~$untrusted": "literal key"},
    {"~~": "tilde key", "~~x": 1, "~$ref": 2},
    {"t": "t:2026-01-01T00:00:00Z", "s": "~t:literal"},
])
def test_text_roundtrip(res):
    msg = {"v": 1, "op": "result", "id": 1, "res": res}
    assert from_binary(to_binary(msg)) == msg


def test_reserved_dollar_keys_rejected_in_text():
    with pytest.raises(VolmandaatError, match="reserved"):
        to_binary({"v": 1, "op": "result", "id": 1, "res": {"$untrusted": "x", "other": 1}})


def test_literal_untrusted_key_roundtrips_via_escape():
    wire = encode({0: 1, 1: 4, 2: 1, 6: {"$untrusted": "x"}})
    msg = from_binary(wire)
    assert msg["res"] == {"~$untrusted": "x"}
    assert to_binary(msg) == wire


@pytest.mark.parametrize("wire", [
    {0: 1, 1: 4, 2: 1, 6: {1: "a"}},                 # integer nested key
    {0: 1, 1: 4, 2: 1, 6: Tag(1, 1.5)},              # fractional time
    {0: 1, 1: 4, 2: 1, 6: Tag(1, 2**63)},           # absurd time
    {0: 1, 1: 4, 2: 1, 6: float("nan")},
    {0: 1, 1: 4, 2: 1, 6: float("inf")},
])
def test_non_representable_values_rejected(wire):
    with pytest.raises(VolmandaatError):
        from_binary(encode(wire))


def test_text_rejects_nan_and_duplicates():
    with pytest.raises(VolmandaatError):
        parse_text('{"v":1,"op":"result","id":1,"res":NaN}')
    with pytest.raises(VolmandaatError, match="duplicate"):
        parse_text('{"v":1,"op":"discover","id":1,"id":2}')


# 8. strict base64
@pytest.mark.parametrize("s", ["AA!!EC", "AB", "A", "AA+/", "AAA="])
def test_strict_base64(s):
    with pytest.raises(VolmandaatError):
        m.b64d(s)


# 9. Noise error state and limits
def test_handshake_unusable_after_failure():
    sr = KeyPair()
    r = Handshake("IK", False, s=sr)
    with pytest.raises(NoiseError):
        r.read(b"\x00" * 10)
    i = Handshake("IK", True, s=KeyPair(), rs=sr.public)
    with pytest.raises(NoiseError, match="failed earlier"):
        r.read(i.write())


def test_low_order_point_is_noise_error():
    r = Handshake("NN", False)
    i = Handshake("NN", True)
    r.read(i.write())
    i2 = Handshake("NN", True)
    i2.write()
    with pytest.raises(NoiseError):
        i2.read(b"\x00" * 32 + b"\x00" * 16)


def test_missing_keys_rejected_at_construction():
    with pytest.raises(NoiseError):
        Handshake("KK", True, s=KeyPair())
    with pytest.raises(NoiseError):
        Handshake("XX", True)


def test_size_limit_and_one_way():
    ti, tr = channel()
    with pytest.raises(NoiseError):
        ti.encrypt(b"x" * 70000)
    sr = KeyPair()
    i = Handshake("N", True, rs=sr.public)
    r = Handshake("N", False, s=sr)
    r.read(i.write())
    with pytest.raises(NoiseError, match="one-way"):
        r.result.encrypt(b"reply")


# 12. malformed hello
@pytest.mark.parametrize("hello", [
    {"v": 1, "op": "hello", "id": 0},
    {"v": 1, "op": "hello", "id": 0, "ext": {"key": "nope", "sig": "nope"}},
    {"v": 1, "op": "hello", "id": 0, "ext": {"key": "b64:AAAA", "sig": "b64:AAAA"}},
])
def test_malformed_hello(hello):
    ti, tr = channel()
    with pytest.raises(VolmandaatError):
        Session(tr, Signer()).accept_hello(hello)
