/* Noise Protocol Framework (revision 34) subset for AXL v1:
 * suite 25519_ChaChaPoly_BLAKE2s, prologue "AXL/1", patterns N K NN KK IK XX,
 * the same with a pre-shared key (Npsk0 Kpsk0 NNpsk0 KKpsk0 IKpsk2 XXpsk3, Noise section 9),
 * NNpsk2 to reopen a channel with a ticket
 * and, with AXL_HYBRID, the hybrid patterns NNhfs KKhfs IKhfs XXhfs (X25519 + ML-KEM-768,
 * Noise "hfs" extension, suite 25519+MLKEM768_ChaChaPoly_BLAKE2s);
 * stream transport and datagram transport (8-byte counter + replay window).
 * Mirrors python/axl/noise.py. Originated by Stijn Mollemans. Apache-2.0. */
#include "axl_internal.h"
#include "blake2.h"
#include <string.h>

#define MAX_NONCE 0xFFFFFFFFFFFFFFFFull /* 2^64-1 is reserved */

enum { T_END = 0, T_E, T_S, T_EE, T_ES, T_SE, T_SS, T_PSK, T_E1, T_EKEM1 };
enum { F_PSK = 1, F_HFS = 2 };
enum { PSK_USED = 2 }; /* has_psk: 0 none, 1 set, 2 mixed in and wiped */

typedef struct {
    const char *name;
    uint8_t pre_i, pre_r, nmsg, flags;
    uint8_t msg[3][5];
} pattern_t;

static const pattern_t PAT[AXL_PATTERN_COUNT] = {
    {"N", 0, 1, 1, 0, {{T_E, T_ES}}},
    {"K", 1, 1, 1, 0, {{T_E, T_ES, T_SS}}},
    {"NN", 0, 0, 2, 0, {{T_E}, {T_E, T_EE}}},
    {"KK", 1, 1, 2, 0, {{T_E, T_ES, T_SS}, {T_E, T_EE, T_SE}}},
    {"IK", 0, 1, 2, 0, {{T_E, T_ES, T_S, T_SS}, {T_E, T_EE, T_SE}}},
    {"XX", 0, 0, 3, 0, {{T_E}, {T_E, T_EE, T_S, T_ES}, {T_S, T_SE}}},
    /* pre-shared key: psk = MixKeyAndHash(psk), and every e is also mixed into the key */
    {"Npsk0", 0, 1, 1, F_PSK, {{T_PSK, T_E, T_ES}}},
    {"Kpsk0", 1, 1, 1, F_PSK, {{T_PSK, T_E, T_ES, T_SS}}},
    {"NNpsk0", 0, 0, 2, F_PSK, {{T_PSK, T_E}, {T_E, T_EE}}},
    {"KKpsk0", 1, 1, 2, F_PSK, {{T_PSK, T_E, T_ES, T_SS}, {T_E, T_EE, T_SE}}},
    {"IKpsk2", 0, 1, 2, F_PSK, {{T_E, T_ES, T_S, T_SS}, {T_E, T_EE, T_SE, T_PSK}}},
    {"XXpsk3", 0, 0, 3, F_PSK, {{T_E}, {T_E, T_EE, T_S, T_ES}, {T_S, T_SE, T_PSK}}},
    /* hybrid: e1 = one-time ML-KEM-768 public key, ekem1 = encapsulation to it */
    {"NNhfs", 0, 0, 2, F_HFS, {{T_E, T_E1}, {T_E, T_EE, T_EKEM1}}},
    {"KKhfs", 1, 1, 2, F_HFS, {{T_E, T_ES, T_E1, T_SS}, {T_E, T_EE, T_EKEM1, T_SE}}},
    {"IKhfs", 0, 1, 2, F_HFS, {{T_E, T_ES, T_E1, T_S, T_SS}, {T_E, T_EE, T_EKEM1, T_SE}}},
    {"XXhfs", 0, 0, 3, F_HFS, {{T_E, T_E1}, {T_E, T_EE, T_EKEM1, T_S, T_ES}, {T_S, T_SE}}},
    /* reopening a channel: the first message names the ticket, the second mixes its key in */
    {"NNpsk2", 0, 0, 2, F_PSK, {{T_E}, {T_E, T_EE, T_PSK}}},
};

static const char PROLOGUE[] = "AXL/1";
static const char SUITE[] = "_25519_ChaChaPoly_BLAKE2s";
static const char SUITE_HFS[] = "_25519+MLKEM768_ChaChaPoly_BLAKE2s";

