"""Pre-shared key patterns (SPEC §5.5.3) and the repeatable hybrid handshake used for the C vectors."""
import os

import pytest

from volmandaat import message as m
from volmandaat import noise
from volmandaat.bridge import main as bridge_main
from volmandaat.link import LinkError, connect, resolve_pattern, serve
from volmandaat.noise import PATTERNS, PSK_PATTERNS, Handshake, KeyPair, NoiseError, has_psk, mode_of, pattern_for
from volmandaat.token import Signer

PSK = bytes(range(32))


def pair(pattern, psk_i=PSK, psk_r=PSK, e=(None, None)):
    pre_i, pre_r, msgs = PATTERNS[pattern]
    si, sr = KeyPair(b"\x01" * 32), KeyPair(b"\x02" * 32)
    use_si = bool(pre_i) or any("s" in x for j, x in enumerate(msgs) if j % 2 == 0)
    use_sr = bool(pre_r) or any("s" in x for j, x in enumerate(msgs) if j % 2 == 1)
    i = Handshake(pattern, True, s=si if use_si else None, rs=sr.public if pre_r else None, psk=psk_i, _e=e[0])
    r = Handshake(pattern, False, s=sr if use_sr else None, rs=si.public if pre_i else None, psk=psk_r, _e=e[1])
    return i, r


def run(i, r, payload=b"hi"):
    sizes = []
    for step in range(len(i.msgs)):
        a, b = (i, r) if step % 2 == 0 else (r, i)
        msg = a.write(payload)
        sizes.append(len(msg))
        assert b.read(msg) == payload
    return i.result, r.result, sizes


@pytest.mark.parametrize("pattern", sorted(PSK_PATTERNS.values()))
def test_same_key_gives_a_channel(pattern):
    ti, tr, _ = run(*pair(pattern))
    assert ti.handshake_hash == tr.handshake_hash and ti.psk and tr.psk and ti.mode == "classic"
    assert tr.decrypt(ti.encrypt(b"reading 21.5")) == b"reading 21.5"


@pytest.mark.parametrize("pattern", sorted(PSK_PATTERNS.values()))
def test_another_key_gives_no_channel(pattern):
    i, r = pair(pattern, psk_r=bytes(32))
    with pytest.raises(NoiseError):
        ti, tr, _ = run(i, r)
        tr.decrypt(ti.encrypt(b"x"))  # not reached: the handshake itself fails


@pytest.mark.parametrize("base", sorted(PSK_PATTERNS))
def test_with_and_without_a_key_never_mix(base):
    """Another protocol name, so another transcript: no downgrade to the pattern without the key."""
    pre_i, pre_r, msgs = PATTERNS[base]
    si, sr = KeyPair(), KeyPair()
    use_si = bool(pre_i) or any("s" in x for j, x in enumerate(msgs) if j % 2 == 0)
    use_sr = bool(pre_r) or any("s" in x for j, x in enumerate(msgs) if j % 2 == 1)
    for with_key in (True, False):
        i = Handshake(PSK_PATTERNS[base] if with_key else base, True, s=si if use_si else None,
                      rs=sr.public if pre_r else None, psk=PSK if with_key else None)
        r = Handshake(base if with_key else PSK_PATTERNS[base], False, s=sr if use_sr else None,
                      rs=si.public if pre_i else None, psk=None if with_key else PSK)
        assert not gives_channel(i, r)


def gives_channel(i, r):
    """True only if the handshake ends and the two sides can talk. (A reader without a key takes
    the first, unauthenticated message of NN and XX as it comes, as Noise always does; the next
    message then fails.)"""
    try:
        for step in range(len(i.msgs)):
            a, b = (i, r) if step % 2 == 0 else (r, i)
            b.read(a.write(b""))
        return r.result.decrypt(i.result.encrypt(b"x")) == b"x"
    except NoiseError:
        return False


