/* AXL: certainty around one action (SPEC 5.9 to 5.12) for small devices.
 *
 *   a budget      (token field bud)   counted per token, by the device
 *   an approval   (token field apr)   a second person signs one exact call, usable once
 *   a withdrawal  ("axl.revoke")      a signed record stops a right and all delegated from it
 *   a receipt     (meta.rcpt)         the device signs what it ran, for whom, and when
 *
 * Mirrors python/volmandaat/guard.py, with the three differences for chips that axl.h lists. No malloc:
 * the tables are arrays the application owns. Originated by Stijn Mollemans. Apache-2.0. */
#include "axl_internal.h"
#include <string.h>

#define TWO53 9007199254740992.0
#define TWO64 18446744073709551616.0
#define BUDGET_MAX_CALLS 4294967296ull /* 2^32, as the reference */
#define BUDGET_MAX_ARGS 8u             /* arguments a budget may name at all (SPEC 5.9) */
#define PERIOD_MAX 31622400u           /* longest period of a budget in seconds: 366 days */
#define PERIOD_MONTH UINT32_MAX        /* bud_t.per: a calendar month in UTC */

/* each kind of signed statement starts its signed bytes with a label of its own */
#define LABEL(s) {(const uint8_t *)(s), sizeof(s) - 1}
static const axl_slice CTX_APPROVAL = LABEL("AXL/1 approval");
static const axl_slice CTX_RECEIPT = LABEL("AXL/1 receipt");
static const axl_slice CTX_REVOKE = LABEL("AXL/1 revoke");
#define CTX_MAX 16u

static int key_is(const axl_item *k, const char *s)
{
    size_t n = strlen(s);
    return k->type == AXL_T_TEXT && k->len == n && memcmp(k->s, s, n) == 0;
}

/* ---- the shape of a budget and an approval rule (python: _check_terms) -------- */

static int terms_shape(const axl_tok *t)
{
    axl_reader r;
    axl_item m, k, v;
    if (t->bud.n) {
        int counts = 0;
        axl_r_init(&r, t->bud.p, t->bud.n);
        if (axl_r_next(&r, &m) || m.type != AXL_T_MAP || m.u == 0) return AXL_E_TOKEN;
        for (uint64_t i = 0; i < m.u; i++) {
            if (axl_r_next(&r, &k)) return AXL_E_TOKEN;
            if (key_is(&k, "n")) {
                if (axl_r_next(&r, &v) || v.type != AXL_T_UINT || v.u < 1 || v.u > BUDGET_MAX_CALLS) {
                    return AXL_E_TOKEN;
                }
                counts = 1;
            } else if (key_is(&k, "per")) { /* a budget per period, counted from nbf */
                if (axl_r_next(&r, &v)) return AXL_E_TOKEN;
                if (!key_is(&v, "month") && (v.type != AXL_T_UINT || v.u < 1 || v.u > PERIOD_MAX)) return AXL_E_TOKEN;
                if (t->has_nbf && t->nbf.kind != 0) return AXL_E_TOKEN;
            } else if (key_is(&k, "sum")) {
                axl_item s;
                if (axl_r_next(&r, &s) || s.type != AXL_T_MAP || s.u < 1 || s.u > BUDGET_MAX_ARGS) {
                    return AXL_E_TOKEN;
                }
                for (uint64_t j = 0; j < s.u; j++) {
                    if (axl_r_next(&r, &k) || k.type != AXL_T_TEXT) return AXL_E_TOKEN;
                    if (axl_r_next(&r, &v)) return AXL_E_TOKEN;
                    if (v.type == AXL_T_UINT) continue;
                    /* a number from 0 to below 2^64; NaN fails both comparisons */
                    if (v.type != AXL_T_FLOAT || !(v.f >= 0 && v.f < TWO64)) return AXL_E_TOKEN;
                }
                counts = 1;
            } else {
                return AXL_E_TOKEN;
            }
        }
        if (!counts) return AXL_E_TOKEN; /* a period without anything to count */
    }
    if (t->apr.n) {
        const uint8_t *key[AXL_APR_KEYS] = {0}; /* [0] the approver, then the deputies */
        uint64_t need = 0;
        size_t keys = 1;
        axl_r_init(&r, t->apr.p, t->apr.n);
        if (axl_r_next(&r, &m) || m.type != AXL_T_MAP) return AXL_E_TOKEN;
        for (uint64_t i = 0; i < m.u; i++) {
            axl_slice raw;
            if (axl_r_next(&r, &k)) return AXL_E_TOKEN;
            if (axl_r_skip(&r, &raw) || axl_item_of(raw, &v)) return AXL_E_TOKEN;
            if (key_is(&k, "k")) {
                if (v.type != AXL_T_BYTES || v.len != 32) return AXL_E_TOKEN;
                key[0] = v.s;
            } else if (key_is(&k, "or")) { /* deputies: 1 to 3 keys */
                axl_reader a;
                axl_item d;
                if (v.type != AXL_T_ARRAY || v.u < 1 || v.u > AXL_APR_KEYS - 1) return AXL_E_TOKEN;
                axl_r_init(&a, raw.p, raw.n);
                axl_r_next(&a, &d);
                for (uint64_t j = 0; j < v.u; j++) {
                    if (axl_r_next(&a, &d) || d.type != AXL_T_BYTES || d.len != 32 || keys >= AXL_APR_KEYS)
                        return AXL_E_TOKEN;
                    key[keys++] = d.s;
                }
            } else if (key_is(&k, "n")) { /* how many people must sign */
                if (v.type != AXL_T_UINT || v.u < 2) return AXL_E_TOKEN;
                need = v.u;
            } else if (key_is(&k, "free")) {
                if (axl_i_bounds(raw) || v.u == 0) return AXL_E_TOKEN; /* at least one argument */
            } else {
                return AXL_E_TOKEN;
            }
        }
        if (!key[0] || need > keys) return AXL_E_TOKEN; /* more signatures than that cannot be had */
        for (size_t i = 1; i < keys; i++) /* no key may appear twice (SPEC 5.10) */
            for (size_t j = 0; j < i; j++)
                if (axl_ct_equal(key[i], key[j], 32)) return AXL_E_TOKEN;
    }
    return AXL_OK;
}

/* ---- budgets as this device can count them -------------------------------------- */

typedef struct {
    int has_n;
    uint32_t per; /* 0: one budget for the token's whole life */
    uint64_t max_n;
    size_t nsum;
    axl_slice key[AXL_GUARD_SUMS];
    uint64_t top[AXL_GUARD_SUMS];
} bud_t;

/* A budget whose shape was checked. AXL_E_TOKEN if this build cannot enforce it: too many
 * arguments, or a maximum that is a float of 2^53 or more (not exact as a decimal). Whole numbers
 * are all a chip counts, so a maximum of 99.5 is the same as 99. */
