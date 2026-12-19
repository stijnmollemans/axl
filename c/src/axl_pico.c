/* Pico profile (SPEC 5.7): an AXL channel for chips that are too small for public-key
 * arithmetic. A 32-byte key is installed once, when the device is paired with its gateway.
 * Every packet is sealed with that key by XChaCha20-Poly1305 (Monocypher's crypto_aead_lock);
 * the 24-byte nonce is: 8 bytes the gateway chose for this session, 8 bytes the device chose
 * for this session, 3 zero bytes, the packet type and a 4-byte counter. Nothing else is
 * computed here: no key derivation, no hash, no curve.
 *
 * What this gives up against the Noise profiles is in the specification and in docs/pico.md:
 * no forward secrecy (the key read out of a chip opens every recording of that chip), no
 * identity by signature, no capability tokens on the device (its gateway checks them).
 * Originated by Stijn Mollemans. Apache-2.0. */
#include "axl_internal.h"
#include "monocypher.h"
#include <string.h>

#define T_OPEN 0x50
#define T_ACCEPT 0x51
#define T_KNOCK 0x52
#define T_DOWN 0x53 /* gateway to device */
#define T_UP 0x54   /* device to gateway */
#define HEAD 5u     /* type + 4-byte counter */
#define AD_LEN 19u

static void put32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16); p[2] = (uint8_t)(v >> 8); p[3] = (uint8_t)v;
}

