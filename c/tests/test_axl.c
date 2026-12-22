/* AXL C core tests: replays vectors generated from the Python reference
 * (tests/vectors.h) plus C-specific checks. No dynamic memory, no libm, so it
 * also runs on cross targets under QEMU. Originated by Stijn Mollemans. */
#include <stdio.h>
#include <string.h>
#include "axl.h"
#include "vectors.h"

static int fails = 0, checks = 0;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); } } while (0)
#define N(a) (sizeof(a) / sizeof((a)[0]))

static int eq(const uint8_t *a, size_t an, axl_slice b) { return an == b.n && (an == 0 || memcmp(a, b.p, an) == 0); }

static uint8_t buf[70000], buf2[70000];

static void test_blake(void)
{
    uint8_t h[32];
    for (size_t i = 0; i < N(BLAKE); i++) {
        axl_blake2s(h, BLAKE[i].in.p, BLAKE[i].in.n);
        CHECK(eq(h, 32, BLAKE[i].out));
    }
}

static void test_floats(void)
{
    for (size_t i = 0; i < N(FLOATS); i++) {
        double d;
        uint8_t o[16];
        axl_writer w;
        axl_item it;
        uint64_t b = FLOATS[i].bits;
        memcpy(&d, &b, 8);
        axl_w_init(&w, o, sizeof o);
        axl_w_float(&w, d);
        CHECK(w.err == 0 && eq(o, w.len, FLOATS[i].enc));
        CHECK(axl_cbor_check(FLOATS[i].enc.p, FLOATS[i].enc.n, AXL_CBOR_GENERIC) == AXL_OK);
        CHECK(axl_item_of(FLOATS[i].enc, &it) == AXL_OK && it.type == AXL_T_FLOAT);
        CHECK(memcmp(&it.f, &d, 8) == 0);
    }
}

static void test_messages(void)
{
    int accepted = 0;
    for (size_t i = 0; i < N(MSGS); i++) {
        axl_msg m;
        int rc = axl_msg_decode(&m, MSGS[i].b.p, MSGS[i].b.n, AXL_MAX_PLAINTEXT);
        int rn = axl_msg_decode(&m, MSGS[i].b.p, MSGS[i].b.n, AXL_NANO_MAX);
        if ((rc == AXL_OK) != MSGS[i].ok_full) {
            printf("  message vector %u: C=%d python=%d\n", (unsigned)i, rc, MSGS[i].ok_full);
        }
        CHECK((rc == AXL_OK) == MSGS[i].ok_full);
        CHECK((rn == AXL_OK) == MSGS[i].ok_nano);
        if (rc == AXL_OK) {
            size_t n;
            axl_msg m2;
            accepted++;
            axl_msg_decode(&m, MSGS[i].b.p, MSGS[i].b.n, AXL_MAX_PLAINTEXT);
            CHECK(axl_msg_encode(&m, buf, sizeof buf, &n, AXL_MAX_PLAINTEXT) == AXL_OK);
            CHECK(axl_msg_decode(&m2, buf, n, AXL_MAX_PLAINTEXT) == AXL_OK);
        }
    }
    CHECK(accepted > 20);
}

static void test_encode_examples(void)
{
    uint8_t a[64], p[64];
    size_t n;
    axl_writer w;
    axl_msg m;
    /* {"v":1,"op":"call","id":7,"to":"temp","args":{}} */
    axl_w_init(&w, a, sizeof a); axl_w_map(&w, 0);
    axl_msg_init(&m, AXL_OP_CALL, 7); axl_msg_to(&m, "temp");
    m.args.p = a; m.args.n = w.len; m.fields |= AXL_F_ARGS;
    CHECK(axl_msg_encode(&m, buf, sizeof buf, &n, AXL_NANO_MAX) == AXL_OK && eq(buf, n, ENC[0]));
    /* {"v":1,"op":"result","id":7,"res":{"c":21.5}} */
    axl_w_init(&w, a, sizeof a); axl_w_map(&w, 1); axl_w_str(&w, "c"); axl_w_float(&w, 21.5);
    axl_msg_init(&m, AXL_OP_RESULT, 7); m.res.p = a; m.res.n = w.len; m.fields |= AXL_F_RES;
    CHECK(axl_msg_encode(&m, buf, sizeof buf, &n, AXL_NANO_MAX) == AXL_OK && eq(buf, n, ENC[1]));
    /* {"v":1,"op":"call","id":8,"to":"lamp.set","args":{"on":true,"pct":40}} built unsorted */
    axl_w_init(&w, p, sizeof p);
    axl_w_str(&w, "pct"); axl_w_uint(&w, 40); axl_w_str(&w, "on"); axl_w_bool(&w, 1);
    {
        axl_writer w2;
        axl_w_init(&w2, a, sizeof a);
        axl_w_map_sorted(&w2, p, w.len, 2);
        CHECK(w2.err == 0);
        axl_msg_init(&m, AXL_OP_CALL, 8); axl_msg_to(&m, "lamp.set");
        m.args.p = a; m.args.n = w2.len; m.fields |= AXL_F_ARGS;
    }
    CHECK(axl_msg_encode(&m, buf, sizeof buf, &n, AXL_NANO_MAX) == AXL_OK && eq(buf, n, ENC[2]));
    /* duplicates are refused */
    axl_w_init(&w, p, sizeof p);
    axl_w_str(&w, "on"); axl_w_uint(&w, 1); axl_w_str(&w, "on"); axl_w_uint(&w, 2);
    {
        axl_writer w2;
        axl_w_init(&w2, a, sizeof a);
        axl_w_map_sorted(&w2, p, w.len, 2);
        CHECK(w2.err != 0);
    }
    /* missing required field is refused by the encoder */
    axl_msg_init(&m, AXL_OP_CALL, 1);
    CHECK(axl_msg_encode(&m, buf, sizeof buf, &n, AXL_NANO_MAX) == AXL_E_MSG);
    /* invalid UTF-8 target */
    axl_msg_init(&m, AXL_OP_CALL, 1); axl_msg_to(&m, "\xff");
    CHECK(axl_msg_encode(&m, buf, sizeof buf, &n, AXL_NANO_MAX) != AXL_OK);
}

static void kp(axl_keypair *k, axl_slice priv) { axl_keypair_from_private(k, priv.p); }

static int run_handshake(const vec_noise *v, axl_handshake *hi, axl_handshake *hr, int check_bytes)
{
    axl_keypair si, sr, ei, er;
    int ok = 1;
    kp(&si, v->si); kp(&sr, v->sr); kp(&ei, v->ei); kp(&er, v->er);
    CHECK(axl_hs_init(hi, v->pattern, 1, v->use_si ? &si : NULL, v->pre_r ? sr.pub : NULL) == AXL_OK);
    CHECK(axl_hs_init(hr, v->pattern, 0, v->use_sr ? &sr : NULL, v->pre_i ? si.pub : NULL) == AXL_OK);
    axl_hs_fixed_ephemeral(hi, &ei);
    axl_hs_fixed_ephemeral(hr, &er);
    if (v->psk.n) {
        CHECK(axl_hs_set_psk(hi, v->psk.p) == AXL_OK && axl_hs_set_psk(hr, v->psk.p) == AXL_OK);
    } else {
        CHECK(axl_hs_set_psk(hi, v->si.p) == AXL_E_ARG); /* not a psk pattern */
    }
    if (v->kem_seed.n) {
        CHECK(axl_hs_fixed_kem(hi, v->kem_seed.p, v->kem_m.p) == AXL_OK);
        CHECK(axl_hs_fixed_kem(hr, v->kem_seed.p, v->kem_m.p) == AXL_OK);
    }
    for (int s = 0; s < v->nhs; s++) {
        axl_handshake *a = (s % 2 == 0) ? hi : hr, *b = (s % 2 == 0) ? hr : hi;
        size_t n, pn;
        const uint8_t *pl = check_bytes ? v->pl[s].p : NULL;
        size_t pln = check_bytes ? v->pl[s].n : 0;
        CHECK(axl_hs_read(a, buf, 0, buf2, sizeof buf2, &pn) == AXL_E_STATE); /* not a's turn to read */
        if (axl_hs_write(a, pl, pln, buf, sizeof buf, &n) != AXL_OK) { ok = 0; CHECK(0); break; }
        if (check_bytes) CHECK(eq(buf, n, v->hs[s]));
        if (axl_hs_read(b, buf, n, buf2, sizeof buf2, &pn) != AXL_OK) { ok = 0; CHECK(0); break; }
        CHECK(pn == pln && (pn == 0 || memcmp(buf2, pl, pn) == 0));
    }
    CHECK(axl_hs_done(hi) && axl_hs_done(hr));
    return ok;
}

static void test_noise(void)
{
    for (size_t i = 0; i < N(NOISE); i++) {
        const vec_noise *v = &NOISE[i];
        axl_handshake hi, hr;
        axl_transport ti, tr;
        axl_datagram di, dr;
        size_t n, pn;
        if (v->kem_seed.n && !axl_hybrid_available()) { /* built without AXL_HYBRID */
            CHECK(axl_hs_init(&hi, v->pattern, 1, NULL, NULL) == AXL_E_UNSUPPORTED);
            continue;
        }
        if (!run_handshake(v, &hi, &hr, 1)) continue;
        { /* the ticket to reopen this channel: the same on both sides and as in Python */
            uint8_t ia[48], ra[48];
            int rci = axl_hs_ticket(&hi, ia, ia + 16), rcr = axl_hs_ticket(&hr, ra, ra + 16);
            if (v->nhs == 1) CHECK(rci == AXL_E_STATE && rcr == AXL_E_STATE && v->ticket.n == 0);
            else CHECK(rci == AXL_OK && rcr == AXL_OK && eq(ia, 48, v->ticket) && eq(ra, 48, v->ticket));
        }
        CHECK(axl_hs_split(&hi, &ti) == AXL_OK && axl_hs_split(&hr, &tr) == AXL_OK);
        { uint8_t x[48]; CHECK(axl_hs_ticket(&hi, x, x + 16) == AXL_E_STATE); } /* gone after the split */
        CHECK(axl_hs_split(&hi, &ti) == AXL_E_STATE);
        CHECK(eq(ti.hh, 32, v->hh) && eq(tr.hh, 32, v->hh));
        for (int k = 0; k < v->ntm; k++) {
            axl_transport *a = v->tm[k].dir == 0 ? &ti : &tr, *b = v->tm[k].dir == 0 ? &tr : &ti;
            CHECK(axl_tr_encrypt(a, v->tm[k].pt.p, v->tm[k].pt.n, buf, sizeof buf, &n) == AXL_OK);
            CHECK(eq(buf, n, v->tm[k].ct));
            CHECK(axl_tr_decrypt(b, buf, n, buf2, sizeof buf2, &pn) == AXL_OK && eq(buf2, pn, v->tm[k].pt));
        }
        /* a tampered message fails and does not advance the nonce */
        if (v->ntm > 0) {
            CHECK(axl_tr_encrypt(&ti, (const uint8_t *)"x", 1, buf, sizeof buf, &n) == AXL_OK);
            buf[0] ^= 1;
            CHECK(axl_tr_decrypt(&tr, buf, n, buf2, sizeof buf2, &pn) == AXL_E_DECRYPT);
            buf[0] ^= 1;
            CHECK(axl_tr_decrypt(&tr, buf, n, buf2, sizeof buf2, &pn) == AXL_OK);
        }
        if (v->nhs == 1) { /* one-way: responder cannot send, initiator cannot receive */
            CHECK(axl_tr_encrypt(&tr, (const uint8_t *)"x", 1, buf, sizeof buf, &n) == AXL_E_STATE);
            CHECK(axl_tr_decrypt(&ti, buf, 17, buf2, sizeof buf2, &pn) == AXL_E_STATE);
        }
        /* stream mode used: datagram mode refused (shared keys) */
        CHECK(axl_dg_init(&di, &ti) == AXL_E_STATE);

        /* datagram mode on a fresh channel */
        if (!run_handshake(v, &hi, &hr, 0)) continue;
        axl_hs_split(&hi, &ti); axl_hs_split(&hr, &tr);
        CHECK(axl_dg_init(&di, &ti) == AXL_OK && axl_dg_init(&dr, &tr) == AXL_OK);
        {
            static uint8_t pk[4][64];
            size_t pkn[4];
            for (int k = 0; k < 4; k++) {
                char t[16];
                snprintf(t, sizeof t, "dgram %d", k);
                CHECK(axl_dg_encrypt(&di, (const uint8_t *)t, strlen(t), pk[k], sizeof pk[k], &pkn[k]) == AXL_OK);
                CHECK(eq(pk[k], pkn[k], v->dg[k]));
            }
            CHECK(axl_dg_decrypt(&dr, pk[2], pkn[2], buf2, sizeof buf2, &pn) == AXL_OK);
            CHECK(axl_dg_decrypt(&dr, pk[0], pkn[0], buf2, sizeof buf2, &pn) == AXL_OK && pn == 7 && buf2[6] == '0');
            CHECK(axl_dg_decrypt(&dr, pk[2], pkn[2], buf2, sizeof buf2, &pn) == AXL_E_REPLAY);
            CHECK(axl_dg_decrypt(&dr, pk[3], pkn[3], buf2, sizeof buf2, &pn) == AXL_OK);
            pk[1][10] ^= 1;
            CHECK(axl_dg_decrypt(&dr, pk[1], pkn[1], buf2, sizeof buf2, &pn) == AXL_E_DECRYPT);
            pk[1][10] ^= 1;
            CHECK(axl_dg_decrypt(&dr, pk[1], pkn[1], buf2, sizeof buf2, &pn) == AXL_OK);
            CHECK(axl_dg_decrypt(&dr, pk[1], pkn[1], buf2, sizeof buf2, &pn) == AXL_E_REPLAY);
            CHECK(axl_tr_encrypt(&ti, (const uint8_t *)"x", 1, buf, sizeof buf, &n) == AXL_E_STATE);
        }
    }
}

/* One handshake with fresh random keys; returns 1 if both sides end with the same keys. */
static int live_handshake(int pattern, const uint8_t *psk_i, const uint8_t *psk_r, int damage_step, size_t damage_at)
{
    static uint8_t m[3000], pl[64];
    axl_handshake hi, hr;
    axl_transport ti, tr;
    axl_keypair si, sr;
    size_t n, pn;
    if (axl_keypair_generate(&si) || axl_keypair_generate(&sr)) return -1;
    if (axl_hs_init(&hi, pattern, 1, &si, sr.pub) || axl_hs_init(&hr, pattern, 0, &sr, si.pub)) return -1;
    if (psk_i) axl_hs_set_psk(&hi, psk_i);
    if (psk_r) axl_hs_set_psk(&hr, psk_r);
    for (int s = 0; !axl_hs_done(&hi) || !axl_hs_done(&hr); s++) {
        axl_handshake *a = (s % 2 == 0) ? &hi : &hr, *b = (s % 2 == 0) ? &hr : &hi;
        int rc = axl_hs_write(a, (const uint8_t *)"hi", 2, m, sizeof m, &n);
        if (rc) return rc;
        if (s == damage_step && damage_at < n) m[damage_at] ^= 0x10;
        rc = axl_hs_read(b, m, n, pl, sizeof pl, &pn);
        if (rc) return rc;
        if (pn != 2 || pl[0] != 'h') return -1;
    }
    if (axl_hs_split(&hi, &ti) || axl_hs_split(&hr, &tr)) return -1;
    if (axl_tr_encrypt(&ti, (const uint8_t *)"ok", 2, m, sizeof m, &n)) return -1;
    return axl_tr_decrypt(&tr, m, n, pl, sizeof pl, &pn) == AXL_OK && pn == 2 ? 1 : 0;
}

/* Pre-shared key and hybrid patterns: what the vectors cannot show. */
/* Reopening a channel with a ticket (SPEC 5.8): full handshake, ticket, NNpsk2. */
static int reopen(const uint8_t id[16], const uint8_t key_i[32], const uint8_t key_r[32],
                  uint8_t next_id[16], uint8_t next_key[32])
{
    static uint8_t m[128], pl[64];
    axl_handshake hi, hr;
    axl_transport ti, tr;
    uint8_t rid[16], rkey[32];
    size_t n, pn;
    int ok;
    if (axl_hs_init(&hi, AXL_NOISE_NNPSK2, 1, NULL, NULL) || axl_hs_init(&hr, AXL_NOISE_NNPSK2, 0, NULL, NULL)) return -1;
    if (axl_hs_set_psk(&hi, key_i)) return -1;
    if (axl_hs_write(&hi, id, 16, m, sizeof m, &n) || n != 64) return -1;       /* e, then the ticket id */
    if (axl_hs_read(&hr, m, n, pl, sizeof pl, &pn) || pn != 16 || memcmp(pl, id, 16)) return -1;
    if (axl_hs_write(&hr, 0, 0, m, sizeof m, &n) != AXL_E_STATE) return -1;     /* no key chosen yet */
    if (axl_hs_init(&hr, AXL_NOISE_NNPSK2, 0, NULL, NULL)) return -1;           /* a failed handshake starts again */
    if (axl_hs_write(&hi, 0, 0, m, sizeof m, &n) != AXL_E_STATE) return -1;     /* not the initiator's turn */
    if (axl_hs_init(&hi, AXL_NOISE_NNPSK2, 1, NULL, NULL) || axl_hs_set_psk(&hi, key_i)) return -1;
    if (axl_hs_write(&hi, id, 16, m, sizeof m, &n) || axl_hs_read(&hr, m, n, pl, sizeof pl, &pn)) return -1;
    if (axl_hs_set_psk(&hr, key_r)) return -1;                                  /* looked up by the id */
    if (axl_hs_write(&hr, 0, 0, m, sizeof m, &n) || n != 48) return -1;
    if (axl_hs_read(&hi, m, n, pl, sizeof pl, &pn)) return 0;                   /* another key: refused here */
    if (axl_hs_ticket(&hi, next_id, next_key) || axl_hs_ticket(&hr, rid, rkey)) return -1;
    if (memcmp(next_id, rid, 16) || memcmp(next_key, rkey, 32)) return -1;
    if (axl_hs_split(&hi, &ti) || axl_hs_split(&hr, &tr)) return -1;
    /* the responder sends nothing until the initiator's first message has shown the key */
    if (axl_tr_encrypt(&tr, (const uint8_t *)"x", 1, m, sizeof m, &n) != AXL_E_STATE) return -1;
    if (axl_tr_encrypt(&ti, (const uint8_t *)"ping", 4, m, sizeof m, &n)) return -1;
    ok = axl_tr_decrypt(&tr, m, n, pl, sizeof pl, &pn) == AXL_OK && pn == 4 && memcmp(pl, "ping", 4) == 0;
    if (axl_tr_encrypt(&tr, (const uint8_t *)"pong", 4, m, sizeof m, &n)) return -1;
    return ok && axl_tr_decrypt(&ti, m, n, pl, sizeof pl, &pn) == AXL_OK && pn == 4;
}