static int bud_parse(axl_slice bud, bud_t *b)
{
    axl_reader r;
    axl_item m, k, v, s;
    memset(b, 0, sizeof *b);
    axl_r_init(&r, bud.p, bud.n);
    if (axl_r_next(&r, &m)) return AXL_E_TOKEN;
    for (uint64_t i = 0; i < m.u; i++) {
        if (axl_r_next(&r, &k)) return AXL_E_TOKEN;
        if (key_is(&k, "n")) {
            if (axl_r_next(&r, &v)) return AXL_E_TOKEN;
            b->has_n = 1;
            b->max_n = v.u;
            continue;
        }
        if (key_is(&k, "per")) {
            if (axl_r_next(&r, &v)) return AXL_E_TOKEN;
            b->per = v.type == AXL_T_UINT ? (uint32_t)v.u : PERIOD_MONTH;
            continue;
        }
        if (axl_r_next(&r, &s) || s.u > AXL_GUARD_SUMS) return AXL_E_TOKEN;
        for (uint64_t j = 0; j < s.u; j++) {
            if (axl_r_next(&r, &k) || axl_r_next(&r, &v)) return AXL_E_TOKEN;
            b->key[j].p = k.s;
            b->key[j].n = k.len;
            if (v.type == AXL_T_UINT) {
                b->top[j] = v.u;
            } else {
                if (!(v.f < TWO53)) return AXL_E_TOKEN;
                b->top[j] = (uint64_t)v.f; /* v.f >= 0 was checked: this rounds down */
            }
        }
        b->nsum = (size_t)s.u;
    }
    return AXL_OK;
}

/* The period of a budget that `now` falls in: its first second, and in *after the first second of
 * the next one. `now` is not before `nbf`, and neither is negative (the chain was checked).
 * (python: period) */
static int64_t period_of(uint32_t per, int64_t nbf, int64_t now, int64_t *after)
{
    int64_t start, len;
    if (per == PERIOD_MONTH) {
        static const uint8_t DAYS[12] = {31, 30, 31, 30, 31, 31, 30, 31, 30, 31, 31, 28}; /* from March on */
        /* the calendar in eras of 400 years that begin on 1 March, so a leap day comes last */
        int64_t day = now / 86400, z = day + 719468, era = z / 146097;
        int64_t doe = z - era * 146097, yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
        int64_t doy = doe - (365 * yoe + yoe / 4 - yoe / 100), mon = (5 * doy + 2) / 153, y = yoe + 1;
        start = (day - (doy - (153 * mon + 2) / 5)) * 86400;
        len = DAYS[mon];
        if (mon == 11 && y % 4 == 0 && (y % 100 != 0 || y == 400)) len++; /* that February is in the next year */
        len *= 86400;
    } else {
        start = now - (now - nbf) % (int64_t)per;
        len = (int64_t)per;
    }
    *after = start > INT64_MAX - len ? INT64_MAX : start + len;
    return start;
}

/* A counted argument: a whole number of 0 or more, given as an integer or as a float below
 * 2^53 without a fraction (there the float, its decimal form and the integer are one value). */
static int whole(const axl_item *v, uint64_t *out)
{
    if (v->type == AXL_T_UINT) {
        *out = v->u;
        return 1;
    }
    if (v->type == AXL_T_FLOAT && v->f >= 0 && v->f < TWO53) {
        uint64_t u = (uint64_t)v->f;
        if ((double)u == v->f) {
            *out = u;
            return 1;
        }
    }
    return 0;
}

/* Who may sign for an approval rule: the approver first, then the deputies (the keys point into
 * the token), and how many of them must. */
typedef axl_signers signers_t;

static int key_in(const uint8_t *const *keys, size_t n, const uint8_t *key)
{
    for (size_t i = 0; i < n; i++)
        if (axl_ct_equal(keys[i], key, 32)) return 1;
    return 0;
}

static int may_sign(const signers_t *s, const uint8_t *key)
{
    return key_in(s->key, s->keys, key);
}

/* Whoever may sign for `a` may sign for `b` too, and `a` asks for at least as many: what is enough
 * for `a` is enough for `b`. */
static int covers(const signers_t *a, const signers_t *b)
{
    if (a->need < b->need) return 0;
    for (size_t i = 0; i < a->keys; i++)
        if (!may_sign(b, a->key[i])) return 0;
    return 1;
}

/* Does the rule `apr` ask for an approval of a call with `args`? Without "free" every call
 * does. With it a call is free only if every named argument is present, a number, and inside
 * its bounds. *who gets the keys that may sign. (python: needs_approval, approvers, signatures) */
static int needs_approval(axl_slice apr, axl_slice args, signers_t *who)
{
    axl_reader r;
    axl_item m, k, v, b, lo, hi, a;
    axl_slice raw, free_map = {0, 0};
    axl_num nlo, nhi, nv;
    memset(who, 0, sizeof *who);
    who->keys = 1;
    who->need = 1;
    axl_r_init(&r, apr.p, apr.n);
    axl_r_next(&r, &m);
    for (uint64_t i = 0; i < m.u; i++) {
        axl_r_next(&r, &k);
        axl_r_skip(&r, &raw);
        if (key_is(&k, "k")) {
            axl_item_of(raw, &v);
            who->key[0] = v.s;
        } else if (key_is(&k, "or")) {
            axl_reader d;
            axl_r_init(&d, raw.p, raw.n);
            axl_r_next(&d, &a);
            for (uint64_t j = a.u; j > 0 && who->keys < AXL_APR_KEYS; j--) { /* 1 to 3: terms_shape checked it */
                axl_r_next(&d, &v);
                who->key[who->keys++] = v.s;
            }
        } else if (key_is(&k, "n")) {
            axl_item_of(raw, &v);
            who->need = (size_t)v.u; /* 2 to 4 */
        } else {
            free_map = raw;
        }
    }
    if (!free_map.n) return 1;
    axl_r_init(&r, free_map.p, free_map.n);
    axl_r_next(&r, &m);
    for (uint64_t i = 0; i < m.u; i++) {
        int c1, c2;
        axl_r_next(&r, &k);
        axl_r_next(&r, &b);
        axl_r_next(&r, &lo);
        axl_r_next(&r, &hi);
        axl_i_num_of(&lo, &nlo);
        axl_i_num_of(&hi, &nhi);
        if (!axl_i_arg_get(args, k.s, k.len, &a) || !axl_i_num_of(&a, &nv)) return 1;
        c1 = axl_i_num_cmp(&nlo, &nv);
        c2 = axl_i_num_cmp(&nv, &nhi);
        if (!((c1 == -1 || c1 == 0) && (c2 == -1 || c2 == 0))) return 1;
    }
    return 0;
}

/* the end of a token as a row keeps it */
static int64_t exp_i64(const axl_num *e)
{
    if (e->kind == 0) return e->u > (uint64_t)INT64_MAX ? INT64_MAX : (int64_t)e->u;
    return e->u > (uint64_t)INT64_MAX ? INT64_MIN : -1 - (int64_t)e->u;
}

/* ---- tables ----------------------------------------------------------------------- */

static const uint16_t REF_SHARES[4] = {256, 64, 16, 4};

static axl_row *row_at(const axl_table *t, size_t i)
{
    if (t->kind == AXL_TABLE_BUDGETS) return &((axl_budget_row *)t->rows)[i].row;
    return &((axl_row *)t->rows)[i];
}

/* the budget row that a row of a budget table is the head of */
static axl_budget_row *budget_row(const axl_table *t, const axl_row *r)
{
    axl_budget_row *rows = (axl_budget_row *)t->rows;
    if (!r) return 0;
    return &rows[(size_t)((const uint8_t *)r - (const uint8_t *)t->rows) / sizeof(axl_budget_row)];
}

static int table_ok(const axl_table *t, int kind)
{
    return t && t->rows && t->kind == kind && t->size > 0
           && t->stride == (kind == AXL_TABLE_BUDGETS ? sizeof(axl_budget_row) : sizeof(axl_row));
}

static int table_bad(axl_table *t)
{
    memset(t, 0, sizeof *t);
    return AXL_E_ARG;
}