/* Do [a, a+an) and [b, b+bn) share a byte? Compared as integers, so a huge
 * length cannot wrap a pointer (audit round 2, R-C3). */
static int overlaps(const uint8_t *a, size_t an, const uint8_t *b, size_t bn)
{
    uintptr_t x = (uintptr_t)a, y = (uintptr_t)b;
    if (!a || !b || !an || !bn) return 0;
    if (x <= y) return y - x < an;
    return x - y < bn;
}

/* ---- symmetric state ---------------------------------------------------------- */

static void mix_hash(axl_handshake *hs, const uint8_t *d, size_t n)
{
    blake2s_state s;
    blake2s_init(&s, 32);
    blake2s_update(&s, hs->h, 32);
    if (n) blake2s_update(&s, d, (uint64_t)n);
    blake2s_final(&s, hs->h, 32);
}

static void hkdf2(const uint8_t ck[32], const uint8_t *ikm, size_t n, uint8_t o1[32], uint8_t o2[32])
{
    uint8_t temp[32], one = 1, two = 2;
    axl_hmac_blake2s(temp, ck, ikm, n, 0, 0);
    axl_hmac_blake2s(o1, temp, &one, 1, 0, 0);
    axl_hmac_blake2s(o2, temp, o1, 32, &two, 1);
    axl_wipe(temp, sizeof temp);
}

/* Noise MixKeyAndHash (section 5.2): three HKDF outputs */
static void mix_key_and_hash(axl_handshake *hs, const uint8_t ikm[32])
{
    uint8_t temp[32], o1[32], o2[32], one = 1, two = 2, three = 3;
    axl_hmac_blake2s(temp, hs->ck, ikm, 32, 0, 0);
    axl_hmac_blake2s(o1, temp, &one, 1, 0, 0);
    axl_hmac_blake2s(o2, temp, o1, 32, &two, 1);
    memcpy(hs->ck, o1, 32);
    axl_hmac_blake2s(o1, temp, o2, 32, &three, 1); /* o1 = third output: the key */
    mix_hash(hs, o2, 32);
    memcpy(hs->cs.k, o1, 32);
    hs->cs.n = 0;
    hs->cs.has_k = 1;
    axl_wipe(temp, sizeof temp);
    axl_wipe(o1, sizeof o1);
    axl_wipe(o2, sizeof o2);
}

static void mix_key(axl_handshake *hs, const uint8_t ikm[32])
{
    uint8_t ck[32];
    hkdf2(hs->ck, ikm, 32, ck, hs->cs.k);
    memcpy(hs->ck, ck, 32);
    hs->cs.n = 0;
    hs->cs.has_k = 1;
    axl_wipe(ck, sizeof ck);
}

/* out may equal pt (in place) but must not otherwise overlap */
static int encrypt_and_hash(axl_handshake *hs, const uint8_t *pt, size_t n, uint8_t *out, size_t *outn)
{
    if (hs->cs.has_k) {
        if (hs->cs.n >= MAX_NONCE) return AXL_E_NOISE;
        axl_aead_encrypt(hs->cs.k, hs->cs.n, hs->h, 32, pt, n, out);
        hs->cs.n++;
        *outn = n + 16;
    } else {
        if (n && out != pt) memmove(out, pt, n);
        *outn = n;
    }
    mix_hash(hs, out, *outn);
    return AXL_OK;
}

static int decrypt_and_hash(axl_handshake *hs, const uint8_t *ct, size_t n, uint8_t *out, size_t *outn)
{
    uint8_t h_before[32];
    if (hs->cs.has_k) {
        int rc;
        if (n < 16) return AXL_E_DECRYPT;
        if (hs->cs.n >= MAX_NONCE) return AXL_E_NOISE;
        memcpy(h_before, hs->h, 32);
        mix_hash(hs, ct, n); /* hash ciphertext first: out may alias ct */
        rc = axl_aead_decrypt(hs->cs.k, hs->cs.n, h_before, 32, ct, n, out);
        if (rc) return rc;
        hs->cs.n++;
        *outn = n - 16;
    } else {
        mix_hash(hs, ct, n);
        if (n && out != ct) memmove(out, ct, n);
        *outn = n;
    }
    return AXL_OK;
}

/* ---- handshake ------------------------------------------------------------------- */

static int pattern_needs_s(const pattern_t *p, int initiator)
{
    if (initiator ? p->pre_i : p->pre_r) return 1;
    for (int m = 0; m < p->nmsg; m++) {
        if ((m % 2 == 0) != (initiator != 0)) continue;
        for (int t = 0; t < 5 && p->msg[m][t]; t++)
            if (p->msg[m][t] == T_S) return 1;
    }
    return 0;
}

