import pytest

pytest.importorskip("noise", reason="pip install noiseprotocol==0.3.1 for the interop tests with that library")
from noise.connection import NoiseConnection, Keypair  # noqa: E402
from volmandaat.noise import Handshake, KeyPair, NoiseError, PATTERNS

def run(pattern, si=None, sr=None):
    rs_i = sr.public if sr and pattern in ("KK", "IK", "N", "K") else None
    rs_r = si.public if si and pattern in ("KK", "K") else None
    i = Handshake(pattern, True, s=si, rs=rs_i)
    r = Handshake(pattern, False, s=sr, rs=rs_r)
    turn = 0
    while not (i.complete and r.complete):
        a, b = (i, r) if turn % 2 == 0 else (r, i)
        assert b.read(a.write(b"p%d" % turn)) == b"p%d" % turn
        turn += 1
    return i.result, r.result

@pytest.mark.parametrize("pattern", ["NN", "KK", "IK", "XX", "N", "K"])
def test_patterns_roundtrip(pattern):
    si, sr = KeyPair(), KeyPair()
    ti, tr = run(pattern, si if "s" in str(PATTERNS[pattern]) else None, sr)
    assert ti.handshake_hash == tr.handshake_hash
    assert tr.decrypt(ti.encrypt(b"hello")) == b"hello"
    if not ti.one_way:
        assert ti.decrypt(tr.encrypt(b"back")) == b"back"

def test_tamper_detected():
    ti, tr = run("XX", KeyPair(), KeyPair())
    ct = bytearray(ti.encrypt(b"lamp on"))
    ct[0] ^= 1
    with pytest.raises(NoiseError):
        tr.decrypt(bytes(ct))

def test_wrong_server_key_fails():
    real, fake = KeyPair(), KeyPair()
    i = Handshake("IK", True, s=KeyPair(), rs=fake.public)
    r = Handshake("IK", False, s=real)
    with pytest.raises(NoiseError):
        r.read(i.write(b""))

@pytest.mark.parametrize("pattern", ["NN", "XX", "IK", "KK"])
def test_interop_with_noiseprotocol_library(pattern):
    """Our initiator against the independent `noiseprotocol` responder."""
    name = f"Noise_{pattern}_25519_ChaChaPoly_BLAKE2s".encode()
    si, sr = KeyPair(), KeyPair()
    ours = Handshake(pattern, True, s=si if pattern != "NN" else None,
                     rs=sr.public if pattern in ("IK", "KK") else None)
    lib = NoiseConnection.from_name(name)
    lib.set_as_responder()
    lib.set_prologue(b"AXL/1")
    if pattern != "NN":
        lib.set_keypair_from_private_bytes(Keypair.STATIC, sr.private)
    if pattern == "KK":
        lib.set_keypair_from_public_bytes(Keypair.REMOTE_STATIC, si.public)
    lib.start_handshake()
    turn = 0
    while not ours.complete:
        if turn % 2 == 0:
            assert lib.read_message(ours.write(b"i%d" % turn)) == b"i%d" % turn
        else:
            assert ours.read(lib.write_message(b"r%d" % turn)) == b"r%d" % turn
        turn += 1
    assert lib.handshake_finished
    t = ours.result
    assert lib.decrypt(t.encrypt(b"ping")) == b"ping"
    assert t.decrypt(lib.encrypt(b"pong")) == b"pong"
    assert t.handshake_hash == lib.get_handshake_hash()
