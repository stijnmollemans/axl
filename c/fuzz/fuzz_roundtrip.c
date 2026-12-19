/* libFuzzer target (audit round 2): full handshake round trips for every pattern, with an
 * optional single mutation of one handshake message, in-place and separate-buffer reads,
 * then stream + datagram transport, hello build/verify with real keys, frame/unframe.
 * Input: [pattern][flags][mut_msg][mut_off:2][mut_xor][payload bytes...]
 * Invariants:
 *   - no mutation: both sides finish, same handshake hash, payloads round-trip, hello verifies
 *     in both directions and is refused in the wrong direction / on another channel;
 *   - a mutated handshake message never leads to two finished sides. */
#include "axl.h"
#include <assert.h>
#include <string.h>

static uint8_t ctr;
static int det_rng(void *ctx, uint8_t *out, size_t n) { (void)ctx; for (size_t i = 0; i < n; i++) out[i] = (uint8_t)(ctr++ * 37 + 11); return 0; }

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    static uint8_t wire[3][2048], a_out[2048], b_out[2048], tmp[2048], tmp2[2048];
    axl_keypair is, rs; uint8_t sk[32], ed_i[64], ed_r[64], pk_i[32], pk_r[32], seed[32], peer[32];
    axl_handshake hi, hr; axl_transport ti, tr; size_t wn[3], pn, n, n2;
    if (size < 6) return 0;
    int pattern = data[0] % 6, flags = data[1], mut_msg = data[2] % 4; /* 3 = no mutation */
    size_t mut_off = (size_t)data[3] << 8 | data[4]; uint8_t mut_xor = data[5];
    const uint8_t *pay = data + 6; size_t plen = (size - 6) % 600;
    int mutated = 0, step = 0;
    ctr = data[1]; axl_set_random(det_rng, 0);
    memset(sk, 7, 32); axl_keypair_from_private(&is, sk);
    memset(sk, 9, 32); axl_keypair_from_private(&rs, sk);
    memset(seed, 1, 32); axl_ed25519_keypair(ed_i, pk_i, seed);
    memset(seed, 2, 32); axl_ed25519_keypair(ed_r, pk_r, seed);
    assert(axl_hs_init(&hi, pattern, 1, &is, rs.pub) == AXL_OK);
    assert(axl_hs_init(&hr, pattern, 0, &rs, is.pub) == AXL_OK);
    while (!axl_hs_done(&hi) || !axl_hs_done(&hr)) {
        axl_handshake *w = axl_hs_my_turn(&hi) ? &hi : &hr, *r = w == &hi ? &hr : &hi;
        assert(step < 3 && axl_hs_my_turn(w) && !axl_hs_my_turn(r));
        assert(axl_hs_write(w, pay, plen, wire[step], sizeof wire[step], &wn[step]) == AXL_OK);
        assert(wn[step] <= plen + 32 + 48 + 16);
        if (mut_msg == step && mut_xor) { wire[step][mut_off % wn[step]] ^= mut_xor; mutated = 1; }
        int rc;
        if (flags & (1 << step)) {            /* in-place read (audit C3 path) */
            memcpy(tmp, wire[step], wn[step]);
            rc = axl_hs_read(r, tmp, wn[step], tmp, sizeof tmp, &pn);
        } else {
            rc = axl_hs_read(r, wire[step], wn[step], tmp, sizeof tmp, &pn);
        }
        if (rc != AXL_OK) {
            assert(mutated);                   /* an honest run never fails */
            assert(axl_hs_read(r, wire[step], wn[step], tmp, sizeof tmp, &pn) == AXL_E_STATE);
            assert(axl_hs_split(r, &tr) == AXL_E_STATE);
            return 0;
        }
        if (!mutated) assert(pn == plen && (plen == 0 || memcmp(tmp, pay, plen) == 0));
        step++;
    }
    assert(!mutated);                          /* a tampered handshake must not finish on both sides */
    assert(axl_hs_split(&hi, &ti) == AXL_OK && axl_hs_split(&hr, &tr) == AXL_OK);
    assert(axl_hs_split(&hi, &ti) == AXL_E_STATE);
    assert(memcmp(ti.hh, tr.hh, 32) == 0);
    /* hello, both directions, with real keys */
    {
        axl_msg m; axl_slice none = {0, 0}; axl_transport other = tr;
        assert(axl_hello_build(&ti, ed_i, none, a_out, sizeof a_out, &n, AXL_NANO_MAX) == AXL_OK);
        assert(axl_msg_decode(&m, a_out, n, AXL_NANO_MAX) == AXL_OK);
        assert(axl_hello_verify(&tr, &m, pk_r, peer) == AXL_OK && memcmp(peer, pk_i, 32) == 0);
        assert(axl_hello_verify(&ti, &m, pk_r, peer) == AXL_E_HELLO);   /* reflected to the sender */
        assert(axl_hello_verify(&tr, &m, pk_i, peer) == AXL_E_HELLO);   /* our own key */
        other.hh[data[1] % 32] ^= 1;
        assert(axl_hello_verify(&other, &m, pk_r, peer) == AXL_E_HELLO); /* another channel */
        assert(axl_hello_build(&tr, ed_r, none, a_out, sizeof a_out, &n, AXL_NANO_MAX) == AXL_OK);
        assert(axl_msg_decode(&m, a_out, n, AXL_NANO_MAX) == AXL_OK);
        assert(axl_hello_verify(&ti, &m, pk_i, peer) == AXL_OK && memcmp(peer, pk_r, 32) == 0);
    }
    if (flags & 0x40) {                        /* stream, then framing */
        axl_slice s; size_t used;
        assert(axl_tr_encrypt(&ti, pay, plen, a_out, sizeof a_out, &n) == AXL_OK && n == plen + 16);
        assert(axl_frame(a_out, n, tmp2, sizeof tmp2, &n2) == AXL_OK && n2 == n + 2);
        assert(axl_unframe(tmp2, n2 - 1, &s, &used) == AXL_E_SPACE);
        assert(axl_unframe(tmp2, n2, &s, &used) == AXL_OK && used == n2 && s.n == n);
        memcpy(b_out, s.p, s.n);
        if (mut_xor & 1) { b_out[mut_off % n] ^= 0x80; assert(axl_tr_decrypt(&tr, b_out, n, b_out, sizeof b_out, &pn) == AXL_E_DECRYPT); b_out[mut_off % n] ^= 0x80; }
        assert(axl_tr_decrypt(&tr, b_out, n, b_out, sizeof b_out, &pn) == AXL_OK && pn == plen && (!plen || !memcmp(b_out, pay, plen)));
        assert(axl_tr_decrypt(&tr, a_out, n, b_out, sizeof b_out, &pn) == AXL_E_DECRYPT); /* replay */
        int one_way = pattern <= AXL_NOISE_K;
        assert((axl_tr_encrypt(&tr, pay, plen, a_out, sizeof a_out, &n) == AXL_OK) == !one_way);
        if (!one_way) assert(axl_tr_decrypt(&ti, a_out, n, tmp, sizeof tmp, &pn) == AXL_OK && pn == plen);
    } else {                                   /* datagram: reorder, replay, tamper */
        axl_datagram di, dr; size_t n0, n1;
        assert(axl_dg_init(&di, &ti) == AXL_OK && axl_dg_init(&dr, &tr) == AXL_OK);
        assert(axl_dg_init(&di, &ti) == AXL_E_STATE && axl_tr_encrypt(&ti, pay, plen, a_out, sizeof a_out, &n) == AXL_E_STATE);
        assert(axl_dg_encrypt(&di, pay, plen, a_out, sizeof a_out, &n0) == AXL_OK);
        assert(axl_dg_encrypt(&di, pay, plen, b_out, sizeof b_out, &n1) == AXL_OK);
        assert(axl_dg_decrypt(&dr, b_out, n1, tmp, sizeof tmp, &pn) == AXL_OK && pn == plen);
        a_out[8 + mut_off % (n0 - 8)] ^= 1;
        assert(axl_dg_decrypt(&dr, a_out, n0, tmp, sizeof tmp, &pn) == AXL_E_DECRYPT);
        a_out[8 + mut_off % (n0 - 8)] ^= 1;
        assert(axl_dg_decrypt(&dr, a_out, n0, tmp, sizeof tmp, &pn) == AXL_OK && (!plen || !memcmp(tmp, pay, plen)));
        assert(axl_dg_decrypt(&dr, a_out, n0, tmp, sizeof tmp, &pn) == AXL_E_REPLAY);
        assert(axl_dg_decrypt(&dr, b_out, n1, tmp, sizeof tmp, &pn) == AXL_E_REPLAY);
    }
    return 0;
}