/* A state that could not be set up is marked failed, so that a caller who ignores the
 * return value gets AXL_E_STATE from every later call instead of a half-made handshake. */
static int init_refused(axl_handshake *hs, int rc)
{
    memset(hs, 0, sizeof *hs);
    hs->failed = 1;
    return rc;
}

int axl_hs_init_sized(axl_handshake *hs, size_t size, int pattern, int initiator,
                      const axl_keypair *s, const uint8_t *rs)
{
    /* The caller's idea of the state must be ours: it differs with and without AXL_HYBRID.
     * Checked before anything is written, so a mismatch cannot run past the caller's memory. */
    if (size != sizeof(axl_handshake)) return AXL_E_BUILD;
    return (axl_hs_init)(hs, pattern, initiator, s, rs);
}

int (axl_hs_init)(axl_handshake *hs, int pattern, int initiator, const axl_keypair *s, const uint8_t *rs)
{
    const pattern_t *p;
    char name[56];
    size_t nl;
    if (!hs) return AXL_E_ARG;
    if (pattern < 0 || pattern >= AXL_PATTERN_COUNT) return init_refused(hs, AXL_E_ARG);
    p = &PAT[pattern];
#ifndef AXL_HYBRID
    if (p->flags & F_HFS) return init_refused(hs, AXL_E_UNSUPPORTED);
#endif
    memset(hs, 0, sizeof *hs);
    if (pattern_needs_s(p, initiator) && !s) return init_refused(hs, AXL_E_ARG);
    if ((initiator ? p->pre_r : p->pre_i) && !rs) return init_refused(hs, AXL_E_ARG);
    hs->pattern = (uint8_t)pattern;
    hs->initiator = initiator ? 1 : 0;
    if (s) { hs->s = *s; hs->has_s = 1; }
    if (rs) { memcpy(hs->rs, rs, 32); hs->has_rs = 1; }
    memcpy(name, "Noise_", 6); nl = 6; /* NOLINT(bugprone-not-null-terminated-result): length-counted */
    memcpy(name + nl, p->name, strlen(p->name)); nl += strlen(p->name);
    if (p->flags & F_HFS) { memcpy(name + nl, SUITE_HFS, sizeof SUITE_HFS - 1); nl += sizeof SUITE_HFS - 1; }
    else { memcpy(name + nl, SUITE, sizeof SUITE - 1); nl += sizeof SUITE - 1; }
    if (nl <= 32) {
        memset(hs->h, 0, 32);
        memcpy(hs->h, name, nl);
    } else {
        axl_blake2s(hs->h, (const uint8_t *)name, nl);
    }
    memcpy(hs->ck, hs->h, 32);
    mix_hash(hs, (const uint8_t *)PROLOGUE, sizeof PROLOGUE - 1);
    if (p->pre_i) mix_hash(hs, initiator ? hs->s.pub : hs->rs, 32);
    if (p->pre_r) mix_hash(hs, initiator ? hs->rs : hs->s.pub, 32);
    return AXL_OK;
}

#ifndef AXL_NO_TEST_HOOKS
/* Test vectors only. Firmware builds can compile this out with -DAXL_NO_TEST_HOOKS. */
void axl_hs_fixed_ephemeral(axl_handshake *hs, const axl_keypair *e)
{
    hs->fixed = *e;
    hs->fixed_e = 1;
}
#endif

int axl_hs_set_psk(axl_handshake *hs, const uint8_t psk[AXL_PSK_LEN])
{
    if (!hs || !psk) return AXL_E_ARG;
    if (hs->failed || hs->done || hs->pattern >= AXL_PATTERN_COUNT) return AXL_E_STATE;
    if (!(PAT[hs->pattern].flags & F_PSK)) return AXL_E_ARG;
    if (hs->has_psk == PSK_USED) return AXL_E_STATE; /* already mixed in: it cannot change any more */
    memcpy(hs->psk, psk, AXL_PSK_LEN);
    hs->has_psk = 1;
    return AXL_OK;
}

int axl_hs_set_psk_fn(axl_handshake *hs, axl_psk_fn fn, void *ctx)
{
    if (!hs || !fn) return AXL_E_ARG;
    if (hs->failed || hs->done || hs->pattern >= AXL_PATTERN_COUNT) return AXL_E_STATE;
    if (!(PAT[hs->pattern].flags & F_PSK)) return AXL_E_ARG;
    if (hs->has_psk == PSK_USED) return AXL_E_STATE;
    hs->psk_fn = fn;
    hs->psk_ctx = ctx;
    return AXL_OK;
}

