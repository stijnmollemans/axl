/* AXL capability tokens: offline verification of a delegation chain.
 * Mirrors python/volmandaat/token.py (verify_chain). Originated by Stijn Mollemans.
 * Apache-2.0. */
#include "axl_internal.h"
#include <string.h>

/* ---- exact numbers (CBOR uint / negint / float), compared like Python ------ */

typedef axl_num num_t;
typedef axl_tok tok_t;
#define num_of axl_i_num_of
#define num_cmp axl_i_num_cmp
#define num_i64 axl_i_num_i64
#define check_lim axl_i_bounds
#define arg_get axl_i_arg_get

int axl_i_num_of(const axl_item *it, axl_num *n)
{
    if (it->type == AXL_T_UINT) { n->kind = 0; n->u = it->u; return 1; }
    if (it->type == AXL_T_NEGINT) { n->kind = 1; n->u = it->u; return 1; }
    if (it->type == AXL_T_FLOAT) { n->kind = 2; n->f = it->f; return 1; }
    return 0;
}

#define TWO64 18446744073709551616.0

/* compare integer a (kind 0/1) with double d: -1, 0, 1, or 2 if unordered */
static int cmp_int_dbl(const num_t *a, double d)
{
    if (d != d) return 2;
    if (a->kind == 0) {
        if (d < 0) return 1;
        if (d >= TWO64) return -1;
        uint64_t ud = (uint64_t)d;
        double frac = d - (double)ud;
        if (a->u < ud) return -1;
        if (a->u > ud) return 1;
        return frac > 0 ? -1 : 0;
    }
    /* a = -1 - m, |a| = m + 1 in [1, 2^64] */
    if (d >= 0) return -1;
    double md = -d;
    if (md >= TWO64) {
        if (md == TWO64 && a->u == UINT64_MAX) return 0;
        return 1; /* |a| < |d| */
    }
    uint64_t ud = (uint64_t)md;
    double frac = md - (double)ud;
    if (a->u == UINT64_MAX) return -1; /* |a| = 2^64 > |d| */
    uint64_t mag = a->u + 1;
    if (mag < ud) return 1;
    if (mag > ud) return -1;
    return frac > 0 ? 1 : 0;
}

int axl_i_num_cmp(const axl_num *a, const axl_num *b)
{
    if (a->kind == 2 && b->kind == 2) {
        if (a->f != a->f || b->f != b->f) return 2;
        return a->f < b->f ? -1 : (a->f > b->f ? 1 : 0);
    }
    if (a->kind == 2) {
        int c = cmp_int_dbl(b, a->f);
        return c == 2 ? 2 : -c;
    }
    if (b->kind == 2) return cmp_int_dbl(a, b->f);
    if (a->kind != b->kind) return a->kind == 1 ? -1 : 1;
    if (a->u == b->u) return 0;
    if (a->kind == 0) return a->u < b->u ? -1 : 1;
    return a->u > b->u ? -1 : 1; /* negatives: bigger m = smaller value */
}

axl_num axl_i_num_i64(int64_t v)
{
    num_t n;
    if (v >= 0) { n.kind = 0; n.u = (uint64_t)v; }
    else { n.kind = 1; n.u = (uint64_t)(-(v + 1)); }
    n.f = 0;
    return n;
}

/* ---- token parsing ------------------------------------------------------------ */

static int text_is(const axl_item *k, const char *s)
{
    size_t n = strlen(s);
    return k->type == AXL_T_TEXT && k->len == n && memcmp(k->s, s, n) == 0;
}

static int op_known(const uint8_t *s, size_t n)
{
    for (int i = 0; i < 10; i++) {
        const char *o = axl_op_name(i);
        if (strlen(o) == n && memcmp(o, s, n) == 0) return 1;
    }
    return 0;
}