def test_sizes_stay_small():
    """Nothing is added on the wire, except the tag on a payload that used to travel in clear."""
    for base, pattern in PSK_PATTERNS.items():
        pre_i, pre_r, msgs = PATTERNS[base]
        si, sr = KeyPair(), KeyPair()
        use_si = bool(pre_i) or any("s" in x for j, x in enumerate(msgs) if j % 2 == 0)
        use_sr = bool(pre_r) or any("s" in x for j, x in enumerate(msgs) if j % 2 == 1)
        i = Handshake(base, True, s=si if use_si else None, rs=sr.public if pre_r else None)
        r = Handshake(base, False, s=sr if use_sr else None, rs=si.public if pre_i else None)
        _, _, plain = run(i, r, b"")
        _, _, keyed = run(*pair(pattern), b"")
        extra = sum(keyed) - sum(plain)
        assert extra == (16 if base in ("NN", "XX") else 0), (base, plain, keyed)
        assert max(keyed) <= 96
    # a one-way sensor reading (K) is exactly as long with a key as without
    ti, _, _ = run(*pair("Kpsk0"), b"")
    assert len(ti.datagram().encrypt(b"x" * 27)) == 51


def test_a_recorded_session_stays_secret_without_the_key():
    """What a quantum computer could do: it knows every X25519 private key (static and ephemeral)
    and has the recorded messages. Without the pre-shared key it still cannot read them."""
    for pattern in sorted(PSK_PATTERNS.values()):
        ei, er = KeyPair(b"\x07" * 32), KeyPair(b"\x08" * 32)
        i, r = pair(pattern, e=(ei, er))
        recorded = []
        for step in range(len(i.msgs)):
            a, b = (i, r) if step % 2 == 0 else (r, i)
            recorded.append(a.write(b"secret payload"))
            b.read(recorded[-1])
        first = i.result.encrypt(b"annual accounts")
        # the attacker replays the transcript with all the private keys, guessing the pre-shared key
        ai, ar = pair(pattern, psk_i=bytes(32), psk_r=bytes(32), e=(ei, er))
        with pytest.raises(NoiseError):
            for step, msg in enumerate(recorded):
                (ar if step % 2 == 0 else ai).read(msg)
                (ai if step % 2 == 0 else ar).write(b"secret payload")
            ar.result.decrypt(first)
        # with the right key the same replay opens everything: the key is what protects it
        bi, br = pair(pattern, e=(ei, er))
        for step, msg in enumerate(recorded):
            assert (br if step % 2 == 0 else bi).read(msg) == b"secret payload"
            (bi if step % 2 == 0 else br).write(b"secret payload")
        assert br.result.decrypt(first) == b"annual accounts"


def test_key_per_peer():
    """IKpsk2 and XXpsk3 mix the key in after the static keys, so a device can hold one per peer."""
    for pattern in ("IKpsk2", "XXpsk3"):
        si, sr = KeyPair(), KeyPair()
        book = {si.public: PSK}
        seen = []

        def lookup(rs):
            seen.append(rs)
            return book.get(rs)

        i = Handshake(pattern, True, s=si, rs=sr.public if pattern == "IKpsk2" else None, psk=PSK)
        r = Handshake(pattern, False, s=sr, psk=lookup)
        ti, tr, _ = run(i, r)
        assert seen == [si.public] and tr.decrypt(ti.encrypt(b"ok")) == b"ok"
        stranger = KeyPair()
        i = Handshake(pattern, True, s=stranger, rs=sr.public if pattern == "IKpsk2" else None, psk=PSK)
        r = Handshake(pattern, False, s=sr, psk=lookup)
        with pytest.raises(NoiseError, match="pre-shared key"):
            run(i, r)


def test_arguments_are_checked():
    with pytest.raises(NoiseError, match="needs a pre-shared key"):
        Handshake("NNpsk0", True)
    with pytest.raises(NoiseError, match="32 bytes"):
        Handshake("NNpsk0", True, psk=b"short")
    with pytest.raises(NoiseError, match="takes no pre-shared key"):
        Handshake("NN", True, psk=PSK)
    with pytest.raises(NoiseError, match="takes no pre-shared key"):
        Handshake("NNhfs", True, psk=PSK)
    assert has_psk("XXpsk3") and not has_psk("XX") and mode_of("XXpsk3") == "classic"
    assert noise.base_of("IKpsk2") == "IK" and pattern_for("KK", psk=True) == "KKpsk0"
    with pytest.raises(NoiseError, match="classic mode only"):
        pattern_for("XX", "hybrid", psk=True)
    assert resolve_pattern("XX", None, PSK) == "XXpsk3" and resolve_pattern("XXpsk3", "classic", PSK) == "XXpsk3"
    with pytest.raises(LinkError, match="needs psk"):
        resolve_pattern("XXpsk3")
    with pytest.raises(LinkError, match="classic mode only"):
        resolve_pattern("XX", "pq", PSK)