static void test_reopen(void)
{
    static const int FULL[5] = {AXL_NOISE_XX, AXL_NOISE_IK, AXL_NOISE_KK, AXL_NOISE_XXPSK3, AXL_NOISE_XXHFS};
    static uint8_t m[1400], pl[64];
    uint8_t psk[32];
    memset(psk, 0x5a, 32);
    for (int f = 0; f < 5; f++) {
        axl_handshake hi, hr;
        axl_keypair si, sr;
        uint8_t id[16], key[32], id2[16], key2[32], id3[16], key3[32], bad[32];
        size_t n, pn;
        int rc = 0;
        if (FULL[f] == AXL_NOISE_XXHFS && !axl_hybrid_available()) continue;
        CHECK(axl_keypair_generate(&si) == AXL_OK && axl_keypair_generate(&sr) == AXL_OK);
        CHECK(axl_hs_init(&hi, FULL[f], 1, &si, sr.pub) == AXL_OK && axl_hs_init(&hr, FULL[f], 0, &sr, si.pub) == AXL_OK);
        (void)axl_hs_set_psk(&hi, psk); (void)axl_hs_set_psk(&hr, psk);
        CHECK(axl_hs_ticket(&hi, id, key) == AXL_E_STATE); /* not before the handshake is done */
        for (int s = 0; !rc && (!axl_hs_done(&hi) || !axl_hs_done(&hr)); s++) {
            axl_handshake *a = (s % 2 == 0) ? &hi : &hr, *b = (s % 2 == 0) ? &hr : &hi;
            rc = axl_hs_write(a, 0, 0, m, sizeof m, &n);
            if (!rc) rc = axl_hs_read(b, m, n, pl, sizeof pl, &pn);
        }
        CHECK(rc == AXL_OK);
        CHECK(axl_hs_ticket(&hi, id, key) == AXL_OK && axl_hs_ticket(&hr, id2, key2) == AXL_OK);
        CHECK(memcmp(id, id2, 16) == 0 && memcmp(key, key2, 32) == 0);
        /* reopen, and reopen again with the ticket the reopened channel gave */
        CHECK(reopen(id, key, key2, id2, key2) == 1);
        CHECK(memcmp(id, id2, 16) != 0 && memcmp(key, key2, 32) != 0);
        CHECK(reopen(id2, key2, key2, id3, key3) == 1);
        CHECK(memcmp(id3, id2, 16) != 0 && memcmp(key3, key2, 32) != 0);
        /* an old or a wrong key opens nothing */
        CHECK(reopen(id3, key, key3, id2, key2) == 0);
        memcpy(bad, key3, 32); bad[31] ^= 1;
        CHECK(reopen(id3, bad, key3, id2, key2) == 0);
    }
    { /* the key is refused by patterns without one, and NULL arguments are errors */
        axl_handshake h;
        uint8_t id[16], key[32];
        CHECK(axl_hs_ticket(NULL, id, key) == AXL_E_ARG);
        CHECK(axl_hs_init(&h, AXL_NOISE_NNPSK2, 1, NULL, NULL) == AXL_OK);
        CHECK(axl_hs_ticket(&h, NULL, key) == AXL_E_ARG && axl_hs_ticket(&h, id, key) == AXL_E_STATE);
    }
}

static void test_psk_and_hybrid(void)
{
    static const int PSK[6] = {AXL_NOISE_NPSK0, AXL_NOISE_KPSK0, AXL_NOISE_NNPSK0, AXL_NOISE_KKPSK0,
                               AXL_NOISE_IKPSK2, AXL_NOISE_XXPSK3};
    static const int HFS[4] = {AXL_NOISE_NNHFS, AXL_NOISE_KKHFS, AXL_NOISE_IKHFS, AXL_NOISE_XXHFS};
    uint8_t k1[32], k2[32], rs[32], coins[64];
    size_t n, pn;
    memset(k1, 0x11, 32); memset(k2, 0x22, 32); memset(coins, 0x33, 64);
    for (int i = 0; i < 6; i++) {
        CHECK(live_handshake(PSK[i], k1, k1, -1, 0) == 1);
        /* another key on one side: the handshake fails, or (one-way patterns end after one
         * message) no later than the first message */
        CHECK(live_handshake(PSK[i], k1, k2, -1, 0) != 1);
        /* no key set: refused before anything is sent or accepted */
        CHECK(live_handshake(PSK[i], NULL, k1, -1, 0) == AXL_E_STATE);
        CHECK(live_handshake(PSK[i], k1, NULL, -1, 0) == AXL_E_STATE || i >= 4);
    }
    CHECK(live_handshake(AXL_NOISE_IKPSK2, k1, NULL, -1, 0) == AXL_E_STATE);
    CHECK(live_handshake(AXL_NOISE_XXPSK3, k1, NULL, -1, 0) == AXL_E_STATE);
    {   /* XXpsk3: the responder picks the key once it knows who is calling */
        axl_handshake hi, hr;
        axl_keypair si, sr;
        CHECK(axl_keypair_generate(&si) == AXL_OK && axl_keypair_generate(&sr) == AXL_OK);
        CHECK(axl_hs_init(&hi, AXL_NOISE_XXPSK3, 1, &si, NULL) == AXL_OK);
        CHECK(axl_hs_init(&hr, AXL_NOISE_XXPSK3, 0, &sr, NULL) == AXL_OK);
        CHECK(axl_hs_set_psk(&hi, k2) == AXL_OK);
        CHECK(axl_hs_remote_static(&hr, rs) == AXL_E_STATE);
        /* 16 bytes more than XX: the (empty) payload of the first message is now encrypted */
        CHECK(axl_hs_write(&hi, 0, 0, buf, sizeof buf, &n) == AXL_OK && n == 48);
        CHECK(axl_hs_read(&hr, buf, n, buf2, sizeof buf2, &pn) == AXL_OK);
        CHECK(axl_hs_write(&hr, 0, 0, buf, sizeof buf, &n) == AXL_OK && n == 96);
        CHECK(axl_hs_read(&hi, buf, n, buf2, sizeof buf2, &pn) == AXL_OK);
        CHECK(axl_hs_write(&hi, 0, 0, buf, sizeof buf, &n) == AXL_OK && n == 64); /* same size as XX */
        /* the key is mixed in at the end of the message, after the static key has been read */
        CHECK(axl_hs_read(&hr, buf, n, buf2, sizeof buf2, &pn) == AXL_E_STATE);
        CHECK(axl_hs_set_psk(&hr, k2) == AXL_E_STATE); /* a failed handshake stays failed */
    }
    if (!axl_hybrid_available()) {
        axl_handshake hs;
        for (int i = 0; i < 4; i++) CHECK(axl_hs_init(&hs, HFS[i], 1, NULL, NULL) == AXL_E_UNSUPPORTED);
        CHECK(axl_hs_fixed_kem(&hs, coins, k1) == AXL_E_UNSUPPORTED);
        return;
    }
    for (int i = 0; i < 4; i++) {
        CHECK(live_handshake(HFS[i], NULL, NULL, -1, 0) == 1);
        /* one flipped bit in the ML-KEM public key (first message) or in the ciphertext (second) */
        CHECK(live_handshake(HFS[i], NULL, NULL, 0, 600) < 0);
        CHECK(live_handshake(HFS[i], NULL, NULL, 1, 600) < 0);
        CHECK(live_handshake(HFS[i], k1, k1, -1, 0) == 1); /* set_psk is refused, the handshake is unaffected */
    }
    {   /* NNhfs sends the ML-KEM public key in clear: a key with a coefficient >= q is refused
         * (FIPS 203 modulus check), and nothing is encapsulated to it */
        axl_handshake hi, hr;
        CHECK(axl_hs_init(&hi, AXL_NOISE_NNHFS, 1, NULL, NULL) == AXL_OK);
        CHECK(axl_hs_init(&hr, AXL_NOISE_NNHFS, 0, NULL, NULL) == AXL_OK);
        CHECK(axl_hs_write(&hi, 0, 0, buf, sizeof buf, &n) == AXL_OK && n == 32 + AXL_MLKEM_PUB);
        buf[32] = 0xFF; buf[33] |= 0x0F; /* first coefficient = 4095 */
        CHECK(axl_hs_read(&hr, buf, n, buf2, sizeof buf2, &pn) == AXL_E_KEY);
        CHECK(axl_hs_write(&hr, 0, 0, buf, sizeof buf, &n) == AXL_E_STATE);
    }
    {   /* sizes: XXhfs = 1216, 1200, 64 bytes; too small a buffer is an error, not an overflow */
        axl_handshake hi, hr;
        axl_keypair si, sr;
        CHECK(axl_keypair_generate(&si) == AXL_OK && axl_keypair_generate(&sr) == AXL_OK);
        CHECK(axl_hs_init(&hi, AXL_NOISE_XXHFS, 1, &si, NULL) == AXL_OK);
        CHECK(axl_hs_init(&hr, AXL_NOISE_XXHFS, 0, &sr, NULL) == AXL_OK);
        CHECK(axl_hs_write(&hi, 0, 0, buf, 1215, &n) == AXL_E_SPACE);
        CHECK(axl_hs_init(&hi, AXL_NOISE_XXHFS, 1, &si, NULL) == AXL_OK);
        CHECK(axl_hs_write(&hi, 0, 0, buf, sizeof buf, &n) == AXL_OK && n == 1216);
        CHECK(axl_hs_read(&hr, buf, n, buf2, sizeof buf2, &pn) == AXL_OK);
        CHECK(axl_hs_write(&hr, 0, 0, buf, sizeof buf, &n) == AXL_OK && n == 32 + 1088 + 16 + 48 + 16);
        CHECK(axl_hs_read(&hi, buf, n - 1, buf2, sizeof buf2, &pn) != AXL_OK); /* truncated */
    }
}

/* Replay window against a model, with counters forged by encrypting at chosen positions. */
static void test_replay_window(void)
{
    axl_handshake hi, hr;
    axl_transport ti, tr;
    axl_datagram di, dr;
    size_t n, pn;
    const vec_noise *v = &NOISE[2]; /* NN */
    static const uint64_t seq[] = {5, 3, 5, 2000, 2050, 3, 2049, 4097, 2050, 2049, 4096, 4095, 2048, 2049, 10000, 7953, 7952, 7954};
    static const int expect[] = {1, 1, 0, 1, 1, 0, 1, 1, 0, 0, 1, 1, 0, 0, 1, 1, 0, 1};
    run_handshake(v, &hi, &hr, 0);
    axl_hs_split(&hi, &ti); axl_hs_split(&hr, &tr);
    axl_dg_init(&di, &ti); axl_dg_init(&dr, &tr);
    for (size_t k = 0; k < N(seq); k++) {
        di.send_n = seq[k];
        CHECK(axl_dg_encrypt(&di, (const uint8_t *)"p", 1, buf, sizeof buf, &n) == AXL_OK);
        int ok = axl_dg_decrypt(&dr, buf, n, buf2, sizeof buf2, &pn) == AXL_OK;
        if (ok != expect[k]) printf("  window step %u counter %llu: got %d\n", (unsigned)k, (unsigned long long)seq[k], ok);
        CHECK(ok == expect[k]);
    }
    di.send_n = 0xFFFFFFFFFFFFFFFFull;
    CHECK(axl_dg_encrypt(&di, (const uint8_t *)"p", 1, buf, sizeof buf, &n) == AXL_E_NOISE);
}

static void test_hello(void)
{
    axl_keypair si, sr, ei, er;
    axl_handshake hi, hr;
    axl_transport ti, tr;
    uint8_t edi_sk[64], edi_pk[32], edr_sk[64], edr_pk[32], peer[32];
    size_t n, pn;
    axl_msg m;
    axl_slice none = {0, 0};
    kp(&si, HELLO.si); kp(&sr, HELLO.sr); kp(&ei, HELLO.ei); kp(&er, HELLO.er);
    axl_ed25519_keypair(edi_sk, edi_pk, HELLO.edi.p);
    axl_ed25519_keypair(edr_sk, edr_pk, HELLO.edr.p);
    axl_hs_init(&hi, AXL_NOISE_KK, 1, &si, sr.pub);
    axl_hs_init(&hr, AXL_NOISE_KK, 0, &sr, si.pub);
    axl_hs_fixed_ephemeral(&hi, &ei);
    axl_hs_fixed_ephemeral(&hr, &er);
    CHECK(axl_hs_write(&hi, NULL, 0, buf, sizeof buf, &n) == AXL_OK);
    CHECK(axl_hs_read(&hr, buf, n, NULL, 0, &pn) == AXL_OK);
    CHECK(axl_hs_write(&hr, NULL, 0, buf, sizeof buf, &n) == AXL_OK);
    CHECK(axl_hs_read(&hi, buf, n, NULL, 0, &pn) == AXL_OK);
    axl_hs_split(&hi, &ti); axl_hs_split(&hr, &tr);
    /* C builds exactly the bytes Python builds (Ed25519 is deterministic) */
    CHECK(axl_hello_build(&ti, edi_sk, none, buf2, sizeof buf2, &pn, AXL_NANO_MAX) == AXL_OK);
    CHECK(eq(buf2, pn, HELLO.plain_i));
    CHECK(axl_tr_encrypt(&ti, buf2, pn, buf, sizeof buf, &n) == AXL_OK && eq(buf, n, HELLO.hello_i));
    CHECK(axl_hello_build(&tr, edr_sk, none, buf2, sizeof buf2, &pn, AXL_NANO_MAX) == AXL_OK);
    CHECK(eq(buf2, pn, HELLO.plain_r));
    /* verify the Python-made hellos */
    CHECK(axl_tr_decrypt(&tr, HELLO.hello_i.p, HELLO.hello_i.n, buf2, sizeof buf2, &pn) == AXL_OK);
    CHECK(axl_msg_decode(&m, buf2, pn, AXL_NANO_MAX) == AXL_OK);
    CHECK(axl_hello_verify(&tr, &m, edr_pk, peer) == AXL_OK && memcmp(peer, edi_pk, 32) == 0);
    CHECK(axl_hello_verify(&tr, &m, edi_pk, peer) == AXL_E_HELLO);  /* reflection: carries "our" key */
    CHECK(axl_hello_verify(&ti, &m, edr_pk, peer) == AXL_E_HELLO);  /* wrong role */
    CHECK(axl_tr_decrypt(&ti, HELLO.hello_r.p, HELLO.hello_r.n, buf2, sizeof buf2, &pn) == AXL_OK);
    CHECK(axl_msg_decode(&m, buf2, pn, AXL_NANO_MAX) == AXL_OK);
    CHECK(axl_hello_verify(&ti, &m, edi_pk, peer) == AXL_OK && memcmp(peer, edr_pk, 32) == 0);
    buf2[pn - 1] ^= 1; /* last byte is inside the signature */
    CHECK(axl_msg_decode(&m, buf2, pn, AXL_NANO_MAX) == AXL_OK);
    CHECK(axl_hello_verify(&ti, &m, edi_pk, peer) == AXL_E_HELLO);
    /* early data policy */
    CHECK(axl_accept_early(&m, HELLO.plain_i.p, HELLO.plain_i.n, AXL_NANO_MAX) == AXL_OK);
    CHECK(axl_accept_early(&m, ENC[0].p, ENC[0].n, AXL_NANO_MAX) == AXL_E_EARLY);
    CHECK(axl_accept_early(&m, NULL, 0, AXL_NANO_MAX) == AXL_OK && m.op == 0xFF);
}

static void test_tokens(void)
{
    for (size_t i = 0; i < N(TOKENS); i++) {
        const vec_token *t = &TOKENS[i];
        int rc = axl_token_verify(t->chain, (size_t)t->n, t->root.p, t->holder.p, t->op, t->target,
                                  strlen(t->target), t->args, t->now, t->verifier.n ? t->verifier.p : NULL, NULL);
        if ((rc == AXL_OK) != t->ok) printf("  token vector %u: C=%d python=%d\n", (unsigned)i, rc, t->ok);
        CHECK((rc == AXL_OK) == t->ok);
    }
}

/* hot paths (assembly where built) must match the portable C versions exactly */
int axl_ct_equal_c(const uint8_t *a, const uint8_t *b, size_t n);
size_t axl_ascii_prefix_c(const uint8_t *s, size_t n);
int axl_utf8_valid(const uint8_t *s, size_t n);
int axl_utf8_valid_c(const uint8_t *s, size_t n);

static void test_hot_paths(void)
{
    static uint8_t a[300], b[300];
    uint32_t x = 12345;
    for (size_t i = 0; i < sizeof a; i++) { x = x * 1103515245u + 12345u; a[i] = (uint8_t)((x >> 16) & 0x7F); }
    memcpy(b, a, sizeof a);
    for (size_t off = 0; off < 16; off++) {
        for (size_t n = 0; n + off <= 140; n++) {
            CHECK(axl_ct_equal(a + off, b + off, n) == axl_ct_equal_c(a + off, b + off, n));
            CHECK(axl_ct_equal(a + off, b + off, n) == 1);
            if (n) {
                size_t pos = (n * 7 + off) % n;
                b[off + pos] ^= (uint8_t)(1u << (n % 8));
                CHECK(axl_ct_equal(a + off, b + off, n) == 0);
                b[off + pos] ^= (uint8_t)(1u << (n % 8));
                a[off + pos] |= 0x80; /* non-ASCII at pos */
                CHECK(axl_utf8_valid(a + off, n) == axl_utf8_valid_c(a + off, n));
                a[off + pos] &= 0x7F;
            }
            CHECK(axl_utf8_valid(a + off, n) == 1);
        }
    }
#ifdef AXL_ASM
    {
        size_t axl_ascii_prefix_asm(const uint8_t *s, size_t n);
        int axl_ct_equal_asm(const uint8_t *p, const uint8_t *q, size_t n);
        for (size_t off = 0; off < 16; off++)
            for (size_t n = 0; n + off <= 140; n++)
                for (size_t pos = 0; pos <= n; pos += 3) {
                    if (pos < n) a[off + pos] |= 0x80;
                    CHECK(axl_ascii_prefix_asm(a + off, n) == axl_ascii_prefix_c(a + off, n));
                    if (pos < n) a[off + pos] &= 0x7F;
                    CHECK(axl_ct_equal_asm(a + off, b + off, n) == 1);
                }
    }
#endif
}