int axl_table_init_sized(axl_table *t, int kind, void *rows, size_t size, const uint16_t *shares,
                         int load, size_t row_bytes, size_t guard_chain)
{
    size_t stride = kind == AXL_TABLE_BUDGETS ? sizeof(axl_budget_row) : sizeof(axl_row);
    size_t others;
    if (!t) return AXL_E_ARG;
    memset(t, 0, sizeof *t); /* after an error the table is unusable: every function refuses it */
    if (!rows || size == 0 || size > 65535u) return AXL_E_ARG;
    if (kind != AXL_TABLE_REVOKED && kind != AXL_TABLE_BUDGETS && kind != AXL_TABLE_APPROVALS) return AXL_E_ARG;
    if (row_bytes != stride || guard_chain != AXL_GUARD_CHAIN) return AXL_E_BUILD;
    t->rows = rows;
    t->size = size;
    t->stride = stride;
    t->kind = kind;
    t->reserve = size / 4;
    t->given = INT64_MIN;
    others = size - t->reserve;
    for (size_t d = 0; d < 4; d++) {
        if (shares) {
            if (shares[d] == 0) return table_bad(t);
            t->share[d] = shares[d];
        } else {
            size_t s = others >> (d + 1); /* a small table: half the room, a quarter, ... */
            if (s < 1) s = 1;
            t->share[d] = s < REF_SHARES[d] ? (uint16_t)s : REF_SHARES[d];
        }
    }
    if (!load) {
        memset(rows, 0, size * stride);
        return AXL_OK;
    }
    for (size_t i = 0; i < size; i++) { /* what comes back from storage is checked before it is used */
        const axl_row *r = row_at(t, i);
        if (r->flags & ~(AXL_ROW_USED | AXL_ROW_OWNER)) return table_bad(t);
        if (!(r->flags & AXL_ROW_USED)) continue;
        if (r->depth > AXL_GUARD_CHAIN) return table_bad(t);
        if ((r->flags & AXL_ROW_OWNER) && kind != AXL_TABLE_REVOKED) return table_bad(t);
        if (kind == AXL_TABLE_BUDGETS && ((const axl_budget_row *)rows)[i].n > BUDGET_MAX_CALLS) return table_bad(t);
    }
    return AXL_OK;
}

/* A row whose time has passed no longer counts: it takes no room, and its place is given away
 * when a new row needs one. It is NOT wiped when that time comes. As long as it lies there it is
 * still honoured, so a clock that runs ahead for a moment (a glitch, a wrong time from the
 * network) and is then set right loses no withdrawal, no count and no used approval; and a
 * check that changes nothing (a dry run) really changes nothing. With a clock that is right, a
 * row that is past its time belongs to a right that is refused for that reason already. */
static int row_live(const axl_row *r, int64_t now)
{
    return (r->flags & AXL_ROW_USED) && r->exp > now;
}

static axl_row *row_find(const axl_table *t, const uint8_t key[32])
{
    for (size_t i = 0; i < t->size; i++) {
        axl_row *r = row_at(t, i);
        if ((r->flags & AXL_ROW_USED) && memcmp(r->key, key, 32) == 0) return r;
    }
    return 0;
}

/* A place for a new row: an empty one, else the row whose time passed longest ago. */
static axl_row *row_free(const axl_table *t, int64_t now)
{
    axl_row *old = 0;
    for (size_t i = 0; i < t->size; i++) {
        axl_row *r = row_at(t, i);
        if (!(r->flags & AXL_ROW_USED)) return r;
        if (r->exp <= now && (!old || r->exp < old->exp)) old = r;
    }
    return old;
}

/* The clock is behind the end of a withdrawal whose place was given away: at that moment it ran ahead.
 * Until that end has really come the list cannot say "not withdrawn". A lost count or used approval
 * needs no such care: a place is given away only when no row is empty, the oldest first, so with the
 * clock back every row there still runs, and a new one is refused for lack of room. */
static int row_lost(const axl_table *t, int64_t now) { return now < t->given; }

static int row_beneath(const axl_row *r, const uint8_t h[32])
{
    for (size_t d = 0; d < r->depth; d++)
        if (memcmp(r->path[d], h, 32) == 0) return 1;
    return 0;
}

static size_t rows_used(const axl_table *t, int64_t now)
{
    size_t n = 0;
    for (size_t i = 0; i < t->size; i++)
        if (row_live(row_at(t, i), now)) n++;
    return n;
}

/* rows beneath the token with hash h; the owner's own withdrawals count against no token */
static size_t rows_under(const axl_table *t, const uint8_t h[32], int64_t now)
{
    size_t n = 0;
    for (size_t i = 0; i < t->size; i++) {
        const axl_row *r = row_at(t, i);
        if (!row_live(r, now) || (r->flags & AXL_ROW_OWNER)) continue;
        if (row_beneath(r, h)) n++;
    }
    return n;
}

/* Index in path (the first `depth` of `hash`) of the deepest token that has no room for another
 * row beneath it, or -1. extra[i] (optional): rows about to be added beneath hash[i]. */
static int path_full(const axl_table *t, uint8_t (*hash)[32], size_t depth, const size_t *extra, int64_t now)
{
    for (size_t i = depth; i-- > 0;) {
        size_t share = t->share[i < 3 ? i : 3];
        if (rows_under(t, hash[i], now) + (extra ? extra[i] : 0) >= share) return (int)i;
    }
    return -1;
}

static void row_set(axl_table *t, axl_row *r, const uint8_t key[32], uint8_t (*hash)[32], size_t depth,
                    int64_t exp, unsigned flags)
{
    if ((r->flags & AXL_ROW_USED) && r->exp > t->given) t->given = r->exp;
    memset(r, 0, t->stride); /* also the padding: a row is written to storage as it is */
    memcpy(r->key, key, 32);
    for (size_t d = 0; d < depth; d++) memcpy(r->path[d], hash[d], 32);
    r->exp = exp;
    r->depth = (uint8_t)depth;
    r->flags = (uint8_t)(AXL_ROW_USED | flags);
    t->dirty = 1;
}

size_t axl_table_count(const axl_table *t, int64_t now)
{
    if (!t || !t->rows || !t->size) return 0;
    return rows_used(t, now);
}

int axl_table_digest(const axl_table *t, uint8_t out[32])
{
    uint8_t head[8];
    axl_slice part[2];
    if (!t || !t->rows || !t->size || !out) return AXL_E_ARG;
    head[0] = 'A'; head[1] = 'X'; head[2] = 'L';
    head[3] = t->kind == AXL_TABLE_BUDGETS ? 2 : 1; /* the layout of a row: a budget has a period since 1.0 */
    head[4] = (uint8_t)t->kind;
    head[5] = AXL_GUARD_CHAIN;
    head[6] = AXL_GUARD_SUMS;
    head[7] = (uint8_t)t->stride;
    part[0].p = head; part[0].n = sizeof head;
    part[1].p = (const uint8_t *)t->rows; part[1].n = t->size * t->stride;
    axl_blake2s_parts(out, part, 2);
    return AXL_OK;
}

int axl_budget_used(const axl_table *t, const uint8_t token_hash[32], uint64_t *calls, uint64_t *sums)
{
    const axl_budget_row *r;
    if (!table_ok(t, AXL_TABLE_BUDGETS) || !token_hash) return AXL_E_ARG;
    r = budget_row(t, row_find(t, token_hash));
    if (!r) return AXL_E_ARG;
    if (calls) *calls = r->n;
    if (sums) memcpy(sums, r->sum, sizeof r->sum);
    return AXL_OK;
}

/* ---- signed statements: approval, receipt, withdrawal -------------------------------- */

/* The hash that names one exact call: BLAKE2s over {"to": tool, "args": args} in deterministic
 * CBOR ("to" sorts first). The caller has checked `to` and `args`. */