int axl_i_bounds(axl_slice lim)
{
    axl_reader r;
    axl_item m, k, a, lo, hi;
    num_t nlo, nhi;
    axl_r_init(&r, lim.p, lim.n);
    if (axl_r_next(&r, &m) || m.type != AXL_T_MAP) return AXL_E_TOKEN;
    for (uint64_t i = 0; i < m.u; i++) {
        if (axl_r_next(&r, &k) || k.type != AXL_T_TEXT) return AXL_E_TOKEN;
        if (axl_r_next(&r, &a) || a.type != AXL_T_ARRAY || a.u != 2) {
            return AXL_E_TOKEN;
        }
        if (axl_r_next(&r, &lo) || !num_of(&lo, &nlo)) return AXL_E_TOKEN;
        if (axl_r_next(&r, &hi) || !num_of(&hi, &nhi)) return AXL_E_TOKEN;
        int c = num_cmp(&nlo, &nhi);
        if (c != -1 && c != 0) return AXL_E_TOKEN;
    }
    return AXL_OK;
}

static int parse_token(axl_slice raw, tok_t *t)
{
    axl_reader r;
    axl_item m;
    int have_exp = 0;
    memset(t, 0, sizeof *t);
    t->raw = raw;
    if (axl_cbor_check(raw.p, raw.n, AXL_CBOR_GENERIC)) return AXL_E_TOKEN;
    axl_r_init(&r, raw.p, raw.n);
    if (axl_r_next(&r, &m) || m.type != AXL_T_MAP) return AXL_E_TOKEN;
    t->count = (size_t)m.u;
    for (uint64_t i = 0; i < m.u; i++) {
        axl_item k, v;
        axl_slice vraw;
        size_t entry_start = r.i;
        if (axl_r_next(&r, &k) || k.type != AXL_T_TEXT) return AXL_E_TOKEN;
        if (axl_r_skip(&r, &vraw) || axl_item_of(vraw, &v)) return AXL_E_TOKEN;
        if (text_is(&k, "iss") || text_is(&k, "aud") || text_is(&k, "prf") || text_is(&k, "rsc")) {
            if (v.type != AXL_T_BYTES || v.len != 32) return AXL_E_TOKEN;
            if (k.s[0] == 'i') t->iss = v.s;
            else if (k.s[0] == 'a') t->aud = v.s;
            else if (k.s[0] == 'p') t->prf = v.s;
            else t->rsc = v.s;
        } else if (text_is(&k, "sig")) {
            if (v.type != AXL_T_BYTES || v.len != 64) return AXL_E_TOKEN;
            t->sig = v.s;
            t->sig_start = entry_start;
            t->sig_end = r.i;
        } else if (text_is(&k, "to")) {
            if (v.type != AXL_T_TEXT || v.len == 0) return AXL_E_TOKEN;
            t->to.p = v.s; t->to.n = v.len;
        } else if (text_is(&k, "ops")) {
            axl_reader ar;
            axl_item a, o;
            axl_r_init(&ar, vraw.p, vraw.n);
            if (axl_r_next(&ar, &a) || a.type != AXL_T_ARRAY || a.u == 0) return AXL_E_TOKEN;
            for (uint64_t j = 0; j < a.u; j++)
                if (axl_r_next(&ar, &o) || o.type != AXL_T_TEXT || !op_known(o.s, o.len)) return AXL_E_TOKEN;
            t->ops = vraw;
        } else if (text_is(&k, "exp") || text_is(&k, "nbf")) {
            num_t n;
            if (v.type != AXL_T_UINT && v.type != AXL_T_NEGINT) return AXL_E_TOKEN;
            num_of(&v, &n);
            if (k.s[0] == 'e') { t->exp = n; have_exp = 1; }
            else { t->nbf = n; t->has_nbf = 1; }
        } else if (text_is(&k, "nce")) {
            if (v.type != AXL_T_BYTES || v.len > 32) return AXL_E_TOKEN; /* no padding to any size */
        } else if (text_is(&k, "lim")) {
            if (check_lim(vraw)) return AXL_E_TOKEN;
            t->lim = vraw;
        } else if (text_is(&k, "bud")) {
            t->bud = vraw; /* shape and use: axl_guard.c (SPEC 5.9); refused without it */
        } else if (text_is(&k, "apr")) {
            t->apr = vraw; /* SPEC 5.10 */
        } else {
            return AXL_E_TOKEN; /* unknown field */
        }
    }
    if (!t->iss || !t->aud || !t->sig || !t->to.p || !t->ops.p || !have_exp) return AXL_E_TOKEN;
    return AXL_OK;
}