static int test_rng(void *ctx, uint8_t *out, size_t n)
{
    static uint32_t x = 2463534242u; /* NOT secure: tests only */
    (void)ctx;
    while (n--) { x ^= x << 13; x ^= x >> 17; x ^= x << 5; *out++ = (uint8_t)x; }
    return 0;
}

/* C-issued tokens are byte-identical to Python-issued ones */
static void test_token_issue(void)
{
    uint8_t seed[32], sk[64], pk[32], dseed[32], dsk[64], dpk[32], aseed[32], ask[64], apk[32], nce[12], lim[32];
    uint8_t tok[600];
    size_t n;
    axl_writer w;
    axl_slice l;
    for (int i = 0; i < 12; i++) nce[i] = (uint8_t)i;
    axl_blake2s(seed, (const uint8_t *)"owner", 5);
    axl_blake2s(aseed, (const uint8_t *)"agent", 5);
    axl_blake2s(dseed, (const uint8_t *)"device", 6);
    axl_ed25519_keypair(sk, pk, seed);
    axl_ed25519_keypair(ask, apk, aseed);
    axl_ed25519_keypair(dsk, dpk, dseed);
    axl_w_init(&w, lim, sizeof lim);
    axl_w_map(&w, 1); axl_w_str(&w, "pct"); axl_w_array(&w, 2); axl_w_uint(&w, 0); axl_w_uint(&w, 60);
    l.p = lim; l.n = w.len;
    /* TOKENS[0] is the root token: owner -> agent, "lamp.*", call+sub, NOW+3600, rsc device */
    CHECK(axl_token_issue(sk, apk, "lamp.*", (1u << AXL_OP_CALL) | (1u << AXL_OP_SUB), 1800000000LL + 3600,
                          AXL_NO_NBF, dpk, nce, l, NULL, tok, sizeof tok, &n) == AXL_OK);
    CHECK(eq(tok, n, TOKENS[0].chain[0]));
    {   /* and the delegated token from TOKENS[17] (agent -> sub, "lamp.set", call, pct 10..50) */
        uint8_t sseed[32], ssk[64], spk[32];
        axl_blake2s(sseed, (const uint8_t *)"sub", 3);
        axl_ed25519_keypair(ssk, spk, sseed);
        axl_w_init(&w, lim, sizeof lim);
        axl_w_map(&w, 1); axl_w_str(&w, "pct"); axl_w_array(&w, 2); axl_w_uint(&w, 10); axl_w_uint(&w, 50);
        l.n = w.len;
        CHECK(axl_token_issue(ask, spk, "lamp.set", 1u << AXL_OP_CALL, 1800000000LL + 1800, AXL_NO_NBF, dpk, nce, l,
                              &TOKENS[0].chain[0], tok, sizeof tok, &n) == AXL_OK);
        CHECK(TOKENS[17].n == 2 && eq(tok, n, TOKENS[17].chain[1]));
    }
}

static void test_misc(void)
{
    size_t n, used;
    axl_slice s;
    uint8_t a[8], k1[32], k2[32];
    CHECK(axl_frame((const uint8_t *)"abc", 3, buf, sizeof buf, &n) == AXL_OK && n == 5 && buf[1] == 3);
    CHECK(axl_unframe(buf, 4, &s, &used) == AXL_E_SPACE);
    CHECK(axl_unframe(buf, 5, &s, &used) == AXL_OK && s.n == 3 && used == 5);
    memset(k1, 7, 32); memcpy(k2, k1, 32);
    CHECK(axl_ct_equal(k1, k2, 32) == 1);
    for (int i = 0; i < 32; i++) {
        k2[i] ^= 0x80;
        CHECK(axl_ct_equal(k1, k2, 32) == 0);
        k2[i] ^= 0x80;
    }
    CHECK(axl_ct_equal(k1, k2, 0) == 1);
    if (axl_random(a, sizeof a) == AXL_E_RNG) { /* bare metal: no OS source; register one */
        printf("  no OS random source: using the test generator\n");
        axl_set_random(test_rng, NULL);
    }
    CHECK(axl_random(a, sizeof a) == AXL_OK);
    CHECK(axl_cbor_check((const uint8_t *)"\x63\xe2\x82\xac", 4, AXL_CBOR_GENERIC) == AXL_OK); /* euro sign */
    CHECK(axl_cbor_check((const uint8_t *)"\x63\xed\xa0\x80", 4, AXL_CBOR_GENERIC) != AXL_OK); /* surrogate */
    CHECK(axl_cbor_check((const uint8_t *)"\x62\xc0\x80", 3, AXL_CBOR_GENERIC) != AXL_OK);     /* overlong */
}


/* Audit 2026-12-19 regressions (docs/audits/2026-12-19-internal-audit.md). */
static void test_audit_2026_12_19(void)
{
    axl_handshake hi, hr;
    axl_transport ti, tr;
    axl_datagram d1, d2, dr;
    size_t n, n2, pn;
    static uint8_t p1[64], p2[64];
    const vec_noise *v = &NOISE[2]; /* NN */

    /* C1: datagram mode can be entered only once per transport. A second init
     * would restart the counter at 0 under the same key (nonce reuse). */
    run_handshake(v, &hi, &hr, 0);
    axl_hs_split(&hi, &ti); axl_hs_split(&hr, &tr);
    CHECK(axl_dg_init(&d1, &ti) == AXL_OK);
    CHECK(axl_dg_encrypt(&d1, (const uint8_t *)"PIN=1234", 8, p1, sizeof p1, &n) == AXL_OK);
    CHECK(axl_dg_init(&d2, &ti) == AXL_E_STATE);
    CHECK(axl_dg_init(&d1, &ti) == AXL_E_STATE);
    /* receiver side: a second window would accept replays */
    CHECK(axl_dg_init(&dr, &tr) == AXL_OK);
    CHECK(axl_dg_decrypt(&dr, p1, n, buf2, sizeof buf2, &pn) == AXL_OK);
    CHECK(axl_dg_init(&dr, &tr) == AXL_E_STATE);
    CHECK(axl_dg_decrypt(&dr, p1, n, buf2, sizeof buf2, &pn) == AXL_E_REPLAY);

    /* C2: NULL output with a non-empty datagram is refused, not written to */
    CHECK(axl_dg_encrypt(&d1, (const uint8_t *)"abc", 3, p2, sizeof p2, &n2) == AXL_OK);
    CHECK(axl_dg_decrypt(&dr, p2, n2, NULL, sizeof buf2, &pn) == AXL_E_SPACE);
    CHECK(axl_dg_decrypt(&dr, p2, n2, buf2, sizeof buf2, &pn) == AXL_OK && pn == 3);

    /* C3: handshake read in place (payload == msg) with the payload at an
     * offset (after the 32-byte ephemeral key) gives the right plaintext. */
    {
        axl_keypair si, sr;
        static uint8_t io[256];
        kp(&si, v->si); kp(&sr, v->sr);
        CHECK(axl_hs_init(&hi, AXL_NOISE_N, 1, NULL, sr.pub) == AXL_OK);
        CHECK(axl_hs_init(&hr, AXL_NOISE_N, 0, &sr, NULL) == AXL_OK);
        CHECK(axl_hs_write(&hi, (const uint8_t *)"in place payload, longer than one block of sixty-four bytes......", 66,
                           io, sizeof io, &n) == AXL_OK);
        CHECK(axl_hs_read(&hr, io, n, io, sizeof io, &pn) == AXL_OK);
        CHECK(pn == 66 && memcmp(io, "in place payload, longer than one block of sixty-four bytes......", 66) == 0);
    }

    /* C4: a target that is a byte string used to change into an empty text when it was sent on.
     * Since 1.0 a target is text (SPEC 3), so such a message is refused; likewise a time, a token
     * that is text, and untrusted text in the place of the arguments. */
    {
        static const uint8_t text[] = {0xA4, 0x00, 0x01, 0x01, 0x03, 0x02, 0x08, 0x03, 0x63, 'a', '.', 'b'};
        static const uint8_t bytes[] = {0xA4, 0x00, 0x01, 0x01, 0x03, 0x02, 0x08, 0x03, 0x43, 'a', '.', 'b'};
        static const uint8_t time_to[] = {0xA4, 0x00, 0x01, 0x01, 0x03, 0x02, 0x08, 0x03, 0xC1, 0x18, 0x64};
        static const uint8_t cap_text[] = {0xA5, 0x00, 0x01, 0x01, 0x03, 0x02, 0x08, 0x03, 0x61, 'a',
                                           0x04, 0xA1, 0x61, 'h', 0x61, 'x'};
        static const uint8_t cap_bytes[] = {0xA5, 0x00, 0x01, 0x01, 0x03, 0x02, 0x08, 0x03, 0x61, 'a',
                                            0x04, 0xA1, 0x61, 'h', 0x41, 'x'};
        static const uint8_t args_text[] = {0xA5, 0x00, 0x01, 0x01, 0x03, 0x02, 0x08, 0x03, 0x61, 'a',
                                            0x05, 0xD9, 0xA3, 0x48, 0x61, 'x'};
        axl_msg m;
        CHECK(axl_msg_decode(&m, text, sizeof text, AXL_NANO_MAX) == AXL_OK && m.to_text.n == 3);
        CHECK(axl_msg_decode(&m, bytes, sizeof bytes, AXL_NANO_MAX) == AXL_E_MSG);
        CHECK(axl_msg_decode(&m, time_to, sizeof time_to, AXL_NANO_MAX) == AXL_E_MSG);
        CHECK(axl_msg_decode(&m, cap_text, sizeof cap_text, AXL_NANO_MAX) == AXL_E_MSG);
        CHECK(axl_msg_decode(&m, cap_bytes, sizeof cap_bytes, AXL_NANO_MAX) == AXL_OK);
        CHECK(axl_msg_decode(&m, args_text, sizeof args_text, AXL_NANO_MAX) == AXL_E_MSG);
    }
    /* C5: empty text from a NULL pointer is valid and not undefined behaviour */
    {
        axl_writer w;
        axl_w_init(&w, buf, sizeof buf);
        axl_w_text(&w, NULL, 0);
        CHECK(w.err == 0 && w.len == 1 && buf[0] == 0x60);
    }
}


/* Audit round 2 regressions (docs/audits/2026-12-19-internal-audit-round-2.md). */
static void test_audit_round2(void)
{
    axl_handshake hi, hr;
    axl_transport ti, tr, zero;
    axl_datagram d;
    size_t n, pn;
    const vec_noise *v = &NOISE[2]; /* NN */
    axl_keypair si, sr, other;
    axl_slice none = {0, 0};

    /* R-C1: a transport that did not come from a finished handshake is refused
     * everywhere; it used to encrypt with the all-zero key. */
    memset(&zero, 0, sizeof zero);
    CHECK(axl_tr_encrypt(&zero, (const uint8_t *)"x", 1, buf, sizeof buf, &n) == AXL_E_STATE);
    CHECK(axl_tr_decrypt(&zero, buf, 17, buf2, sizeof buf2, &pn) == AXL_E_STATE);
    CHECK(axl_dg_init(&d, &zero) == AXL_E_STATE);
    {
        uint8_t sk[64], pk[32], seed[32] = {1};
        axl_msg m;
        static const uint8_t hello[] = {0xA3, 0x00, 0x01, 0x01, 0x00, 0x02, 0x00};
        axl_ed25519_keypair(sk, pk, seed);
        CHECK(axl_hello_build(&zero, sk, none, buf, sizeof buf, &n, AXL_NANO_MAX) == AXL_E_STATE);
        CHECK(axl_msg_decode(&m, hello, sizeof hello, AXL_NANO_MAX) == AXL_OK);
        CHECK(axl_hello_verify(&zero, &m, pk, buf2) == AXL_E_STATE);
    }

    /* R-C3: huge lengths are a limit error, not a wrapped size check */
    run_handshake(v, &hi, &hr, 0);
    axl_hs_split(&hi, &ti); axl_hs_split(&hr, &tr);
    CHECK(axl_tr_encrypt(&ti, buf2, (size_t)-1, buf, 128, &n) == AXL_E_LIMIT);
    CHECK(axl_tr_encrypt(&ti, buf2, (size_t)-8, buf, 128, &n) == AXL_E_LIMIT);
    CHECK(axl_frame(buf2, 10, buf, 1, &n) == AXL_E_SPACE);
    CHECK(axl_dg_init(&d, &ti) == AXL_OK);
    CHECK(axl_dg_encrypt(&d, buf2, (size_t)-1, buf, 128, &n) == AXL_E_LIMIT);
    CHECK(axl_dg_encrypt(&d, buf2, (size_t)-20, buf, 128, &n) == AXL_E_LIMIT);
    kp(&si, v->si); kp(&sr, v->sr);
    CHECK(axl_hs_init(&hi, AXL_NOISE_N, 1, NULL, sr.pub) == AXL_OK);
    CHECK(axl_hs_write(&hi, buf2, (size_t)-15, buf, 128, &n) == AXL_E_LIMIT);

    /* R-C6: a remote static key given for XX is a pin */
    kp(&other, v->ei);
    CHECK(axl_hs_init(&hi, AXL_NOISE_XX, 1, &si, other.pub) == AXL_OK); /* expects `other`, gets sr */
    CHECK(axl_hs_init(&hr, AXL_NOISE_XX, 0, &sr, NULL) == AXL_OK);
    CHECK(axl_hs_write(&hi, NULL, 0, buf, sizeof buf, &n) == AXL_OK);
    CHECK(axl_hs_read(&hr, buf, n, NULL, 0, &pn) == AXL_OK);
    CHECK(axl_hs_write(&hr, NULL, 0, buf, sizeof buf, &n) == AXL_OK);
    CHECK(axl_hs_read(&hi, buf, n, NULL, 0, &pn) == AXL_E_KEY);
    CHECK(axl_hs_write(&hi, NULL, 0, buf, sizeof buf, &n) == AXL_E_STATE); /* failed for good */
    /* R-C13: a failed handshake keeps no key material */
    {
        static const axl_keypair blank;
        CHECK(memcmp(&hi.s, &blank, sizeof blank) == 0 && memcmp(&hi.e, &blank, sizeof blank) == 0);
    }
    CHECK(axl_hs_init(&hi, AXL_NOISE_XX, 1, &si, sr.pub) == AXL_OK);     /* the right pin works */
    CHECK(axl_hs_init(&hr, AXL_NOISE_XX, 0, &sr, si.pub) == AXL_OK);
    CHECK(axl_hs_write(&hi, NULL, 0, buf, sizeof buf, &n) == AXL_OK && axl_hs_read(&hr, buf, n, NULL, 0, &pn) == AXL_OK);
    CHECK(axl_hs_write(&hr, NULL, 0, buf, sizeof buf, &n) == AXL_OK && axl_hs_read(&hi, buf, n, NULL, 0, &pn) == AXL_OK);
    CHECK(axl_hs_write(&hi, NULL, 0, buf, sizeof buf, &n) == AXL_OK && axl_hs_read(&hr, buf, n, NULL, 0, &pn) == AXL_OK);
    CHECK(axl_hs_done(&hi) && axl_hs_done(&hr));

    /* R-C4, R-C5, R-C10: token verification */
    {
        uint8_t osk[64], opk[32], hsk[64], hpk[32], seed[32], tok[400], lim[32];
        size_t tn;
        axl_writer w;
        axl_slice l, chain, args;
        static const uint8_t ok_args[] = {0xA1, 0x63, 'p', 'c', 't', 0x18, 0x5A};      /* {"pct": 90} */
        static const uint8_t long_args[] = {0xA1, 0x63, 'p', 'c', 't', 0x19, 0x00, 0x5A}; /* not shortest form */
        static const uint8_t arr_args[] = {0x81, 0x18, 0x5A};                            /* [90] */
        memset(seed, 3, 32); axl_ed25519_keypair(osk, opk, seed);
        memset(seed, 4, 32); axl_ed25519_keypair(hsk, hpk, seed);
        axl_w_init(&w, lim, sizeof lim);
        axl_w_map(&w, 1); axl_w_str(&w, "pct"); axl_w_array(&w, 2); axl_w_uint(&w, 0); axl_w_uint(&w, 60);
        l.p = lim; l.n = w.len;
        CHECK(axl_token_issue(osk, hpk, "lamp.set", 1u << AXL_OP_CALL, 2000, AXL_NO_NBF, NULL, NULL, l, NULL,
                              tok, sizeof tok, &tn) == AXL_OK);
        chain.p = tok; chain.n = tn;
        args.p = ok_args; args.n = sizeof ok_args;
        CHECK(axl_token_verify(&chain, 1, opk, hpk, AXL_OP_CALL, "lamp.set", 8, args, 1000, NULL, NULL) == AXL_E_TOKEN);
        args.p = long_args; args.n = sizeof long_args; /* used to count as "pct absent" */
        CHECK(axl_token_verify(&chain, 1, opk, hpk, AXL_OP_CALL, "lamp.set", 8, args, 1000, NULL, NULL) == AXL_E_TOKEN);
        args.p = arr_args; args.n = sizeof arr_args;
        CHECK(axl_token_verify(&chain, 1, opk, hpk, AXL_OP_CALL, "lamp.set", 8, args, 1000, NULL, NULL) == AXL_E_TOKEN);
        CHECK(axl_token_verify(&chain, 1, opk, hpk, AXL_OP_CALL, "lamp.set", 8, none, 1000, NULL, NULL) == AXL_OK);
        CHECK(axl_token_verify(&chain, 1, opk, hpk, AXL_OP_CALL, "lamp.set", 8, none, -1, NULL, NULL) == AXL_E_TOKEN);
        CHECK(axl_token_verify(&chain, 1, opk, hpk, AXL_OP_CALL, "", 0, none, 1000, NULL, NULL) == AXL_E_TOKEN);
        /* a "*" token covers the empty target; no target at all (NULL) is a mistake of the caller */
        CHECK(axl_token_issue(osk, hpk, "*", 1u << AXL_OP_CALL, 2000, AXL_NO_NBF, NULL, NULL, none, NULL,
                              tok, sizeof tok, &tn) == AXL_OK);
        chain.n = tn;
        CHECK(axl_token_verify(&chain, 1, opk, hpk, AXL_OP_CALL, "", 0, none, 1000, NULL, NULL) == AXL_OK);
        CHECK(axl_token_verify(&chain, 1, opk, hpk, AXL_OP_CALL, NULL, 0, none, 1000, NULL, NULL) == AXL_E_ARG);
    }

    /* R-C7: meta.seq helper for one-way reports */
    {
        static const uint8_t ev5[] = {0xA5, 0x00, 0x01, 0x01, 0x07, 0x02, 0x00, 0x06, 0x01,
                                      0x08, 0xA1, 0x63, 's', 'e', 'q', 0x05};
        static const uint8_t ev0[] = {0xA4, 0x00, 0x01, 0x01, 0x07, 0x02, 0x00, 0x06, 0x01};
        axl_msg m;
        uint64_t next = 0;
        CHECK(axl_msg_decode(&m, ev5, sizeof ev5, AXL_NANO_MAX) == AXL_OK);
        CHECK(axl_seq_accept(&next, &m) == AXL_OK && next == 6);
        CHECK(axl_seq_accept(&next, &m) == AXL_E_REPLAY);
        CHECK(axl_msg_decode(&m, ev0, sizeof ev0, AXL_NANO_MAX) == AXL_OK);
        CHECK(axl_seq_accept(&next, &m) == AXL_E_MSG);
    }

    /* R-C10: NULL with zero length is defined behaviour */
    {
        axl_writer w;
        axl_w_init(&w, buf, sizeof buf);
        axl_w_map_sorted(&w, NULL, 0, 0);
        CHECK(w.err == 0 && w.len == 1 && buf[0] == 0xA0);
        axl_w_init(&w, buf, sizeof buf);
        axl_w_map_sorted(&w, NULL, 0, 1);
        CHECK(w.err != 0);
        CHECK(axl_hs_init(&hr, AXL_NOISE_NN, 0, NULL, NULL) == AXL_OK);
        CHECK(axl_hs_read(&hr, NULL, 0, NULL, 0, &pn) == AXL_E_NOISE);
    }
}