static void act_hash(uint8_t out[32], const char *to, size_t to_len, axl_slice args)
{
    static const uint8_t ARGS_KEY[5] = {0x64, 'a', 'r', 'g', 's'};
    static const uint8_t EMPTY_MAP[1] = {0xa0};
    uint8_t head[4 + 9];
    axl_writer w;
    axl_slice part[4];
    axl_w_init(&w, head, sizeof head);
    axl_w_map(&w, 2);
    axl_w_str(&w, "to");
    /* the header of a text of to_len bytes; the text itself is hashed where it lies */
    if (to_len < 24) {
        head[w.len++] = (uint8_t)(0x60 | to_len);
    } else if (to_len < 256) {
        head[w.len++] = 0x78;
        head[w.len++] = (uint8_t)to_len;
    } else {
        size_t bytes = to_len > 0xffffu ? 4 : 2;
        head[w.len++] = bytes == 4 ? 0x7a : 0x79;
        while (bytes-- > 0) head[w.len++] = (uint8_t)((uint32_t)to_len >> (8 * bytes)); /* size_t may be 16 bits */
    }
    part[0].p = head; part[0].n = w.len;
    part[1].p = (const uint8_t *)to; part[1].n = to_len;
    part[2].p = ARGS_KEY; part[2].n = sizeof ARGS_KEY;
    if (args.n) part[3] = args;
    else { part[3].p = EMPTY_MAP; part[3].n = 1; }
    axl_blake2s_parts(out, part, 4);
}

static int call_ok(const char *to, size_t to_len, axl_slice args)
{
    if (!to || (uint64_t)to_len > 0xffffffffu) return AXL_E_ARG;
    return axl_i_call_shape(to, to_len, args) ? AXL_E_ARG : AXL_OK;
}

int axl_act_hash(uint8_t out[32], const char *to, size_t to_len, axl_slice args)
{
    int rc;
    if (!out) return AXL_E_ARG;
    if ((rc = call_ok(to, to_len, args))) return rc;
    act_hash(out, to, to_len, args);
    return AXL_OK;
}

/* Sign `count` key/value pairs (in w, any order) as one statement: the signature is over the
 * label followed by the sorted map, and goes into that map as "sig". */
static int sign_record(const uint8_t sk[64], axl_slice context, uint8_t *pairs, axl_writer *w, size_t count,
                       uint8_t *out, size_t cap, size_t *out_len)
{
    uint8_t signed_bytes[CTX_MAX + AXL_RECORD_MAX], sig[64];
    size_t cn = context.n;
    axl_writer b;
    if (w->err) return w->err;
    memcpy(signed_bytes, context.p, cn);
    axl_w_init(&b, signed_bytes + cn, sizeof signed_bytes - cn);
    axl_w_map_sorted(&b, pairs, w->len, count);
    if (b.err) return b.err;
    axl_ed25519_sign(sig, sk, signed_bytes, cn + b.len);
    axl_w_str(w, "sig");
    axl_w_bytes(w, sig, 64);
    if (w->err) return w->err;
    axl_w_init(&b, out, cap);
    axl_w_map_sorted(&b, pairs, w->len, count + 1);
    if (b.err) return b.err;
    if (b.len > AXL_RECORD_MAX) return AXL_E_LIMIT;
    *out_len = b.len;
    return AXL_OK;
}

/* a field of a statement: 'b' = 32 bytes, 'n' = 8 to 32 bytes, 'i' = whole number of 0 or more;
 * upper case = may be absent */
typedef struct {
    const char *name;
    char kind;
} field_t;

typedef struct {
    axl_slice raw;
    const uint8_t *sig;
    size_t sig_start, sig_end, count, first;
} record_t;

#define RECORD_FIELDS_MAX 7

/* Decode a statement and check its shape (python: _open, without the signature). vals[i] is
 * the value of fields[i]; an absent optional field has vals[i].raw.n == 0. */
static int record_open(axl_slice raw, const field_t *fields, size_t nf, axl_item *vals, record_t *rec)
{
    axl_reader r;
    axl_item m;
    if (!raw.p || raw.n == 0 || raw.n > AXL_RECORD_MAX) return AXL_E_TOKEN;
    if (axl_cbor_check(raw.p, raw.n, AXL_CBOR_GENERIC)) return AXL_E_TOKEN;
    memset(rec, 0, sizeof *rec);
    memset(vals, 0, nf * sizeof *vals);
    rec->raw = raw;
    axl_r_init(&r, raw.p, raw.n);
    if (axl_r_next(&r, &m) || m.type != AXL_T_MAP) return AXL_E_TOKEN;
    rec->count = (size_t)m.u;
    rec->first = r.i;
    for (uint64_t i = 0; i < m.u; i++) {
        axl_item k, v;
        axl_slice vraw;
        size_t start = r.i, f;
        if (axl_r_next(&r, &k) || k.type != AXL_T_TEXT) return AXL_E_TOKEN;
        if (axl_r_skip(&r, &vraw) || axl_item_of(vraw, &v)) return AXL_E_TOKEN;
        if (key_is(&k, "sig")) {
            if (v.type != AXL_T_BYTES || v.len != 64) return AXL_E_TOKEN;
            rec->sig = v.s;
            rec->sig_start = start;
            rec->sig_end = r.i;
            continue;
        }
        for (f = 0; f < nf; f++)
            if (key_is(&k, fields[f].name)) break;
        if (f == nf) return AXL_E_TOKEN; /* a field that does not belong */
        switch (fields[f].kind | 0x20) {
        case 'b': if (v.type != AXL_T_BYTES || v.len != 32) return AXL_E_TOKEN; break;
        case 'n': if (v.type != AXL_T_BYTES || v.len < 8 || v.len > 32) return AXL_E_TOKEN; break;
        default: if (v.type != AXL_T_UINT) return AXL_E_TOKEN; break;
        }
        vals[f] = v;
    }
    if (!rec->sig) return AXL_E_TOKEN;
    for (size_t f = 0; f < nf; f++)
        if (!vals[f].raw.n && (fields[f].kind & 0x20)) return AXL_E_TOKEN; /* a required field is missing */
    return AXL_OK;
}

/* the signature of an opened statement, by `pk`, over label || map without "sig" */
static int record_sig(const record_t *rec, axl_slice context, const uint8_t pk[32])
{
    uint8_t head[CTX_MAX + 9];
    size_t cn = context.n;
    axl_writer w;
    memcpy(head, context.p, cn);
    axl_w_init(&w, head + cn, sizeof head - cn);
    axl_w_map(&w, rec->count - 1);
    return axl_ed25519_verify3(rec->sig, pk, head, cn + w.len,
                               rec->raw.p + rec->first, rec->sig_start - rec->first,
                               rec->raw.p + rec->sig_end, rec->raw.n - rec->sig_end)
           ? AXL_E_TOKEN : AXL_OK;
}

static int nonce_of(const uint8_t *given, uint8_t out[12])
{
    if (given) {
        memcpy(out, given, 12);
        return AXL_OK;
    }
    return axl_random(out, 12);
}

/* approvals */

static const field_t APPROVAL[6] = {{"k", 'b'}, {"act", 'b'}, {"aud", 'b'}, {"rsc", 'b'}, {"exp", 'i'}, {"nce", 'n'}};
enum { A_K, A_ACT, A_AUD, A_RSC, A_EXP, A_NCE };