def test_link_with_a_pre_shared_key():
    owner, dev = Signer(), Signer()

    def handler(conn, msg):
        return {"v": 1, "op": "result", "id": msg["id"], "res": {"psk": conn.psk, "mode": conn.mode}}

    with serve("127.0.0.1", 0, dev, KeyPair(), handler, psk=PSK) as srv:
        assert srv.pattern == "XXpsk3"
        host, port = srv.address
        conn = connect(host, port, owner, KeyPair(), psk=PSK, expect_peer=dev.public)
        assert conn.psk and conn.request({"v": 1, "op": "call", "id": 1, "to": "x"})["res"] == {"psk": True, "mode": "classic"}
        conn.close()
        for kw in ({}, {"psk": bytes(32)}, {"security": "hybrid"}):  # no key, another key, another mode
            if kw.get("security") == "hybrid" and not noise.hybrid_available():
                continue
            with pytest.raises((LinkError, NoiseError, OSError)):
                connect(host, port, owner, KeyPair(), timeout=2, **kw)


def test_command_line_key_file(tmp_path, capsys):
    key, psk = str(tmp_path / "k.json"), str(tmp_path / "shared.key")
    bridge_main(["keygen", key])
    bridge_main(["keygen-psk", psk])
    assert len(m.b64d(open(psk).read().strip())) == 32
    if os.name != "nt":  # Windows has no owner-only file mode
        assert (os.stat(psk).st_mode & 0o077) == 0
    with pytest.raises(FileExistsError):
        bridge_main(["keygen-psk", psk])  # never overwrites a key
    bad = tmp_path / "bad.key"
    bad.write_text("AAAA")
    with pytest.raises(SystemExit, match="32 bytes"):
        bridge_main(["serve-mcp", "--key", key, "--psk", str(bad), "--peer", "lamp=127.0.0.1:9@" + "A" * 43])
    with pytest.raises(SystemExit, match="classic mode only"):
        bridge_main(["serve-mcp", "--key", key, "--psk", psk, "--security", "hybrid",
                     "--peer", "lamp=127.0.0.1:9@" + "A" * 43])


@pytest.mark.skipif(not noise.hybrid_available(), reason="needs ML-KEM")
def test_repeatable_hybrid_handshake_for_the_c_vectors():
    """The C vectors fix the ML-KEM key seed (OpenSSL) and the encapsulation randomness (kyber-py)."""
    kyber = pytest.importorskip("kyber_py.ml_kem")
    seed, mm = bytes(range(64)), bytes(range(32))
    kem = {"seed": seed, "encaps": lambda pk: kyber.ML_KEM_768._encaps_internal(pk, mm)}
    out = []
    for _ in range(2):
        i = Handshake("XXhfs", True, s=KeyPair(b"\x01" * 32), _e=KeyPair(b"\x03" * 32), _kem=kem)
        r = Handshake("XXhfs", False, s=KeyPair(b"\x02" * 32), _e=KeyPair(b"\x04" * 32), _kem=kem)
        msgs = [i.write(b"")]
        r.read(msgs[0])
        msgs.append(r.write(b""))
        i.read(msgs[1])
        msgs.append(i.write(b""))
        r.read(msgs[2])
        out.append((msgs, i.result.handshake_hash))
        assert [len(x) for x in msgs] == [1216, 1200, 64]
    assert out[0] == out[1]
    # two independent ML-KEM implementations agree on the key pair made from the seed
    ek, _ = kyber.ML_KEM_768._keygen_internal(seed[:32], seed[32:])
    assert out[0][0][0][32:] == ek