/* The psk token: MixKeyAndHash(psk). A key set with axl_hs_set_psk wins; otherwise the
 * caller's function chooses it, now that the peer's static key is known (if the pattern
 * sends one). The key is wiped from the state as soon as it is mixed in. */
static int use_psk(axl_handshake *hs)
{
    if (hs->has_psk == PSK_USED) return AXL_E_STATE;
    if (!hs->has_psk && hs->psk_fn) {
        if (hs->psk_fn(hs->psk_ctx, hs->has_rs ? hs->rs : NULL, hs->psk) != 0) {
            axl_wipe(hs->psk, sizeof hs->psk);
            return AXL_E_KEY; /* no key for this peer */
        }
        hs->has_psk = 1;
    }
    if (!hs->has_psk) return AXL_E_STATE;
    mix_key_and_hash(hs, hs->psk);
    axl_wipe(hs->psk, sizeof hs->psk);
    hs->has_psk = PSK_USED;
    return AXL_OK;
}

int axl_hs_remote_static(const axl_handshake *hs, uint8_t rs[32])
{
    if (!hs || !rs) return AXL_E_ARG;
    if (!hs->has_rs) return AXL_E_STATE;
    memcpy(rs, hs->rs, 32);
    return AXL_OK;
}

int axl_hs_ticket(const axl_handshake *hs, uint8_t id[AXL_TICKET_ID_LEN], uint8_t key[AXL_PSK_LEN])
{
    static const char LABEL[] = "AXL/1 resume";
    uint8_t o1[32];
    if (!hs || !id || !key) return AXL_E_ARG;
    if (!hs->done || hs->failed || hs->pattern >= AXL_PATTERN_COUNT) return AXL_E_STATE;
    if (PAT[hs->pattern].nmsg < 2) return AXL_E_STATE; /* one-way: nobody could answer a reopening */
    /* its own HKDF input, so the ticket is independent of the transport keys (input "") */
    hkdf2(hs->ck, (const uint8_t *)LABEL, sizeof LABEL - 1, o1, key);
    memcpy(id, o1, AXL_TICKET_ID_LEN);
    axl_wipe(o1, sizeof o1);
    return AXL_OK;
}

int axl_hybrid_available(void)
{
#ifdef AXL_HYBRID
    return 1;
#else
    return 0;
#endif
}

#ifndef AXL_NO_TEST_HOOKS
/* Test vectors only. */
int axl_hs_fixed_kem(axl_handshake *hs, const uint8_t seed[64], const uint8_t m[32])
{
#ifdef AXL_HYBRID
    if (!hs || !seed || !m) return AXL_E_ARG;
    memcpy(hs->kem_coins, seed, 64);
    memcpy(hs->kem_coins + 64, m, 32);
    hs->fixed_kem = 1;
    return AXL_OK;
#else
    (void)hs; (void)seed; (void)m;
    return AXL_E_UNSUPPORTED;
#endif
}
#endif

int axl_hs_done(const axl_handshake *hs) { return hs->done; }

/* A state that never went through axl_hs_init (or was overwritten) must not index the tables. */
static int state_ok(const axl_handshake *hs)
{
    return hs->pattern < AXL_PATTERN_COUNT && (hs->done || hs->step < PAT[hs->pattern].nmsg);
}

int axl_hs_my_turn(const axl_handshake *hs)
{
    return !hs->done && ((hs->step % 2 == 0) == (hs->initiator != 0));
}

static int do_dh(axl_handshake *hs, int token)
{
    /* first letter = initiator's key, second = responder's key */
    int a_e = (token == T_EE || token == T_ES);
    int b_e = (token == T_EE || token == T_SE);
    const uint8_t *mine, *theirs;
    int have_mine, have_theirs, rc;
    uint8_t shared[32];
    if (hs->initiator) {
        mine = a_e ? hs->e.priv : hs->s.priv; have_mine = a_e ? hs->has_e : hs->has_s;
        theirs = b_e ? hs->re : hs->rs; have_theirs = b_e ? hs->has_re : hs->has_rs;
    } else {
        mine = b_e ? hs->e.priv : hs->s.priv; have_mine = b_e ? hs->has_e : hs->has_s;
        theirs = a_e ? hs->re : hs->rs; have_theirs = a_e ? hs->has_re : hs->has_rs;
    }
    if (!have_mine || !have_theirs) return AXL_E_NOISE;
    rc = axl_x25519(shared, mine, theirs);
    if (rc == AXL_OK) mix_key(hs, shared);
    axl_wipe(shared, sizeof shared);
    return rc;
}