int axl_approval_make(const uint8_t approver_sk[64], const char *to, size_t to_len, axl_slice args,
                      const uint8_t aud[32], const uint8_t rsc[32], int64_t exp,
                      const uint8_t *nonce12, uint8_t *out, size_t cap, size_t *out_len)
{
    uint8_t pairs[320], act[32], nce[12];
    axl_writer w;
    int rc;
    if (!approver_sk || !aud || !rsc || !out || !out_len || exp < 0) return AXL_E_ARG;
    if ((rc = call_ok(to, to_len, args))) return rc;
    if ((rc = nonce_of(nonce12, nce))) return rc;
    act_hash(act, to, to_len, args);
    axl_w_init(&w, pairs, sizeof pairs);
    axl_w_str(&w, "k"); axl_w_bytes(&w, approver_sk + 32, 32);
    axl_w_str(&w, "act"); axl_w_bytes(&w, act, 32);
    axl_w_str(&w, "aud"); axl_w_bytes(&w, aud, 32);
    axl_w_str(&w, "rsc"); axl_w_bytes(&w, rsc, 32);
    axl_w_str(&w, "exp"); axl_w_int(&w, exp);
    axl_w_str(&w, "nce"); axl_w_bytes(&w, nce, 12);
    return sign_record(approver_sk, CTX_APPROVAL, pairs, &w, 6, out, cap, out_len);
}

/* receipts */

static const field_t RECEIPT[7] = {{"by", 'b'}, {"for", 'b'}, {"act", 'b'}, {"res", 'b'}, {"t", 'i'},
                                   {"nce", 'n'}, {"log", 'B'}};
enum { R_BY, R_FOR, R_ACT, R_RES, R_T, R_NCE, R_LOG };

static int value_ok(axl_slice v)
{
    return v.p && v.n && axl_cbor_check(v.p, v.n, AXL_CBOR_VALUE) == AXL_OK;
}

int axl_receipt_make(const uint8_t device_sk[64], const uint8_t caller[32], const char *to, size_t to_len,
                     axl_slice args, axl_slice res, int64_t t, const uint8_t *nonce12,
                     const uint8_t *log32, uint8_t *out, size_t cap, size_t *out_len)
{
    uint8_t pairs[360], act[32], rh[32], nce[12];
    axl_writer w;
    size_t count = 6;
    int rc;
    if (!device_sk || !caller || !out || !out_len || t < 0 || !value_ok(res)) return AXL_E_ARG;
    if ((rc = call_ok(to, to_len, args))) return rc;
    if ((rc = nonce_of(nonce12, nce))) return rc;
    act_hash(act, to, to_len, args);
    axl_blake2s(rh, res.p, res.n);
    axl_w_init(&w, pairs, sizeof pairs);
    axl_w_str(&w, "by"); axl_w_bytes(&w, device_sk + 32, 32);
    axl_w_str(&w, "for"); axl_w_bytes(&w, caller, 32);
    axl_w_str(&w, "act"); axl_w_bytes(&w, act, 32);
    axl_w_str(&w, "res"); axl_w_bytes(&w, rh, 32);
    axl_w_str(&w, "t"); axl_w_int(&w, t);
    axl_w_str(&w, "nce"); axl_w_bytes(&w, nce, 12);
    if (log32) { axl_w_str(&w, "log"); axl_w_bytes(&w, log32, 32); count++; }
    return sign_record(device_sk, CTX_RECEIPT, pairs, &w, count, out, cap, out_len);
}

int axl_receipt_verify(axl_slice receipt, const uint8_t device[32], const char *to, size_t to_len,
                       axl_slice args, axl_slice res, const uint8_t *caller, axl_receipt *out)
{
    axl_item v[RECORD_FIELDS_MAX];
    record_t rec;
    uint8_t h[32];
    if (!device) return AXL_E_ARG;
    /* arguments without a tool, or a result of no bytes: the caller means to check them and cannot */
    if ((!to && (to_len || args.n)) || (res.p && !res.n)) return AXL_E_ARG;
    if (record_open(receipt, RECEIPT, 7, v, &rec)) return AXL_E_TOKEN;
    if (!axl_ct_equal(v[R_BY].s, device, 32)) return AXL_E_TOKEN; /* signed by another device */
    if (record_sig(&rec, CTX_RECEIPT, device)) return AXL_E_TOKEN;
    if (to) {
        if (call_ok(to, to_len, args)) return AXL_E_TOKEN;
        act_hash(h, to, to_len, args);
        if (!axl_ct_equal(v[R_ACT].s, h, 32)) return AXL_E_TOKEN; /* for another call */
    }
    if (res.n) {
        if (!value_ok(res)) return AXL_E_TOKEN;
        axl_blake2s(h, res.p, res.n);
        if (!axl_ct_equal(v[R_RES].s, h, 32)) return AXL_E_TOKEN; /* for another result */
    }
    if (caller && !axl_ct_equal(v[R_FOR].s, caller, 32)) return AXL_E_TOKEN; /* given to another caller */
    if (out) {
        out->by = v[R_BY].s;
        out->caller = v[R_FOR].s;
        out->act = v[R_ACT].s;
        out->res = v[R_RES].s;
        out->log = v[R_LOG].raw.n ? v[R_LOG].s : 0;
        out->t = v[R_T].u;
    }
    return AXL_OK;
}

/* ---- withdrawals ------------------------------------------------------------------------ */

static const field_t REVOCATION[2] = {{"rev", 'b'}, {"iss", 'b'}};
enum { V_REV, V_ISS };

int axl_revoke_make(const uint8_t signer_sk[64], axl_slice token, uint8_t *out, size_t cap, size_t *out_len)
{
    uint8_t pairs[160], h[32];
    axl_writer w;
    if (!signer_sk || !token.p || !token.n || !out || !out_len) return AXL_E_ARG;
    axl_token_hash(h, token);
    axl_w_init(&w, pairs, sizeof pairs);
    axl_w_str(&w, "rev"); axl_w_bytes(&w, h, 32);
    axl_w_str(&w, "iss"); axl_w_bytes(&w, signer_sk + 32, 32);
    return sign_record(signer_sk, CTX_REVOKE, pairs, &w, 2, out, cap, out_len);
}

int axl_revoke_args(axl_slice args, axl_slice *record, axl_slice *chain, size_t max, size_t *n)
{
    axl_reader r;
    axl_item m, a, t;
    axl_slice rec, arr;
    if (!record || !chain || !n) return AXL_E_ARG;
    if (!args.p || !args.n || axl_cbor_check(args.p, args.n, AXL_CBOR_VALUE)) return AXL_E_MSG;
    if (axl_item_of(args, &m) || m.type != AXL_T_MAP || m.u != 2) return AXL_E_MSG;
    if (axl_map_get(args, "rec", &rec) || axl_map_get(args, "chain", &arr)) return AXL_E_MSG;
    if (axl_item_of(rec, &t) || t.type != AXL_T_BYTES) return AXL_E_MSG;
    record->p = t.s;
    record->n = t.len;
    axl_r_init(&r, arr.p, arr.n);
    if (axl_r_next(&r, &a) || a.type != AXL_T_ARRAY || a.u == 0 || a.u > AXL_MAX_CHAIN) return AXL_E_MSG;
    if (a.u > max) return AXL_E_TOKEN; /* a chain this device does not accept */
    for (uint64_t i = 0; i < a.u; i++) {
        if (axl_r_next(&r, &t) || t.type != AXL_T_BYTES) return AXL_E_MSG;
        chain[i].p = t.s;
        chain[i].n = t.len;
    }
    *n = (size_t)a.u;
    return AXL_OK;
}