static uint32_t get32(const uint8_t *p)
{
    return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

static const uint8_t LABEL[10] = {'A', 'X', 'L', '/', '1', ' ', 'p', 'i', 'c', 'o'};

static void make_ad(const axl_pico *p, uint8_t ad[AD_LEN])
{
    memcpy(ad, LABEL, sizeof LABEL);
    ad[10] = AXL_PICO_VERSION;
    memcpy(ad + 11, p->kid, 8);
}

static void make_nonce(uint8_t nonce[24], const uint8_t session[16], uint8_t type, uint32_t counter)
{
    memcpy(nonce, session, 16);
    nonce[16] = nonce[17] = nonce[18] = 0;
    nonce[19] = type;
    put32(nonce + 20, counter);
}

static void seal(const axl_pico *p, const uint8_t session[16], uint8_t type, uint32_t counter,
                 const uint8_t *pt, size_t n, uint8_t *ct, uint8_t mac[16])
{
    uint8_t ad[AD_LEN], nonce[24];
    make_ad(p, ad);
    make_nonce(nonce, session, type, counter);
    crypto_aead_lock(ct, mac, p->key, nonce, ad, AD_LEN, pt, n);
}

/* 0 if the packet is genuine (then the plaintext is in pt), -1 if not (pt untouched) */
static int unseal(const axl_pico *p, const uint8_t session[16], uint8_t type, uint32_t counter,
                  const uint8_t *ct, size_t n, const uint8_t mac[16], uint8_t *pt)
{
    uint8_t ad[AD_LEN], nonce[24];
    make_ad(p, ad);
    make_nonce(nonce, session, type, counter);
    return crypto_aead_unlock(pt, mac, p->key, nonce, ad, AD_LEN, ct, n);
}

static int start(axl_pico *p, const uint8_t kid[AXL_PICO_KID], const uint8_t key[AXL_PICO_KEY])
{
    if (!p || !kid || !key) return AXL_E_ARG;
    memset(p, 0, sizeof *p);
    memcpy(p->kid, kid, AXL_PICO_KID);
    memcpy(p->key, key, AXL_PICO_KEY);
    return AXL_OK;
}

int axl_pico_device(axl_pico *p, const uint8_t kid[AXL_PICO_KID], const uint8_t key[AXL_PICO_KEY],
                    uint32_t boot)
{
    int rc = start(p, kid, key);
    if (rc) return rc;
    p->device = 1;
    p->boot = boot;
    return AXL_OK;
}

int axl_pico_gateway(axl_pico *p, const uint8_t kid[AXL_PICO_KID], const uint8_t key[AXL_PICO_KEY])
{
    return start(p, kid, key);
}

static void head(const axl_pico *p, uint8_t type, uint8_t *out)
{
    out[0] = type;
    out[1] = AXL_PICO_VERSION;
    memcpy(out + 2, p->kid, 8);
}

/* type, version and key id of an opening packet */
static int check_head(const axl_pico *p, uint8_t type, const uint8_t *pkt, size_t n, size_t want)
{
    if (n != want || pkt[0] != type) return AXL_E_NOISE;
    if (pkt[1] != AXL_PICO_VERSION) return AXL_E_UNSUPPORTED;
    if (!axl_ct_equal(pkt + 2, p->kid, 8)) return AXL_E_KEY;
    return AXL_OK;
}

int axl_pico_knock(const axl_pico *p, uint8_t out[AXL_PICO_KNOCK])
{
    if (!p || !out) return AXL_E_ARG;
    if (!p->device) return AXL_E_STATE;
    head(p, T_KNOCK, out);
    return AXL_OK;
}

int axl_pico_is_knock(const axl_pico *p, const uint8_t *pkt, size_t n)
{
    if (!p || !pkt) return AXL_E_ARG;
    return check_head(p, T_KNOCK, pkt, n, AXL_PICO_KNOCK);
}

int axl_pico_open(axl_pico *p, const uint8_t *nonce, uint8_t out[AXL_PICO_OPEN])
{
    if (!p || !out) return AXL_E_ARG;
    if (p->device) return AXL_E_STATE;
    if (nonce) {
        memcpy(p->next, nonce, 8);
    } else {
        int rc = axl_random(p->next, 8);
        if (rc) return rc;
    }
    p->pending = 1;
    head(p, T_OPEN, out);
    memcpy(out + 10, p->next, 8);
    return AXL_OK;
}

int axl_pico_accept(axl_pico *p, const uint8_t *open, size_t n, uint8_t out[AXL_PICO_ACCEPT])
{
    int rc;
    if (!p || !open || !out) return AXL_E_ARG;
    if (!p->device) return AXL_E_STATE;
    if ((rc = check_head(p, T_OPEN, open, n, AXL_PICO_OPEN))) return rc;
    /* The device's half of the nonce must never repeat under this key: boot counter (kept by
     * the application across power cuts) and the number of this offer since the boot. */
    if (p->count == 0xFFFFFFFFu) return AXL_E_LIMIT;
    p->count++;
    memmove(p->next, open + 10, 8); /* open and out may be the same buffer */
    put32(p->next + 8, p->boot);
    put32(p->next + 12, p->count);
    p->pending = 1;
    head(p, T_ACCEPT, out);
    memcpy(out + 10, p->next + 8, 8);
    seal(p, p->next, T_ACCEPT, 0, 0, 0, 0, out + 18); /* proof: the tag of an empty message */
    return AXL_OK;
}

int axl_pico_finish(axl_pico *p, const uint8_t *accept, size_t n)
{
    uint8_t session[16];
    int rc;
    if (!p || !accept) return AXL_E_ARG;
    if (p->device || !p->pending) return AXL_E_STATE;
    if ((rc = check_head(p, T_ACCEPT, accept, n, AXL_PICO_ACCEPT))) return rc;
    memcpy(session, p->next, 8);
    memcpy(session + 8, accept + 10, 8);
    if (unseal(p, session, T_ACCEPT, 0, 0, 0, accept + 18, 0)) return AXL_E_DECRYPT;
    /* A device's half only goes up. One that is not above the last one seen means an answer
     * that arrived late, or a device whose boot counter went back: no session, tell someone. */
    if (memcmp(session + 8, p->seen, 8) <= 0) return AXL_E_REPLAY;
    memcpy(p->seen, session + 8, 8);
    memcpy(p->n, session, 16);
    p->live = 1;
    p->pending = 0;
    p->tx = p->rx = 0;
    return AXL_OK;
}

int axl_pico_live(const axl_pico *p) { return p && p->live; }

/* in place (text exactly 5 bytes into the packet) or no overlap at all */
static int bad_overlap(const uint8_t *text, size_t tn, const uint8_t *pkt, size_t pn)
{
    if (!text || !tn || text == pkt + HEAD) return 0;
    return text < pkt + pn && pkt < text + tn;
}

int axl_pico_seal(axl_pico *p, const uint8_t *pt, size_t n, uint8_t *out, size_t cap, size_t *out_len)
{
    if (!p || !out || !out_len || (!pt && n)) return AXL_E_ARG;
    if (!p->live) return AXL_E_STATE;
    if (n > AXL_PICO_MAX) return AXL_E_LIMIT;
    if (cap < n + AXL_PICO_OVERHEAD) return AXL_E_SPACE;
    if (bad_overlap(pt, n, out, n + AXL_PICO_OVERHEAD)) return AXL_E_ARG;
    if (p->tx == 0xFFFFFFFFu) return AXL_E_LIMIT; /* open a new session */
    p->tx++;
    seal(p, p->n, p->device ? T_UP : T_DOWN, p->tx, pt, n, out + HEAD, out + HEAD + n);
    out[0] = p->device ? T_UP : T_DOWN;
    put32(out + 1, p->tx);
    *out_len = n + AXL_PICO_OVERHEAD;
    return AXL_OK;
}

int axl_pico_unseal(axl_pico *p, const uint8_t *pkt, size_t n, uint8_t *out, size_t cap, size_t *out_len)
{
    uint32_t c;
    uint8_t type;
    size_t tn;
    if (!p || !pkt || !out_len) return AXL_E_ARG;
    if (n < AXL_PICO_OVERHEAD || n > AXL_PICO_MAX + AXL_PICO_OVERHEAD) return AXL_E_LIMIT;
    tn = n - AXL_PICO_OVERHEAD;
    if (cap < tn || (!out && tn)) return AXL_E_SPACE;
    if (bad_overlap(out, tn, pkt, n)) return AXL_E_ARG;
    type = p->device ? T_DOWN : T_UP;
    if (pkt[0] != type) return AXL_E_DECRYPT;
    c = get32(pkt + 1);
    /* Counters only go up: a packet is accepted once, and never after a later one. */
    if (p->live && c > p->rx && !unseal(p, p->n, type, c, pkt + HEAD, tn, pkt + HEAD + tn, out)) {
        p->rx = c;
        *out_len = tn;
        return AXL_OK;
    }
    /* The first genuine packet of an offered session makes it the live one. Until then the
     * old session stays, so a stranger who sends an opening packet cuts nothing off. */
    if (p->device && p->pending && c &&
        !unseal(p, p->next, type, c, pkt + HEAD, tn, pkt + HEAD + tn, out)) {
        memcpy(p->n, p->next, 16);
        p->live = 1;
        p->pending = 0;
        p->tx = 0;
        p->rx = c;
        *out_len = tn;
        return AXL_OK;
    }
    return (p->live && c <= p->rx) ? AXL_E_REPLAY : AXL_E_DECRYPT;
}

size_t axl_sizeof_pico(void) { return sizeof(axl_pico); }
