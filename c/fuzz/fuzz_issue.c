/* libFuzzer target (audit round 2): axl_token_issue + axl_w_map_sorted. Input: [n_tokens][ops_mask:2][flags][to_len][to...][exp:8][nbf:8][lim...]
 * Invariants: whatever issue() returns OK for is canonical CBOR and verifies as a one-token
 * chain for an allowed op/target at a valid time; a delegated copy (same fields, parent set)
 * verifies as a two-token chain; and axl_w_map_sorted never emits non-canonical maps from
 * canonical pairs. */
#include "axl_internal.h"
#include <assert.h>
#include <string.h>

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    uint8_t sk0[64], pk0[32], sk1[64], pk1[32], sk2[64], pk2[32], seed[32], rsc[32], nce[12];
    static uint8_t t0[4096], t1[4096], sorted[4096]; char to[256];
    size_t n0, n1, i = 0; axl_slice lim = {0, 0}, none = {0, 0}, chain[2], leaf; axl_writer w;
    if (size < 22) return 0;
    uint32_t mask = ((uint32_t)data[0] << 8 | data[1]) & 0x7FF; int flags = data[2]; size_t tl = data[3];
    i = 4; if (tl > size - i - 16) tl = size - i - 16;
    memcpy(to, data + i, tl); to[tl] = 0; i += tl;
    int64_t exp, nbf; memcpy(&exp, data + i, 8); memcpy(&nbf, data + i + 8, 8); i += 16;
    if (i < size && !(flags & 8)) { lim.p = data + i; lim.n = size - i; }
    memset(seed, 1, 32); axl_ed25519_keypair(sk0, pk0, seed);
    memset(seed, 2, 32); axl_ed25519_keypair(sk1, pk1, seed);
    memset(seed, 3, 32); axl_ed25519_keypair(sk2, pk2, seed);
    memset(rsc, 0x55, 32); memset(nce, 0x66, 12);
    /* 1. map_sorted on arbitrary pair bytes: canonical in => canonical out */
    {
        size_t cnt = (size_t)(flags >> 4);
        axl_w_init(&w, sorted, sizeof sorted);
        axl_w_map_sorted(&w, lim.p, lim.n, cnt); /* NULL pairs: only the empty map (R-C10) */
        if (!lim.p) assert(cnt ? w.err != 0 : (w.err == 0 && w.len == 1));
        if (!w.err && lim.p) {
            axl_reader r; axl_slice it; int all = 1;
            axl_r_init(&r, lim.p, lim.n);
            for (size_t k = 0; k < 2 * cnt; k++) {
                assert(axl_r_skip(&r, &it) == AXL_OK);
                if (axl_cbor_check_depth(it.p, it.n, AXL_CBOR_GENERIC, 1)) all = 0; /* depth 1: the item sits inside the map */
                if (!(k & 1) && (it.p[0] >> 5) > 3) all = 0; /* key type not allowed in a map */
            }
            if (all) assert(axl_cbor_check(sorted, w.len, AXL_CBOR_GENERIC) == AXL_OK);
        }
    }
    /* 2. issue, then verify what we issued */
    int rc = axl_token_issue(sk0, pk1, to, mask, exp, (flags & 1) ? nbf : AXL_NO_NBF, (flags & 2) ? rsc : NULL,
                             (flags & 4) ? nce : NULL, lim, NULL, t0, sizeof t0, &n0);
    if (rc != AXL_OK) return 0;
    assert(axl_cbor_check(t0, n0, AXL_CBOR_GENERIC) == AXL_OK);
    if (exp == INT64_MIN || ((flags & 1) && nbf >= exp)) return 0;
    int op = -1; for (int k = 0; k < 10; k++) if (mask & (1u << k)) op = k;
    int64_t now = (flags & 1) ? nbf : exp - 1;
    if (now < 0) return 0; /* a token without nbf is valid from time 0 on (R-C5); the unit tests cover earlier times */
    size_t tgt = strlen(to); if (tgt && to[tgt - 1] == '*') tgt--;       /* a target the pattern allows */
    chain[0].p = t0; chain[0].n = n0;
    assert(axl_token_verify(chain, 1, pk0, pk1, op, to, tgt, none, now, (flags & 2) ? rsc : NULL, &leaf) == AXL_OK);
    assert(axl_token_verify(chain, 1, pk0, pk1, op, to, tgt, none, exp, rsc, &leaf) == AXL_E_TOKEN); /* expired */
    assert(axl_token_verify(chain, 1, pk0, pk2, op, to, tgt, none, now, rsc, &leaf) == AXL_E_TOKEN); /* other holder */
    assert(axl_token_verify(chain, 1, pk1, pk1, op, to, tgt, none, now, rsc, &leaf) == AXL_E_TOKEN); /* other root */
    if (flags & 2) assert(axl_token_verify(chain, 1, pk0, pk1, op, to, tgt, none, now, pk2, &leaf) == AXL_E_TOKEN);
    /* 3. delegate with identical rights: must verify; without rsc when the parent has one: must not */
    rc = axl_token_issue(sk1, pk2, to, mask, exp, AXL_NO_NBF, (flags & 2) ? rsc : NULL, NULL, lim, &chain[0], t1, sizeof t1, &n1);
    assert(rc == AXL_OK);
    chain[1].p = t1; chain[1].n = n1;
    assert(axl_token_verify(chain, 2, pk0, pk2, op, to, tgt, none, now, (flags & 2) ? rsc : NULL, &leaf) == AXL_OK);
    assert(axl_token_verify(chain + 1, 1, pk0, pk2, op, to, tgt, none, now, rsc, &leaf) == AXL_E_TOKEN); /* leaf alone */
    if (flags & 2) {
        assert(axl_token_issue(sk1, pk2, to, mask, exp, AXL_NO_NBF, NULL, NULL, lim, &chain[0], t1, sizeof t1, &n1) == AXL_OK);
        chain[1].n = n1;
        assert(axl_token_verify(chain, 2, pk0, pk2, op, to, tgt, none, now, rsc, &leaf) == AXL_E_TOKEN);
    }
    return 0;
}
