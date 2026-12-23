"""Post-quantum hybrid forward secrecy (SPEC §5.6): Noise *hfs patterns with ML-KEM-768."""
import pytest

from volmandaat import noise  # noqa: E402

if not noise.hybrid_available():
    pytest.skip("cryptography without ML-KEM", allow_module_level=True)
from volmandaat.link import connect, serve  # noqa: E402
from volmandaat.noise import KEM_CTLEN, KEM_PUBLEN, Handshake, KeyPair, NoiseError  # noqa: E402
from volmandaat.session import Session  # noqa: E402
from volmandaat.token import Signer  # noqa: E402


def run(pattern, si=None, sr=None, payloads=(b"", b"", b"")):
    base = pattern.removesuffix("hfs")
    i = Handshake(pattern, True, s=si, rs=sr.public if base in ("IK", "KK") else None)
    r = Handshake(pattern, False, s=sr, rs=si.public if base == "KK" else None)
    sizes, k = [], 0
    while not (i.complete and r.complete):
        a, b = (i, r) if k % 2 == 0 else (r, i)
        msg = a.write(payloads[k])
        sizes.append(len(msg))
        assert b.read(msg) == payloads[k]
        k += 1
    return i.result, r.result, sizes


@pytest.mark.parametrize("pattern", ["NNhfs", "XXhfs", "IKhfs", "KKhfs"])
def test_hybrid_handshake_and_transport(pattern):
    si, sr = KeyPair(), KeyPair()
    ti, tr, sizes = run(pattern, si if pattern != "NNhfs" else None, sr if pattern != "NNhfs" else None,
                        (b"early", b"second", b"third"))
    assert ti.handshake_hash == tr.handshake_hash
    assert tr.decrypt(ti.encrypt(b"hello pq")) == b"hello pq"
    assert ti.decrypt(tr.encrypt(b"back")) == b"back"
    # the ML-KEM key and ciphertext travel in the first two messages
    assert sizes[0] >= 32 + KEM_PUBLEN and sizes[1] >= 32 + KEM_CTLEN


def test_hybrid_differs_from_classic_and_both_secrets_count():
    si, sr = KeyPair(), KeyPair()
    t1, _, _ = run("XXhfs", si, sr)
    t2, _, _ = run("XX", si, sr)
    assert t1.handshake_hash != t2.handshake_hash
    # A classic responder cannot read a hybrid first message (no silent downgrade or upgrade).
    i = Handshake("XXhfs", True, s=si)
    r = Handshake("XX", False, s=sr)
    r.read(i.write())   # the classic side takes the 1184-byte KEM key for a payload ...
    m2 = r.write()
    with pytest.raises(NoiseError):
        i.read(m2)      # ... so the transcripts differ and the hybrid side refuses the answer


def test_tampered_kem_ciphertext_fails():
    si, sr = KeyPair(), KeyPair()
    i = Handshake("XXhfs", True, s=si)
    r = Handshake("XXhfs", False, s=sr)
    r.read(i.write())
    m2 = bytearray(r.write())
    m2[32 + 100] ^= 1  # inside the encrypted ML-KEM ciphertext
    with pytest.raises(NoiseError):
        i.read(bytes(m2))


def test_truncated_kem_key_fails():
    i = Handshake("NNhfs", True)
    r = Handshake("NNhfs", False)
    m1 = i.write()
    with pytest.raises(NoiseError):
        r.read(m1[:32 + 1000])


def test_hybrid_over_tcp_with_hello():
    srv_id, cli_id = Signer(), Signer()

    def handler(conn, msg):
        return {"v": 1, "op": "result", "id": msg["id"], "res": {"pq": True}}
    with serve("127.0.0.1", 0, srv_id, KeyPair(), handler, pattern="XXhfs") as srv:
        conn = connect(srv.address[0], srv.address[1], cli_id, KeyPair(), pattern="XXhfs",
                       expect_peer=srv_id.public)
        r = conn.request({"v": 1, "op": "call", "id": conn.next_id(), "to": "x"})
        assert r["res"] == {"pq": True}
        conn.close()
