/* Thin wrappers around audited primitives: Monocypher 4 (X25519, Ed25519,
 * ChaCha20-Poly1305) and the BLAKE2 reference code (BLAKE2s).
 * Only standard constructions are composed here: HMAC (RFC 2104) and the
 * Noise nonce layout. Originated by Stijn Mollemans. Apache-2.0. */
#include "axl_internal.h"
#include "monocypher.h"
#include "monocypher-ed25519.h"
#include "blake2.h"
#include <string.h>

/* ---- random source ------------------------------------------------------- */

#if !defined(AXL_NO_OS_RNG)
#  if defined(_WIN32)
#    include <windows.h>
#    include <bcrypt.h>
static int os_random(void *ctx, uint8_t *out, size_t n)
{
    (void)ctx;
    while (n) {
        ULONG chunk = n > 0x10000000 ? 0x10000000 : (ULONG)n;
        if (BCryptGenRandom(NULL, out, chunk, BCRYPT_USE_SYSTEM_PREFERRED_RNG) != 0) return -1;
        out += chunk; n -= chunk;
    }
    return 0;
}
#    define AXL_HAVE_OS_RNG 1
#  elif defined(__APPLE__) || defined(__OpenBSD__) || defined(__FreeBSD__) || defined(__NetBSD__)
#    include <stdlib.h>
static int os_random(void *ctx, uint8_t *out, size_t n)
{
    (void)ctx;
    arc4random_buf(out, n);
    return 0;
}
#    define AXL_HAVE_OS_RNG 1
#  elif defined(__linux__) || defined(__unix__)
#    include <fcntl.h>
#    include <unistd.h>
#    include <errno.h>
#    if defined(__linux__) && defined(__has_include)
#      if __has_include(<sys/random.h>)
#        include <sys/random.h>
#        define AXL_HAVE_GETRANDOM 1
#      endif
#    endif
static int os_random(void *ctx, uint8_t *out, size_t n)
{
    (void)ctx;
#    ifdef AXL_HAVE_GETRANDOM
    while (n) {
        ssize_t r = getrandom(out, n > 256 ? 256 : n, 0);
        if (r < 0) {
            if (errno == EINTR) continue;
            break; /* e.g. ENOSYS: fall back to /dev/urandom */
        }
        out += r; n -= (size_t)r;
    }
    if (!n) return 0;
#    endif
    int fd = open("/dev/urandom", O_RDONLY);
    if (fd < 0) return -1;
    while (n) {
        ssize_t r = read(fd, out, n);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) { close(fd); return -1; }
        out += r; n -= (size_t)r;
    }
    close(fd);
    return 0;
}
#    define AXL_HAVE_OS_RNG 1
#  endif
#endif

#ifdef AXL_HAVE_OS_RNG
static axl_random_fn rng_fn = os_random;
#else
static axl_random_fn rng_fn = 0;
#endif
static void *rng_ctx = 0;

void axl_set_random(axl_random_fn fn, void *ctx) { rng_fn = fn; rng_ctx = ctx; }

int axl_random(uint8_t *out, size_t n)
{
    if (!rng_fn) return AXL_E_RNG;
    return rng_fn(rng_ctx, out, n) == 0 ? AXL_OK : AXL_E_RNG;
}

/* ---- hashing ---------------------------------------------------------------- */

void axl_blake2s(uint8_t out[32], const uint8_t *in, size_t n)
{
    blake2s_state s;
    blake2s_init(&s, 32);
    blake2s_update(&s, in, (uint64_t)n);
    blake2s_final(&s, out, 32);
    crypto_wipe(&s, sizeof s);
}

void axl_blake2s_parts(uint8_t out[32], const axl_slice *parts, size_t n)
{
    blake2s_state s;
    blake2s_init(&s, 32);
    for (size_t i = 0; i < n; i++)
        if (parts[i].n) blake2s_update(&s, parts[i].p, (uint64_t)parts[i].n);
    blake2s_final(&s, out, 32);
    crypto_wipe(&s, sizeof s);
}

void axl_hmac_blake2s(uint8_t out[32], const uint8_t key[32],
                      const uint8_t *a, size_t an, const uint8_t *b, size_t bn)
{
    uint8_t pad[64], inner[32];
    blake2s_state s;
    memset(pad, 0x36, 64);
    for (int i = 0; i < 32; i++) pad[i] ^= key[i];
    blake2s_init(&s, 32);
    blake2s_update(&s, pad, 64);
    if (an) blake2s_update(&s, a, (uint64_t)an);
    if (bn) blake2s_update(&s, b, (uint64_t)bn);
    blake2s_final(&s, inner, 32);
    memset(pad, 0x5C, 64);
    for (int i = 0; i < 32; i++) pad[i] ^= key[i];
    blake2s_init(&s, 32);
    blake2s_update(&s, pad, 64);
    blake2s_update(&s, inner, 32);
    blake2s_final(&s, out, 32);
    crypto_wipe(pad, sizeof pad);
    crypto_wipe(inner, sizeof inner);
    crypto_wipe(&s, sizeof s);
}