/* Audit of 2026-12-19 on compaction (docs/audits/2026-12-19-compaction-audit.md), C side. */
typedef struct { uint8_t want[32]; uint8_t key[32]; int calls; int saw_rs; int refuse; } psk_book;

static int psk_lookup(void *ctx, const uint8_t *rs, uint8_t psk[AXL_PSK_LEN])
{
    psk_book *b = (psk_book *)ctx;
    b->calls++;
    b->saw_rs = rs != NULL;
    if (b->refuse) return -1;
    if (rs && memcmp(rs, b->want, 32) != 0) return -1; /* a peer we hold no key for */
    memcpy(psk, b->key, AXL_PSK_LEN);
    return 0;
}

static int drive(axl_handshake *hi, axl_handshake *hr)
{
    static uint8_t m[1400], pl[64];
    size_t n, pn;
    int rc = 0;
    for (int s = 0; !rc && s < 4 && (!axl_hs_done(hi) || !axl_hs_done(hr)); s++) {
        axl_handshake *a = (s % 2 == 0) ? hi : hr, *b = (s % 2 == 0) ? hr : hi;
        rc = axl_hs_write(a, 0, 0, m, sizeof m, &n);
        if (!rc) rc = axl_hs_read(b, m, n, pl, sizeof pl, &pn);
    }
    return rc;
}

static void test_audit_compaction(void)
{
    static uint8_t m[1400], pl[64];
    axl_handshake hi, hr;
    axl_transport t;
    axl_keypair si, sr, other;
    uint8_t key[32], zero[32];
    size_t n, pn;
    memset(key, 0x6b, 32); memset(zero, 0, 32);
    CHECK(axl_keypair_generate(&si) == AXL_OK && axl_keypair_generate(&sr) == AXL_OK &&
          axl_keypair_generate(&other) == AXL_OK);

    /* T-C1: an application built with another AXL_HYBRID setting has another sizeof(axl_handshake).
     * That is refused before a single byte is written (it used to run past the caller's memory). */
    {
        static uint8_t guard[sizeof(axl_handshake) + 64];
        size_t i, same = 1;
        memset(guard, 0xa5, sizeof guard);
        CHECK(axl_hs_init_sized((axl_handshake *)(void *)guard, sizeof(axl_handshake) - 8, AXL_NOISE_NN, 1, NULL, NULL)
              == AXL_E_BUILD);
        CHECK(axl_hs_init_sized((axl_handshake *)(void *)guard, 416, AXL_NOISE_NN, 1, NULL, NULL)
              == (sizeof(axl_handshake) == 416 ? AXL_OK : AXL_E_BUILD));
        if (sizeof(axl_handshake) != 416) {
            for (i = 0; i < sizeof guard; i++) same &= guard[i] == 0xa5;
            CHECK(same);
        }
        CHECK(axl_hs_init_sized(&hi, sizeof hi, AXL_NOISE_NN, 1, NULL, NULL) == AXL_OK);
        CHECK(axl_sizeof_handshake() == sizeof(axl_handshake));
        CHECK(strcmp(axl_strerror(AXL_E_BUILD), axl_strerror(AXL_E_STATE)) != 0);
    }

    /* T-C6: a handshake that could not be set up answers AXL_E_STATE to everything after it,
     * and a state that never went through axl_hs_init does not index the pattern tables. */
    CHECK(axl_hs_init(&hi, AXL_PATTERN_COUNT, 1, NULL, NULL) == AXL_E_ARG);
    CHECK(axl_hs_write(&hi, 0, 0, m, sizeof m, &n) == AXL_E_STATE);
    CHECK(axl_hs_read(&hi, m, 32, pl, sizeof pl, &pn) == AXL_E_STATE);
    CHECK(axl_hs_set_psk(&hi, key) == AXL_E_STATE && axl_hs_split(&hi, &t) == AXL_E_STATE);
    CHECK(axl_hs_init(&hi, -1, 1, NULL, NULL) == AXL_E_ARG && axl_hs_write(&hi, 0, 0, m, sizeof m, &n) == AXL_E_STATE);
    CHECK(axl_hs_init(&hi, AXL_NOISE_KK, 1, NULL, NULL) == AXL_E_ARG); /* KK without keys */
    CHECK(axl_hs_write(&hi, 0, 0, m, sizeof m, &n) == AXL_E_STATE);
    CHECK(axl_hs_init(&hi, AXL_NOISE_KK, 1, &si, NULL) == AXL_E_ARG);
    CHECK(axl_hs_write(&hi, 0, 0, m, sizeof m, &n) == AXL_E_STATE);
    if (!axl_hybrid_available()) {
        CHECK(axl_hs_init(&hi, AXL_NOISE_XXHFS, 1, &si, NULL) == AXL_E_UNSUPPORTED);
        CHECK(axl_hs_write(&hi, 0, 0, m, sizeof m, &n) == AXL_E_STATE);
    }
    CHECK(axl_hs_init(&hi, AXL_NOISE_NN, 1, NULL, NULL) == AXL_OK);
    hi.pattern = 200; /* overwritten state */
    CHECK(axl_hs_write(&hi, 0, 0, m, sizeof m, &n) == AXL_E_STATE);
    CHECK(axl_hs_read(&hi, m, 32, pl, sizeof pl, &pn) == AXL_E_STATE);
    CHECK(axl_hs_set_psk(&hi, key) == AXL_E_STATE && axl_hs_set_psk_fn(&hi, psk_lookup, NULL) == AXL_E_STATE);
    hi.done = 1;
    CHECK(axl_hs_split(&hi, &t) == AXL_E_STATE);
    CHECK(axl_hs_init(&hi, AXL_NOISE_NN, 1, NULL, NULL) == AXL_OK);
    hi.step = 7; /* past the last message of the pattern */
    CHECK(axl_hs_write(&hi, 0, 0, m, sizeof m, &n) == AXL_E_STATE);
    CHECK(axl_hs_read(&hi, m, 32, pl, sizeof pl, &pn) == AXL_E_STATE);

    /* T-C8: once the key is mixed in it is wiped from the state and cannot be set again. */
    CHECK(axl_hs_init(&hi, AXL_NOISE_NNPSK0, 1, NULL, NULL) == AXL_OK && axl_hs_set_psk(&hi, key) == AXL_OK);
    CHECK(memcmp(hi.psk, key, 32) == 0);
    CHECK(axl_hs_write(&hi, 0, 0, m, sizeof m, &n) == AXL_OK);
    CHECK(memcmp(hi.psk, zero, 32) == 0);
    CHECK(axl_hs_set_psk(&hi, key) == AXL_E_STATE && axl_hs_set_psk_fn(&hi, psk_lookup, NULL) == AXL_E_STATE);
    CHECK(axl_hs_init(&hi, AXL_NOISE_NN, 1, NULL, NULL) == AXL_OK);
    CHECK(axl_hs_set_psk_fn(&hi, psk_lookup, NULL) == AXL_E_ARG); /* not a psk pattern */
    CHECK(axl_hs_set_psk_fn(NULL, psk_lookup, NULL) == AXL_E_ARG && axl_hs_set_psk_fn(&hi, NULL, NULL) == AXL_E_ARG);

    /* T-C4: a device chooses the key per peer. In XXpsk3 and IKpsk2 the responder learns who is
     * calling during the handshake; the function gets that static key and gives the key, or refuses. */
    {
        static const int PER_PEER[2] = {AXL_NOISE_XXPSK3, AXL_NOISE_IKPSK2};
        for (int i = 0; i < 2; i++) {
            psk_book book;
            memset(&book, 0, sizeof book);
            memcpy(book.want, si.pub, 32); memcpy(book.key, key, 32);
            CHECK(axl_hs_init(&hi, PER_PEER[i], 1, &si, sr.pub) == AXL_OK && axl_hs_set_psk(&hi, key) == AXL_OK);
            CHECK(axl_hs_init(&hr, PER_PEER[i], 0, &sr, NULL) == AXL_OK);
            CHECK(axl_hs_set_psk_fn(&hr, psk_lookup, &book) == AXL_OK);
            CHECK(drive(&hi, &hr) == AXL_OK && axl_hs_done(&hi) && axl_hs_done(&hr));
            CHECK(book.calls == 1 && book.saw_rs == 1);
            CHECK(memcmp(hi.h, hr.h, 32) == 0 && memcmp(hr.psk, zero, 32) == 0);
            /* a caller we hold no key for: refused with AXL_E_KEY, and the handshake is over */
            memset(&book, 0, sizeof book);
            memcpy(book.want, si.pub, 32); memcpy(book.key, key, 32);
            CHECK(axl_hs_init(&hi, PER_PEER[i], 1, &other, sr.pub) == AXL_OK && axl_hs_set_psk(&hi, key) == AXL_OK);
            CHECK(axl_hs_init(&hr, PER_PEER[i], 0, &sr, NULL) == AXL_OK);
            CHECK(axl_hs_set_psk_fn(&hr, psk_lookup, &book) == AXL_OK);
            CHECK(drive(&hi, &hr) == AXL_E_KEY && book.calls == 1 && !axl_hs_done(&hr));
            CHECK(axl_hs_write(&hr, 0, 0, m, sizeof m, &n) == AXL_E_STATE);
            CHECK(axl_hs_split(&hr, &t) == AXL_E_STATE);
            /* the wrong key for the right peer fails like any wrong key */
            memset(&book, 0, sizeof book);
            memcpy(book.want, si.pub, 32); memset(book.key, 0x01, 32);
            CHECK(axl_hs_init(&hi, PER_PEER[i], 1, &si, sr.pub) == AXL_OK && axl_hs_set_psk(&hi, key) == AXL_OK);
            CHECK(axl_hs_init(&hr, PER_PEER[i], 0, &sr, NULL) == AXL_OK);
            CHECK(axl_hs_set_psk_fn(&hr, psk_lookup, &book) == AXL_OK);
            CHECK(drive(&hi, &hr) != AXL_OK);
        }
        {   /* where the peer has no static key (NNpsk0) the function is asked without one;
             * a key set with axl_hs_set_psk wins and the function is not asked at all */
            psk_book book;
            memset(&book, 0, sizeof book);
            memcpy(book.key, key, 32);
            CHECK(axl_hs_init(&hi, AXL_NOISE_NNPSK0, 1, NULL, NULL) == AXL_OK && axl_hs_set_psk(&hi, key) == AXL_OK);
            CHECK(axl_hs_init(&hr, AXL_NOISE_NNPSK0, 0, NULL, NULL) == AXL_OK);
            CHECK(axl_hs_set_psk_fn(&hr, psk_lookup, &book) == AXL_OK);
            CHECK(drive(&hi, &hr) == AXL_OK && book.calls == 1 && book.saw_rs == 0);
            book.calls = 0; book.refuse = 1;
            CHECK(axl_hs_init(&hi, AXL_NOISE_NNPSK0, 1, NULL, NULL) == AXL_OK && axl_hs_set_psk(&hi, key) == AXL_OK);
            CHECK(axl_hs_init(&hr, AXL_NOISE_NNPSK0, 0, NULL, NULL) == AXL_OK);
            CHECK(axl_hs_set_psk_fn(&hr, psk_lookup, &book) == AXL_OK && axl_hs_set_psk(&hr, key) == AXL_OK);
            CHECK(drive(&hi, &hr) == AXL_OK && book.calls == 0);
            CHECK(axl_hs_init(&hi, AXL_NOISE_NNPSK0, 1, NULL, NULL) == AXL_OK && axl_hs_set_psk(&hi, key) == AXL_OK);
            CHECK(axl_hs_init(&hr, AXL_NOISE_NNPSK0, 0, NULL, NULL) == AXL_OK);
            CHECK(axl_hs_set_psk_fn(&hr, psk_lookup, &book) == AXL_OK);
            CHECK(drive(&hi, &hr) == AXL_E_KEY && book.calls == 1);
        }
    }

    /* T-C11: a payload that cannot fit in a Noise message is refused before any arithmetic. */
    CHECK(axl_hs_init(&hi, AXL_NOISE_NN, 1, NULL, NULL) == AXL_OK);
    CHECK(axl_hs_write(&hi, m, AXL_MAX_NOISE_MSG - 31u, m, sizeof m, &n) == AXL_E_LIMIT);
    CHECK(axl_hs_write(&hi, 0, 0, m, sizeof m, &n) == AXL_OK); /* the refusal did not use up the turn */

    /* T-P2 on the C side: a token cannot be padded to any size with a long "nce". */
    {
        static uint8_t pairs[400], tok[400], chain_buf[400];
        uint8_t seed[32], sk[64], pk[32], sig[64], filler[33];
        axl_slice none = {0, 0};
        memset(filler, 0x77, sizeof filler);
        axl_blake2s(seed, (const uint8_t *)"owner", 5);
        axl_ed25519_keypair(sk, pk, seed);
        for (size_t len = 32; len <= 33; len++) {
            axl_writer w, b;
            axl_slice one;
            axl_w_init(&w, pairs, sizeof pairs);
            axl_w_str(&w, "iss"); axl_w_bytes(&w, pk, 32);
            axl_w_str(&w, "aud"); axl_w_bytes(&w, si.pub, 32);
            axl_w_str(&w, "to"); axl_w_str(&w, "lamp.*");
            axl_w_str(&w, "ops"); axl_w_array(&w, 1); axl_w_str(&w, "call");
            axl_w_str(&w, "exp"); axl_w_int(&w, 1800003600LL);
            axl_w_str(&w, "nce"); axl_w_bytes(&w, filler, len);
            axl_w_init(&b, tok, sizeof tok);
            axl_w_map_sorted(&b, pairs, w.len, 6);
            axl_ed25519_sign(sig, sk, tok, b.len);
            axl_w_str(&w, "sig"); axl_w_bytes(&w, sig, 64);
            axl_w_init(&b, chain_buf, sizeof chain_buf);
            axl_w_map_sorted(&b, pairs, w.len, 7);
            CHECK(!w.err && !b.err);
            one.p = chain_buf; one.n = b.len;
            CHECK(axl_token_verify(&one, 1, pk, si.pub, AXL_OP_CALL, "lamp.set", 8, none, 1800000000LL, NULL, NULL)
                  == (len <= 32 ? AXL_OK : AXL_E_TOKEN));
        }
    }
}

/* ---- Pico profile (SPEC 5.7) -------------------------------------------------- */

#define PICO_FREEZER_FIRMWARE
#include "../examples/pico_freezer.c"
#include "monocypher.h"

static void pico_pair(axl_pico *g, axl_pico *d, uint32_t boot)
{
    uint8_t kid[8], key[32], o[AXL_PICO_OPEN], a[AXL_PICO_ACCEPT], gn[8];
    memset(kid, 0xA1, 8); memset(key, 0xB2, 32); memset(gn, (int)boot, 8);
    CHECK(axl_pico_gateway(g, kid, key) == AXL_OK && axl_pico_device(d, kid, key, boot) == AXL_OK);
    CHECK(axl_pico_open(g, gn, o) == AXL_OK && axl_pico_accept(d, o, sizeof o, a) == AXL_OK);
    CHECK(axl_pico_finish(g, a, sizeof a) == AXL_OK && axl_pico_live(g) && !axl_pico_live(d));
}

