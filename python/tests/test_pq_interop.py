"""Post-quantum patterns against an independent implementation: the Rust crate clatter.

Build the peer once (needs Rust):  cargo build --release --manifest-path interop/clatter/Cargo.toml
Without the binary these tests are skipped. CI builds it (.github/workflows/python.yml).
"""
import os
import subprocess

import pytest

from volmandaat import noise

HERE = os.path.dirname(os.path.abspath(__file__))
PEER = os.environ.get("AXL_PQ_INTEROP") or os.path.join(
    HERE, "..", "..", "interop", "clatter", "target", "release", "axl-pq-interop")

REQUIRED = bool(os.environ.get("AXL_REQUIRE_PQ"))  # set in CI: missing parts fail instead of skipping
if not noise.pq_available():
    if REQUIRED:
        raise RuntimeError("AXL_REQUIRE_PQ is set but cryptography has no ML-KEM")
    pytest.skip("cryptography without ML-KEM", allow_module_level=True)
if not os.path.exists(PEER):
    if REQUIRED:
        raise RuntimeError(f"AXL_REQUIRE_PQ is set but the Rust peer is not built: {PEER}")
    pytest.skip("Rust interop peer not built", allow_module_level=True)

from volmandaat.noise import Handshake, KemKeyPair  # noqa: E402


class Rust:
    def __init__(self, pattern, role):
        self.p = subprocess.Popen([PEER, pattern, role], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True)

    def read(self, tag):
        line = self.p.stdout.readline().strip()
        t, _, v = line.partition(" ")
        assert t == tag, f"expected {tag}, got {line[:60]!r}"
        return b"" if v == "-" else bytes.fromhex(v)

    def write(self, tag, data):
        self.p.stdin.write(f"{tag} {data.hex() if data else '-'}\n")
        self.p.stdin.flush()

    def close(self):
        self.p.stdin.close()
        assert self.p.wait(timeout=10) == 0


@pytest.mark.parametrize("pattern", ["pqNN", "pqXX", "pqIK", "pqKK"])
@pytest.mark.parametrize("we_initiate", [True, False])
def test_python_and_rust_agree(pattern, we_initiate):
    base = noise.base_of(pattern)
    rust = Rust(pattern, "responder" if we_initiate else "initiator")
    try:
        ours = None if base == "NN" else KemKeyPair()
        theirs = rust.read("S")
        rust.write("RS", ours.public if ours else b"")
        known = base == "KK" or (base == "IK" and we_initiate)
        hs = Handshake(pattern, we_initiate, s=ours, rs=theirs if known else None)
        n = 0
        while not hs.complete:
            if (hs.step % 2 == 0) == we_initiate:
                rust.write("M", hs.write(b"python-%d" % n))
                assert rust.read("P") == b"python-%d" % n
            else:
                assert hs.read(rust.read("M")) == b"rust-%d" % n
            n += 1
        t = hs.result
        assert rust.read("H") == t.handshake_hash
        if base != "NN":
            assert t.remote_static == theirs
        assert t.decrypt(rust.read("T")) == b"from-rust"
        rust.write("T", t.encrypt(b"from-python"))
        assert rust.read("P") == b"from-python"
        rust.close()
    finally:
        if rust.p.poll() is None:
            rust.p.kill()
