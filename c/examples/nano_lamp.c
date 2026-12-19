/* Nano profile example: a lamp controller that only obeys signed capabilities.
 *
 * The device part (nano_device_*) is what runs on a microcontroller: it is the
 * Noise KK responder, proves its identity with hello, and executes "lamp.set"
 * only if the caller presents a capability chain from the owner that allows it
 * (including the bound on "pct"). Everything uses fixed, caller-owned buffers.
 *
 * On a PC, main() plays the owner's server too, so the whole exchange can be
 * run and read: make -C c example && c/build/nano_lamp
 * Originated by Stijn Mollemans. Apache-2.0. */
#include <stdio.h>
#include <string.h>
#include "axl.h"

/* ------------------------------------------------------------------ device */

typedef struct {
    axl_keypair noise;          /* device Noise static key */
    uint8_t ed_sk[64], ed_pk[32]; /* device Ed25519 identity */
    uint8_t owner_noise[32];    /* paired server's Noise key (KK) */
    uint8_t owner_ed[32];       /* root of trust for capabilities */
    axl_handshake hs;
    axl_transport tr;           /* live session (valid only if have_tr) */
    axl_transport next;         /* new handshake, not yet proven by a hello (valid only if have_next) */
    uint8_t peer_ed[32];
    int have_tr, have_next, have_peer;
    int lamp_pct;
} nano_device;

static uint8_t dev_io[AXL_NANO_MAX + 64];

/* message 1 of KK in, message 2 + encrypted hello out.
 *
 * The new channel goes into d->next and replaces the live one only when the
 * peer proves it is there now by sending a valid hello on it. A recorded
 * message 1 replayed by an attacker therefore cannot cut off the live session
 * (the attacker cannot produce that hello). */
static int nano_device_accept(nano_device *d, const uint8_t *m1, size_t n1,
                              uint8_t *out, size_t cap, size_t *out_len, uint8_t *hello, size_t hcap, size_t *hlen)
{
    size_t pn, n;
    axl_msg early;
    axl_slice none = {0, 0};
    int rc;
    d->have_next = 0;
    axl_wipe(&d->next, sizeof d->next);
    if ((rc = axl_hs_init(&d->hs, AXL_NOISE_KK, 0, &d->noise, d->owner_noise))) return rc;
    if ((rc = axl_hs_read(&d->hs, m1, n1, dev_io, sizeof dev_io, &pn))) return rc;
    if ((rc = axl_accept_early(&early, dev_io, pn, AXL_NANO_MAX))) return rc; /* only hello/discover */
    if ((rc = axl_hs_write(&d->hs, NULL, 0, out, cap, out_len))) return rc;
    if ((rc = axl_hs_split(&d->hs, &d->next))) return rc;
    if ((rc = axl_hello_build(&d->next, d->ed_sk, none, dev_io, sizeof dev_io, &n, AXL_NANO_MAX))) return rc;
    if ((rc = axl_tr_encrypt(&d->next, dev_io, n, hello, hcap, hlen))) return rc;
    d->have_next = 1;
    return AXL_OK;
}

static int reply(nano_device *d, int op, uint64_t id, const uint8_t *body, size_t blen,
                 uint8_t *out, size_t cap, size_t *out_len)
{
    size_t n;
    int rc = axl_msg_simple(op, id, NULL, 0, body, blen, dev_io, sizeof dev_io, &n, AXL_NANO_MAX);
    if (rc) return rc;
    return axl_tr_encrypt(&d->tr, dev_io, n, out, cap, out_len);
}

/* First message on a pending channel: it must be the peer's hello. On success the
 * pending channel becomes the live one and the identity of the old session is gone. */
static int nano_device_promote(nano_device *d, const uint8_t *in, size_t n)
{
    size_t pn;
    axl_msg m;
    uint8_t peer[32];
    axl_transport probe = d->next; /* a failed attempt must not advance the pending nonce */
    int rc;
    if ((rc = axl_tr_decrypt(&probe, in, n, dev_io, sizeof dev_io, &pn)) == AXL_OK &&
        (rc = axl_msg_decode(&m, dev_io, pn, AXL_NANO_MAX)) == AXL_OK &&
        (rc = axl_hello_verify(&probe, &m, d->ed_pk, peer)) == AXL_OK) {
        d->tr = probe;
        memcpy(d->peer_ed, peer, 32);
        d->have_tr = d->have_peer = 1;
        d->have_next = 0;
        axl_wipe(&d->next, sizeof d->next);
    }
    axl_wipe(&probe, sizeof probe);
    return rc;
}