static void test_pico(void)
{
    static uint8_t pkt[200], out[200], keep[200];
    axl_pico g, d, g2, snap;
    uint8_t o[AXL_PICO_OPEN], a[AXL_PICO_ACCEPT], a2[AXL_PICO_ACCEPT], k[AXL_PICO_KNOCK], gn[8];
    size_t n, n2, on;

    /* the vendored XChaCha20-Poly1305 is the published one (draft-irtf-cfrg-xchacha-03, A.3.1) */
    crypto_aead_lock(buf, buf + XCHACHA.pt.n, XCHACHA.key.p, XCHACHA.nonce.p, XCHACHA.ad.p, XCHACHA.ad.n,
                     XCHACHA.pt.p, XCHACHA.pt.n);
    CHECK(eq(buf, XCHACHA.pt.n + 16, XCHACHA.ct));

    /* every packet byte for byte as the Python reference makes it, in both roles */
    for (size_t i = 0; i < N(PICO); i++) {
        const vec_pico *v = &PICO[i];
        if (v->session == 1) {
            CHECK(axl_pico_gateway(&g, v->kid.p, v->key.p) == AXL_OK);
            CHECK(axl_pico_device(&d, v->kid.p, v->key.p, v->boot) == AXL_OK);
        }
        CHECK(axl_pico_open(&g, v->gn.p, o) == AXL_OK && eq(o, sizeof o, v->open));
        CHECK(axl_pico_accept(&d, o, sizeof o, a) == AXL_OK && eq(a, sizeof a, v->accept));
        CHECK(axl_pico_finish(&g, a, sizeof a) == AXL_OK);
        for (int j = 0; j < 6; j++) {
            const vec_pmsg *q = &v->m[j];
            axl_pico *from = q->up ? &d : &g, *to = q->up ? &g : &d;
            CHECK(axl_pico_seal(from, q->pt.p, q->pt.n, pkt, sizeof pkt, &n) == AXL_OK && eq(pkt, n, q->pkt));
            CHECK(axl_pico_unseal(to, q->pkt.p, q->pkt.n, out, sizeof out, &on) == AXL_OK && eq(out, on, q->pt));
            CHECK(axl_pico_unseal(to, q->pkt.p, q->pkt.n, out, sizeof out, &on) == AXL_E_REPLAY);
        }
    }

    /* the example device answers every packet exactly as the Python model of it does */
    {
        static freezer f;
        static uint8_t in[AXL_PICO_MAX + AXL_PICO_OVERHEAD], back[AXL_PICO_MAX + AXL_PICO_OVERHEAD];
        CHECK(freezer_start(&f, PICO_FREEZER.kid.p, PICO_FREEZER.key.p, PICO_FREEZER.boot) == AXL_OK);
        memcpy(in, PICO_FREEZER.open.p, PICO_FREEZER.open.n);
        freezer_handle(&f, in, PICO_FREEZER.open.n, back, sizeof back, &n);
        CHECK(eq(back, n, PICO_FREEZER.accept));
        for (size_t i = 0; i < N(PICO_FREEZER.step); i++) {
            memcpy(in, PICO_FREEZER.step[i].in.p, PICO_FREEZER.step[i].in.n);
            freezer_handle(&f, in, PICO_FREEZER.step[i].in.n, back, sizeof back, &n);
            CHECK(eq(back, n, PICO_FREEZER.step[i].out));
        }
        CHECK(f.alarm_c == -300);
        memcpy(in, PICO_FREEZER.step[1].in.p, PICO_FREEZER.step[1].in.n); /* a recorded "set the alarm" */
        freezer_handle(&f, in, PICO_FREEZER.step[1].in.n, back, sizeof back, &n);
        CHECK(n == 0 && f.alarm_c == -300);
    }

    /* wrong order, wrong side */
    pico_pair(&g, &d, 5);
    CHECK(axl_pico_seal(&d, (const uint8_t *)"x", 1, pkt, sizeof pkt, &n) == AXL_E_STATE); /* not proven yet */
    CHECK(axl_pico_open(&d, NULL, o) == AXL_E_STATE && axl_pico_accept(&g, o, sizeof o, a) == AXL_E_STATE);
    CHECK(axl_pico_finish(&d, a, sizeof a) == AXL_E_STATE);
    CHECK(axl_pico_gateway(&g2, g.kid, g.key) == AXL_OK && axl_pico_finish(&g2, a, sizeof a) == AXL_E_STATE);
    CHECK(axl_pico_seal(&g2, (const uint8_t *)"x", 1, pkt, sizeof pkt, &n) == AXL_E_STATE);
    CHECK(axl_pico_knock(&g, k) == AXL_E_STATE && axl_pico_knock(&d, k) == AXL_OK);
    CHECK(axl_pico_is_knock(&g, k, sizeof k) == AXL_OK && axl_pico_is_knock(&g, k, 9) == AXL_E_NOISE);
    k[5] ^= 1;
    CHECK(axl_pico_is_knock(&g, k, sizeof k) == AXL_E_KEY);

    /* the first genuine packet makes the device's side live; after that both can speak */
    CHECK(axl_pico_seal(&g, (const uint8_t *)"one", 3, pkt, sizeof pkt, &n) == AXL_OK && n == 3 + AXL_PICO_OVERHEAD);
    memcpy(keep, pkt, n);
    CHECK(axl_pico_unseal(&d, pkt, n, out, sizeof out, &on) == AXL_OK && on == 3 && !memcmp(out, "one", 3));
    CHECK(axl_pico_live(&d));
    CHECK(axl_pico_seal(&d, (const uint8_t *)"two", 3, pkt, sizeof pkt, &n2) == AXL_OK);
    CHECK(axl_pico_unseal(&d, pkt, n2, out, sizeof out, &on) == AXL_E_DECRYPT);   /* its own packet back */
    CHECK(axl_pico_unseal(&g, keep, n, out, sizeof out, &on) == AXL_E_DECRYPT);   /* and the gateway's */
    CHECK(axl_pico_unseal(&g, pkt, n2, out, sizeof out, &on) == AXL_OK && !memcmp(out, "two", 3));

    /* every single changed bit is refused and changes nothing; the true packet still passes after */
    CHECK(axl_pico_seal(&g, (const uint8_t *)"valve 40", 8, keep, sizeof keep, &n) == AXL_OK);
    snap = d;
    for (size_t i = 0; i < n * 8; i++) {
        memcpy(pkt, keep, n);
        pkt[i / 8] ^= (uint8_t)(1u << (i % 8));
        memset(out, 0x5A, 16);
        CHECK(axl_pico_unseal(&d, pkt, n, out, sizeof out, &on) != AXL_OK);
        CHECK(out[0] == 0x5A && out[7] == 0x5A && memcmp(&d, &snap, sizeof d) == 0);
    }
    CHECK(axl_pico_unseal(&d, keep, n - 1, out, sizeof out, &on) == AXL_E_DECRYPT);
    CHECK(axl_pico_unseal(&d, keep, 20, out, sizeof out, &on) == AXL_E_LIMIT);
    CHECK(axl_pico_unseal(&d, keep, n, out, 7, &on) == AXL_E_SPACE);
    CHECK(axl_pico_unseal(&d, keep, n, keep + 6, sizeof keep - 6, &on) == AXL_E_ARG);   /* overlapping */
    CHECK(axl_pico_unseal(&d, keep, n, out, sizeof out, &on) == AXL_OK && on == 8);

    /* counters only go up: a packet that arrives after a later one is refused */
    CHECK(axl_pico_seal(&g, (const uint8_t *)"a", 1, keep, sizeof keep, &n) == AXL_OK);
    CHECK(axl_pico_seal(&g, (const uint8_t *)"b", 1, pkt, sizeof pkt, &n2) == AXL_OK);
    CHECK(axl_pico_unseal(&d, pkt, n2, out, sizeof out, &on) == AXL_OK && out[0] == 'b');
    CHECK(axl_pico_unseal(&d, keep, n, out, sizeof out, &on) == AXL_E_REPLAY);
    CHECK(axl_pico_unseal(&d, pkt, n2, out, sizeof out, &on) == AXL_E_REPLAY);

    /* in place, both ways; the limit of 128 bytes */
    memset(pkt + 5, 0x42, AXL_PICO_MAX);
    CHECK(axl_pico_seal(&g, pkt + 5, AXL_PICO_MAX, pkt, sizeof pkt, &n) == AXL_OK && n == AXL_PICO_MAX + AXL_PICO_OVERHEAD);
    CHECK(axl_pico_unseal(&d, pkt, n, pkt + 5, AXL_PICO_MAX, &on) == AXL_OK && on == AXL_PICO_MAX && pkt[5] == 0x42 && pkt[132] == 0x42);
    CHECK(axl_pico_seal(&g, out, AXL_PICO_MAX + 1, pkt, sizeof pkt, &n) == AXL_E_LIMIT);
    CHECK(axl_pico_seal(&g, out, 8, pkt, 28, &n) == AXL_E_SPACE);
    CHECK(axl_pico_seal(&g, pkt + 4, 8, pkt, sizeof pkt, &n) == AXL_E_ARG);
    CHECK(axl_pico_seal(&g, NULL, 0, pkt, sizeof pkt, &n) == AXL_OK && n == AXL_PICO_OVERHEAD);
    CHECK(axl_pico_unseal(&d, pkt, n, NULL, 0, &on) == AXL_OK && on == 0);
    CHECK(axl_pico_unseal(&d, pkt, n + AXL_PICO_MAX + 1, out, sizeof out, &on) == AXL_E_LIMIT);

    /* a stranger's opening packet (or a recorded one) cuts nothing off */
    memset(gn, 0x77, 8);
    CHECK(axl_pico_gateway(&g2, g.kid, g.key) == AXL_OK && axl_pico_open(&g2, gn, o) == AXL_OK);
    CHECK(axl_pico_accept(&d, o, sizeof o, a) == AXL_OK);
    CHECK(axl_pico_seal(&g, (const uint8_t *)"still here", 10, pkt, sizeof pkt, &n) == AXL_OK);
    CHECK(axl_pico_unseal(&d, pkt, n, out, sizeof out, &on) == AXL_OK && on == 10);
    /* the same opening packet again gets another answer: the device's half never repeats */
    CHECK(axl_pico_accept(&d, o, sizeof o, a2) == AXL_OK && memcmp(a, a2, sizeof a) != 0);
    CHECK(axl_pico_finish(&g2, a, sizeof a) == AXL_OK);       /* an answer that the device has replaced */
    CHECK(axl_pico_seal(&g2, (const uint8_t *)"late", 4, pkt, sizeof pkt, &n) == AXL_OK);
    CHECK(axl_pico_unseal(&d, pkt, n, out, sizeof out, &on) != AXL_OK);
    /* the holder of the key takes over with the current answer; the old session is then closed */
    CHECK(axl_pico_open(&g2, gn, o) == AXL_OK && axl_pico_accept(&d, o, sizeof o, a) == AXL_OK);
    CHECK(axl_pico_finish(&g2, a, sizeof a) == AXL_OK);
    CHECK(axl_pico_seal(&g2, (const uint8_t *)"new", 3, pkt, sizeof pkt, &n) == AXL_OK);
    CHECK(axl_pico_unseal(&d, pkt, n, out, sizeof out, &on) == AXL_OK && on == 3);
    CHECK(axl_pico_seal(&g, (const uint8_t *)"old", 3, pkt, sizeof pkt, &n) == AXL_OK);
    CHECK(axl_pico_unseal(&d, pkt, n, out, sizeof out, &on) == AXL_E_DECRYPT);
    CHECK(axl_pico_seal(&d, (const uint8_t *)"up", 2, pkt, sizeof pkt, &n) == AXL_OK);
    CHECK(axl_pico_unseal(&g, pkt, n, out, sizeof out, &on) != AXL_OK);
    CHECK(axl_pico_unseal(&g2, pkt, n, out, sizeof out, &on) == AXL_OK && on == 2);

    /* opening packets: size, type, version, key label; a proof that is not the device's */
    CHECK(axl_pico_open(&g, gn, o) == AXL_OK);
    CHECK(axl_pico_accept(&d, o, sizeof o - 1, a) == AXL_E_NOISE);
    o[0] = 0x51; CHECK(axl_pico_accept(&d, o, sizeof o, a) == AXL_E_NOISE); o[0] = 0x50;
    o[1] = 2; CHECK(axl_pico_accept(&d, o, sizeof o, a) == AXL_E_UNSUPPORTED); o[1] = 1;
    o[9] ^= 1; CHECK(axl_pico_accept(&d, o, sizeof o, a) == AXL_E_KEY); o[9] ^= 1;
    CHECK(axl_pico_accept(&d, o, sizeof o, a) == AXL_OK);
    for (size_t i = 0; i < sizeof a * 8; i++) {
        memcpy(a2, a, sizeof a);
        a2[i / 8] ^= (uint8_t)(1u << (i % 8));
        CHECK(axl_pico_finish(&g, a2, sizeof a2) != AXL_OK && g.pending);
    }
    CHECK(axl_pico_finish(&g, a, sizeof a - 1) == AXL_E_NOISE);
    CHECK(axl_pico_finish(&g, a, sizeof a) == AXL_OK && axl_pico_finish(&g, a, sizeof a) == AXL_E_STATE);

    /* another boot: the recording of an earlier session opens nothing, in either role */
    {
        axl_pico g_old, d_old, d_new;
        uint8_t o_old[AXL_PICO_OPEN], a_old[AXL_PICO_ACCEPT];
        static uint8_t cmd[64];
        size_t cn;
        pico_pair(&g_old, &d_old, 8);
        memset(gn, 8, 8);
        CHECK(axl_pico_open(&g2, gn, o_old) == AXL_OK);        /* the same opening bytes as in pico_pair */
        CHECK(axl_pico_seal(&g_old, (const uint8_t *)"open the door", 13, cmd, sizeof cmd, &cn) == AXL_OK);
        CHECK(axl_pico_device(&d_new, g_old.kid, g_old.key, 9) == AXL_OK);
        CHECK(axl_pico_accept(&d_new, o_old, sizeof o_old, a_old) == AXL_OK);
        CHECK(axl_pico_unseal(&d_new, cmd, cn, out, sizeof out, &on) == AXL_E_DECRYPT && !axl_pico_live(&d_new));
        CHECK(axl_pico_unseal(&d_old, cmd, cn, out, sizeof out, &on) == AXL_OK);
        /* another key: nothing */
        g2.key[0] ^= 1;
        CHECK(axl_pico_finish(&g2, a_old, sizeof a_old) == AXL_E_DECRYPT);
    }

    /* a device whose boot counter went back (or an answer that arrives late) gets no session */
    {
        axl_pico d_back;
        uint8_t seen[8];
        pico_pair(&g, &d, 7);
        CHECK(axl_pico_device(&d_back, g.kid, g.key, 7) == AXL_OK);       /* the same boot number again */
        CHECK(axl_pico_open(&g, gn, o) == AXL_OK && axl_pico_accept(&d_back, o, sizeof o, a) == AXL_OK);
        CHECK(axl_pico_finish(&g, a, sizeof a) == AXL_E_REPLAY && g.pending);
        CHECK(axl_pico_accept(&d_back, o, sizeof o, a) == AXL_OK);         /* its second offer is above */
        CHECK(axl_pico_finish(&g, a, sizeof a) == AXL_OK);
        memcpy(seen, g.seen, 8);                                           /* the gateway restarts */
        CHECK(axl_pico_gateway(&g2, g.kid, g.key) == AXL_OK);
        memcpy(g2.seen, seen, 8);
        CHECK(axl_pico_device(&d_back, g.kid, g.key, 6) == AXL_OK);
        CHECK(axl_pico_open(&g2, gn, o) == AXL_OK && axl_pico_accept(&d_back, o, sizeof o, a) == AXL_OK);
        CHECK(axl_pico_finish(&g2, a, sizeof a) == AXL_E_REPLAY && !axl_pico_live(&g2));
        CHECK(axl_pico_device(&d_back, g.kid, g.key, 8) == AXL_OK);
        CHECK(axl_pico_accept(&d_back, o, sizeof o, a) == AXL_OK && axl_pico_finish(&g2, a, sizeof a) == AXL_OK);
    }

    /* the counters end, they never wrap */
    pico_pair(&g, &d, 6);
    g.tx = 0xFFFFFFFEu;
    CHECK(axl_pico_seal(&g, (const uint8_t *)"x", 1, pkt, sizeof pkt, &n) == AXL_OK);
    CHECK(axl_pico_unseal(&d, pkt, n, out, sizeof out, &on) == AXL_OK && d.rx == 0xFFFFFFFFu);
    CHECK(axl_pico_seal(&g, (const uint8_t *)"x", 1, pkt, sizeof pkt, &n) == AXL_E_LIMIT);
    d.count = 0xFFFFFFFFu;
    CHECK(axl_pico_open(&g, gn, o) == AXL_OK && axl_pico_accept(&d, o, sizeof o, a) == AXL_E_LIMIT);
    CHECK(axl_pico_device(&d, NULL, g.key, 1) == AXL_E_ARG && axl_pico_gateway(NULL, g.kid, g.key) == AXL_E_ARG);
    CHECK(axl_sizeof_pico() == sizeof(axl_pico) && !axl_pico_live(NULL));
}

/* ---- certainty around one action (SPEC 5.9 to 5.12) -------------------------------------- */

#if AXL_GUARD_CHAIN == 4 && AXL_GUARD_SUMS == 4
#  define GUARD_STORY_BUILD 1 /* the story was recorded for a chip with these settings */
#else
#  define GUARD_STORY_BUILD 0
#endif

static axl_row g_rev_rows[4], g_apr_rows[4], g_flash_rev[4], g_flash_apr[4];
static axl_budget_row g_bud_rows[8], g_flash_bud[8];

/* The story of tests/vectors.h (a payment run, a dosing pump, withdrawals), with the answer the
 * Python reference gave at every step. It runs on every target the tests run on. */