int axl_revoke_hit(axl_table *t, const axl_slice *chain, size_t n, int64_t now, uint8_t *token)
{
    uint8_t h[32];
    if (!table_ok(t, AXL_TABLE_REVOKED) || !chain) return AXL_E_ARG;
    /* a longer chain is one whose links this device can neither store nor look up beneath: it
     * is not "not withdrawn", it is not accepted */
    if (n == 0 || n > AXL_GUARD_CHAIN) return AXL_E_TOKEN;
    for (size_t i = 0; i < n; i++) {
        axl_token_hash(h, chain[i]);
        if (row_find(t, h)) { /* whatever the clock says (see row_live) */
            if (token) memcpy(token, h, 32);
            return AXL_E_REVOKED;
        }
    }
    return row_lost(t, now) ? AXL_E_FULL : AXL_OK;
}

int axl_revoke_add(axl_table *t, axl_slice record, const axl_slice *chain, size_t n,
                   const uint8_t root[32], const uint8_t *device, int owner, int64_t now, int dry,
                   axl_revoke_result *out)
{
    axl_tok toks[AXL_GUARD_CHAIN];
    uint8_t hash[AXL_GUARD_CHAIN][32];
    axl_num end[AXL_GUARD_CHAIN], nnow = axl_i_num_i64(now);
    axl_item v[RECORD_FIELDS_MAX];
    axl_slice none = {0, 0};
    record_t rec;
    const uint8_t *signer;
    axl_row *place;
    size_t target, used, others, gone = 0, gone_others = 0;
    int is_free, full = -1, known = 0;
    if (!table_ok(t, AXL_TABLE_REVOKED) || !chain || !root || !out) return AXL_E_ARG;
    memset(out, 0, sizeof *out);
    if (n == 0 || n > AXL_GUARD_CHAIN) return AXL_E_TOKEN; /* this device accepts no longer chain either */
    if (record_open(record, REVOCATION, 2, v, &rec)) return AXL_E_TOKEN;
    /* the chain must be one that could be used: signatures, issuers, narrowing */
    if (axl_i_chain(chain, n, root, 0, 0, 0, 0, none, 0, 0, terms_shape, toks)) return AXL_E_TOKEN;
    for (size_t i = 0; i < n; i++) axl_token_hash(hash[i], chain[i]);
    if (!axl_ct_equal(v[V_REV].s, hash[n - 1], 32)) return AXL_E_TOKEN; /* the chain must end in that token */
    /* signed by an issuer in the chain (the root included) or by the holder of the token itself */
    signer = v[V_ISS].s;
    for (size_t i = 0; i < n; i++)
        if (axl_ct_equal(signer, toks[i].iss, 32)) known = 1;
    if (axl_ct_equal(signer, toks[n - 1].aud, 32)) known = 1;
    if (!known) return AXL_E_TOKEN;
    if (record_sig(&rec, CTX_REVOKE, signer)) return AXL_E_TOKEN;
    memcpy(out->revoked, hash[n - 1], 32);
    memcpy(out->by, signer, 32);
    /* a right ends when the first token above it ends, whatever its own exp says */
    for (size_t i = 0; i < n; i++) {
        end[i] = toks[i].exp;
        if (i && axl_i_num_cmp(&end[i - 1], &end[i]) == -1) end[i] = end[i - 1];
    }
    if (axl_i_num_cmp(&end[n - 1], &nnow) != 1) return AXL_OK; /* ended: it is refused anyway */
    if (device) {
        for (size_t i = 0; i < n; i++)
            if (toks[i].rsc && !axl_ct_equal(toks[i].rsc, device, 32)) return AXL_OK; /* for another device */
    }
    for (size_t i = 0; i < n; i++)
        if (row_find(t, hash[i])) return AXL_OK; /* this token, or one above it, is withdrawn already */
    is_free = owner && axl_ct_equal(signer, root, 32);
    target = n - 1;
    if (!is_free) full = path_full(t, hash, n - 1, 0, now);
    if (full >= 0) { /* no room beneath that token: withdraw the token itself, in place of what is beneath it */
        target = (size_t)full;
        out->did_collapse = 1;
        memcpy(out->collapsed, hash[target], 32);
    }
    used = rows_used(t, now);
    others = 0;
    for (size_t i = 0; i < t->size; i++) {
        const axl_row *r = row_at(t, i);
        if (!row_live(r, now)) continue;
        if (!(r->flags & AXL_ROW_OWNER)) others++;
        if (full >= 0 && row_beneath(r, hash[target])) {
            gone++;
            if (!(r->flags & AXL_ROW_OWNER)) gone_others++;
        }
    }
    if (used - gone >= t->size || (!is_free && others - gone_others >= t->size - t->reserve)) {
        return AXL_E_FULL; /* the list is full: the right is NOT withdrawn on this device */
    }
    if (dry) return AXL_OK;
    if (full >= 0) {
        for (size_t i = 0; i < t->size; i++) {
            axl_row *r = row_at(t, i);
            if ((r->flags & AXL_ROW_USED) && row_beneath(r, hash[target])) memset(r, 0, t->stride);
        }
    }
    place = row_free(t, now);
    if (!place) return AXL_E_FULL; /* cannot happen: the room was counted above */
    row_set(t, place, hash[target], hash, target, exp_i64(&end[target]), is_free ? AXL_ROW_OWNER : 0u);
    out->stored = 1;
    return AXL_OK;
}

/* ---- one call, with everything checked ---------------------------------------------------- */

int axl_token_issue_terms(const uint8_t issuer_sk[64], const uint8_t aud[32],
                          const char *to, uint32_t ops_mask, int64_t exp, int64_t nbf,
                          const uint8_t *rsc, const uint8_t *nonce12, axl_slice lim,
                          axl_slice bud, axl_slice apr, const axl_slice *parent,
                          uint8_t *out, size_t cap, size_t *out_len)
{
    axl_tok t;
    memset(&t, 0, sizeof t);
    if ((bud.n && (!bud.p || axl_cbor_check(bud.p, bud.n, AXL_CBOR_GENERIC)))
        || (apr.n && (!apr.p || axl_cbor_check(apr.p, apr.n, AXL_CBOR_GENERIC)))) return AXL_E_ARG;
    t.bud = bud;
    t.apr = apr;
    t.has_nbf = nbf != AXL_NO_NBF;
    t.nbf = axl_i_num_i64(nbf);
    if (terms_shape(&t)) return AXL_E_ARG;
    return axl_i_issue(issuer_sk, aud, to, ops_mask, exp, nbf, rsc, nonce12, lim, bud, apr, parent, out, cap,
                       out_len);
}

/* The approvals a message carries in ext.apr: a list of at most 8 byte strings. */
static int offered_of(axl_slice ext, axl_slice *offered, size_t *count)
{
    axl_reader r;
    axl_item m, a, it;
    axl_slice arr;
    *count = 0;
    if (!ext.n) return AXL_OK;
    if (!ext.p || axl_cbor_check(ext.p, ext.n, AXL_CBOR_VALUE)) return AXL_E_MSG;
    if (axl_item_of(ext, &m) || m.type != AXL_T_MAP) return AXL_E_MSG;
    if (axl_map_get(ext, "apr", &arr)) return AXL_OK; /* none sent */
    axl_r_init(&r, arr.p, arr.n);
    if (axl_r_next(&r, &a) || a.type != AXL_T_ARRAY || a.u > AXL_APPROVALS_MAX) return AXL_E_MSG;
    for (uint64_t i = 0; i < a.u; i++) {
        if (axl_r_next(&r, &it) || it.type != AXL_T_BYTES) return AXL_E_MSG;
        offered[i].p = it.s;
        offered[i].n = it.len;
    }
    *count = (size_t)a.u;
    return AXL_OK;
}

