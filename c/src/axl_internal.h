/* Internal helpers shared by the AXL C sources. Not part of the public API. */
#ifndef AXL_INTERNAL_H
#define AXL_INTERNAL_H
#include "axl.h"

/* MSVC in C mode spells inline as __inline (used by the BLAKE2 headers) */
#if defined(_MSC_VER) && !defined(__cplusplus) && !defined(BLAKE2_LOCAL_INLINE)
#  define BLAKE2_LOCAL_INLINE(type) static __inline type
#endif

int axl_is_finite(double x);
int axl_cbor_check_depth(const uint8_t *buf, size_t n, int mode, int depth);

/* UTF-8 validation: returns 1 if valid. axl_utf8_valid may use an assembly
 * fast path for ASCII runs and falls back to the portable C version. */
int axl_utf8_valid(const uint8_t *s, size_t n);
int axl_utf8_valid_c(const uint8_t *s, size_t n);
int axl_ct_equal_c(const uint8_t *a, const uint8_t *b, size_t n);
size_t axl_ascii_prefix_c(const uint8_t *s, size_t n);

/* HMAC-BLAKE2s (RFC 2104, block 64) and Noise HKDF */
void axl_hmac_blake2s(uint8_t out[32], const uint8_t key[32],
                      const uint8_t *a, size_t an, const uint8_t *b, size_t bn);
/* ChaCha20-Poly1305 (RFC 8439) with the Noise nonce (4 zero bytes || 64-bit LE counter) */
void axl_aead_encrypt(const uint8_t k[32], uint64_t n, const uint8_t *ad, size_t adn,
                      const uint8_t *pt, size_t ptn, uint8_t *out /* ptn + 16 */);
int axl_aead_decrypt(const uint8_t k[32], uint64_t n, const uint8_t *ad, size_t adn,
                     const uint8_t *ct, size_t ctn, uint8_t *out /* ctn - 16 */);
/* returns AXL_E_KEY if the shared secret is all zero (low-order point) */
int axl_x25519(uint8_t out[32], const uint8_t priv[32], const uint8_t pub[32]);

int axl_ed25519_verify3(const uint8_t sig[64], const uint8_t pk[32],
                        const uint8_t *a, size_t an, const uint8_t *b, size_t bn,
                        const uint8_t *c, size_t cn);

#endif