static void advance(axl_handshake *hs)
{
    hs->step++;
    if (hs->step == PAT[hs->pattern].nmsg) hs->done = 1;
}

/* A failed handshake keeps no key material (audit round 2, R-C13). */
static void hs_fail(axl_handshake *hs)
{
    axl_wipe(hs, sizeof *hs);
    hs->failed = 1;
}

static int hs_write(axl_handshake *hs, const uint8_t *payload, size_t plen,
                    uint8_t *out, size_t cap, size_t *out_len)
{
    const uint8_t *toks = PAT[hs->pattern].msg[hs->step];
    const int psk_mode = PAT[hs->pattern].flags & F_PSK;
    size_t off = 0, n;
    int rc;
    /* worst case: e(32) + s(48) + payload + 16, plus e1 (1200) or ekem1 (1104) in the hybrid patterns */
    for (int t = 0; t < 5 && toks[t]; t++) {
        switch (toks[t]) {
        case T_E:
            if (cap - off < 32) return AXL_E_SPACE;
#ifndef AXL_NO_TEST_HOOKS
            if (hs->fixed_e) hs->e = hs->fixed;
            else
#endif
            if ((rc = axl_keypair_generate(&hs->e))) return rc;
            hs->has_e = 1;
            memcpy(out + off, hs->e.pub, 32);
            mix_hash(hs, hs->e.pub, 32);
            if (psk_mode) mix_key(hs, hs->e.pub);
            off += 32;
            break;
        case T_S:
            if (cap - off < 32 + (hs->cs.has_k ? 16u : 0u)) return AXL_E_SPACE;
            if ((rc = encrypt_and_hash(hs, hs->s.pub, 32, out + off, &n))) return rc;
            off += n;
            break;
        case T_PSK:
            if ((rc = use_psk(hs))) return rc;
            break;
#ifdef AXL_HYBRID
        case T_E1: {
            uint8_t seed[64];
            if (cap - off < AXL_MLKEM_PUB + (hs->cs.has_k ? 16u : 0u)) return AXL_E_SPACE;
#ifndef AXL_NO_TEST_HOOKS
            if (hs->fixed_kem) memcpy(seed, hs->kem_coins, 64);
            else
#endif
            if ((rc = axl_random(seed, 64))) return rc;
            rc = axl_mlkem_keypair(out + off, hs->kem.sk, seed); /* public key straight into the message */
            axl_wipe(seed, sizeof seed);
            if (rc) return rc;
            hs->has_kem = 1;
            if ((rc = encrypt_and_hash(hs, out + off, AXL_MLKEM_PUB, out + off, &n))) return rc;
            off += n;
            break;
        }
        case T_EKEM1: {
            uint8_t m[32], ss[32];
            if (hs->has_kem != 2) return AXL_E_NOISE;
            if (cap - off < AXL_MLKEM_CT + (hs->cs.has_k ? 16u : 0u)) return AXL_E_SPACE;
#ifndef AXL_NO_TEST_HOOKS
            if (hs->fixed_kem) memcpy(m, hs->kem_coins + 64, 32);
            else
#endif
            if ((rc = axl_random(m, 32))) return rc;
            rc = axl_mlkem_encaps(out + off, ss, hs->kem.re1, m);
            axl_wipe(m, sizeof m);
            if (rc == AXL_OK) rc = encrypt_and_hash(hs, out + off, AXL_MLKEM_CT, out + off, &n);
            if (rc == AXL_OK) mix_key(hs, ss);
            axl_wipe(ss, sizeof ss);
            if (rc) return rc;
            hs->has_kem = 0;
            off += n;
            break;
        }
#else
        case T_E1:
        case T_EKEM1:
            return AXL_E_UNSUPPORTED;
#endif
        default:
            if ((rc = do_dh(hs, toks[t]))) return rc;
        }
    }
    if (cap - off < plen + (hs->cs.has_k ? 16u : 0u)) return AXL_E_SPACE;
    if (off + plen + (hs->cs.has_k ? 16u : 0u) > AXL_MAX_NOISE_MSG) return AXL_E_LIMIT;
    if ((rc = encrypt_and_hash(hs, payload, plen, out + off, &n))) return rc;
    off += n;
    advance(hs);
    *out_len = off;
    return AXL_OK;
}