static void test_guard_story(void)
{
    axl_table rev, bud, apr;
    axl_guard g;
    axl_guard_report rep;
    axl_revoke_result rr;
    int runs = 0, refused = 0;
    CHECK(GUARD.sizes[0] == N(g_rev_rows) && GUARD.sizes[1] == N(g_bud_rows) && GUARD.sizes[2] == N(g_apr_rows));
    CHECK(axl_table_init(&rev, AXL_TABLE_REVOKED, g_rev_rows, N(g_rev_rows), GUARD.shares, 0) == AXL_OK);
    CHECK(axl_table_init(&bud, AXL_TABLE_BUDGETS, g_bud_rows, N(g_bud_rows), GUARD.shares, 0) == AXL_OK);
    CHECK(axl_table_init(&apr, AXL_TABLE_APPROVALS, g_apr_rows, N(g_apr_rows), GUARD.shares, 0) == AXL_OK);
    g.revoked = &rev; g.budgets = &bud; g.approvals = &apr;
    g.root = GUARD.owner.p; g.device = GUARD.device.p;
    for (size_t i = 0; GUARD_STORY_BUILD && i < N(GUARD_STORY); i++) {
        const vec_guard *s = &GUARD_STORY[i];
        int rc;
        if (s->kind == 4) { /* a restart: the tables come back from what was written to storage */
            memcpy(g_flash_rev, g_rev_rows, sizeof g_rev_rows);
            memcpy(g_flash_bud, g_bud_rows, sizeof g_bud_rows);
            memcpy(g_flash_apr, g_apr_rows, sizeof g_apr_rows);
            memset(g_rev_rows, 0xAA, sizeof g_rev_rows);
            memset(g_bud_rows, 0xAA, sizeof g_bud_rows);
            memset(g_apr_rows, 0xAA, sizeof g_apr_rows);
            CHECK(axl_table_init(&rev, AXL_TABLE_REVOKED, g_rev_rows, N(g_rev_rows), GUARD.shares, 1) == AXL_E_ARG);
            memcpy(g_rev_rows, g_flash_rev, sizeof g_rev_rows);
            memcpy(g_bud_rows, g_flash_bud, sizeof g_bud_rows);
            memcpy(g_apr_rows, g_flash_apr, sizeof g_apr_rows);
            CHECK(axl_table_init(&rev, AXL_TABLE_REVOKED, g_rev_rows, N(g_rev_rows), GUARD.shares, 1) == AXL_OK);
            CHECK(axl_table_init(&bud, AXL_TABLE_BUDGETS, g_bud_rows, N(g_bud_rows), GUARD.shares, 1) == AXL_OK);
            CHECK(axl_table_init(&apr, AXL_TABLE_APPROVALS, g_apr_rows, N(g_apr_rows), GUARD.shares, 1) == AXL_OK);
            continue;
        }
        if (s->kind >= 2) { /* a withdrawal */
            rc = axl_revoke_add(&rev, s->record, s->chain, (size_t)s->n, GUARD.owner.p, GUARD.device.p, s->owner,
                                s->now, s->kind == 3, &rr);
            if (rc != s->rc) printf("  guard story step %u: C=%d python=%d\n", (unsigned)i, rc, s->rc);
            CHECK(rc == s->rc);
            if (rc == AXL_OK) {
                CHECK(rr.stored == s->stored && rr.did_collapse == s->collapsed);
                CHECK(eq(s->collapsed ? rr.collapsed : rr.revoked, 32, s->detail));
            }
            CHECK(rev.dirty == (rc == AXL_OK && rr.stored)); /* only a stored record needs saving */
            rev.dirty = 0;
            continue;
        }
        rc = axl_guard_check(&g, s->chain, (size_t)s->n, s->holder.p, s->op, s->target, strlen(s->target), s->args,
                             s->ext, s->now, s->kind, &rep);
        if (rc != s->rc) printf("  guard story step %u: C=%d python=%d\n", (unsigned)i, rc, s->rc);
        CHECK(rc == s->rc);
        if (rc == AXL_OK && s->kind == AXL_GUARD_RUN) runs++;
        if (rc != AXL_OK) refused++;
        if (rc == AXL_E_REVOKED) CHECK(eq(rep.token, 32, s->detail));
        if (rc == AXL_E_APPROVAL || (rc == AXL_OK && s->op == AXL_OP_CALL)) {
            CHECK(rep.approvers * 32 == s->detail.n);
            for (size_t k = 0; k < rep.approvers && rep.approvers * 32 == s->detail.n; k++)
                CHECK(memcmp(rep.approver[k], s->detail.p + 32 * k, 32) == 0);
        }
        /* nothing is counted or used up by a dry run or by a refused call */
        if (rc != AXL_OK || s->kind == AXL_GUARD_DRY) CHECK(!bud.dirty && !apr.dirty);
        bud.dirty = apr.dirty = 0;
        if (s->watch.n) {
            uint64_t un = 0, sums[AXL_GUARD_SUMS];
            int have = axl_budget_used(&bud, s->watch.p, &un, sums) == AXL_OK;
            CHECK(have ? (un == s->used_n && sums[0] == s->used_sum) : s->used_n == 0);
        }
    }
    if (GUARD_STORY_BUILD) CHECK(runs >= 15 && refused >= 25);
}

/* What the review of the guard found (docs/audits/2026-12-20-c-guard-audit.md), each point pinned. */
static void test_guard_review(void)
{
    static axl_row rev_rows[4], apr_rows[2], rev_copy[4], apr_copy[2];
    static axl_budget_row bud_rows[4], bud_copy[4];
    static uint8_t tk[6][440], ap[3][AXL_RECORD_MAX], ext[AXL_RECORD_MAX + 16], rec[AXL_RECORD_MAX];
    axl_table rev, bud, apr;
    axl_guard g;
    axl_guard_report rep;
    axl_revoke_result out;
    axl_slice t[6], none = {0, 0}, sb, sa, sargs, sext, srec, five[5];
    uint8_t b[48], a[64], args[32], nce[12], h[32], d1[32], d2[32];
    uint64_t calls = 0, sums[AXL_GUARD_SUMS];
    axl_writer w;
    size_t n = 0;
    const int64_t now = GUARD.now, year = 31536000;
    const uint32_t verbs = 1u << AXL_OP_CALL | 1u << AXL_OP_SUB | 1u << AXL_OP_DESCRIBE;
    const uint8_t *agent = GUARD.agent.p, *dev = GUARD.device.p;

    CHECK(axl_table_init(&rev, AXL_TABLE_REVOKED, rev_rows, 4, NULL, 0) == AXL_OK);
    CHECK(axl_table_init(&bud, AXL_TABLE_BUDGETS, bud_rows, 4, NULL, 0) == AXL_OK);
    CHECK(axl_table_init(&apr, AXL_TABLE_APPROVALS, apr_rows, 2, NULL, 0) == AXL_OK);
    g.revoked = &rev; g.budgets = &bud; g.approvals = &apr; g.root = GUARD.owner.p; g.device = dev;
    memset(nce, 7, sizeof nce);

    /* rights: [0] one call; [1] every call approved by the boss; [2] the same, another token;
     * [3] a budget and an approval rule on arguments whose names the text form escapes; [4] one call */
    axl_w_init(&w, b, sizeof b);
    axl_w_map(&w, 1); axl_w_str(&w, "n"); axl_w_uint(&w, 1);
    sb.p = b; sb.n = w.len;
    axl_w_init(&w, a, sizeof a);
    axl_w_map(&w, 1); axl_w_str(&w, "k"); axl_w_bytes(&w, GUARD.boss_sk.p + 32, 32);
    sa.p = a; sa.n = w.len;
    for (int i = 0; i < 5; i++) {
        if (i == 3) continue;
        nce[0] = (uint8_t)i;
        CHECK(axl_token_issue_terms(GUARD_OWNER_SK, agent, "pump.*", verbs, now + 600, AXL_NO_NBF, dev, nce, none,
                                    (i == 0 || i == 4) ? sb : none, (i == 1 || i == 2) ? sa : none, NULL,
                                    tk[i], sizeof tk[i], &n) == AXL_OK);
        t[i].p = tk[i]; t[i].n = n;
    }
    {
        uint8_t ob[48], oa[80];
        axl_slice so, sf;
        axl_w_init(&w, ob, sizeof ob);
        axl_w_map(&w, 1); axl_w_str(&w, "sum"); axl_w_map(&w, 1); axl_w_str(&w, "$top"); axl_w_uint(&w, 10);
        so.p = ob; so.n = w.len;
        axl_w_init(&w, oa, sizeof oa);
        axl_w_map(&w, 2); axl_w_str(&w, "k"); axl_w_bytes(&w, GUARD.boss_sk.p + 32, 32);
        axl_w_str(&w, "free"); axl_w_map(&w, 1); axl_w_str(&w, "~x"); axl_w_array(&w, 2); axl_w_uint(&w, 0); axl_w_uint(&w, 5);
        sf.p = oa; sf.n = w.len;
        nce[0] = 3;
        CHECK(axl_token_issue_terms(GUARD_OWNER_SK, agent, "pump.*", verbs, now + 600, AXL_NO_NBF, dev, nce, none, so, sf,
                                    NULL, tk[3], sizeof tk[3], &n) == AXL_OK);
        t[3].p = tk[3]; t[3].n = n;
    }
#define ASK(tok, verb, ar, ex, when, mode) \
    axl_guard_check(&g, (tok), 1, agent, (verb), "pump.dose", 9, (ar), (ex), (when), (mode), &rep)

    /* K-1: the names in bud.sum and apr.free are the names in the message, byte for byte */
    axl_w_init(&w, args, sizeof args);
    axl_w_map(&w, 2); axl_w_str(&w, "~x"); axl_w_uint(&w, 5); axl_w_str(&w, "$top"); axl_w_uint(&w, 7);
    sargs.p = args; sargs.n = w.len;
    CHECK(ASK(&t[3], AXL_OP_CALL, sargs, none, now, AXL_GUARD_RUN) == AXL_OK);
    axl_token_hash(h, t[3]);
    CHECK(axl_budget_used(&bud, h, &calls, sums) == AXL_OK && calls == 1 && sums[0] == 7);
    CHECK(ASK(&t[3], AXL_OP_CALL, sargs, none, now, AXL_GUARD_RUN) == AXL_E_BUDGET);      /* 7 + 7 > 10 */
    axl_w_init(&w, args, sizeof args);
    axl_w_map(&w, 2); axl_w_str(&w, "~x"); axl_w_uint(&w, 6); axl_w_str(&w, "$top"); axl_w_uint(&w, 1);
    sargs.n = w.len;
    CHECK(ASK(&t[3], AXL_OP_CALL, sargs, none, now, AXL_GUARD_RUN) == AXL_E_APPROVAL);    /* "~x" = 6 is not free */
    axl_w_init(&w, args, sizeof args);
    axl_w_map(&w, 2); axl_w_str(&w, "~~x"); axl_w_uint(&w, 1); axl_w_str(&w, "~$top"); axl_w_uint(&w, 1);
    sargs.n = w.len;
    CHECK(ASK(&t[3], AXL_OP_CALL, sargs, none, now, AXL_GUARD_DRY) == AXL_E_BUDGET);      /* "$top" is not there */

    /* K-4: a right with a budget or an approval rule covers calls, and no verb that cannot be counted */
    CHECK(ASK(&t[0], AXL_OP_SUB, none, none, now, AXL_GUARD_RUN) == AXL_E_TOKEN);
    CHECK(ASK(&t[1], AXL_OP_SUB, none, none, now, AXL_GUARD_RUN) == AXL_E_TOKEN);
    CHECK(ASK(&t[0], AXL_OP_DESCRIBE, none, none, now, AXL_GUARD_RUN) == AXL_OK);
    g.budgets = NULL;                                     /* and none at all where it cannot be enforced */
    CHECK(ASK(&t[0], AXL_OP_DESCRIBE, none, none, now, AXL_GUARD_RUN) == AXL_E_TOKEN);
    g.budgets = &bud;
    CHECK(axl_budget_used(&bud, (axl_token_hash(h, t[0]), h), &calls, NULL) == AXL_E_ARG); /* nothing was counted */

    /* K-2: a clock that runs ahead and is set right again loses nothing, and a dry run changes nothing */
    CHECK(ASK(&t[0], AXL_OP_CALL, none, none, now, AXL_GUARD_RUN) == AXL_OK);
    CHECK(axl_revoke_make(GUARD_OWNER_SK, t[1], rec, sizeof rec, &n) == AXL_OK);
    srec.p = rec; srec.n = n;
    CHECK(axl_revoke_add(&rev, srec, &t[1], 1, GUARD.owner.p, dev, 1, now, 0, &out) == AXL_OK && out.stored);
    CHECK(axl_approval_make(GUARD.boss_sk.p, "pump.dose", 9, none, agent, dev, now + 60, NULL, ap[0], sizeof ap[0], &n) == AXL_OK);
    axl_w_init(&w, ext, sizeof ext);
    axl_w_map(&w, 1); axl_w_str(&w, "apr"); axl_w_array(&w, 1); axl_w_bytes(&w, ap[0], n);
    sext.p = ext; sext.n = w.len;
    CHECK(ASK(&t[2], AXL_OP_CALL, none, sext, now, AXL_GUARD_RUN) == AXL_OK && rep.approvers == 1);
    memcpy(rev_copy, rev_rows, sizeof rev_rows);
    memcpy(bud_copy, bud_rows, sizeof bud_rows);
    memcpy(apr_copy, apr_rows, sizeof apr_rows);
    rev.dirty = bud.dirty = apr.dirty = 0;
    CHECK(ASK(&t[0], AXL_OP_CALL, none, none, now + 10 * year, AXL_GUARD_DRY) == AXL_E_TOKEN); /* ended, by that clock */
    CHECK(ASK(&t[4], AXL_OP_CALL, none, none, now + 10 * year, AXL_GUARD_RUN) == AXL_E_TOKEN);
    CHECK(axl_table_count(&rev, now + 10 * year) == 0 && axl_table_count(&bud, now + 10 * year) == 0);
    CHECK(axl_revoke_hit(&rev, &t[1], 1, now + 10 * year, NULL) == AXL_E_REVOKED); /* what lies there is honoured */
    CHECK(memcmp(rev_copy, rev_rows, sizeof rev_rows) == 0 && memcmp(bud_copy, bud_rows, sizeof bud_rows) == 0
          && memcmp(apr_copy, apr_rows, sizeof apr_rows) == 0 && !rev.dirty && !bud.dirty && !apr.dirty);
    CHECK(axl_table_count(&rev, now) == 1 && axl_table_count(&bud, now) == 2 && axl_table_count(&apr, now) == 1);
    CHECK(ASK(&t[0], AXL_OP_CALL, none, none, now + 1, AXL_GUARD_RUN) == AXL_E_BUDGET);        /* the one call is used */
    CHECK(ASK(&t[1], AXL_OP_CALL, none, none, now + 1, AXL_GUARD_RUN) == AXL_E_REVOKED);
    CHECK(ASK(&t[2], AXL_OP_CALL, none, sext, now + 61, AXL_GUARD_RUN) == AXL_E_APPROVAL);     /* the approval has ended */
    CHECK(ASK(&t[2], AXL_OP_CALL, none, sext, now + 30, AXL_GUARD_RUN) == AXL_E_APPROVAL);     /* and is still used */
    CHECK(!rev.dirty && !bud.dirty && !apr.dirty);

    /* a place is given away only when it is needed, and the row whose time passed longest ago goes first */
    CHECK(axl_approval_make(GUARD.boss_sk.p, "pump.dose", 9, none, agent, dev, now + 120, NULL, ap[1], sizeof ap[1], &n) == AXL_OK);
    axl_w_init(&w, ext, sizeof ext);
    axl_w_map(&w, 1); axl_w_str(&w, "apr"); axl_w_array(&w, 1); axl_w_bytes(&w, ap[1], n);
    sext.n = w.len;
    CHECK(ASK(&t[2], AXL_OP_CALL, none, sext, now + 30, AXL_GUARD_RUN) == AXL_E_FULL);  /* one row beneath this right */
    CHECK(!apr.dirty && memcmp(apr_copy, apr_rows, sizeof apr_rows) == 0);
    CHECK(ASK(&t[2], AXL_OP_CALL, none, sext, now + 61, AXL_GUARD_RUN) == AXL_OK);      /* the first one's time has passed */
    CHECK(apr.dirty && axl_table_count(&apr, now + 61) == 1 && axl_table_count(&apr, now) == 2); /* both still lie there */
    CHECK(axl_approval_make(GUARD.boss_sk.p, "pump.dose", 9, none, agent, dev, now + 400, NULL, ap[2], sizeof ap[2], &n) == AXL_OK);
    axl_w_init(&w, ext, sizeof ext);
    axl_w_map(&w, 1); axl_w_str(&w, "apr"); axl_w_array(&w, 1); axl_w_bytes(&w, ap[2], n);
    sext.n = w.len;
    CHECK(ASK(&t[2], AXL_OP_CALL, none, sext, now + 121, AXL_GUARD_RUN) == AXL_OK);     /* takes the place of the oldest */
    CHECK(apr_rows[0].exp + apr_rows[1].exp == (now + 120) + (now + 400));

    {   /* a second form of the same signature (S + L) is no signature: single use and withdrawal go by the bytes */
        static const uint8_t L[32] = {0xed, 0xd3, 0xf5, 0x5c, 0x1a, 0x63, 0x12, 0x58, 0xd6, 0x9c, 0xf7, 0xa2, 0xde, 0xf9, 0xde, 0x14,
                                      0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x10};
        uint8_t alt[AXL_RECORD_MAX];
        axl_slice sl;
        unsigned carry = 0;
        memcpy(alt, GUARD.receipt.p, GUARD.receipt.n);
        for (size_t i = 0; i < 32; i++) {
            unsigned v = (unsigned)alt[GUARD.receipt.n - 32 + i] + L[i] + carry;
            alt[GUARD.receipt.n - 32 + i] = (uint8_t)v;
            carry = v >> 8;
        }
        sl.p = alt; sl.n = GUARD.receipt.n;
        CHECK(carry == 0 && axl_receipt_verify(sl, dev, NULL, 0, none, none, NULL, NULL) == AXL_E_TOKEN);
        CHECK(axl_receipt_verify(GUARD.receipt, dev, NULL, 0, none, none, NULL, NULL) == AXL_OK);
    }

    /* K-5: a chain longer than this device stores is not "not withdrawn" */
    for (int i = 0; i < 5; i++) five[i] = t[4];
    CHECK(axl_revoke_hit(&rev, five, 5, now, NULL) == AXL_E_TOKEN && axl_revoke_hit(&rev, five, 0, now, NULL) == AXL_E_TOKEN);
    CHECK(AXL_GUARD_CHAIN != 4 || axl_revoke_hit(&rev, five, 4, now, NULL) == AXL_OK);

    /* K-6: after a failed start a table is unusable; a count that cannot be right is refused */
    CHECK(axl_table_digest(&rev, d1) == AXL_OK);
    memcpy(rev_copy, rev_rows, sizeof rev_rows);
    {
        axl_table again, broken;
        static const uint16_t zero_share[4] = {2, 0, 1, 1};
        CHECK(axl_table_init(&again, AXL_TABLE_REVOKED, rev_copy, 4, NULL, 1) == AXL_OK);
        CHECK(axl_table_digest(&again, d2) == AXL_OK && memcmp(d1, d2, 32) == 0);
        {   /* rows of withdrawals did not change since 0.8, so a table that was stored then still fits */
            uint8_t was[8 + sizeof rev_copy];
            memcpy(was, "AXL\001", 4);
            was[4] = AXL_TABLE_REVOKED; was[5] = AXL_GUARD_CHAIN; was[6] = AXL_GUARD_SUMS; was[7] = (uint8_t)sizeof(axl_row);
            memcpy(was + 8, rev_copy, sizeof rev_copy);
            axl_blake2s(d2, was, sizeof was);
            CHECK(memcmp(d1, d2, 32) == 0);
        }
        CHECK(axl_revoke_hit(&again, &t[1], 1, now, NULL) == AXL_E_REVOKED);
        rev_copy[3].key[5] ^= 1;                                    /* a byte that load = 1 cannot judge */
        CHECK(axl_table_digest(&again, d2) == AXL_OK && memcmp(d1, d2, 32) != 0);
        rev_copy[0].depth = 200;
        CHECK(axl_table_init(&broken, AXL_TABLE_REVOKED, rev_copy, 4, NULL, 1) == AXL_E_ARG);
        CHECK(axl_table_count(&broken, now) == 0 && axl_table_digest(&broken, d2) == AXL_E_ARG);
        CHECK(axl_revoke_hit(&broken, &t[1], 1, now, NULL) == AXL_E_ARG);
        CHECK(axl_revoke_add(&broken, srec, &t[1], 1, GUARD.owner.p, dev, 1, now, 0, &out) == AXL_E_ARG);
        CHECK(axl_table_init(&broken, AXL_TABLE_REVOKED, rev_copy, 4, zero_share, 0) == AXL_E_ARG && broken.rows == NULL);
        CHECK(axl_table_digest(NULL, d2) == AXL_E_ARG);
        /* a budget table of the same bytes is another table */
        CHECK(axl_table_init(&again, AXL_TABLE_BUDGETS, bud_copy, 2, NULL, 0) == AXL_OK && axl_table_digest(&again, d1) == AXL_OK);
        CHECK(axl_table_init(&broken, AXL_TABLE_BUDGETS, bud_copy, 3, NULL, 0) == AXL_OK && axl_table_digest(&broken, d2) == AXL_OK);
        CHECK(memcmp(d1, d2, 32) != 0);
    }
    memcpy(bud_copy, bud_rows, sizeof bud_rows);
    {
        axl_table again;
        axl_guard g2 = g;
        axl_budget_row *row = NULL;
        axl_token_hash(h, t[4]);
        for (int i = 0; i < 4; i++)
            if (!(bud_copy[i].row.flags & AXL_ROW_USED)) row = &bud_copy[i];
        CHECK(row != NULL);
        if (row) {
            memcpy(row->row.key, h, 32);
            row->row.flags = AXL_ROW_USED;
            row->row.exp = now + 600;
            row->n = 4294967297ull;                                 /* more calls than any budget allows */
            CHECK(axl_table_init(&again, AXL_TABLE_BUDGETS, bud_copy, 4, NULL, 1) == AXL_E_ARG);
            row->n = 4294967296ull;                                 /* cannot go up: nothing runs on it */
            CHECK(axl_table_init(&again, AXL_TABLE_BUDGETS, bud_copy, 4, NULL, 1) == AXL_OK);
            g2.budgets = &again;
            CHECK(axl_guard_check(&g2, &t[4], 1, agent, AXL_OP_CALL, "pump.dose", 9, none, none, now, AXL_GUARD_RUN, NULL)
                  == AXL_E_FULL);
            row->n = 0;
            row->row.exp = now;                                     /* a count that ends before its right does */
            CHECK(axl_guard_check(&g2, &t[4], 1, agent, AXL_OP_CALL, "pump.dose", 9, none, none, now, AXL_GUARD_RUN, NULL)
                  == AXL_E_FULL);
            row->row.exp = now + 600;
            CHECK(axl_guard_check(&g2, &t[4], 1, agent, AXL_OP_CALL, "pump.dose", 9, none, none, now, AXL_GUARD_RUN, NULL)
                  == AXL_OK && row->n == 1);
        }
    }
#undef ASK
}

