# Classic, hybrid or post-quantum: which one do I choose?

*Also in [Nederlands](beveiligingsmodi.md) and [français](modes-de-securite.md). Specification:
[SPEC §5.5 and §5.6](../SPEC.md#55-security-modes-classic-hybrid-post-quantum).*

AXL encrypts every connection. Since version 0.5 you choose **how**, out of three modes. AXL does
not choose for you, and two devices never negotiate the mode between them: you set it on both
ends. That is on purpose. If devices could agree on a mode over the wire, an attacker in the middle
could talk them into the weakest one.

## The question in one minute

Today's encryption (X25519) is safe against today's computers. A large quantum computer, if one is
built, could break it. Nobody knows when. What is known is that an attacker can **record your
traffic today and decrypt it later**. So the question is not "is there a quantum computer now?"
but "how long must what I send stay secret?".

- A lamp command is worthless tomorrow. Classic is fine.
- Invoices, payroll, contracts and medical or personal data must often stay confidential for years
  (in Belgium, accounting records and VAT invoices are kept for 10 years). Choose hybrid or
  post-quantum.

## The three modes

| | Classic | Hybrid | Post-quantum |
| --- | --- | --- | --- |
| In one sentence | Today's proven encryption. | Today's encryption **and** the new one together. | Only the new, quantum-resistant algorithms. |
| Key exchange | X25519 | X25519 + ML-KEM-768 | ML-KEM-1024 |
| Recorded traffic stays secret if | X25519 holds | X25519 **or** ML-KEM holds | ML-KEM holds |
| Safe against "record now, decrypt later" | No | Yes | Yes |
| Device keys in the handshake | X25519 | X25519 | ML-KEM-1024 |
| Signatures on identity and rights | Ed25519 | Ed25519, ML-DSA-87 optional | Ed25519 + ML-DSA-87, both required |
| Identity and rights resist a quantum computer | No | Only if you switch on ML-DSA-87 | Yes |
| Cost to open a channel | 468 bytes | 2,756 bytes | 24,264 bytes |
| Handshake computing time (both sides, laptop) | 0.5 ms | 0.8 ms | 1.2 ms |
| One right (capability token) | 195 bytes | 195 bytes | 7,466 bytes |
| Messages after the handshake | same size and speed | same | same |
| Runs on the smallest chips (Nano, 38 kB) | Yes | No | No |
| Works over LoRa, sound, single UDP packets | Yes | Only after a handshake over a stream link | Only after a handshake over a stream link |

Numbers are measured with the Python reference (`bench/results.json`, key `security`). You can
measure them on your own machine: `python -m axl.security`.

## How to weigh it

**Choose hybrid if** your data must stay secret for years and you have no rule that says otherwise.
This is the safe middle. ML-KEM was standardised in 2024 and is young; X25519 has twenty years of
attacks behind it but falls to a quantum computer. Hybrid needs **both** to fail before your
traffic can be read. It is what European guidance asks for (the German BSI and the French ANSSI
recommend combining the two, and the EU's agreed mechanisms say that ML-KEM "should not be used in
a standalone way"), and what web browsers and Signal already do. It costs about 2.3 kB and a
quarter of a millisecond, once per connection.

**Choose post-quantum if** one of these holds:

- Your customer or regulator asks for post-quantum algorithms without a classical part. The US
  rules for national security systems (CNSA 2.0) and the Australian government manual (ISM) ask for
  ML-KEM-1024 and ML-DSA-87 and do not want hybrids.
- You want the device keys, the identities and the rights to resist a quantum computer too, not
  only the recorded traffic. In this mode nothing can be forged with an elliptic-curve key alone.
- You do not want to depend on elliptic curves at all.

Know what you give up: the secrecy of the channel then rests on ML-KEM alone. If a flaw is found in
ML-KEM, there is no second lock. You also pay more: about 24 kB to open a channel and 7.5 kB per
right, because post-quantum keys and signatures are large.

**Stay classic if** the device is a Nano chip, or the link carries only small packets (LoRa, sound,
one UDP datagram). The larger handshakes do not fit there. If such a device handles data that must
stay secret for years, put a gateway in front of it and use hybrid or post-quantum from the gateway
onward.

A middle road exists too: **hybrid with ML-DSA-87 switched on** (`require_pq=True`). The key
exchange then needs both X25519 and ML-KEM to fail, and identities and rights need both Ed25519 and
ML-DSA to fail. Only the device keys in the handshake stay classical.

## What the authorities say (December 2026)

| Who | Position |
| --- | --- |
| EU, coordinated roadmap (June 2025) | Member States start the transition by end 2026; high-risk use cases protected by end 2030. Hybrid is the accepted way to get there. |
| Germany, BSI TR-02102-1 | Recommends hybrid (ML-KEM with a classical algorithm). |
| France, ANSSI | Hybrid strongly recommended. |
| EU agreed cryptographic mechanisms (ECCG) | ML-KEM and ML-DSA "should not be used in a standalone way". |
| United Kingdom, NCSC | Hybrid as an interim step towards post-quantum only. |
| United States, NSA CNSA 2.0 | Post-quantum only, ML-KEM-1024 and ML-DSA-87; hybrids not required. |
| Australia, ASD ISM | Expects post-quantum only; prefers ML-KEM-1024. |
| Belgium | The CCB asks organisations to prepare now (inventory, crypto-agility) and follows the EU milestones; the BIPT set a roadmap for telecom operators (most critical systems by 2030). Neither prescribes hybrid or post-quantum only. |

Positions change. Check the rules that apply to you before you decide; this table is a summary, not
legal advice.

## How to switch it on

Both ends get the same setting.

```python
from axl.link import connect, serve
from axl.noise import KeyPair, KemKeyPair
from axl.token import Signer, PQSigner

# hybrid: same keys as before, one extra word
serve("0.0.0.0", 7400, signer, KeyPair(), handler, security="hybrid")
conn = connect(host, 7400, signer, KeyPair(), security="hybrid", expect_peer=server_key)

# post-quantum: ML-KEM device key and ML-DSA identity next to the Ed25519 one
serve("0.0.0.0", 7400, signer, KemKeyPair(), handler, security="pq", pq_signer=PQSigner())
conn = connect(host, 7400, signer, KemKeyPair(), security="pq", pq_signer=PQSigner(),
               expect_peer_pq=server_pq_id)
```

With the bridge:

```sh
python -m axl.bridge keygen gateway.json            # also makes the post-quantum keys; prints pq_id
python -m axl.bridge expose-mcp --key gateway.json --owner-pub <key> --security hybrid -- <mcp server>
python -m axl.bridge expose-mcp --key gateway.json --owner-pub <key> --owner-pq <pq_id> --security pq -- <mcp server>
python -m axl.bridge issue --owner owner.json --holder <key> --holder-pq <pq_id> --target "ledger.*"
python -m axl.bridge serve-mcp --key agent.json --security pq --peer books=host:7400@<key>+<pq_id>
```

Ask for advice for your case (it is advice; nothing is changed):

```sh
python -m axl.security --keep-years 10 --rules eu      # -> hybrid
python -m axl.security --rules pure                    # -> post-quantum
python -m axl.security --nano                          # -> classic, with a gateway
python -m axl.security --lang nl                       # the comparison in Dutch (or fr)
```

You need `cryptography` 48 or newer (`pip install "axl-proto[pq]"`).

## What is tested

- The four post-quantum patterns (`pqNN`, `pqXX`, `pqIK`, `pqKK`) are checked byte for byte against
  an independent implementation, the Rust library `clatter`, in both roles, on every change.
- 72 tests cover the three modes: mixing modes never gives a channel, damaged or truncated
  handshake messages fail, a right forged with a stolen Ed25519 key alone is refused, a stripped
  post-quantum signature is refused.
- Scenario 13 in [scenarios.md](scenarios.md) files the same document in all three modes.
- An internal, AI-assisted audit of this code: [audits/2026-12-19-post-quantum-audit.md](audits/2026-12-19-post-quantum-audit.md).
  It is not an independent external audit.

## What is not there yet

- The C core speaks classic only, so hybrid and post-quantum need the Python reference for now.
- One-way messages (sensor reports) have no post-quantum form.
- Nobody outside the project has reviewed this design. The algorithms are NIST standards
  (FIPS 203 and 204) and the handshake follows published work (Noise HFS, PQNoise), but AXL's use
  of them is new. Use at your own risk; see the [disclaimer](../DISCLAIMER.md).

## Sources

[FIPS 203, ML-KEM](https://csrc.nist.gov/pubs/fips/203/final) ·
[FIPS 204, ML-DSA](https://csrc.nist.gov/pubs/fips/204/final) ·
[PQNoise (Angel, Dowling, Hülsing, Schwabe, Wiggers)](https://www.cryptojedi.org/papers/pqnoise-20220519.pdf) ·
[clatter](https://docs.rs/crate/clatter/2.2.0) ·
[EU: post-quantum cryptography policy and roadmap](https://digital-strategy.ec.europa.eu/en/policies/post-quantum-cryptography) ·
[CCB: Preparing for the quantum era](https://ccb.belgium.be/news/preparing-quantum-era-strategic-imperative-belgian-organisations) ·
[BIPT: communication of 13 January 2026](https://bipt.be/operators/publication/communication-of-13-january-2026-on-minimum-requirements-and-roadmap-for-the-post-quantum-transition-in-the-telecommunications-sector) ·
[Hybrid or post-quantum only, by authority (PostQuantum.com overview, October 2026)](https://postquantum.com/pqc-migration-timelines/hybrid-vs-pure-pqc-compliance/) ·
[earlier evaluation](post-quantum-2026-12-19.md)

---
AXL was originated by Stijn Mollemans. CC BY 4.0.