int axl_hs_write(axl_handshake *hs, const uint8_t *payload, size_t plen,
                 uint8_t *out, size_t cap, size_t *out_len)
{
    int rc;
    if (!hs || !out || !out_len || (!payload && plen)) return AXL_E_ARG;
    if (hs->failed || !state_ok(hs)) return AXL_E_STATE;
    if (!axl_hs_my_turn(hs)) return AXL_E_STATE;
    /* before any size arithmetic (R-C3); every message starts with at least 32 bytes of keys,
     * so this also keeps plen + 16 from wrapping where size_t has 16 bits */
    if (plen > AXL_MAX_NOISE_MSG - 32u) return AXL_E_LIMIT;
    if (overlaps(payload, plen, out, cap)) return AXL_E_ARG;
    rc = hs_write(hs, payload, plen, out, cap, out_len);
    if (rc) hs_fail(hs);
    return rc;
}

static int hs_read(axl_handshake *hs, const uint8_t *msg, size_t len,
                   uint8_t *payload, size_t cap, size_t *plen)
{
    const uint8_t *toks = PAT[hs->pattern].msg[hs->step];
    const int psk_mode = PAT[hs->pattern].flags & F_PSK;
    size_t i = 0, n;
    int rc;
    for (int t = 0; t < 5 && toks[t]; t++) {
        switch (toks[t]) {
        case T_E:
            if (len - i < 32) return AXL_E_NOISE;
            memcpy(hs->re, msg + i, 32);
            hs->has_re = 1;
            mix_hash(hs, hs->re, 32);
            if (psk_mode) mix_key(hs, hs->re);
            i += 32;
            break;
        case T_PSK:
            if ((rc = use_psk(hs))) return rc;
            break;
#ifdef AXL_HYBRID
        case T_E1: {
            size_t need = AXL_MLKEM_PUB + (hs->cs.has_k ? 16u : 0u);
            if (len - i < need) return AXL_E_NOISE;
            if ((rc = decrypt_and_hash(hs, msg + i, need, hs->kem.re1, &n))) return rc;
            if ((rc = axl_mlkem_check_pk(hs->kem.re1))) return rc; /* FIPS 203 modulus check */
            hs->has_kem = 2;
            i += need;
            break;
        }
        case T_EKEM1: {
            size_t need = AXL_MLKEM_CT + (hs->cs.has_k ? 16u : 0u);
            uint8_t ct[AXL_MLKEM_CT], ss[32];
            if (hs->has_kem != 1) return AXL_E_NOISE;
            if (len - i < need) return AXL_E_NOISE;
            if ((rc = decrypt_and_hash(hs, msg + i, need, ct, &n))) return rc;
            rc = axl_mlkem_decaps(ss, ct, hs->kem.sk);
            axl_wipe(ct, sizeof ct);
            axl_wipe(hs->kem.sk, sizeof hs->kem.sk); /* used once */
            hs->has_kem = 0;
            if (rc == AXL_OK) mix_key(hs, ss);
            axl_wipe(ss, sizeof ss);
            if (rc) return rc;
            i += need;
            break;
        }
#else
        case T_E1:
        case T_EKEM1:
            return AXL_E_UNSUPPORTED;
#endif
        case T_S: {
            size_t need = 32 + (hs->cs.has_k ? 16u : 0u);
            uint8_t tmp[32];
            if (len - i < need) return AXL_E_NOISE;
            if ((rc = decrypt_and_hash(hs, msg + i, need, tmp, &n))) return rc;
            /* A remote static key given to axl_hs_init for a pattern that also
             * transmits it is a pin: the peer must present exactly that key (R-C6). */
            if (hs->has_rs && !axl_ct_equal(tmp, hs->rs, 32)) { axl_wipe(tmp, 32); return AXL_E_KEY; }
            memcpy(hs->rs, tmp, 32);
            hs->has_rs = 1;
            i += need;
            break;
        }
        default:
            if ((rc = do_dh(hs, toks[t]))) return rc;
        }
    }
    n = len - i;
    if (hs->cs.has_k) {
        if (n < 16) return AXL_E_DECRYPT;
        if (cap < n - 16) return AXL_E_SPACE;
    } else if (cap < n) {
        return AXL_E_SPACE;
    }
    if (payload == msg && i > 0) {
        /* In-place call (payload == msg): the payload starts at offset i, so the
         * buffers overlap with a shift. Monocypher only allows exact aliasing,
         * so decrypt in place at msg + i (writable: it is the caller's payload
         * buffer) and move the plaintext down afterwards (audit C3). */
        uint8_t *at = payload + i;
        if ((rc = decrypt_and_hash(hs, at, n, at, plen))) return rc;
        if (*plen) memmove(payload, at, *plen);
    } else if ((rc = decrypt_and_hash(hs, msg + i, n, payload, plen))) {
        return rc;
    }
    advance(hs);
    return AXL_OK;
}