static void test_guard(void)
{
    uint8_t out[AXL_RECORD_MAX + 64], h[32], args[2 * AXL_RECORD_MAX + 1024];
    size_t n = 0, cn = 0;
    axl_slice none = {0, 0}, rec, chain[AXL_MAX_CHAIN], a, tok = GUARD.token;
    axl_receipt r;
    axl_writer w;
    const char *to = "pay.send";
    size_t tl = strlen(to);

    /* the three signed statements and the name of a call are the bytes the reference makes */
    CHECK(axl_act_hash(h, to, tl, GUARD.args) == AXL_OK && eq(h, 32, GUARD.act));
    CHECK(axl_approval_make(GUARD.boss_sk.p, to, tl, GUARD.args, GUARD.agent.p, GUARD.device.p, GUARD.now + 300,
                            GUARD.nce.p, out, sizeof out, &n) == AXL_OK);
    CHECK(eq(out, n, GUARD.approval));
    CHECK(axl_receipt_make(GUARD.device_sk.p, GUARD.agent.p, to, tl, GUARD.args, GUARD.res, GUARD.now, GUARD.nce.p,
                           NULL, out, sizeof out, &n) == AXL_OK);
    CHECK(eq(out, n, GUARD.receipt));
    CHECK(axl_receipt_make(GUARD.device_sk.p, GUARD.agent.p, "pump.dose", 9, none, GUARD.res, GUARD.now, GUARD.nce.p,
                           GUARD.log.p, out, sizeof out, &n) == AXL_OK);
    CHECK(eq(out, n, GUARD.receipt_log));
    CHECK(axl_revoke_make(GUARD.agent_sk.p, GUARD_STORY[13].chain[1], out, sizeof out, &n) == AXL_OK);
    CHECK(eq(out, n, GUARD.revocation));
    CHECK(axl_token_issue_terms(GUARD_OWNER_SK, GUARD.agent.p, "pay.*", 1u << AXL_OP_CALL, GUARD.now + 3600, AXL_NO_NBF,
                                GUARD.device.p, GUARD_NCE, GUARD.lim, GUARD.bud, GUARD.apr, NULL, out, sizeof out, &n)
          == AXL_OK);
    CHECK(eq(out, n, tok));
    /* a rule no verifier would accept is not signed */
    CHECK(axl_token_issue_terms(GUARD_OWNER_SK, GUARD.agent.p, "pay.*", 1u << AXL_OP_CALL, GUARD.now + 3600, AXL_NO_NBF,
                                NULL, NULL, none, GUARD.lim, none, NULL, out, sizeof out, &n) == AXL_E_ARG);
    CHECK(axl_token_issue_terms(GUARD_OWNER_SK, GUARD.agent.p, "pay.*", 1u << AXL_OP_CALL, GUARD.now + 3600, AXL_NO_NBF,
                                NULL, NULL, none, none, GUARD.bud, NULL, out, sizeof out, &n) == AXL_E_ARG);

    /* a receipt is checked with nothing but the device's key */
    CHECK(axl_receipt_verify(GUARD.receipt, GUARD.device.p, to, tl, GUARD.args, GUARD.res, GUARD.agent.p, &r) == AXL_OK);
    CHECK(r.t == (uint64_t)GUARD.now && r.log == NULL && memcmp(r.by, GUARD.device.p, 32) == 0
          && memcmp(r.caller, GUARD.agent.p, 32) == 0 && memcmp(r.act, GUARD.act.p, 32) == 0);
    CHECK(axl_receipt_verify(GUARD.receipt, GUARD.device.p, NULL, 0, none, none, NULL, NULL) == AXL_OK);
    CHECK(axl_receipt_verify(GUARD.receipt_log, GUARD.device.p, "pump.dose", 9, none, GUARD.res, NULL, &r) == AXL_OK);
    CHECK(r.log && memcmp(r.log, GUARD.log.p, 32) == 0);
    CHECK(axl_receipt_verify(GUARD.receipt, GUARD.agent.p, NULL, 0, none, none, NULL, NULL) == AXL_E_TOKEN);
    CHECK(axl_receipt_verify(GUARD.receipt, GUARD.device.p, "pay.other", 9, GUARD.args, none, NULL, NULL) == AXL_E_TOKEN);
    CHECK(axl_receipt_verify(GUARD.receipt, GUARD.device.p, to, tl, none, none, NULL, NULL) == AXL_E_TOKEN);
    CHECK(axl_receipt_verify(GUARD.receipt, GUARD.device.p, NULL, 0, none, GUARD.args, NULL, NULL) == AXL_E_TOKEN);
    CHECK(axl_receipt_verify(GUARD.receipt, GUARD.device.p, NULL, 0, none, none, GUARD.device.p, NULL) == AXL_E_TOKEN);
    CHECK(axl_receipt_verify(GUARD.approval, GUARD.device.p, NULL, 0, none, none, NULL, NULL) == AXL_E_TOKEN);
    for (size_t i = 0; i < GUARD.receipt.n; i++) { /* any changed byte makes it worthless */
        memcpy(out, GUARD.receipt.p, GUARD.receipt.n);
        out[i] ^= 0x04;
        a.p = out; a.n = GUARD.receipt.n;
        CHECK(axl_receipt_verify(a, GUARD.device.p, NULL, 0, none, none, NULL, NULL) == AXL_E_TOKEN);
    }
    a.p = GUARD.receipt.p; a.n = GUARD.receipt.n - 1;
    CHECK(axl_receipt_verify(a, GUARD.device.p, NULL, 0, none, none, NULL, NULL) == AXL_E_TOKEN);
    CHECK(axl_receipt_make(GUARD.device_sk.p, GUARD.agent.p, to, tl, GUARD.args, GUARD.res, -1, GUARD.nce.p, NULL, out,
                           sizeof out, &n) == AXL_E_ARG);
    CHECK(axl_receipt_make(GUARD.device_sk.p, GUARD.agent.p, to, tl, GUARD.args, none, 1, GUARD.nce.p, NULL, out,
                           sizeof out, &n) == AXL_E_ARG);
    CHECK(axl_receipt_make(GUARD.device_sk.p, GUARD.agent.p, to, tl, GUARD.args, GUARD.res, 1, GUARD.nce.p, NULL, out,
                           40, &n) == AXL_E_SPACE);
    /* without a nonce of the caller's the random source supplies one: two receipts of one call differ */
    CHECK(axl_receipt_make(GUARD.device_sk.p, GUARD.agent.p, to, tl, GUARD.args, GUARD.res, 1, NULL, NULL, out,
                           sizeof out, &n) == AXL_OK);
    CHECK(axl_receipt_make(GUARD.device_sk.p, GUARD.agent.p, to, tl, GUARD.args, GUARD.res, 1, NULL, NULL,
                           out + 300, sizeof out - 300, &cn) == AXL_OK);
    CHECK(n == cn && memcmp(out, out + 300, n) != 0);

    /* axl_token_verify does not enforce a budget or an approval rule, so it refuses the right */
    CHECK(axl_token_verify(&tok, 1, GUARD.owner.p, GUARD.agent.p, AXL_OP_CALL, to, tl, none, GUARD.now, GUARD.device.p,
                           NULL) == AXL_E_TOKEN);
    {   /* and so does a guard without the table that the term needs */
        axl_guard g;
        axl_table t;
        axl_row rows[2];
        axl_budget_row brows[2];
        uint8_t small[8];
        memset(&g, 0, sizeof g);
        g.root = GUARD.owner.p; g.device = GUARD.device.p;
        axl_w_init(&w, small, sizeof small);
        axl_w_map(&w, 1); axl_w_str(&w, "amt"); axl_w_uint(&w, 7);
        a.p = small; a.n = w.len;
        CHECK(axl_guard_check(&g, &tok, 1, GUARD.agent.p, AXL_OP_CALL, to, tl, a, none, GUARD.now, AXL_GUARD_DRY, NULL)
              == AXL_E_TOKEN);
        CHECK(axl_table_init(&t, AXL_TABLE_BUDGETS, brows, 2, NULL, 0) == AXL_OK);
        g.budgets = &t;
        CHECK(axl_guard_check(&g, &tok, 1, GUARD.agent.p, AXL_OP_CALL, to, tl, a, none, GUARD.now, AXL_GUARD_DRY, NULL)
              == AXL_E_TOKEN); /* still no table for the approval rule */
        g.approvals = &t; /* a table of the wrong kind is a mistake of the application */
        CHECK(axl_guard_check(&g, &tok, 1, GUARD.agent.p, AXL_OP_CALL, to, tl, a, none, GUARD.now, AXL_GUARD_DRY, NULL)
              == AXL_E_ARG);
        g.approvals = NULL;
        g.budgets = NULL;
        CHECK(axl_guard_check(&g, &tok, 1, GUARD.agent.p, AXL_OP_CALL, to, tl, a, none, GUARD.now, 7, NULL) == AXL_E_ARG);
        /* the sizes of the rows are part of the contract with the application */
        CHECK(axl_table_init_sized(&t, AXL_TABLE_REVOKED, rows, 2, NULL, 0, sizeof(axl_row) + 1, AXL_GUARD_CHAIN)
              == AXL_E_BUILD);
        CHECK(axl_table_init_sized(&t, AXL_TABLE_REVOKED, rows, 2, NULL, 0, sizeof(axl_row), AXL_GUARD_CHAIN + 1)
              == AXL_E_BUILD);
        CHECK(axl_table_init(&t, AXL_TABLE_REVOKED, rows, 0, NULL, 0) == AXL_E_ARG);
        CHECK(axl_table_init(&t, 0, rows, 2, NULL, 0) == AXL_E_ARG);
        CHECK(axl_table_init(&t, AXL_TABLE_REVOKED, rows, 2, NULL, 0) == AXL_OK && t.reserve == 0 && t.share[0] == 1);
        CHECK(axl_sizeof_row() == sizeof(axl_row) && axl_sizeof_budget_row() == sizeof(axl_budget_row)
              && axl_sizeof_table() == sizeof(axl_table));
        /* rows that come back damaged from storage are refused, not used */
        memset(rows, 0, sizeof rows);
        rows[1].flags = AXL_ROW_USED; rows[1].depth = AXL_GUARD_CHAIN + 1;
        CHECK(axl_table_init(&t, AXL_TABLE_REVOKED, rows, 2, NULL, 1) == AXL_E_ARG);
        rows[1].depth = 0; rows[1].flags = 0x40;
        CHECK(axl_table_init(&t, AXL_TABLE_REVOKED, rows, 2, NULL, 1) == AXL_E_ARG);
        rows[1].flags = AXL_ROW_USED | AXL_ROW_OWNER;
        CHECK(axl_table_init(&t, AXL_TABLE_APPROVALS, rows, 2, NULL, 1) == AXL_E_ARG);
        CHECK(axl_table_init(&t, AXL_TABLE_REVOKED, rows, 2, NULL, 1) == AXL_OK);
        rows[1].exp = 100;
        CHECK(axl_table_count(&t, 99) == 1 && axl_table_count(&t, 100) == 0);
    }
    {   /* room in a small table is shared out by itself; a large one uses the reference's shares */
        static axl_row many[64];
        axl_table t;
        CHECK(axl_table_init(&t, AXL_TABLE_REVOKED, many, 16, NULL, 0) == AXL_OK);
        CHECK(t.reserve == 4 && t.share[0] == 6 && t.share[1] == 3 && t.share[2] == 1 && t.share[3] == 1);
        CHECK(axl_table_init(&t, AXL_TABLE_REVOKED, many, 64, NULL, 0) == AXL_OK);
        CHECK(t.reserve == 16 && t.share[0] == 24 && t.share[1] == 12 && t.share[2] == 6 && t.share[3] == 3);
    }

    /* the arguments of a call to "axl.revoke" */
    axl_w_init(&w, args, sizeof args);
    axl_w_map(&w, 2);
    axl_w_str(&w, "rec"); axl_w_bytes(&w, GUARD.revocation.p, GUARD.revocation.n);
    axl_w_str(&w, "chain"); axl_w_array(&w, 2);
    axl_w_bytes(&w, GUARD_STORY[13].chain[0].p, GUARD_STORY[13].chain[0].n);
    axl_w_bytes(&w, GUARD_STORY[13].chain[1].p, GUARD_STORY[13].chain[1].n);
    CHECK(w.err == 0);
    a.p = args; a.n = w.len;
    CHECK(axl_revoke_args(a, &rec, chain, AXL_GUARD_CHAIN, &cn) == AXL_OK && cn == 2);
    CHECK(eq(rec.p, rec.n, GUARD.revocation) && eq(chain[1].p, chain[1].n, GUARD_STORY[13].chain[1]));
    CHECK(axl_revoke_args(a, &rec, chain, 1, &cn) == AXL_E_TOKEN); /* longer than this device accepts */
    a.n--;
    CHECK(axl_revoke_args(a, &rec, chain, AXL_GUARD_CHAIN, &cn) == AXL_E_MSG);
    CHECK(axl_revoke_args(GUARD.args, &rec, chain, AXL_GUARD_CHAIN, &cn) == AXL_E_MSG);
    CHECK(axl_revoke_args(none, &rec, chain, AXL_GUARD_CHAIN, &cn) == AXL_E_MSG);
    CHECK(strcmp(axl_strerror(AXL_E_REVOKED), axl_strerror(AXL_E_BUDGET)) != 0
          && strcmp(axl_strerror(AXL_E_APPROVAL), axl_strerror(AXL_E_FULL)) != 0
          && strcmp(axl_strerror(AXL_E_FULL), "unknown error") != 0);
    test_guard_story();
}