static int check_sig(const tok_t *t)
{
    uint8_t hdr[9];
    axl_writer w;
    const uint8_t *body = t->raw.p;
    size_t hdr_len, first;
    axl_reader r;
    axl_item m;
    axl_w_init(&w, hdr, sizeof hdr);
    axl_w_map(&w, t->count - 1);
    hdr_len = w.len;
    axl_r_init(&r, t->raw.p, t->raw.n);
    axl_r_next(&r, &m);
    first = r.i; /* end of the original map header */
    return axl_ed25519_verify3(t->sig, t->iss, hdr, hdr_len,
                               body + first, t->sig_start - first,
                               body + t->sig_end, t->raw.n - t->sig_end);
}

static int ops_has(axl_slice ops, const uint8_t *s, size_t n)
{
    axl_reader r;
    axl_item a, o;
    axl_r_init(&r, ops.p, ops.n);
    axl_r_next(&r, &a);
    for (uint64_t j = 0; j < a.u; j++) {
        axl_r_next(&r, &o);
        if (o.len == n && memcmp(o.s, s, n) == 0) return 1;
    }
    return 0;
}

static int ops_subset(axl_slice child, axl_slice parent)
{
    axl_reader r;
    axl_item a, o;
    axl_r_init(&r, child.p, child.n);
    axl_r_next(&r, &a);
    for (uint64_t j = 0; j < a.u; j++) {
        axl_r_next(&r, &o);
        if (!ops_has(parent, o.s, o.len)) return 0;
    }
    return 1;
}

/* target within pattern: exact, or prefix when the pattern ends in '*' */
static int pattern_match(const uint8_t *s, size_t n, axl_slice pat)
{
    if (pat.n && pat.p[pat.n - 1] == '*')
        return n >= pat.n - 1 && memcmp(s, pat.p, pat.n - 1) == 0;
    return n == pat.n && memcmp(s, pat.p, n) == 0;
}

/* Does every target that matches child match parent? Only a last '*' is a wildcard: it is not part of
 * the text that is compared, or "a*" would fit inside "a**" (python: _pattern_within). */
static int pattern_within(axl_slice child, axl_slice parent)
{
    if (parent.n && parent.p[parent.n - 1] == '*' && child.n && child.p[child.n - 1] == '*') child.n--;
    return pattern_match(child.p, child.n, parent);
}

/* look up [lo, hi] for key in a lim map */
static int lim_get(axl_slice lim, const uint8_t *key, size_t kn, num_t *lo, num_t *hi)
{
    axl_reader r;
    axl_item m, k, a, l, h;
    if (!lim.n) return 0;
    axl_r_init(&r, lim.p, lim.n);
    axl_r_next(&r, &m);
    for (uint64_t i = 0; i < m.u; i++) {
        axl_r_next(&r, &k);
        axl_r_next(&r, &a);
        axl_r_next(&r, &l);
        axl_r_next(&r, &h);
        if (k.len == kn && memcmp(k.s, key, kn) == 0) {
            num_of(&l, lo);
            num_of(&h, hi);
            return 1;
        }
    }
    return 0;
}

/* Find an argument by its name. The names in a token's lim, bud.sum and apr.free are the names
 * of the arguments as they are in the message, byte for byte: the binary form has no escape,
 * so an argument called "$top" or "~x" is found under exactly that name (the reference host
 * compares the same way: bridge.py hands the un-escaped arguments to the checks). Arguments
 * that are not a map hold no named argument. Returns 1 and the item if present. */
int axl_i_arg_get(axl_slice args, const uint8_t *key, size_t kn, axl_item *out)
{
    axl_reader r;
    axl_item m, k;
    if (!args.n) return 0;
    axl_r_init(&r, args.p, args.n);
    if (axl_r_next(&r, &m) || m.type != AXL_T_MAP) return 0;
    for (uint64_t i = 0; i < m.u; i++) {
        axl_slice v;
        if (axl_r_next(&r, &k)) return 0;
        if (k.type != AXL_T_TEXT) {
            if (k.type == AXL_T_ARRAY || k.type == AXL_T_MAP || k.type == AXL_T_TAG) return 0;
        }
        if (axl_r_skip(&r, &v)) return 0;
        if (k.type == AXL_T_TEXT && k.len == kn && memcmp(k.s, key, kn) == 0)
            return axl_item_of(v, out) == AXL_OK;
    }
    return 0;
}