int axl_hs_read(axl_handshake *hs, const uint8_t *msg, size_t n,
                uint8_t *payload, size_t cap, size_t *plen)
{
    int rc;
    uint8_t dummy;
    if (!hs || (!msg && n) || !plen) return AXL_E_ARG;
    if (hs->failed || !state_ok(hs)) return AXL_E_STATE;
    if (hs->done || axl_hs_my_turn(hs)) return AXL_E_STATE;
    if (!payload) { payload = &dummy; cap = 0; }
    if (!msg) msg = &dummy; /* empty message: keep pointer arithmetic defined (R-C10) */
    if (n > AXL_MAX_NOISE_MSG) { hs_fail(hs); return AXL_E_LIMIT; }
    if (payload != msg && overlaps(msg, n, payload, cap)) return AXL_E_ARG;
    rc = hs_read(hs, msg, n, payload, cap, plen);
    if (rc) hs_fail(hs);
    return rc;
}

int axl_hs_split(axl_handshake *hs, axl_transport *t)
{
    uint8_t k1[32], k2[32];
    if (!hs || !t) return AXL_E_ARG;
    if (!hs->done || hs->failed || hs->pattern >= AXL_PATTERN_COUNT) return AXL_E_STATE;
    memset(t, 0, sizeof *t);
    hkdf2(hs->ck, 0, 0, k1, k2);
    memcpy(t->send.k, hs->initiator ? k1 : k2, 32);
    memcpy(t->recv.k, hs->initiator ? k2 : k1, 32);
    t->send.has_k = t->recv.has_k = 1;
    memcpy(t->hh, hs->h, 32);
    if (hs->has_rs) { memcpy(t->rs, hs->rs, 32); t->has_rs = 1; }
    if (hs->has_s) { memcpy(t->ls, hs->s.pub, 32); t->has_ls = 1; }
    t->initiator = hs->initiator;
    t->one_way = PAT[hs->pattern].nmsg == 1;
    t->unconfirmed = hs->pattern == AXL_NOISE_NNPSK2 && !hs->initiator;
    axl_wipe(k1, 32);
    axl_wipe(k2, 32);
    axl_wipe(hs, sizeof *hs);
    hs->done = 1;   /* keep "done" so a second split is a state error, not a reuse */
    hs->failed = 1;
    return AXL_OK;
}

/* ---- stream transport ---------------------------------------------------------- */

int axl_tr_encrypt(axl_transport *t, const uint8_t *pt, size_t n, uint8_t *out, size_t cap, size_t *out_len)
{
    if (!t || !out || !out_len || (!pt && n)) return AXL_E_ARG;
    if (!t->send.has_k) return AXL_E_STATE; /* never encrypt with an unset (zero) key (R-C1) */
    if (t->dgram) return AXL_E_STATE;
    if (t->one_way && !t->initiator) return AXL_E_STATE;
    if (t->unconfirmed) return AXL_E_STATE; /* read the peer's first message first */
    if (n > AXL_MAX_NOISE_MSG - 16) return AXL_E_LIMIT;
    if (cap < n + 16) return AXL_E_SPACE;
    if (t->send.n >= MAX_NONCE) return AXL_E_NOISE;
    if (pt != out && overlaps(pt, n, out, n + 16)) return AXL_E_ARG;
    axl_aead_encrypt(t->send.k, t->send.n, 0, 0, pt, n, out);
    t->send.n++;
    *out_len = n + 16;
    return AXL_OK;
}

int axl_tr_decrypt(axl_transport *t, const uint8_t *ct, size_t n, uint8_t *out, size_t cap, size_t *out_len)
{
    int rc;
    if (!t || !out_len || (!ct && n)) return AXL_E_ARG;
    if (!t->recv.has_k) return AXL_E_STATE; /* (R-C1) */
    if (t->dgram) return AXL_E_STATE;
    if (t->one_way && t->initiator) return AXL_E_STATE;
    if (n > AXL_MAX_NOISE_MSG) return AXL_E_LIMIT;
    if (n < 16) return AXL_E_DECRYPT;
    if (cap < n - 16 || (!out && n > 16)) return AXL_E_SPACE;
    if (t->recv.n >= MAX_NONCE) return AXL_E_NOISE;
    if (out != ct && overlaps(ct, n, out, n - 16)) return AXL_E_ARG;
    rc = axl_aead_decrypt(t->recv.k, t->recv.n, 0, 0, ct, n, out);
    if (rc) return rc;
    t->recv.n++;
    t->unconfirmed = 0;
    *out_len = n - 16;
    return AXL_OK;
}

