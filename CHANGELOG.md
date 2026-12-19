# Changelog

All notable changes are listed here. Format: [Keep a Changelog](https://keepachangelog.com/), versions follow [SemVer](https://semver.org/).

## [Unreleased]

### Added
- C core (`c/`): portable C99, no malloc, Nano profile and up. Deterministic CBOR, message codec,
  Noise N/K/NN/KK/IK/XX with datagram mode, capability token verification and issuing, role-bound
  hello. Crypto from vendored Monocypher 4 and the BLAKE2 reference code.
- Byte-compatibility with `python/axl`: generated vectors, differential fuzzing via ctypes, live handshakes.
- Fortran 2008 binding (`c/fortran`), assembly hot paths for x86-64, AArch64, RISC-V 64 and Cortex-M3+.
- CI for Linux (x86-64, ARM64), macOS, Windows (MSVC x64/ARM64, MinGW), QEMU cross targets
  (RISC-V, ARMv7, i686, ppc64le, s390x, Cortex-M4/M0) and ESP32 builds.
- A2A ⇄ AXL bridge (`python/axl/a2a.py`, `docs/a2a-bridge.md`, SPEC §14): A2A v1.0 JSON-RPC client,
  gateway (A2A skills as AXL tools) and server (AXL tools as an A2A agent with Agent Card). Interop
  tests with the official `a2a-sdk` 1.4.1 in both directions; CI workflow `a2a.yml`.

### Changed
- Nano profile flash target raised from 32 kB to 48 kB (measured: 38 kB on Cortex-M4).

## [0.3.0] — 2026-12-19

### Security
- `discover` and `describe` now require a capability and list only the tools it covers
  (ops `call`, `discover` or `describe`). Public tools are opt-in (`public=True`). A `call` without
  rights is answered `denied` before the tool is looked up, so tool names do not leak.
- Approval by a person before first use is now the default (`Pins(tofu=False)`); trust on first use
  needs `--tofu`. New command `python -m axl.bridge approve` to review and approve tools; running
  gateways and bridges pick up new approvals without a restart.
- SPEC §5.1, §5.4, §6 and §13 updated accordingly.

### Changed (breaking)
- `discover` without `cap` returns `denied` (or only public items). `--strict` is replaced by `--tofu`.

## [0.2.0] — 2026-12-19

### Added
- MCP ⇄ AXL bridge (`axl.bridge`): MCP servers as AXL tools (`McpGateway`) and AXL devices as MCP
  tools (`DeviceBridge`), with capability checks, JSON Schema validation, description pinning
  against rug pulls, untrusted-text wrapping and a hash-chained audit log. Command line:
  `python -m axl.bridge keygen | issue | expose-mcp | serve-mcp | audit-verify`. See docs/mcp-bridge.md.
- Schema mini-notation parser and JSON Schema 2020-12 mapping with a stdlib validator (`axl.schema`).
- Minimal MCP client and server over stdio (`axl.mcp`), MCP 2024-11-05 to 2026-07-28, tested
  against the official MCP Python SDK.
- AXL over TCP: handshake, mutual hello, request/reply, threaded server (`axl.link`).
- Demo: Belgian bookkeeping MCP server and robot arm (`examples/mcp_bridge_demo.py`).
- SPEC: notation table (§4), MCP bridge rules (§13).

### Fixed
- PRIMER.md was emptied by accident in 0.1.1; restored and extended with the schema notation.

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