/* ---- audit of 1.0.0rc1, 22 December 2026: the findings in this library (C-1 to C-5, W-3, W-12) ---- */

#include "monocypher-ed25519.h"

/* An Ed25519 signature by the holder of sk whose R was moved by the point of order 2, (0, -1): then R
 * is (-x, -y), so y becomes p - y and the sign of x turns over. moved = 0: an ordinary signature. */
static void sign_moved(uint8_t sig[64], const uint8_t sk[64], const uint8_t *msg, size_t n, int moved)
{
    uint8_t hash[64], a[32], r[32], h[32];
    crypto_sha512_ctx c;
    crypto_sha512(hash, sk, 32);
    crypto_eddsa_trim_scalar(a, hash);
    crypto_sha512_init(&c);
    crypto_sha512_update(&c, hash + 32, 32);
    crypto_sha512_update(&c, msg, n);
    crypto_sha512_final(&c, hash);
    crypto_eddsa_reduce(r, hash);
    crypto_eddsa_scalarbase(sig, r);
    if (moved) {
        int sign = sig[31] >> 7, borrow = 0;
        sig[31] &= 0x7f;
        for (int i = 0; i < 32; i++) {
            int d = (i == 0 ? 0xed : i == 31 ? 0x7f : 0xff) - sig[i] - borrow;
            borrow = d < 0;
            sig[i] = (uint8_t)d;
        }
        sig[31] |= (uint8_t)((1 - sign) << 7);
    }
    crypto_sha512_init(&c);
    crypto_sha512_update(&c, sig, 32);
    crypto_sha512_update(&c, sk + 32, 32);
    crypto_sha512_update(&c, msg, n);
    crypto_sha512_final(&c, hash);
    crypto_eddsa_reduce(h, hash);
    crypto_eddsa_mul_add(sig + 32, h, a, r);
}

/* Sign a statement or a token (a map of less than 24 entries with "sig") again, in place. */
static void sign_again(uint8_t *rec, size_t n, const char *label, const uint8_t sk[64], int moved)
{
    static const uint8_t SIG[6] = {0x63, 's', 'i', 'g', 0x58, 0x40};
    uint8_t body[600];
    size_t at = 0, l = strlen(label);
    while (at + 70 < n && memcmp(rec + at, SIG, 6)) at++;
    memcpy(body, label, l);
    memcpy(body + l, rec, at);
    body[l]--; /* one entry less in the map */
    memcpy(body + l + at, rec + at + 70, n - at - 70);
    sign_moved(rec + at + 6, sk, body, l + n - 70, moved);
}

static axl_slice token22(uint8_t *out, const uint8_t sk[64], const uint8_t aud[32], const char *to, uint32_t verbs,
                         int64_t exp, uint8_t nonce, axl_slice apr, const axl_slice *parent)
{
    uint8_t nce[12] = {0};
    axl_slice none = {0, 0}, t = {0, 0};
    nce[0] = nonce;
    t.p = out;
    CHECK(axl_token_issue_terms(sk, aud, to, verbs, exp, AXL_NO_NBF, NULL, nce, none, none, apr, parent, out, 400,
                                &t.n) == AXL_OK);
    return t;
}

static void test_audit_2026_12_22(void)
{
    static axl_row rrows[4], arows[4];
    static uint8_t t1[400], t2[400], many[4][400], rec[AXL_RECORD_MAX];
    static const uint8_t ARGS[5] = {0xa1, 0x62, 'm', 'l', 0x05}, OTHER[6] = {0xa1, 0x62, 'm', 'l', 0x18, 0x32};
    static const uint8_t TRUE_[1] = {0xf5};
    const uint32_t call = 1u << AXL_OP_CALL, both = call | 1u << AXL_OP_DELEGATE;
    uint8_t sk[4][64], pk[4][32], seed[32], sig[64], nce[12] = {0}, aprb[200];
    const uint8_t *owner = pk[0], *agent = pk[1], *device = pk[2], *boss = pk[3];
    const uint16_t shares[4] = {4, 4, 4, 4};
    axl_slice none = {0, 0}, args, other, res, chain[2], apr, s;
    axl_revoke_result rr;
    axl_table revoked, used;
    axl_guard g;
    axl_writer w;
    size_t n;
    for (int i = 0; i < 4; i++) {
        memset(seed, 0x40 + i, 32);
        axl_ed25519_keypair(sk[i], pk[i], seed);
    }
    args.p = ARGS; args.n = sizeof ARGS;
    other.p = OTHER; other.n = sizeof OTHER;
    res.p = TRUE_; res.n = 1;
    memset(&g, 0, sizeof g);
    g.root = owner; g.device = device; g.revoked = &revoked; g.approvals = &used;
    CHECK(axl_table_init(&revoked, AXL_TABLE_REVOKED, rrows, 4, shares, 0) == AXL_OK);
    CHECK(axl_table_init(&used, AXL_TABLE_APPROVALS, arows, 4, shares, 0) == AXL_OK);
    axl_w_init(&w, aprb, sizeof aprb);
    axl_w_map(&w, 1); axl_w_str(&w, "k"); axl_w_bytes(&w, boss, 32);
    apr.p = aprb; apr.n = w.len;
#define GUARDED(ch, len, ar, ex, when) \
    axl_guard_check(&g, (ch), (len), agent, AXL_OP_CALL, "pay", 3, (ar), (ex), (when), AXL_GUARD_RUN, NULL)

    /* C-1: a signature that OpenSSL, and so the Python reference, refuses is refused here too. Its
     * maker holds the key; what it could do is have a chip accept what every host then denies. */
    sign_moved(sig, sk[2], ARGS, sizeof ARGS, 0);
    CHECK(axl_ed25519_verify(sig, device, ARGS, sizeof ARGS) == AXL_OK);
    axl_ed25519_sign(buf, sk[2], ARGS, sizeof ARGS);
    CHECK(memcmp(sig, buf, 64) == 0);
    sign_moved(sig, sk[2], ARGS, sizeof ARGS, 1);
    CHECK(crypto_ed25519_check(sig, device, ARGS, sizeof ARGS) == 0); /* the kind that is meant */
    CHECK(axl_ed25519_verify(sig, device, ARGS, sizeof ARGS) == AXL_E_DECRYPT);
    for (int moved = 0; moved < 2; moved++) {
        int want = moved ? AXL_E_TOKEN : AXL_OK;
        CHECK(axl_receipt_make(sk[2], agent, "pay", 3, args, res, 100, nce, NULL, rec, sizeof rec, &n) == AXL_OK);
        sign_again(rec, n, "AXL/1 receipt", sk[2], moved);
        s.p = rec; s.n = n;
        CHECK(axl_receipt_verify(s, device, "pay", 3, args, res, agent, NULL) == want);
        /* a right that was passed on: the owner's token is fine, the one beneath it is not */
        chain[0] = token22(t1, sk[0], boss, "pa*", both, 2000, 1, none, NULL);
        chain[1] = token22(t2, sk[3], agent, "pay", call, 2000, 2, none, chain);
        sign_again(t2, chain[1].n, "", sk[3], moved);
        CHECK(axl_token_verify(chain, 2, owner, agent, AXL_OP_CALL, "pay", 3, args, 100, NULL, NULL) == want);
        CHECK(GUARDED(chain, 2, args, none, 100) == want);
        CHECK(axl_revoke_make(sk[3], chain[0], rec, sizeof rec, &n) == AXL_OK);
        sign_again(rec, n, "AXL/1 revoke", sk[3], moved);
        s.n = n;
        CHECK(axl_revoke_add(&revoked, s, chain, 1, owner, device, 1, 100, 1, &rr) == want);
        chain[0] = token22(t1, sk[0], agent, "pay", call, 2000, 3, apr, NULL);
        nce[0] = (uint8_t)moved;
        CHECK(axl_approval_make(sk[3], "pay", 3, args, agent, device, 500, nce, rec, sizeof rec, &n) == AXL_OK);
        sign_again(rec, n, "AXL/1 approval", sk[3], moved);
        axl_w_init(&w, buf, sizeof buf);
        axl_w_map(&w, 1); axl_w_str(&w, "apr"); axl_w_array(&w, 1); axl_w_bytes(&w, rec, n);
        s.p = buf; s.n = w.len;
        CHECK(GUARDED(chain, 1, args, s, 100) == (moved ? AXL_E_APPROVAL : AXL_OK));
    }

    /* C-2: a message is never encoded over what it is made of */
    {
        axl_msg m, f;
        uint8_t copy[64];
        size_t len;
        axl_msg_init(&m, AXL_OP_CALL, 7);
        axl_msg_to(&m, "t");
        m.args = args; m.fields |= AXL_F_ARGS;
        CHECK(axl_msg_encode(&m, buf, sizeof buf, &n, 512) == AXL_OK && n < sizeof copy);
        memcpy(copy, buf, n);
        CHECK(axl_msg_decode(&f, buf, n, 512) == AXL_OK);
        f.id = 1000; /* passed on under another number: everything behind it moves two bytes */
        CHECK(axl_msg_encode(&f, buf, sizeof buf, &len, 512) == AXL_E_ARG && memcmp(buf, copy, n) == 0);
        axl_msg_init(&f, AXL_OP_CALL, 1000);
        f.to_text.p = buf + 6; f.to_text.n = 1; f.fields |= AXL_F_TO; /* the tool's name alone lies there */
        CHECK(axl_msg_encode(&f, buf, sizeof buf, &len, 512) == AXL_E_ARG && memcmp(buf, copy, n) == 0);
        CHECK(axl_msg_encode(&f, buf + 7, sizeof buf - 7, &len, 512) == AXL_OK); /* right behind it: fine */
    }

    /* C-3: the clock ran ahead, places were given away, and it was set right */
    chain[0] = token22(t1, sk[0], agent, "pay", call, 2000, 4, none, NULL);
    CHECK(axl_revoke_make(sk[0], chain[0], rec, sizeof rec, &n) == AXL_OK);
    s.p = rec; s.n = n;
    CHECK(axl_revoke_add(&revoked, s, chain, 1, owner, device, 1, 1000, 0, &rr) == AXL_OK && rr.stored);
    CHECK(GUARDED(chain, 1, args, none, 1000) == AXL_E_REVOKED);
    for (int i = 0; i < 4; i++) { /* four more, at 2500 by a wrong clock: the first row is overwritten */
        axl_slice t = token22(many[i], sk[0], boss, "x", call, 9000, (uint8_t)(10 + i), none, NULL);
        CHECK(axl_revoke_make(sk[0], t, rec, sizeof rec, &n) == AXL_OK);
        s.n = n;
        CHECK(axl_revoke_add(&revoked, s, &t, 1, owner, device, 1, 2500, 0, &rr) == AXL_OK && rr.stored);
    }
    CHECK(GUARDED(chain, 1, args, none, 1100) == AXL_E_FULL);          /* was AXL_OK: alive again */
    CHECK(axl_revoke_hit(&revoked, chain, 1, 1100, NULL) == AXL_E_FULL);
    CHECK(axl_revoke_hit(&revoked, chain, 1, 2000, NULL) == AXL_OK);   /* ended by now, so nothing is unknown */
    CHECK(axl_table_init(&revoked, AXL_TABLE_REVOKED, rrows, 4, shares, 0) == AXL_OK);
    CHECK(axl_table_init(&used, AXL_TABLE_APPROVALS, arows, 4, shares, 0) == AXL_OK);
    chain[0] = token22(t1, sk[0], agent, "pay", call, 90000, 5, apr, NULL);
    /* a used approval did not come back before either: there is no room to use it a second time */
    for (int i = 0; i < 7; i++) { /* used, offered again, four others while the clock is ahead, the first again */
        static const int64_t WHEN[7] = {1000, 1001, 2000, 2000, 2000, 2000, 1100};
        nce[0] = (uint8_t)(i == 1 || i == 6 ? 0 : i);
        CHECK(axl_approval_make(sk[3], "pay", 3, args, agent, device, i > 1 && i < 6 ? 3000 : 1500, nce, rec, sizeof rec,
                                &n) == AXL_OK);
        axl_w_init(&w, buf, sizeof buf);
        axl_w_map(&w, 1); axl_w_str(&w, "apr"); axl_w_array(&w, 1); axl_w_bytes(&w, rec, n);
        s.p = buf; s.n = w.len;
        CHECK(GUARDED(chain, 1, args, s, WHEN[i]) == (i == 1 ? AXL_E_APPROVAL : i == 6 ? AXL_E_FULL : AXL_OK));
    }

    /* C-5: a check that was asked for and cannot be made is an error, not a yes */
    CHECK(axl_receipt_make(sk[2], agent, "pay", 3, args, res, 100, nce, NULL, rec, sizeof rec, &n) == AXL_OK);
    s.p = rec; s.n = n;
    CHECK(axl_receipt_verify(s, device, NULL, 0, none, none, NULL, NULL) == AXL_OK);
    CHECK(axl_receipt_verify(s, device, NULL, 0, other, res, agent, NULL) == AXL_E_ARG);
    CHECK(axl_receipt_verify(s, device, "pay", 3, other, res, agent, NULL) == AXL_E_TOKEN);
    res.n = 0;
    CHECK(axl_receipt_verify(s, device, "pay", 3, args, res, agent, NULL) == AXL_E_ARG);
    {   /* a tool named by a number has no text: a right to everything must not cover it by accident */
        static const uint8_t BY_NUMBER[9] = {0xa4, 0, 1, 1, 3, 2, 1, 3, 7};
        axl_msg m;
        CHECK(axl_msg_decode(&m, BY_NUMBER, sizeof BY_NUMBER, 512) == AXL_OK && m.to_is_index && m.to_index == 7);
        chain[0] = token22(t1, sk[0], agent, "*", call, 2000, 6, none, NULL);
        CHECK(axl_token_verify(chain, 1, owner, agent, AXL_OP_CALL, (const char *)m.to_text.p, m.to_text.n, none, 100,
                               device, NULL) == AXL_E_ARG);
        CHECK(axl_guard_check(&g, chain, 1, agent, AXL_OP_CALL, (const char *)m.to_text.p, m.to_text.n, none, none, 100,
                              AXL_GUARD_RUN, NULL) == AXL_E_ARG);
    }
    for (int same = 0; same < 3; same++) { /* one key twice in an approval rule: {k, or: [a, b]} */
        axl_w_init(&w, aprb, sizeof aprb);
        axl_w_map(&w, 2); axl_w_str(&w, "k"); axl_w_bytes(&w, boss, 32);
        axl_w_str(&w, "or"); axl_w_array(&w, 2);
        axl_w_bytes(&w, owner, 32); axl_w_bytes(&w, same == 0 ? device : same == 1 ? owner : boss, 32);
        apr.n = w.len;
        CHECK(axl_token_issue_terms(sk[0], agent, "pay", call, 2000, AXL_NO_NBF, NULL, nce, none, none, apr, NULL, t1,
                                    sizeof t1, &n) == (same ? AXL_E_ARG : AXL_OK));
    }

    /* W-3: only the last star of a pattern is a wildcard */
    {
        static const struct { const char *parent, *child; int want; } P[6] = {
            {"**", "*", AXL_E_TOKEN}, {"pa**", "pa*", AXL_E_TOKEN}, {"pa*", "p*", AXL_E_TOKEN},
            {"pa*", "pa*", AXL_OK}, {"p*", "pa*", AXL_OK}, {"*", "**", AXL_E_TOKEN /* "pay" has no star */}};
        for (int i = 0; i < 6; i++) {
            chain[0] = token22(t1, sk[0], boss, P[i].parent, both, 2000, 7, none, NULL);
            chain[1] = token22(t2, sk[3], agent, P[i].child, call, 2000, 8, none, chain);
            CHECK(axl_token_verify(chain, 2, owner, agent, AXL_OP_CALL, "pay", 3, args, 100, NULL, NULL) == P[i].want);
        }
        CHECK(axl_token_verify(chain, 2, owner, agent, AXL_OP_CALL, "*pay", 4, args, 100, NULL, NULL) == AXL_OK);
    }

    /* W-12: 16 levels below the message map, the same count as in the Python reference's text form */
    for (size_t levels = 13; levels < 17; levels++) {
        axl_msg m;
        axl_w_init(&w, buf, sizeof buf);
        axl_w_map(&w, 1); axl_w_str(&w, "x");
        for (size_t i = 0; i < levels; i++) axl_w_array(&w, 1);
        axl_w_uint(&w, 1);
        axl_msg_init(&m, AXL_OP_CALL, 1);
        axl_msg_to(&m, "pay");
        m.args.p = buf; m.args.n = w.len; m.fields |= AXL_F_ARGS;
        CHECK((axl_msg_encode(&m, rec, sizeof rec, &n, 512) == AXL_OK) == (levels <= 14));
    }
}

int main(void)
{
    printf("AXL C core %s, hot paths: %s\n", AXL_LIB_VERSION, axl_asm_backend());
    test_blake();
    test_floats();
    test_messages();
    test_encode_examples();
    test_noise();
    test_replay_window();
    test_hello();
    test_tokens();
    test_token_issue();
    test_hot_paths();
    test_misc();
    test_psk_and_hybrid(); /* after test_misc: it registers the random source on bare metal */
    test_reopen();
    test_audit_2026_12_19();
    test_audit_round2();
    test_audit_compaction();
    test_pico();
    test_guard();
    test_guard_review();
    test_audit_2026_12_22();
    printf("%d checks, %d failed (%u message, %u noise, %u token vectors from the Python reference)\n",
           checks, fails, (unsigned)N(MSGS), (unsigned)N(NOISE), (unsigned)N(TOKENS));
    return fails ? 1 : 0;
}