/* ---- datagram transport ---------------------------------------------------------- */

int axl_dg_init(axl_datagram *d, axl_transport *t)
{
    if (!d || !t) return AXL_E_ARG;
    /* Datagram counters start at 0 with the transport's keys, so the mode can be
     * entered only once and only before any stream message: a second init would
     * reuse (key, nonce) pairs and reset the replay window (audit 2026-12-19 C1). */
    if (t->dgram || t->send.n || t->recv.n) return AXL_E_STATE;
    if (!t->send.has_k || !t->recv.has_k) return AXL_E_STATE; /* not from a finished handshake (R-C1) */
    memset(d, 0, sizeof *d);
    d->t = t;
    t->dgram = 1;
    return AXL_OK;
}

#define BIT_GET(b, c) (((b)[((c) % AXL_REPLAY_WINDOW) >> 3] >> ((c) & 7)) & 1)
#define BIT_SET(b, c) ((b)[((c) % AXL_REPLAY_WINDOW) >> 3] |= (uint8_t)(1u << ((c) & 7)))
#define BIT_CLR(b, c) ((b)[((c) % AXL_REPLAY_WINDOW) >> 3] &= (uint8_t)~(1u << ((c) & 7)))

int axl_dg_encrypt(axl_datagram *d, const uint8_t *pt, size_t n, uint8_t *out, size_t cap, size_t *out_len)
{
    uint64_t c;
    if (!d || !d->t || !out || !out_len || (!pt && n)) return AXL_E_ARG;
    if (!d->t->send.has_k || !d->t->dgram) return AXL_E_STATE;
    if (d->t->one_way && !d->t->initiator) return AXL_E_STATE;
    if (d->t->unconfirmed) return AXL_E_STATE; /* read the peer's first packet first */
    if (d->send_n >= MAX_NONCE) return AXL_E_NOISE;
    if (n > AXL_MAX_NOISE_MSG - 24) return AXL_E_LIMIT;
    if (cap < n + 24) return AXL_E_SPACE;
    if (overlaps(pt, n, out, n + 24)) return AXL_E_ARG;
    c = d->send_n++;
    for (int i = 0; i < 8; i++) out[i] = (uint8_t)(c >> (56 - 8 * i));
    axl_aead_encrypt(d->t->send.k, c, 0, 0, pt, n, out + 8);
    *out_len = n + 24;
    return AXL_OK;
}

int axl_dg_decrypt(axl_datagram *d, const uint8_t *pkt, size_t n, uint8_t *out, size_t cap, size_t *out_len)
{
    uint64_t c = 0;
    int rc;
    if (!d || !d->t || !pkt || !out_len) return AXL_E_ARG;
    if (!d->t->recv.has_k || !d->t->dgram) return AXL_E_STATE;
    if (d->t->one_way && d->t->initiator) return AXL_E_STATE;
    if (n < 24 || n > AXL_MAX_NOISE_MSG) return AXL_E_LIMIT;
    if (cap < n - 24 || (!out && n > 24)) return AXL_E_SPACE; /* audit C2: no NULL write */
    if (overlaps(pkt, n, out, n - 24)) return AXL_E_ARG;
    for (int i = 0; i < 8; i++) c = c << 8 | pkt[i];
    if (c >= MAX_NONCE) return AXL_E_REPLAY;
    if (d->has_max && c <= d->max &&
        (d->max - c >= AXL_REPLAY_WINDOW || BIT_GET(d->bits, c)))
        return AXL_E_REPLAY;
    rc = axl_aead_decrypt(d->t->recv.k, c, 0, 0, pkt + 8, n - 8, out);
    if (rc) return rc;
    d->t->unconfirmed = 0;
    /* only authenticated packets move the window */
    if (!d->has_max || c > d->max) {
        uint64_t shift = d->has_max ? c - d->max : c + 1;
        if (shift >= AXL_REPLAY_WINDOW) {
            memset(d->bits, 0, sizeof d->bits);
        } else {
            for (uint64_t k = 1; k <= shift; k++) BIT_CLR(d->bits, (d->has_max ? d->max : (uint64_t)0 - 1) + k);
        }
        d->max = c;
        d->has_max = 1;
    }
    BIT_SET(d->bits, c);
    *out_len = n - 24;
    return AXL_OK;
}