static int deny(nano_device *d, uint64_t id, const char *code, uint8_t *out, size_t cap, size_t *out_len)
{
    uint8_t pairs[64], e[64];
    axl_writer p, q;
    axl_w_init(&p, pairs, sizeof pairs);
    axl_w_str(&p, "code"); axl_w_str(&p, code);
    axl_w_str(&p, "msg"); axl_w_str(&p, "not allowed");
    axl_w_init(&q, e, sizeof e);
    axl_w_map_sorted(&q, pairs, p.len, 2); /* canonical key order */
    if (q.err) return q.err;
    return reply(d, AXL_OP_ERROR, id, e, q.len, out, cap, out_len);
}

/* one encrypted request in, one encrypted response out */
static int nano_device_handle(nano_device *d, const uint8_t *in, size_t n, int64_t now,
                              uint8_t *out, size_t cap, size_t *out_len)
{
    size_t pn, cn;
    axl_msg m;
    axl_slice chain[AXL_MAX_CHAIN], pct;
    axl_item v;
    int rc;
    if (d->have_next && nano_device_promote(d, in, n) == AXL_OK) {
        *out_len = 0;
        return AXL_OK;
    }
    if (!d->have_tr) return AXL_E_STATE; /* no session yet: nothing is decrypted with an unset key */
    if ((rc = axl_tr_decrypt(&d->tr, in, n, dev_io, sizeof dev_io, &pn))) return rc;
    if ((rc = axl_msg_decode(&m, dev_io, pn, AXL_NANO_MAX))) return rc;
    if (m.op == AXL_OP_HELLO) return deny(d, m.id, "unsupported", out, cap, out_len); /* one hello per session */
    if (m.op != AXL_OP_CALL) return deny(d, m.id, "unsupported", out, cap, out_len);
    if (!d->have_peer) return deny(d, m.id, "no-hello", out, cap, out_len);
    if (!(m.fields & AXL_F_CAP) || axl_cap_chain(m.cap, chain, AXL_MAX_CHAIN, &cn))
        return deny(d, m.id, "no-capability", out, cap, out_len);
    if (m.to_is_index || axl_token_verify(chain, cn, d->owner_ed, d->peer_ed, m.op,
                                          (const char *)m.to_text.p, m.to_text.n, m.args, now,
                                          d->ed_pk, NULL))
        return deny(d, m.id, "denied", out, cap, out_len);
    if (m.to_text.n == 8 && memcmp(m.to_text.p, "lamp.set", 8) == 0 &&
        (m.fields & AXL_F_ARGS) &&
        axl_map_get(m.args, "pct", &pct) == AXL_OK && axl_item_of(pct, &v) == AXL_OK && v.type == AXL_T_UINT) {
        uint8_t res[16];
        axl_writer w;
        /* the device checks its own physical range; the token's lim is the owner's extra bound */
        if (v.u > 100) return deny(d, m.id, "invalid_args", out, cap, out_len);
        d->lamp_pct = (int)v.u; /* here the real firmware drives the PWM output */
        axl_w_init(&w, res, sizeof res);
        axl_w_map(&w, 1); axl_w_str(&w, "pct"); axl_w_uint(&w, v.u);
        return reply(d, AXL_OP_RESULT, m.id, res, w.len, out, cap, out_len);
    }
    return deny(d, m.id, "unknown-tool", out, cap, out_len);
}

/* ----------------------------------------------------------- host demo only */
#ifndef AXL_NANO_FIRMWARE
static void seed_of(uint8_t s[32], const char *label) { axl_blake2s(s, (const uint8_t *)label, strlen(label)); }