/* Is this approval, by one of `who`, good for the call, now, and not used yet? *key gets the signer. */
static int approval_fits(const axl_guard *g, axl_slice raw, const signers_t *who, const uint8_t **key,
                         const uint8_t act[32], const uint8_t holder[32], int64_t now, uint8_t id[32], int64_t *exp)
{
    axl_item v[RECORD_FIELDS_MAX];
    record_t rec;
    uint64_t e;
    if (record_open(raw, APPROVAL, 6, v, &rec)) return 0;
    if (!may_sign(who, v[A_K].s)) return 0;
    if (!axl_ct_equal(v[A_ACT].s, act, 32)) return 0;       /* for another call */
    if (!axl_ct_equal(v[A_AUD].s, holder, 32)) return 0;    /* given to another agent */
    if (!axl_ct_equal(v[A_RSC].s, g->device, 32)) return 0; /* for another device */
    e = v[A_EXP].u;
    if (now >= 0 && e <= (uint64_t)now) return 0;           /* expired */
    if (now > INT64_MAX - AXL_APPROVAL_MAX_LIFE) return 0;
    if (now + AXL_APPROVAL_MAX_LIFE < 0 || e > (uint64_t)(now + AXL_APPROVAL_MAX_LIFE)) return 0; /* runs too long */
    axl_blake2s(id, raw.p, raw.n);
    if (row_find(g->approvals, id)) return 0;               /* used already */
    if (record_sig(&rec, CTX_APPROVAL, v[A_K].s)) return 0; /* the costly check last */
    *key = v[A_K].s;
    *exp = (int64_t)e;
    return 1;
}

/* Does what the row counted still count? Always, unless a new period has begun. Gives the start of
 * the period that counts now and, when asked, that of the next one (0 without periods). */
static int still_counts(const bud_t *bud, const axl_tok *tok, const axl_budget_row *row, int64_t now,
                        int64_t *start, int64_t *next)
{
    int64_t nbf = tok->has_nbf ? (int64_t)tok->nbf.u : 0, end = 0;
    int keep = row != 0;
    *start = 0;
    if (bud->per) {
        *start = period_of(bud->per, nbf, now, &end);
        if (row && row->start < *start) keep = 0;
        else if (row && row->start > *start) /* the clock was set back: go on in the latest period reached */
            *start = period_of(bud->per, nbf, row->start, &end);
    }
    if (next) *next = end;
    return keep;
}

/* For a call that does not fit now: the first second at which every budget has room for it and
 * every right still runs, or 0 if that never comes. */
static int64_t fits_again(const axl_table *budgets, const axl_tok *toks, uint8_t (*hash)[32], size_t n,
                          axl_slice args, int64_t now)
{
    int64_t at = 0;
    axl_num when;
    for (size_t i = 0; i < n; i++) {
        const axl_budget_row *row;
        bud_t bud;
        int64_t start, next;
        int fits;
        if (!toks[i].bud.n) continue;
        if (bud_parse(toks[i].bud, &bud)) return 0;
        row = budget_row(budgets, row_find(budgets, hash[i]));
        if (row && (row->row.exp <= now || row->n >= BUDGET_MAX_CALLS)) return 0; /* damaged: see below */
        if (!still_counts(&bud, &toks[i], row, now, &start, &next)) row = NULL; /* counts from zero */
        fits = !bud.has_n || (row ? row->n : 0) < bud.max_n;
        for (size_t s = 0; s < bud.nsum; s++) {
            axl_item a;
            uint64_t val;
            if (!axl_i_arg_get(args, bud.key[s].p, bud.key[s].n, &a) || !whole(&a, &val) || val > bud.top[s])
                return 0; /* not in an unused period either */
            if (row && row->sum[s] > bud.top[s] - val) fits = 0;
        }
        if (fits) continue;
        if (!next) return 0; /* a budget for the whole life of the right is used up */
        if (next > at) at = next;
    }
    when = axl_i_num_i64(at);
    for (size_t i = 0; i < n; i++)
        if (axl_i_num_cmp(&when, &toks[i].exp) != -1) return 0; /* a right ends first */
    return at;
}

