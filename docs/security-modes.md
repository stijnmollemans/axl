# Classic, hybrid or post-quantum: which one do I choose?

*Also in [Nederlands](beveiligingsmodi.md) and [français](modes-de-securite.md). Specification:
[SPEC §5.5 and §5.6](../SPEC.md#55-security-modes-classic-hybrid-post-quantum).*

Volmandaat encrypts every connection. Since version 0.5 you choose **how**, out of three modes. Since
version 0.6 the classic mode can take a pre-shared key, the hybrid mode also runs in the C core for
chips, and a channel that was opened once is reopened in 128 bytes in every mode. Volmandaat does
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
| Cost to reopen it later (with a ticket, see below) | 128 bytes | 128 bytes | 128 bytes |
| Handshake computing time (both sides, laptop) | 0.5 ms | 0.8 ms | 1.2 ms |
| One right (capability token) | 195 bytes | 195 bytes | 7,466 bytes |
| Messages after the handshake | same size and speed | same | same |
| Runs on the smallest chips (Nano, 40 kB) | Yes | No | No |
| In the C core for chips | Yes | Yes, on chips with about 20 kB of free memory | Not yet |
| Extra pre-shared key for chips that cannot do more | Yes | Not needed | Not needed |
| Works over LoRa, sound, single UDP packets | Yes | Only after a handshake over a stream link | Only after a handshake over a stream link |

Numbers are measured with the Python reference (`bench/results.json`, key `security`). You can
measure them on your own machine: `python -m volmandaat.security`.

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
stay secret for years, give it a pre-shared key or put a gateway in front of it and use hybrid or
post-quantum from the gateway onward. The section below shows how.

A middle road exists too: **hybrid with ML-DSA-87 switched on** (`require_pq=True`). The key
exchange then needs both X25519 and ML-KEM to fail, and identities and rights need both Ed25519 and
ML-DSA to fail. Only the device keys in the handshake stay classical.

## Small, old or other devices: classic stays

Not every device can do more. A sensor chip with 8 kB of memory, a controller from 2010, a device
whose software you cannot change, a radio link that carries 50 bytes at a time: they keep working
in classic. That will not change. Classic is the default, the C core builds without the larger
handshakes (`make HYBRID=0`), and no other mode switches it off.

Three ways to give such a device more protection without asking more of it than it can give:

1. **A pre-shared key.** Both ends hold a secret key of 32 bytes, installed once at pairing, and
   mix it into the classic handshake. Someone who records the traffic and later breaks X25519 with
   a quantum computer still lacks that key. It costs no extra bytes (16 in two of the six forms),
   about 0.6 kB of program and no extra memory. The price is in the handling: the key must be
   random, installed safely and stored like a private key. In two of the forms it protects the
   content but not the names of who is talking (SPEC §5.5.3 lists what is covered).
2. **Hybrid on the chip itself**, if it has room. The C core now speaks hybrid too: about 9 kB more
   program and about 20 kB of free memory during the handshake (measured for a Cortex-M4). An
   ESP32 or a Raspberry Pi Pico has that; a chip with 8 kB of memory does not.
3. **A gateway with two doors.** The gateway speaks hybrid or post-quantum to agents and servers
   and has a separate classic door for the devices that cannot do more. You name the tools that
   the classic door may reach; nothing is reachable through it until you do. An attacker cannot
   push a hybrid client through the classic door: each side is set to its mode and the two
   handshakes do not fit each other.

## Paying the large handshake once: reopening a channel

The first contact in hybrid or post-quantum is large because the keys and signatures are large.
Their sizes are fixed by the standards, so that cannot shrink. What can: after one full handshake
both ends keep a **ticket**, and the next connection is reopened with it in 128 bytes, in every
mode.

| | Classic | Hybrid | Post-quantum |
| --- | --- | --- | --- |
| First contact | 468 bytes | 2,756 bytes | 24,264 bytes |
| Every later contact while the ticket lasts | 128 bytes | 128 bytes | 128 bytes |
| Saving on those | 73% | 95% | 99.5% |

What to know before you switch it on:

- A ticket works once; every reopened channel gives the next one. It lives in memory only and ends
  12 hours after the full handshake (you can set this, up to 7 days). Then the full handshake runs
  again.
- A reopened channel gets fresh keys, but no fresh ML-KEM exchange. Its protection against a
  quantum computer comes from the ticket, which descends from the first handshake. That is the
  trade: far fewer bytes, in return for relying on the memory of both ends for as long as the
  ticket lasts.
- If anything about a ticket is wrong (unknown, used, expired, other settings), the full handshake
  runs. Reopening makes a connection cheaper, never weaker.
- Rights are checked on every call, exactly as before.
- It is off until you switch it on, on both ends.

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
from volmandaat.link import connect, serve
from volmandaat.noise import KeyPair, KemKeyPair
from volmandaat.token import Signer, PQSigner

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
python -m volmandaat.bridge keygen gateway.json            # also makes the post-quantum keys; prints pq_id
python -m volmandaat.bridge expose-mcp --key gateway.json --owner-pub <key> --security hybrid -- <mcp server>
python -m volmandaat.bridge expose-mcp --key gateway.json --owner-pub <key> --owner-pq <pq_id> --security pq -- <mcp server>
python -m volmandaat.bridge issue --owner owner.json --holder <key> --holder-pq <pq_id> --target "ledger.*"
python -m volmandaat.bridge serve-mcp --key agent.json --security pq --peer books=host:7400@<key>+<pq_id>
```

Reopening a channel (both ends):

```python
from volmandaat.link import Tickets
serve("0.0.0.0", 7400, signer, KeyPair(), handler, security="hybrid", tickets=Tickets())
store, device = Tickets(), KeyPair()   # keep both for as long as the program runs
conn = connect(host, 7400, signer, device, security="hybrid", expect_peer=server_key, tickets=store)
conn.resumed                           # False the first time, True from then on
```

```sh
python -m volmandaat.bridge expose-mcp --key gateway.json --owner-pub <key> --security hybrid --resume -- <mcp server>
python -m volmandaat.bridge serve-mcp --key agent.json --security hybrid --resume --peer books=host:7400@<key>
```

A pre-shared key for a device that stays classic:

```sh
python -m volmandaat.bridge keygen-psk shared.key          # the same file on both ends, kept secret
python -m volmandaat.bridge expose-mcp --key device.json --owner-pub <key> --psk shared.key -- <mcp server>
python -m volmandaat.bridge serve-mcp --key agent.json --psk shared.key --peer meter=host:7400@<key>
```

A classic door next to post-quantum (or hybrid), for the devices that cannot do more:

```sh
python -m volmandaat.bridge expose-mcp --key gateway.json --owner-pub <key> --owner-pq <pq_id> --security pq \
    --classic-listen 0.0.0.0:7401 --classic-allow "meter.*" --classic-psk shared.key -- <mcp server>
```

In C: `axl_hs_set_psk` (or `axl_hs_set_psk_fn` to choose the key per caller), the patterns
`AXL_NOISE_*HFS` for hybrid, and `axl_hs_ticket` with `AXL_NOISE_NNPSK2` to reopen
([c/README.md](../c/README.md)).

Ask for advice for your case (it is advice; nothing is changed):

```sh
python -m volmandaat.security --keep-years 10 --rules eu      # -> hybrid
python -m volmandaat.security --rules pure                    # -> post-quantum
python -m volmandaat.security --nano                          # -> classic, with a gateway
python -m volmandaat.security --lang nl                       # the comparison in Dutch (or fr)
```

You need `cryptography` 48 or newer (`pip install "volmandaat[pq]"`).

## What is tested

- The four post-quantum patterns (`pqNN`, `pqXX`, `pqIK`, `pqKK`) are checked byte for byte against
  an independent implementation, the Rust library `clatter`, in both roles, on every change.
- 73 tests cover the three modes: mixing modes never gives a channel, damaged or truncated
  handshake messages fail, a right forged with a stolen Ed25519 key alone is refused, a stripped
  post-quantum signature is refused.
- Scenario 13 in [scenarios.md](scenarios.md) files the same document in all three modes.
- The pre-shared key forms and the reopening handshake agree with an independent library
  (`noiseprotocol`), from Python and from C. The hybrid handshake in C gives the same bytes as the
  Python reference, and its ML-KEM is compared with OpenSSL and with `kyber-py`.
- 68 tests cover the pre-shared key, reopening and the two doors: a ticket works once, a stranger
  who read a ticket's name from the wire can neither use nor destroy it, an expired or foreign
  ticket leads to the full handshake, the classic door reaches only what you allowed.
- The C core passes its 16,512 checks with and without hybrid, also on a Cortex-M4 and a Cortex-M0
  under emulation.
- Two internal, AI-assisted audits of this code:
  [audits/2026-12-19-post-quantum-audit.md](audits/2026-12-19-post-quantum-audit.md) (the modes) and
  [audits/2026-12-19-compaction-audit.md](audits/2026-12-19-compaction-audit.md) (hybrid in C,
  pre-shared key, reopening, classic door: 23 findings, none critical or high, all fixed or
  stated). They are not independent external audits.

## What is not there yet

- The post-quantum mode is not in the C core yet (classic and hybrid are). It needs the Python
  reference for now.
- Tickets live in memory: after a restart the first connection is a full handshake again.
- Hybrid in C is tested under emulation, not yet on a real ESP32 or Pico.
- One-way messages (sensor reports) have no post-quantum form.
- Nobody outside the project has reviewed this design. The algorithms are NIST standards
  (FIPS 203 and 204) and the handshake follows published work (Noise HFS, PQNoise), but Volmandaat's use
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
Volmandaat was originated by Stijn Mollemans. CC BY 4.0.
