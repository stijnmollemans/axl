# Third-party code

Vendored unmodified, with one added line noted below, so the C core builds with no downloads and
no package manager.

| Directory | Project | Version and source | License |
| --- | --- | --- | --- |
| `monocypher/monocypher.{c,h}` | Monocypher by Loup Vaillant | 4.0.3 release files (as shipped in the `pymonocypher` 4.0.3.7 sdist on PyPI) | BSD-2-Clause or CC0-1.0 (`LICENCE.md`) |
| `monocypher/monocypher-ed25519.{c,h}` | Monocypher optional Ed25519/SHA-512 | 4.0.2 tree (as shipped in the `monocypher-sys` 4.0.2 crate) | BSD-2-Clause or CC0-1.0 |
| `blake2/blake2s-ref.c`, `blake2.h`, `blake2-impl.h`, `blake2-config.h` | BLAKE2 reference code by Samuel Neves et al. | reference implementation (as shipped in `pyblake2` 1.1.2) | CC0-1.0, OpenSSL or Apache-2.0 |
| `mlkem-native/mlkem_native.{c,h}`, `mlkem-native/src/` | mlkem-native by the PQ Code Package project (Linux Foundation), ML-KEM of FIPS 203 | git commit `55394eb6171d3e94b9b258b60aefa90bae3636cb`, portable C files only (as shipped in the `mlkem-native-sys` 0.1.0 crate; no assembly backends) | Apache-2.0, ISC or MIT (`mlkem-native/LICENSE`) |

| `ggwave/ggwave.cpp`, `fft.h`, `ggwave/ggwave.h`, `reed-solomon/*.hpp` | ggwave by Georgi Gerganov (data over sound), with the Reed-Solomon code by Mike Lubinets | 0.4.3, git tag `ggwave-v0.4.3` (commit `a38e38b7373f9adf45baf737a104206664b225a1`) of github.com/ggerganov/ggwave | MIT (`ggwave/LICENSE`, `ggwave/reed-solomon/LICENSE`) |

ggwave is C++11 and is used only by the sound binding (`make sound`, `python/axl/sound.py`). It is
not compiled into the C core, which stays C99 without `malloc`.

`blake2/axl_blake2s.c` is a two-line AXL wrapper that includes `<stdint.h>` before the reference file.
`blake2/blake2s-ref.c` has one added line, marked `AXL:`, at the end of `blake2s_final`: it wipes the
temporary buffer that holds the full hash, because in AXL that hash is often key material (finding
T-C3 of the audit of 2026-12-19 on compaction). Keep that line when updating the file.
`mlkem-native/axl_mlkem_config.h` and `mlkem-native/axl_mlkem.c` are AXL files: the configuration
(ML-KEM-768 only, one compilation unit, all names private, no randomness inside the library, wiping
through `axl_wipe`) and four small wrappers. They are compiled only with `-DAXL_HYBRID` (`make`
default; `make HYBRID=0` leaves ML-KEM out).

All of them are tested here against independent implementations on every build: BLAKE2s against Python's
`hashlib`, ChaCha20-Poly1305 and X25519 through live Noise handshakes with the Python reference
(OpenSSL via `cryptography`), and Ed25519 through byte-identical signatures and cross-verification.
XChaCha20-Poly1305 (Monocypher's `crypto_aead_lock`, used by the Pico profile) is checked against the
test vector of draft-irtf-cfrg-xchacha-03 and, through the Python reference, against libsodium.
ML-KEM-768 is checked byte for byte: key generation against OpenSSL and encapsulation against the
independent `kyber-py`, through fixed hybrid handshakes (`tests/vectors.h`), and live against OpenSSL
in the differential tests.
To update, replace the files and run `make test` and the differential tests.

Build `../vendor/axl_monocypher.c` in place of `monocypher/monocypher.c`: it includes that file unchanged
and adds a signature check that gives the same answer as the Python reference.