int axl_guard_check(const axl_guard *g, const axl_slice *chain, size_t n, const uint8_t holder[32],
                    int op, const char *target, size_t target_len, axl_slice args, axl_slice ext,
                    int64_t now, int mode, axl_guard_report *rep)
{
    axl_tok toks[AXL_GUARD_CHAIN];
    uint8_t hash[AXL_GUARD_CHAIN][32], act[32];
    axl_num nnow = axl_i_num_i64(now);
    const char *opname = axl_op_name(op);
    /* budgets: what each token's row will hold if the call goes ahead */
    bud_t bud;
    uint64_t new_n[AXL_GUARD_CHAIN], new_sum[AXL_GUARD_CHAIN][AXL_GUARD_SUMS];
    int64_t new_start[AXL_GUARD_CHAIN] = {0};
    int has_bud[AXL_GUARD_CHAIN], no_row[AXL_GUARD_CHAIN];
    size_t fresh_before = 0, fresh_delegated = 0;
    /* approvals: who may sign for each rule that asks, and the approvals that were found */
    signers_t want[AXL_GUARD_CHAIN];
    size_t want_depth[AXL_GUARD_CHAIN], nwant = 0, missing = 0;
    const uint8_t *found_key[AXL_APPROVALS_MAX];
    size_t found_depth[AXL_APPROVALS_MAX] = {0}, nfound = 0;
    uint8_t found_id[AXL_APPROVALS_MAX][32];
    int64_t found_exp[AXL_APPROVALS_MAX];
    axl_slice offered[AXL_APPROVALS_MAX];
    size_t noffered = 0;
    int rc;

    if (!g || !g->root || !chain || !holder || !opname || !target) return AXL_E_ARG;
    if (mode != AXL_GUARD_DRY && mode != AXL_GUARD_RUN) return AXL_E_ARG;
    if ((g->revoked && !table_ok(g->revoked, AXL_TABLE_REVOKED))
        || (g->budgets && !table_ok(g->budgets, AXL_TABLE_BUDGETS))
        || (g->approvals && (!table_ok(g->approvals, AXL_TABLE_APPROVALS) || !g->device))) return AXL_E_ARG;
    if (rep) memset(rep, 0, sizeof *rep);
    memset(new_n, 0, sizeof new_n);
    memset(new_sum, 0, sizeof new_sum);
    memset(found_id, 0, sizeof found_id);
    memset(found_exp, 0, sizeof found_exp);
    memset(act, 0, sizeof act);
    if (n == 0 || n > AXL_GUARD_CHAIN) return AXL_E_TOKEN;
    if ((rc = axl_i_call_shape(target, target_len, args))) return rc;
    if ((rc = axl_i_chain(chain, n, g->root, holder, opname, target, target_len, args, &nnow, g->device,
                          terms_shape, toks))) return rc;
    for (size_t i = 0; i < n; i++) axl_token_hash(hash[i], chain[i]);

    /* A right whose terms this device cannot enforce is not honoured, for any verb. And a budget
     * counts calls and an approval names one call: no other verb can be held to them, so a right
     * that carries them covers calls (and finding and describing what can be called), nothing else. */
    for (size_t i = 0; i < n; i++) {
        has_bud[i] = toks[i].bud.n != 0;
        no_row[i] = 0;
        if ((has_bud[i] && !g->budgets) || (toks[i].apr.n && !g->approvals)) return AXL_E_TOKEN;
        if ((has_bud[i] || toks[i].apr.n) && op != AXL_OP_CALL && op != AXL_OP_DISCOVER && op != AXL_OP_DESCRIBE)
            return AXL_E_TOKEN;
    }

    /* only a peer whose chain is otherwise in order learns that a link of it was withdrawn */
    if (g->revoked) {
        for (size_t i = 0; i < n; i++) {
            if (row_find(g->revoked, hash[i])) {
                if (rep) memcpy(rep->token, hash[i], 32);
                return AXL_E_REVOKED;
            }
        }
        if (row_lost(g->revoked, now)) return AXL_E_FULL;
    }
    if (op != AXL_OP_CALL) return AXL_OK; /* budgets and approvals are about calls */

    /* the approval rule of every token in the chain, without those an earlier one covers */
    for (size_t i = 0; i < n; i++) {
        size_t j;
        if (!toks[i].apr.n || !needs_approval(toks[i].apr, args, &want[nwant])) continue;
        for (j = 0; j < nwant; j++)
            if (covers(&want[j], &want[nwant])) break;
        if (j < nwant) continue;
        want_depth[nwant++] = i + 1; /* the tokens down to and with the one whose rule asks */
    }
    if (nwant) {
        if ((rc = offered_of(ext, offered, &noffered))) return rc;
        act_hash(act, target, target_len, args);
        if (rep) memcpy(rep->act, act, 32);
    }

    /* budgets: would this call fit the budget of every token? */
    for (size_t i = 0; i < n; i++) {
        const axl_budget_row *row;
        int keep;
        if (!has_bud[i]) continue;
        if (bud_parse(toks[i].bud, &bud)) return AXL_E_TOKEN;
        row = budget_row(g->budgets, row_find(g->budgets, hash[i]));
        /* A count that ends before its token does, or cannot go up: not a row this library
         * wrote. The storage is damaged; nothing is run on it. */
        if (row && (row->row.exp <= now || row->n >= BUDGET_MAX_CALLS)) return AXL_E_FULL;
        keep = still_counts(&bud, &toks[i], row, now, &new_start[i], NULL);
        new_n[i] = (keep ? row->n : 0) + 1;
        if (bud.has_n && new_n[i] > bud.max_n) { /* the calls are used up */
            if (rep) rep->again = fits_again(g->budgets, toks, hash, n, args, now);
            return AXL_E_BUDGET;
        }
        for (size_t s = 0; s < bud.nsum; s++) {
            axl_item a;
            uint64_t val, had = keep ? row->sum[s] : 0;
            /* a counted argument must be there, as a whole number of 0 or more */
            if (!axl_i_arg_get(args, bud.key[s].p, bud.key[s].n, &a) || !whole(&a, &val)) return AXL_E_BUDGET;
            if (val > bud.top[s]) return AXL_E_BUDGET;
            if (had > bud.top[s] - val) {
                if (rep) rep->again = fits_again(g->budgets, toks, hash, n, args, now);
                return AXL_E_BUDGET;
            }
            new_sum[i][s] = had + val;
        }
        no_row[i] = !row;
    }
    /* room for the rows that do not exist yet, beneath every token above them */
    for (size_t i = 0; i < n; i++) {
        size_t extra[AXL_GUARD_CHAIN], delegated = fresh_delegated;
        if (!has_bud[i] || !no_row[i]) continue;
        for (size_t d = 0; d < i; d++) { /* earlier new rows beneath hash[d]: tokens d+1 .. i-1 */
            extra[d] = 0;
            for (size_t e = d + 1; e < i; e++)
                if (has_bud[e] && no_row[e]) extra[d]++;
        }
        for (size_t k = 0; k < g->budgets->size; k++) {
            const axl_row *r = row_at(g->budgets, k);
            if (row_live(r, now) && r->depth) delegated++;
        }
        if (path_full(g->budgets, hash, i, extra, now) >= 0
            || rows_used(g->budgets, now) + fresh_before >= g->budgets->size
            || (i > 0 && delegated >= g->budgets->size - g->budgets->reserve)) return AXL_E_FULL;
        fresh_before++;
        if (i > 0) fresh_delegated++;
    }

    /* approvals: for every rule enough that fit, by different people; one counts for every rule that
     * names its signer */
    if (nwant) {
        for (size_t j = 0; j < nwant; j++) {
            size_t have = 0;
            for (size_t o = 0; o < nfound; o++)
                if (may_sign(&want[j], found_key[o])) have++;
            for (size_t o = 0; o < noffered && have < want[j].need && nfound < AXL_APPROVALS_MAX; o++) {
                if (!approval_fits(g, offered[o], &want[j], &found_key[nfound], act, holder, now, found_id[nfound],
                                   &found_exp[nfound])) continue;
                if (key_in(found_key, nfound, found_key[nfound])) continue; /* signed already */
                found_depth[nfound++] = want_depth[j];
                have++;
            }
            if (have >= want[j].need) continue;
            if (rep) { /* the people who have not signed yet, and how many of them must */
                signers_t *left = &rep->wanted[missing];
                for (size_t s = 0; s < want[j].keys; s++) {
                    if (key_in(found_key, nfound, want[j].key[s]) || key_in(left->key, left->keys, want[j].key[s]))
                        continue;
                    left->key[left->keys++] = want[j].key[s];
                }
                left->need = want[j].need - have;
                memcpy(rep->approver[missing], left->key[0], 32); /* there is one: need <= different keys */
            }
            missing++;
        }
        if (missing) {
            if (rep) rep->approvers = missing;
            return AXL_E_APPROVAL;
        }
        for (size_t j = 0; j < nfound; j++) { /* room to remember each as used */
            size_t extra[AXL_GUARD_CHAIN];
            for (size_t d = 0; d < found_depth[j]; d++) {
                extra[d] = 0;
                for (size_t e = 0; e < j; e++)
                    if (found_depth[e] > d) extra[d]++;
            }
            if (path_full(g->approvals, hash, found_depth[j], extra, now) >= 0
                || rows_used(g->approvals, now) + j >= g->approvals->size) return AXL_E_FULL;
        }
        if (rep) {
            rep->approvers = nfound;
            for (size_t j = 0; j < nfound; j++) memcpy(rep->approver[j], found_key[j], 32);
        }
    }
    if (mode != AXL_GUARD_RUN) return AXL_OK;

    /* The call goes ahead: an approval and a budget are used up together. The room for every new
     * row was counted above, and a row found above is one whose time has not passed, so no place
     * that is given away here is one this call still reads. */
    for (size_t j = 0; j < nfound; j++) {
        axl_row *place = row_free(g->approvals, now);
        if (!place) return AXL_E_FULL; /* cannot happen */
        row_set(g->approvals, place, found_id[j], hash, found_depth[j], found_exp[j], 0);
    }
    for (size_t i = 0; i < n; i++) {
        axl_budget_row *row;
        if (!has_bud[i]) continue;
        row = budget_row(g->budgets, row_find(g->budgets, hash[i]));
        if (!row) {
            row = budget_row(g->budgets, row_free(g->budgets, now));
            if (!row) return AXL_E_FULL; /* cannot happen */
            row_set(g->budgets, &row->row, hash[i], hash, i, exp_i64(&toks[i].exp), 0);
        }
        row->n = new_n[i];
        row->start = new_start[i];
        memcpy(row->sum, new_sum[i], sizeof row->sum);
        g->budgets->dirty = 1;
    }
    return AXL_OK;
}

size_t axl_sizeof_row(void) { return sizeof(axl_row); }
size_t axl_sizeof_budget_row(void) { return sizeof(axl_budget_row); }
size_t axl_sizeof_table(void) { return sizeof(axl_table); }