void axl_token_hash(uint8_t out[32], axl_slice token) { axl_blake2s(out, token.p, token.n); }

/* The walk over a chain that both axl_token_verify and the guards (axl_guard.c) use.
 *
 * now == NULL: links only (python: chain_links). Signatures, issuers and narrowing are checked;
 * validity in time, the device, the holder and the call are not. That is for a statement about
 * a token (a withdrawal, SPEC 5.11), not for using it.
 * terms == NULL: a token that carries a budget or an approval rule is refused, because this
 * caller does not enforce them (SPEC 5.2). Otherwise terms() checks their shape.
 * toks: NULL, or room for n tokens, filled root first. */
int axl_i_chain(const axl_slice *chain, size_t n, const uint8_t root[32], const uint8_t *holder,
                const char *opname, const char *target, size_t target_len, axl_slice args,
                const axl_num *now, const uint8_t *verifier, axl_i_terms_fn terms, axl_tok *toks)
{
    tok_t prev, cur;
    uint8_t prev_hash[32];
    num_t zero = num_i64(0);
    if (n == 0 || n > AXL_MAX_CHAIN) return AXL_E_TOKEN;
    for (size_t i = 0; i < n; i++) {
        if (parse_token(chain[i], &cur)) return AXL_E_TOKEN;
        if (cur.bud.n || cur.apr.n) {
            if (!terms || terms(&cur)) return AXL_E_TOKEN;
        }
        /* who it claims to come from first: a stranger's chain costs no signature check */
        if (i == 0) {
            if (!axl_ct_equal(cur.iss, root, 32)) return AXL_E_TOKEN;
            if (cur.prf) return AXL_E_TOKEN;
        } else {
            if (!axl_ct_equal(cur.iss, prev.aud, 32)) return AXL_E_TOKEN;
            if (!cur.prf || !axl_ct_equal(cur.prf, prev_hash, 32)) return AXL_E_TOKEN;
            if (!ops_subset(cur.ops, prev.ops)) return AXL_E_TOKEN;
            if (!pattern_within(cur.to, prev.to)) return AXL_E_TOKEN;
            if (num_cmp(&cur.exp, &prev.exp) == 1) return AXL_E_TOKEN;
            if (prev.rsc && (!cur.rsc || !axl_ct_equal(cur.rsc, prev.rsc, 32))) return AXL_E_TOKEN;
            if (prev.lim.n) {
                axl_reader r;
                axl_item m, k, a, l, h;
                axl_r_init(&r, prev.lim.p, prev.lim.n);
                axl_r_next(&r, &m);
                for (uint64_t j = 0; j < m.u; j++) {
                    num_t plo, phi, clo, chi;
                    axl_r_next(&r, &k); axl_r_next(&r, &a);
                    axl_r_next(&r, &l); axl_r_next(&r, &h);
                    num_of(&l, &plo); num_of(&h, &phi);
                    if (!lim_get(cur.lim, k.s, k.len, &clo, &chi)) return AXL_E_TOKEN;
                    /* reject if child lo < parent lo or child hi > parent hi */
                    if (num_cmp(&clo, &plo) == -1 || num_cmp(&chi, &phi) == 1) return AXL_E_TOKEN;
                }
            }
        }
        if (check_sig(&cur)) return AXL_E_TOKEN;
        if (now) {
            if (cur.rsc && (!verifier || !axl_ct_equal(cur.rsc, verifier, 32))) return AXL_E_TOKEN;
            /* an absent nbf counts as 0, exactly like the reference (R-C5) */
            if (num_cmp(cur.has_nbf ? &cur.nbf : &zero, now) == 1) return AXL_E_TOKEN;
            if (num_cmp(&cur.exp, now) != 1) return AXL_E_TOKEN;
        }
        axl_token_hash(prev_hash, cur.raw);
        prev = cur;
        if (toks) toks[i] = cur;
    }
    if (!now) return AXL_OK;
    if (!axl_ct_equal(prev.aud, holder, 32)) return AXL_E_TOKEN;
    if (!ops_has(prev.ops, (const uint8_t *)opname, strlen(opname))) return AXL_E_TOKEN;
    if (!pattern_match((const uint8_t *)target, target_len, prev.to)) return AXL_E_TOKEN;
    if (prev.lim.n) {
        axl_reader r;
        axl_item m, k, a, l, h, v;
        axl_r_init(&r, prev.lim.p, prev.lim.n);
        axl_r_next(&r, &m);
        /* arguments that are one untrusted text and not a map: no bound can be checked on them */
        if (m.u && args.n && (axl_item_of(args, &a) || a.type != AXL_T_MAP)) return AXL_E_TOKEN;
        for (uint64_t j = 0; j < m.u; j++) {
            num_t lo, hi, nv;
            axl_r_next(&r, &k); axl_r_next(&r, &a);
            axl_r_next(&r, &l); axl_r_next(&r, &h);
            num_of(&l, &lo); num_of(&h, &hi);
            if (!arg_get(args, k.s, k.len, &v)) continue; /* absent: allowed */
            if (!num_of(&v, &nv)) return AXL_E_TOKEN;
            int c1 = num_cmp(&lo, &nv), c2 = num_cmp(&nv, &hi);
            if (!((c1 == -1 || c1 == 0) && (c2 == -1 || c2 == 0))) return AXL_E_TOKEN;
        }
    }
    return AXL_OK;
}