/* ---- AEAD ------------------------------------------------------------------- */

static void noise_nonce(uint8_t nonce[12], uint64_t n)
{
    memset(nonce, 0, 4);
    for (int i = 0; i < 8; i++) nonce[4 + i] = (uint8_t)(n >> (8 * i));
}

void axl_aead_encrypt(const uint8_t k[32], uint64_t n, const uint8_t *ad, size_t adn,
                      const uint8_t *pt, size_t ptn, uint8_t *out)
{
    crypto_aead_ctx ctx; /* fresh context per message: plain RFC 8439, no ratchet */
    uint8_t nonce[12];
    noise_nonce(nonce, n);
    crypto_aead_init_ietf(&ctx, k, nonce);
    crypto_aead_write(&ctx, out, out + ptn, ad, adn, pt, ptn);
    crypto_wipe(&ctx, sizeof ctx);
}

int axl_aead_decrypt(const uint8_t k[32], uint64_t n, const uint8_t *ad, size_t adn,
                     const uint8_t *ct, size_t ctn, uint8_t *out)
{
    crypto_aead_ctx ctx;
    uint8_t nonce[12];
    if (ctn < 16) return AXL_E_DECRYPT;
    noise_nonce(nonce, n);
    crypto_aead_init_ietf(&ctx, k, nonce);
    int bad = crypto_aead_read(&ctx, out, ct + ctn - 16, ad, adn, ct, ctn - 16);
    crypto_wipe(&ctx, sizeof ctx);
    return bad ? AXL_E_DECRYPT : AXL_OK;
}

/* ---- X25519 / Ed25519 ------------------------------------------------------------ */

int axl_x25519(uint8_t out[32], const uint8_t priv[32], const uint8_t pub[32])
{
    uint8_t acc = 0;
    crypto_x25519(out, priv, pub);
    for (int i = 0; i < 32; i++) acc |= out[i];
    return acc ? AXL_OK : AXL_E_KEY;
}

void axl_x25519_public(uint8_t pub[32], const uint8_t priv[32])
{
    crypto_x25519_public_key(pub, priv);
}

void axl_ed25519_keypair(uint8_t sk[64], uint8_t pk[32], const uint8_t seed[32])
{
    uint8_t tmp[32];
    memcpy(tmp, seed, 32); /* Monocypher wipes the seed it is given */
    crypto_ed25519_key_pair(sk, pk, tmp);
}

void axl_ed25519_sign(uint8_t sig[64], const uint8_t sk[64], const uint8_t *msg, size_t n)
{
    crypto_ed25519_sign(sig, sk, msg, n);
}

int axl_ed25519_verify(const uint8_t sig[64], const uint8_t pk[32], const uint8_t *msg, size_t n)
{
    return axl_ed25519_verify3(sig, pk, msg, n, NULL, 0, NULL, 0);
}

void axl_wipe(void *p, size_t n) { crypto_wipe(p, n); }

/* ---- keypairs -------------------------------------------------------------------- */

void axl_keypair_from_private(axl_keypair *kp, const uint8_t priv[32])
{
    memcpy(kp->priv, priv, 32);
    crypto_x25519_public_key(kp->pub, kp->priv);
}

int axl_keypair_generate(axl_keypair *kp)
{
    uint8_t priv[32];
    int rc = axl_random(priv, 32);
    if (rc) return rc;
    axl_keypair_from_private(kp, priv);
    crypto_wipe(priv, 32);
    return AXL_OK;
}

/* Ed25519 verification of a message given in three parts (a || b || c), so a
 * token body can be checked without copying it: SHA-512(R || A || M), reduce, check the
 * equation, as strictly as the Python reference does (vendor/axl_monocypher.c says how). */
int axl_ed25519_verify3(const uint8_t sig[64], const uint8_t pk[32],
                        const uint8_t *a, size_t an, const uint8_t *b, size_t bn,
                        const uint8_t *c, size_t cn)
{
    uint8_t hash[64], h_ram[32];
    crypto_sha512_ctx ctx;
    crypto_sha512_init(&ctx);
    crypto_sha512_update(&ctx, sig, 32);
    crypto_sha512_update(&ctx, pk, 32);
    crypto_sha512_update(&ctx, a, an);
    crypto_sha512_update(&ctx, b, bn);
    crypto_sha512_update(&ctx, c, cn);
    crypto_sha512_final(&ctx, hash);
    crypto_eddsa_reduce(h_ram, hash);
    return axl_eddsa_check_equation(sig, pk, h_ram) == 0 ? AXL_OK : AXL_E_DECRYPT;
}
