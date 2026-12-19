/* libFuzzer target: capability token semantics past the signature check.
 * Input: [nchain:1][op:1][target:1][for each token: len:2, unsigned canonical CBOR map][args...].
 * The harness signs token i with key i (token 0 with the root key), so the
 * fuzzer explores chain linking, ops/target/expiry narrowing and lim checks.
 * Invariant checked: an accepted chain never grants more than its root token:
 * the requested op must be in the root's ops and the target must match it. */
#include "axl.h"
#include <assert.h>
#include <string.h>

static void key_of(int i, uint8_t sk[64], uint8_t pk[32])
{
    uint8_t seed[32];
    memset(seed, 0x30 + i, 32);
    axl_ed25519_keypair(sk, pk, seed);
}

/* sign map `m` (canonical, no "sig") with sk, write the token into out */
static int sign_token(const uint8_t *m, size_t n, const uint8_t sk[64], uint8_t *out, size_t cap, size_t *outn)
{
    static uint8_t pairs[2048];
    axl_reader r;
    axl_item it;
    axl_writer w, b;
    uint8_t sig[64];
    if (axl_cbor_check(m, n, AXL_CBOR_GENERIC)) return -1;
    axl_r_init(&r, m, n);
    if (axl_r_next(&r, &it) || it.type != AXL_T_MAP || it.u > 15) return -1;
    if (n - r.i + 80 > sizeof pairs) return -1;
    axl_ed25519_sign(sig, sk, m, n);
    axl_w_init(&w, pairs, sizeof pairs);
    axl_w_raw(&w, m + r.i, n - r.i);
    axl_w_str(&w, "sig");
    axl_w_bytes(&w, sig, 64);
    if (w.err) return -1;
    axl_w_init(&b, out, cap);
    axl_w_map_sorted(&b, pairs, w.len, (size_t)it.u + 1);
    if (b.err) return -1;
    *outn = b.len;
    return 0;
}

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    static uint8_t toks[AXL_MAX_CHAIN][2200];
    axl_slice chain[AXL_MAX_CHAIN], args = {0, 0}, leaf;
    uint8_t sk[64], root[32], pk[32], holder[32];
    size_t n = 0, i = 3, want;
    if (size < 4) return 0;
    want = (size_t)(data[0] % AXL_MAX_CHAIN) + 1;
    int op = data[1] % 10;
    key_of(0, sk, root);
    while (n < want && size - i >= 2) {
        size_t len = (size_t)data[i] << 8 | data[i + 1], tn;
        i += 2;
        if (len > size - i) return 0;
        key_of((int)n, sk, pk);
        if (sign_token(data + i, len, sk, toks[n], sizeof toks[n], &tn)) return 0;
        chain[n].p = toks[n]; chain[n].n = tn;
        n++;
        i += len;
    }
    if (n == 0) return 0;
    if (i < size) { args.p = data + i; args.n = size - i; }
    if (args.n && axl_cbor_check(args.p, args.n, AXL_CBOR_VALUE) != AXL_OK) args.n = 0;
    key_of((int)n, sk, holder); /* holder = key n */
    static const char *targets[] = {"lamp.set", "bank.pay", "lamp.get", "x"};
    const char *tg = targets[data[2] & 3];
    if (axl_token_verify(chain, n, root, holder, op, tg, strlen(tg), args, 1700000000, root, &leaf) == AXL_OK) {
        /* the root token must itself allow op and target */
        axl_slice ops, to;
        axl_item a, o, t;
        int found = 0;
        assert(axl_map_get(chain[0], "ops", &ops) == AXL_OK);
        axl_reader r;
        axl_r_init(&r, ops.p, ops.n);
        assert(axl_r_next(&r, &a) == AXL_OK);
        for (uint64_t k = 0; k < a.u; k++) {
            assert(axl_r_next(&r, &o) == AXL_OK);
            if (o.len == strlen(axl_op_name(op)) && memcmp(o.s, axl_op_name(op), o.len) == 0) found = 1;
        }
        assert(found);
        assert(axl_map_get(chain[0], "to", &to) == AXL_OK && axl_item_of(to, &t) == AXL_OK);
        if (t.len && t.s[t.len - 1] == '*') assert(strlen(tg) >= t.len - 1 && memcmp(tg, t.s, t.len - 1) == 0);
        else assert(t.len == strlen(tg) && memcmp(tg, t.s, t.len) == 0);
    }
    return 0;
}