/* What every use of a chain checks before the walk: the arguments and the target. */
int axl_i_call_shape(const char *target, size_t target_len, axl_slice args)
{
    /* Arguments that cannot be parsed must never count as "argument absent", or a
     * lim bound could be skipped (R-C4): only a canonical map or untrusted text. */
    if (args.n) {
        axl_item a;
        if (!args.p || axl_cbor_check(args.p, args.n, AXL_CBOR_VALUE) || axl_item_of(args, &a)) return AXL_E_TOKEN;
        if (a.type != AXL_T_MAP && !(a.type == AXL_T_TAG && a.u == AXL_UNTRUSTED_TAG)) return AXL_E_TOKEN;
    }
    if (axl_utf8_valid((const uint8_t *)target, target_len) != 1) return AXL_E_TOKEN;
    return AXL_OK;
}

int axl_token_verify(const axl_slice *chain, size_t n,
                     const uint8_t root[32], const uint8_t holder[32],
                     int op, const char *target, size_t target_len,
                     axl_slice args, int64_t now, const uint8_t *verifier,
                     axl_slice *leaf)
{
    num_t nnow = num_i64(now);
    const char *opname = axl_op_name(op);
    int rc;
    if (!chain || !root || !holder || !opname || !target) return AXL_E_ARG;
    if (n == 0 || n > AXL_MAX_CHAIN) return AXL_E_TOKEN;
    if ((rc = axl_i_call_shape(target, target_len, args))) return rc;
    /* no terms: a right with a budget or an approval rule is refused here; use axl_guard_check */
    if ((rc = axl_i_chain(chain, n, root, holder, opname, target, target_len, args, &nnow, verifier, 0, 0))) return rc;
    if (leaf) *leaf = chain[n - 1];
    return AXL_OK;
}

int axl_cap_chain(axl_slice cap, axl_slice *chain, size_t max, size_t *n)
{
    axl_slice arr;
    axl_reader r;
    axl_item a, t;
    if (!chain || !n) return AXL_E_ARG;
    if (axl_map_get(cap, "chain", &arr)) return AXL_E_TOKEN;
    axl_r_init(&r, arr.p, arr.n);
    if (axl_r_next(&r, &a) || a.type != AXL_T_ARRAY) return AXL_E_TOKEN;
    if (a.u == 0 || a.u > max || a.u > AXL_MAX_CHAIN) return AXL_E_TOKEN;
    for (uint64_t i = 0; i < a.u; i++) {
        if (axl_r_next(&r, &t) || t.type != AXL_T_BYTES) return AXL_E_TOKEN;
        chain[i].p = t.s;
        chain[i].n = t.len;
    }
    *n = (size_t)a.u;
    return AXL_OK;
}

int axl_token_issue(const uint8_t issuer_sk[64], const uint8_t aud[32],
                    const char *to, uint32_t ops_mask, int64_t exp, int64_t nbf,
                    const uint8_t *rsc, const uint8_t *nonce12, axl_slice lim,
                    const axl_slice *parent, uint8_t *out, size_t cap, size_t *out_len)
{
    axl_slice none = {0, 0};
    return axl_i_issue(issuer_sk, aud, to, ops_mask, exp, nbf, rsc, nonce12, lim, none, none, parent, out, cap,
                       out_len);
}

