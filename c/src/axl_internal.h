/* Internal helpers shared by the AXL C sources. Not part of the public API. */
#ifndef AXL_INTERNAL_H
#define AXL_INTERNAL_H
#include "axl.h"

/* MSVC in C mode spells inline as __inline (used by the BLAKE2 headers) */
#if defined(_MSC_VER) && !defined(__cplusplus) && !defined(BLAKE2_LOCAL_INLINE)
#  define BLAKE2_LOCAL_INLINE(type) static __inline type
#endif

int axl_is_finite(double x);
int axl_i_overlaps(const uint8_t *a, size_t an, const uint8_t *b, size_t bn);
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

#ifdef AXL_HYBRID
/* ML-KEM-768 (FIPS 203) from the vendored mlkem-native (third_party/mlkem-native/axl_mlkem.c).
 * The caller supplies the random bytes: seed = d || z, m = the encapsulation randomness. */
int axl_mlkem_keypair(uint8_t pk[AXL_MLKEM_PUB], uint8_t sk[AXL_MLKEM_PRIV], const uint8_t seed[64]);
int axl_mlkem_check_pk(const uint8_t pk[AXL_MLKEM_PUB]); /* AXL_E_KEY if not a valid key */
int axl_mlkem_encaps(uint8_t ct[AXL_MLKEM_CT], uint8_t ss[32], const uint8_t pk[AXL_MLKEM_PUB],
                     const uint8_t m[32]);
int axl_mlkem_decaps(uint8_t ss[32], const uint8_t ct[AXL_MLKEM_CT], const uint8_t sk[AXL_MLKEM_PRIV]);
#endif

/* ---- capability tokens, shared with the guards (axl_guard.c) ------------------ */

/* An exact number as CBOR carries it, compared like Python compares int and float. */
typedef struct {
    int kind;      /* 0 = uint (value u), 1 = negint (value -1 - u), 2 = float */
    uint64_t u;
    double f;
} axl_num;

typedef struct {
    axl_slice raw;
    const uint8_t *iss, *aud, *sig, *prf, *rsc;
    axl_slice to;           /* text content */
    axl_slice ops;          /* raw array */
    axl_slice lim;          /* raw map, n == 0 if absent */
    axl_slice bud, apr;     /* raw items, n == 0 if absent; NOT checked by the parser */
    axl_num exp, nbf;
    int has_nbf;
    size_t sig_start, sig_end; /* span of the "sig" entry inside raw */
    size_t count;
} axl_tok;

typedef int (*axl_i_terms_fn)(const axl_tok *t);

int axl_i_num_of(const axl_item *it, axl_num *n);
int axl_i_num_cmp(const axl_num *a, const axl_num *b); /* -1, 0, 1, or 2 if unordered */
axl_num axl_i_num_i64(int64_t v);
int axl_i_bounds(axl_slice map);                        /* {"name": [lo, hi]} with lo <= hi */
int axl_i_arg_get(axl_slice args, const uint8_t *key, size_t kn, axl_item *out);
int axl_i_call_shape(const char *target, size_t target_len, axl_slice args);
int axl_i_chain(const axl_slice *chain, size_t n, const uint8_t root[32], const uint8_t *holder,
                const char *opname, const char *target, size_t target_len, axl_slice args,
                const axl_num *now, const uint8_t *verifier, axl_i_terms_fn terms, axl_tok *toks);
int axl_i_issue(const uint8_t issuer_sk[64], const uint8_t aud[32],
                const char *to, uint32_t ops_mask, int64_t exp, int64_t nbf,
                const uint8_t *rsc, const uint8_t *nonce12, axl_slice lim, axl_slice bud, axl_slice apr,
                const axl_slice *parent, uint8_t *out, size_t cap, size_t *out_len);

/* BLAKE2s over several parts, so a call can be hashed without copying its arguments */
void axl_blake2s_parts(uint8_t out[32], const axl_slice *parts, size_t n);

/* vendor/axl_monocypher.c, which is built in place of Monocypher's own monocypher.c: when the linker
 * misses this function, the build still lists third_party/monocypher/monocypher.c */
int axl_eddsa_check_equation(const uint8_t sig[64], const uint8_t pk[32], const uint8_t h[32]);
int axl_ed25519_verify3(const uint8_t sig[64], const uint8_t pk[32],
                        const uint8_t *a, size_t an, const uint8_t *b, size_t bn,
                        const uint8_t *c, size_t cn);

#endif