int main(void)
{
    static nano_device dev;
    axl_keypair srv_noise;
    axl_handshake hs;
    axl_transport tr;
    uint8_t s[32], owner_sk[64], owner_pk[32], agent_sk[64], agent_pk[32];
    uint8_t m1[128], m2[128], hello[256], wire[600], plain[600], tok[400], lim[32], capb[512], args[32];
    size_t n1, n2, hn, n, pn, tn;
    axl_slice none = {0, 0}, l, chain1;
    axl_writer w;
    axl_msg msg;
    const int64_t now = 1800000000;
    int rc, pct_try[2] = {40, 90};

    /* pairing: keys the device stores in flash */
    seed_of(s, "dev-noise"); axl_keypair_from_private(&dev.noise, s);
    seed_of(s, "dev-ed"); axl_ed25519_keypair(dev.ed_sk, dev.ed_pk, s);
    seed_of(s, "srv-noise"); axl_keypair_from_private(&srv_noise, s);
    memcpy(dev.owner_noise, srv_noise.pub, 32);
    seed_of(s, "owner"); axl_ed25519_keypair(owner_sk, owner_pk, s);
    memcpy(dev.owner_ed, owner_pk, 32);
    seed_of(s, "agent"); axl_ed25519_keypair(agent_sk, agent_pk, s);

    /* the server side is the agent: KK initiator */
    axl_hs_init(&hs, AXL_NOISE_KK, 1, &srv_noise, dev.noise.pub);
    rc = axl_hs_write(&hs, NULL, 0, m1, sizeof m1, &n1);
    rc |= nano_device_accept(&dev, m1, n1, m2, sizeof m2, &n2, hello, sizeof hello, &hn);
    rc |= axl_hs_read(&hs, m2, n2, NULL, 0, &pn);
    rc |= axl_hs_split(&hs, &tr);
    rc |= axl_tr_decrypt(&tr, hello, hn, plain, sizeof plain, &pn);
    rc |= axl_msg_decode(&msg, plain, pn, AXL_NANO_MAX);
    rc |= axl_hello_verify(&tr, &msg, agent_pk, s);
    printf("handshake KK: %s, device identity proven: %s\n", rc ? "FAILED" : "ok",
           memcmp(s, dev.ed_pk, 32) == 0 ? "yes" : "no");
    /* our hello */
    axl_hello_build(&tr, agent_sk, none, plain, sizeof plain, &pn, AXL_NANO_MAX);
    axl_tr_encrypt(&tr, plain, pn, wire, sizeof wire, &n);
    rc = nano_device_handle(&dev, wire, n, now, plain, sizeof plain, &pn);
    printf("agent hello accepted by device: %s\n", rc == 0 && dev.have_peer ? "yes" : "no");

    /* the owner grants the agent lamp.set with pct in [0, 60], for this device only */
    axl_w_init(&w, lim, sizeof lim);
    axl_w_map(&w, 1); axl_w_str(&w, "pct"); axl_w_array(&w, 2); axl_w_uint(&w, 0); axl_w_uint(&w, 60);
    l.p = lim; l.n = w.len;
    axl_token_issue(owner_sk, agent_pk, "lamp.set", 1u << AXL_OP_CALL, now + 3600, AXL_NO_NBF,
                    dev.ed_pk, NULL, l, NULL, tok, sizeof tok, &tn);
    chain1.p = tok; chain1.n = tn;
    axl_w_init(&w, capb, sizeof capb);
    axl_w_map(&w, 1); axl_w_str(&w, "chain"); axl_w_array(&w, 1); axl_w_bytes(&w, chain1.p, chain1.n);

    for (int k = 0; k < 2; k++) {
        axl_writer a;
        axl_msg call;
        axl_w_init(&a, args, sizeof args);
        axl_w_map(&a, 1); axl_w_str(&a, "pct"); axl_w_uint(&a, (uint64_t)pct_try[k]);
        axl_msg_init(&call, AXL_OP_CALL, (uint64_t)(10 + k));
        axl_msg_to(&call, "lamp.set");
        call.args.p = args; call.args.n = a.len; call.fields |= AXL_F_ARGS;
        call.cap.p = capb; call.cap.n = w.len; call.fields |= AXL_F_CAP;
        axl_msg_encode(&call, plain, sizeof plain, &pn, AXL_NANO_MAX);
        printf("call lamp.set pct=%d (%u bytes plaintext): ", pct_try[k], (unsigned)pn);
        axl_tr_encrypt(&tr, plain, pn, wire, sizeof wire, &n);
        rc = nano_device_handle(&dev, wire, n, now, wire, sizeof wire, &n);
        if (rc) { printf("device error %s\n", axl_strerror(rc)); continue; }
        axl_tr_decrypt(&tr, wire, n, plain, sizeof plain, &pn);
        axl_msg_decode(&msg, plain, pn, AXL_NANO_MAX);
        printf("%s, lamp now at %d%%\n", axl_op_name(msg.op), dev.lamp_pct);
    }
    printf("device RAM for one session: %u bytes (+ %u bytes I/O buffer)\n",
           (unsigned)sizeof(nano_device), (unsigned)sizeof dev_io);
    return 0;
}
#endif
