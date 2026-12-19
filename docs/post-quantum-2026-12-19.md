# Should AXL use post-quantum encryption? Evaluation of 2026-12-19

> **Update, later the same day (v0.5.0).** At Stijn Mollemans' request the choice is now the
> user's: next to the hybrid handshake described here, AXL offers a post-quantum mode without a
> classical part (ML-KEM-1024, ML-DSA-87). See [security-modes.md](security-modes.md) for how to
> choose, and SPEC §5.5 and §5.6. The evaluation below is kept as it was written.

**Decision: yes, now, as an optional hybrid for Core and Full; not for Nano; signatures later.**
Implemented in the Python reference (`XXhfs`, `IKhfs`, `KKhfs`, `NNhfs`), specified in
[SPEC §5.5](../SPEC.md#55-post-quantum-hybrid-handshake-optional). Asked by Stijn Mollemans after the
[internal audit](audits/2026-12-19-internal-audit.md).

## The threat

| Property | Broken by a future quantum computer? | When does it hurt? |
| --- | --- | --- |
| Confidentiality (X25519 key exchange) | Yes (Shor's algorithm) | **Already now**: traffic recorded today can be decrypted later ("record now, decrypt later") |
| Authentication (Ed25519 `hello`, tokens; X25519 static keys) | Yes | Only once such a computer exists: a finished session cannot be forged afterwards |
| ChaCha20-Poly1305, BLAKE2s | No (256-bit keys keep ~128-bit security against Grover) | — |

AXL's focus is finance, legal and administration. In Belgium accounting records and VAT invoices are
kept for 10 years, and personal data falls under the GDPR. Data that crosses an AXL link today can
still be sensitive in 2036. That makes confidentiality the part to fix first.

## Options considered

| Option | Verdict |
| --- | --- |
| Do nothing until AXL/2 | Rejected: every year of traffic stays exposed to later decryption. |
| Pure post-quantum (ML-KEM only, PQNoise) | Rejected: ML-KEM is young; if a flaw is found, the channel loses all security. |
| **Hybrid X25519 + ML-KEM-768 (Noise HFS)** | **Chosen**: secure as long as either holds. Same choice as TLS (X25519MLKEM768 in browsers), Signal (PQXDH), WireGuard-style PQ VPNs, I2P (hybrid NTCP2). |
| X-Wing combined KEM | Good design, but still an Internet-Draft and not available in our dependency; Noise HFS fits the existing state machine with two tokens. |
| ML-DSA signatures for `hello` and tokens | Postponed to AXL/2: not exposed to "record now, decrypt later", and an ML-DSA-65 signature is 3,309 bytes (tokens would grow 20×). |

## Cost (measured, Python reference, laptop)

| Handshake | Bytes (all messages) | CPU, both sides together |
| --- | --- | --- |
| `XX` | 192 | 0.42 ms |
| `XXhfs` | 2,480 | 0.65 ms |
| `IK` | 144 | 0.47 ms |
| `IKhfs` | 2,448 | 0.73 ms |
| `KK` | 96 | 0.46 ms |
| `KKhfs` | 2,400 | 0.72 ms |

Once per connection, about 2.3 kB more and a quarter of a millisecond. Transport messages do not
change, so the token and time gains of AXL (plans, compact messages) are unaffected.

## Why not on Nano (microcontrollers)

- The first `hfs` message is 1.2–1.3 kB; the Nano message limit is 512 bytes.
- ML-KEM-768 needs several kB of extra RAM plus its own code on Cortex-M (see the pqm4 and RP2040
  measurements in the sources); the Nano target is 48 kB flash and 8 kB RAM in total, of which the
  C core already uses about 38 kB and 6 kB.
- Most Nano traffic (sensor values, commands) is short-lived. A device that handles long-term
  confidential data should sit behind a Core gateway that speaks `hfs` upstream.

## What changes for users

- `python -m axl.bridge expose-mcp --pattern XXhfs` (or `IKhfs`), `serve-mcp --pattern XXhfs`.
- `link.connect(..., pattern="XXhfs")` and `link.serve(..., pattern="XXhfs")`; both ends must agree,
  there is no negotiation (so no downgrade).
- Needs `cryptography >= 48` (`pip install axl-proto[pq]`); `noise.hybrid_available()` tells you.

## Still open

- C core support (vendor mlkem-native or similar for Core-class Linux devices).
- Official cross-implementation test vectors for Noise `hfs` do not exist yet; ours are self-tests.
- ML-DSA (or hybrid Ed25519 + ML-DSA) signatures in AXL/2.

Sources: [FIPS 203 ML-KEM](https://csrc.nist.gov/pubs/fips/203/final),
[Noise HFS extension (moderncrypto list)](https://moderncrypto.org/mail-archive/noise/2018/001877.html),
[NoisePQC++ (arXiv 2608.00954)](https://arxiv.org/pdf/2608.00954),
[X-Wing draft](https://datatracker.ietf.org/doc/draft-connolly-cfrg-xwing-kem/),
[ML-KEM in pyca/cryptography 48 (Trail of Bits)](https://blog.trailofbits.com/2026/06/30/shipping-post-quantum-cryptography-to-python/),
[ML-KEM on Cortex-M0+ (arXiv 2603.19340)](https://arxiv.org/abs/2603.19340).

---
AXL was originated by Stijn Mollemans. CC BY 4.0.