/* bud, apr: raw CBOR maps whose shape the caller has checked, or empty */
int axl_i_issue(const uint8_t issuer_sk[64], const uint8_t aud[32],
                const char *to, uint32_t ops_mask, int64_t exp, int64_t nbf,
                const uint8_t *rsc, const uint8_t *nonce12, axl_slice lim, axl_slice bud, axl_slice apr,
                const axl_slice *parent, uint8_t *out, size_t cap, size_t *out_len)
{
    /* verbs in Python's sorted() order */
    static const uint8_t ALPHA[10] = {AXL_OP_CALL, AXL_OP_CANCEL, AXL_OP_DELEGATE, AXL_OP_DESCRIBE,
                                      AXL_OP_DISCOVER, AXL_OP_ERROR, AXL_OP_EVENT, AXL_OP_HELLO,
                                      AXL_OP_RESULT, AXL_OP_SUB};
    uint8_t pairs[1024], sig[64], prf[32];
    axl_writer w, b;
    size_t count = 0, nops = 0;
    tok_t check;
    if (!issuer_sk || !aud || !to || !out || !out_len || !ops_mask || (ops_mask >> 10)) return AXL_E_ARG;
    if (lim.n && check_lim(lim)) return AXL_E_ARG;
    axl_w_init(&w, pairs, sizeof pairs);
    axl_w_str(&w, "iss"); axl_w_bytes(&w, issuer_sk + 32, 32); count++;
    axl_w_str(&w, "aud"); axl_w_bytes(&w, aud, 32); count++;
    axl_w_str(&w, "to"); axl_w_str(&w, to); count++;
    for (int i = 0; i < 10; i++) if (ops_mask & (1u << i)) nops++;
    axl_w_str(&w, "ops"); axl_w_array(&w, nops); count++;
    for (int i = 0; i < 10; i++)
        if (ops_mask & (1u << ALPHA[i])) axl_w_str(&w, axl_op_name(ALPHA[i]));
    axl_w_str(&w, "exp"); axl_w_int(&w, exp); count++;
    if (rsc) { axl_w_str(&w, "rsc"); axl_w_bytes(&w, rsc, 32); count++; }
    if (nonce12) { axl_w_str(&w, "nce"); axl_w_bytes(&w, nonce12, 12); count++; }
    if (lim.n) { axl_w_str(&w, "lim"); axl_w_raw(&w, lim.p, lim.n); count++; }
    if (bud.n) { axl_w_str(&w, "bud"); axl_w_raw(&w, bud.p, bud.n); count++; }
    if (apr.n) { axl_w_str(&w, "apr"); axl_w_raw(&w, apr.p, apr.n); count++; }
    if (nbf != AXL_NO_NBF) { axl_w_str(&w, "nbf"); axl_w_int(&w, nbf); count++; }
    if (parent) { axl_token_hash(prf, *parent); axl_w_str(&w, "prf"); axl_w_bytes(&w, prf, 32); count++; }
    if (w.err) return w.err;
    /* body without sig, canonical; built in the caller's buffer to save stack (R-C8) */
    if ((uintptr_t)out < (uintptr_t)pairs + sizeof pairs && (uintptr_t)pairs < (uintptr_t)out + cap) return AXL_E_ARG;
    axl_w_init(&b, out, cap);
    axl_w_map_sorted(&b, pairs, w.len, count);
    if (b.err) return b.err;
    axl_ed25519_sign(sig, issuer_sk, out, b.len);
    /* full token: add sig and sort again */
    axl_w_str(&w, "sig"); axl_w_bytes(&w, sig, 64);
    if (w.err) return w.err;
    axl_w_init(&b, out, cap);
    axl_w_map_sorted(&b, pairs, w.len, count + 1);
    if (b.err) return b.err;
    {
        axl_slice t;
        t.p = out; t.n = b.len;
        if (parse_token(t, &check) || check_sig(&check)) return AXL_E_TOKEN; /* self-check */
    }
    *out_len = b.len;
    return AXL_OK;
}
