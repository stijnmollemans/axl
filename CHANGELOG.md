# Changelog

All notable changes are listed here. Format: [Keep a Changelog](https://keepachangelog.com/), versions follow [SemVer](https://semver.org/).

## [0.1.1] — 2026-12-19

### Security
- Fixed 15 findings of the first security review, see [docs/security-review-2026-12-19.md](docs/security-review-2026-12-19.md).
- `hello` is now role-bound and tied to the Noise static key (no reflection, no MITM relay).
- Datagram mode for UDP and other lossy links: explicit 8-byte counter and replay window.
- Early data (0-RTT) limited to `hello` and `discover`.
- Capability tokens: schema validation, optional device binding `rsc`, random nonce `nce`.

### Changed
- Text form is strictly lossless: `~` escape for keys starting with `$` or `~`, whole-second times, finite floats only.
- Profile limits: Nano 512 B, Core and Full 65519 B.

## [0.1.0] — 2026-12-18

### Added
- Specification v0.1, primer for LLMs, Python reference implementation (CBOR, message codec,
  Noise NN/KK/IK/XX/N/K, capability tokens, sessions), lamp demo.
