# Third-party code

Vendored unmodified, so the C core builds with no downloads and no package manager.

| Directory | Project | Version and source | License |
| --- | --- | --- | --- |
| `monocypher/monocypher.{c,h}` | Monocypher by Loup Vaillant | 4.0.3 release files (as shipped in the `pymonocypher` 4.0.3.7 sdist on PyPI) | BSD-2-Clause or CC0-1.0 (`LICENCE.md`) |
| `monocypher/monocypher-ed25519.{c,h}` | Monocypher optional Ed25519/SHA-512 | 4.0.2 tree (as shipped in the `monocypher-sys` 4.0.2 crate) | BSD-2-Clause or CC0-1.0 |
| `blake2/blake2s-ref.c`, `blake2.h`, `blake2-impl.h`, `blake2-config.h` | BLAKE2 reference code by Samuel Neves et al. | reference implementation (as shipped in `pyblake2` 1.1.2) | CC0-1.0, OpenSSL or Apache-2.0 |

| `ggwave/ggwave.cpp`, `fft.h`, `ggwave/ggwave.h`, `reed-solomon/*.hpp` | ggwave by Georgi Gerganov (data over sound), with the Reed-Solomon code by Mike Lubinets | 0.4.3, git tag `ggwave-v0.4.3` (commit `a38e38b7373f9adf45baf737a104206664b225a1`) of github.com/ggerganov/ggwave | MIT (`ggwave/LICENSE`, `ggwave/reed-solomon/LICENSE`) |

ggwave is C++11 and is used only by the sound binding (`make sound`, `python/axl/sound.py`). It is
not compiled into the C core, which stays C99 without `malloc`.

`blake2/axl_blake2s.c` is a two-line AXL wrapper that includes `<stdint.h>` before the reference file.

All three are tested here against independent implementations on every build: BLAKE2s against Python's
`hashlib`, ChaCha20-Poly1305 and X25519 through live Noise handshakes with the Python reference
(OpenSSL via `cryptography`), and Ed25519 through byte-identical signatures and cross-verification.
To update, replace the files and run `make test` and the differential tests.
