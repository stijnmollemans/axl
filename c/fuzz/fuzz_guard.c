/* libFuzzer target: budgets, approvals and withdrawals (src/axl_guard.c) as a device that lives
 * through a list of events. The input is a script; the harness holds the keys, so the fuzzer gets
 * past the signatures and explores the tables, the room rules and the order of the checks.
 *
 * Input: [shares:1] (0xA5: the default shares) then events, each [kind:1] + its bytes (a missing
 * byte reads as 0):
 *   0 issue   [parent][aud][bud][max ml][apr][exp][rsc]   a new right, from the owner or delegated
 *                                                         (bud: 3 bits calls, a fraction, and a period)
 *   1 call    [token][holder][flags][ml][napr] + napr x [key][exp][flaw]   flag 8: asked with a clock
 *                                                         that runs years ahead (must change nothing)
 *   2 revoke  [token][signer][flags]
 *   3 time    [delta]                                     the clock only goes forward
 *   4 restart                                             every table is read back from "storage" and used on
 *   5 raw     [token][len] + len bytes                    as a record, an ext field, a receipt, arguments
 *   6 damage  [table][offset][len] + len bytes            storage that comes back changed: from here on
 *                                                         only "no crash, and a refusal changes nothing"
 *
 * What must hold whatever the script says (the harness keeps its own books to compare):
 *   - a call goes through at most as often, and for at most as much, as the budget of EVERY
 *     token in its chain says, in all or per period, and the device's count equals the harness's;
 *   - a rule that asks for two people is met by two different keys and never by one;
 *   - no call goes through on a chain with a withdrawn token in it, from the moment a withdrawal
 *     was stored until that right would have ended anyway;
 *   - a withdrawal is only taken in from an issuer in the chain or the holder of the token;
 *   - an approval works once: the very same call sent again does not go through on it;
 *   - a refused call, a dry run, a refused or dry withdrawal change no row and set no dirty flag,
 *     whatever the clock says;
 *   - no token has more rows beneath it than its share, and what is not the owner's stays out of
 *     the owner's reserve;
 *   - what the device holds can always be read back (restart), with the same rows and check value. */
#include "axl.h"
#include <assert.h>
#include <string.h>

#define KEYS 6   /* key 0 = owner, key 5 = this device */
#define POOL 6
#define DEEP 5   /* one more than AXL_GUARD_CHAIN: such chains must be refused */
#define REV 6
#define BUD 4
#define APR 3

typedef struct {
    uint8_t raw[480], hash[32];
    size_t n;
    int used, parent, aud, depth, rsc_other, apr, apr_always, deputy, both;
    int64_t per, start; /* 0 = one budget for the whole life; the period the counts below are for */
    uint64_t max_n, max_ml; /* 0 = not limited */
    uint64_t ran, ml;       /* what went through, by the harness's own count */
    int withdrawn;
    int64_t exp;
} tok_t;

static uint8_t SK[KEYS][64], PK[KEYS][32];
static tok_t pool[POOL];
static axl_row rev_rows[REV], apr_rows[APR], rev_copy[REV], apr_copy[APR];
static axl_budget_row bud_rows[BUD], bud_copy[BUD];
static axl_table t_rev, t_bud, t_apr;
static axl_guard guard;
static uint16_t shares[4];
static const uint16_t *use_shares;
static int64_t now;
static int damaged; /* the storage was changed behind the device's back: the books no longer apply */

static const uint8_t *in;
static size_t in_n, in_i;

static uint8_t take(void) { return in_i < in_n ? in[in_i++] : 0; }

static void snapshot(void)
{
    memcpy(rev_copy, rev_rows, sizeof rev_rows);
    memcpy(bud_copy, bud_rows, sizeof bud_rows);
    memcpy(apr_copy, apr_rows, sizeof apr_rows);
    t_rev.dirty = t_bud.dirty = t_apr.dirty = 0;
}

static void assert_untouched(void)
{
    assert(memcmp(rev_copy, rev_rows, sizeof rev_rows) == 0 && !t_rev.dirty);
    assert(memcmp(bud_copy, bud_rows, sizeof bud_rows) == 0 && !t_bud.dirty);
    assert(memcmp(apr_copy, apr_rows, sizeof apr_rows) == 0 && !t_apr.dirty);
}

/* rows beneath every token against its share, and the owner's reserve */
static void assert_room(void)
{
    const axl_table *tabs[3] = {&t_rev, &t_bud, &t_apr};
    if (damaged) return;
    for (int k = 0; k < 3; k++) {
        const axl_table *t = tabs[k];
        size_t others = 0;
        for (size_t i = 0; i < t->size; i++) {
            const axl_row *r = k == 1 ? &bud_rows[i].row : k == 0 ? &rev_rows[i] : &apr_rows[i];
            if (!(r->flags & AXL_ROW_USED) || r->exp <= now) continue;
            assert(r->depth <= AXL_GUARD_CHAIN);
            if (k == 0 && !(r->flags & AXL_ROW_OWNER)) others++;
            if (k == 1 && r->depth) others++;
        }
        assert(axl_table_count(t, now) <= t->size);
        if (k < 2) assert(others <= t->size - t->reserve);
        for (int p = 0; p < POOL; p++) {
            size_t under = 0;
            if (!pool[p].used) continue;
            for (size_t i = 0; i < t->size; i++) {
                const axl_row *r = k == 1 ? &bud_rows[i].row : k == 0 ? &rev_rows[i] : &apr_rows[i];
                if (!(r->flags & AXL_ROW_USED) || r->exp <= now || (r->flags & AXL_ROW_OWNER)) continue;
                for (size_t d = 0; d < r->depth; d++)
                    if (memcmp(r->path[d], pool[p].hash, 32) == 0) { under++; break; }
            }
            assert(under <= t->share[pool[p].depth - 1 < 3 ? pool[p].depth - 1 : 3]);
        }
    }
}

static size_t chain_of(int leaf, axl_slice *chain, int *idx)
{
    int at = leaf, d = pool[leaf].depth;
    for (int i = d - 1; i >= 0; i--) {
        chain[i].p = pool[at].raw;
        chain[i].n = pool[at].n;
        idx[i] = at;
        at = pool[at].parent;
    }
    return (size_t)d;
}

static int pick(void)
{
    int i = take() % POOL;
    return pool[i].used ? i : -1;
}

static void ev_issue(void)
{
    uint8_t bp = take(), ba = take(), bb = take(), bm = take(), bk = take(), be = take(), br = take();
    uint8_t bud[48], apr[128], nce[12] = {0};
    axl_writer w;
    axl_slice sb = {0, 0}, sa = {0, 0}, none = {0, 0}, par;
    tok_t *t = 0;
    int parent = -1, slot;
    for (slot = 0; slot < POOL; slot++)
        if (!pool[slot].used) { t = &pool[slot]; break; }
    if (!t) return;
    if (bp % (POOL + 1)) {
        parent = bp % (POOL + 1) - 1;
        if (!pool[parent].used || pool[parent].depth >= DEEP) return;
    }
    memset(t, 0, sizeof *t);
    nce[0] = (uint8_t)slot; /* two rights with the same terms are still two rights (and two rows of the books) */
    t->parent = parent;
    t->aud = ba % (KEYS - 1);
    t->depth = parent < 0 ? 1 : pool[parent].depth + 1;
    t->max_n = bb & 3;
    t->max_ml = bm;
    t->exp = now + 1 + (be % 16) * 50;
    if (parent >= 0 && !(be & 0x80) && t->exp > pool[parent].exp) t->exp = pool[parent].exp; /* mostly inside the parent's time */
    t->rsc_other = (br & 3) == 3;
    t->apr = (bk & 4) ? 1 + (bk & 3) : -1;
    t->apr_always = t->apr >= 0 && !(bk & 8);
    t->deputy = t->apr >= 0 && (br & 4) ? 1 + (br >> 3 & 3) : -1; /* a second person who may sign instead */
    t->both = t->deputy >= 0 && t->deputy != t->apr && (br & 0x20); /* both of them must sign */
    if (t->max_n || t->max_ml) {
        t->per = (bb & 8) ? 1 + (bb >> 4) * 20 : 0;
        axl_w_init(&w, bud, sizeof bud);
        axl_w_map(&w, (size_t)(t->max_n != 0) + (size_t)(t->max_ml != 0) + (size_t)(t->per != 0));
        if (t->max_n) { axl_w_str(&w, "n"); axl_w_uint(&w, t->max_n); }
        if (t->per) { axl_w_str(&w, "per"); axl_w_uint(&w, (uint64_t)t->per); }
        if (t->max_ml) {
            axl_w_str(&w, "sum"); axl_w_map(&w, 1); axl_w_str(&w, "ml");
            if (bb & 4) axl_w_float(&w, (double)t->max_ml + 0.5); /* 9.5 counts as 9 on a chip */
            else axl_w_uint(&w, t->max_ml);
        }
        sb.p = bud; sb.n = w.len;
    }
    if (t->apr >= 0) {
        axl_w_init(&w, apr, sizeof apr);
        axl_w_map(&w, 1 + (size_t)(t->deputy >= 0) + (size_t)t->both + (size_t)!t->apr_always);
        axl_w_str(&w, "k"); axl_w_bytes(&w, PK[t->apr], 32);
        if (t->both) { axl_w_str(&w, "n"); axl_w_uint(&w, 2); }
        if (t->deputy >= 0) { axl_w_str(&w, "or"); axl_w_array(&w, 1); axl_w_bytes(&w, PK[t->deputy], 32); }
        if (!t->apr_always) {
            axl_w_str(&w, "free"); axl_w_map(&w, 1); axl_w_str(&w, "ml");
            axl_w_array(&w, 2); axl_w_uint(&w, 0); axl_w_uint(&w, bk >> 4);
        }
        sa.p = apr; sa.n = w.len;
    }
    if (parent >= 0) { par.p = pool[parent].raw; par.n = pool[parent].n; }
    if (axl_token_issue_terms(SK[parent < 0 ? 0 : pool[parent].aud], PK[t->aud], parent < 0 ? "pump.*" : "pump.dose",
                              1u << AXL_OP_CALL | 1u << AXL_OP_SUB, t->exp, AXL_NO_NBF,
                              (br & 3) == 0 ? NULL : PK[t->rsc_other ? 4 : 5], nce, none, sb, sa,
                              parent < 0 ? NULL : &par, t->raw, sizeof t->raw, &t->n) != AXL_OK)
        return;
    par.p = t->raw; par.n = t->n;
    axl_token_hash(t->hash, par);
    t->used = 1;
}

static void ev_call(void)
{
    int leaf = pick(), idx[DEEP];
    uint8_t bh = take(), bf = take(), bv = take(), na = take() % 3;
    uint8_t args[24], ext[2 * (AXL_RECORD_MAX + 4) + 16], one[AXL_RECORD_MAX];
    axl_slice chain[DEEP], sargs, sext = {0, 0};
    axl_writer w, e;
    axl_guard_report rep;
    const uint8_t *holder;
    const char *target = (bf & 4) ? "x.y" : "pump.dose";
    int op = (bf & 2) ? AXL_OP_SUB : AXL_OP_CALL, mode = (bf & 1) ? AXL_GUARD_RUN : AXL_GUARD_DRY;
    int whole = (bf & 0x30) != 0x30, rc, has_terms = 0, deputies = 0;
    size_t n, on;
    uint8_t ak[2], ae[2], af[2];
    for (int a = 0; a < na; a++) { ak[a] = take(); ae[a] = take(); af[a] = take(); }
    if (leaf < 0) return;
    n = chain_of(leaf, chain, idx);
    holder = (bh & 0x80) ? PK[bh % KEYS] : PK[pool[leaf].aud];
    axl_w_init(&w, args, sizeof args);
    axl_w_map(&w, 1); axl_w_str(&w, "ml");
    if ((bf & 0x30) == 0) axl_w_uint(&w, bv);
    else axl_w_float(&w, (double)bv + (whole ? 0.0 : 0.5)); /* 3.0 is 3; 3.5 is not a whole number */
    sargs.p = args; sargs.n = w.len;
    if (na) {
        axl_w_init(&e, ext, sizeof ext);
        axl_w_map(&e, 1); axl_w_str(&e, "apr"); axl_w_array(&e, na);
        for (int a = 0; a < na; a++) {
            int64_t exp = now - 400 + (int64_t)ae[a] * 400; /* from "ended" to "runs too long" */
            if (axl_approval_make(SK[ak[a] % KEYS], (af[a] & 1) ? "pump.other" : target, strlen((af[a] & 1) ? "pump.other" : target),
                                  sargs, (af[a] & 2) ? PK[0] : holder, PK[(af[a] & 4) ? 4 : 5], exp < 0 ? 0 : exp,
                                  NULL, one, sizeof one, &on) != AXL_OK)
                on = 0;
            axl_w_bytes(&e, one, on);
        }
        assert(!e.err);
        sext.p = ext; sext.n = e.len;
    }
    snapshot();
    if (bf & 8) { /* a clock that runs years ahead for one question: every right has ended, nothing changes */
        rc = axl_guard_check(&guard, chain, n, holder, op, target, strlen(target), sargs, sext, now + 400000000, mode, &rep);
        assert(rc != AXL_OK || damaged);
        if (rc != AXL_OK) assert_untouched();
        return;
    }
    rc = axl_guard_check(&guard, chain, n, holder, op, target, strlen(target), sargs, sext, now, mode, &rep);
    if (rc != AXL_OK || mode == AXL_GUARD_DRY || op != AXL_OP_CALL) assert_untouched();
    if (rc != AXL_OK || damaged) return;
    assert(n <= AXL_GUARD_CHAIN && holder == PK[pool[leaf].aud] && target[0] == 'p');
    for (size_t i = 0; i < n; i++) {
        const tok_t *t = &pool[idx[i]];
        assert(!t->withdrawn && now < t->exp && !t->rsc_other);
        if (t->max_n || t->max_ml || t->apr >= 0) has_terms = 1;
    }
    assert(op == AXL_OP_CALL || !has_terms); /* a right with a budget or an approval rule covers calls only */
    if (op != AXL_OP_CALL) return;
    for (size_t i = 0; i < n; i++) {
        tok_t *t = &pool[idx[i]];
        uint64_t calls = 0, sums[AXL_GUARD_SUMS] = {0};
        if (t->apr_always) { /* one of the people this rule names has signed */
            int first = 0, second = 0;
            for (size_t k = 0; k < rep.approvers; k++) {
                if (memcmp(rep.approver[k], PK[t->apr], 32) == 0) first = 1;
                if (t->deputy >= 0 && memcmp(rep.approver[k], PK[t->deputy], 32) == 0) second = 1;
            }
            assert(t->both ? first && second : first || second);
        }
        if (t->deputy >= 0) deputies = 1;
        if (!t->max_n && !t->max_ml) continue;
        assert(whole || !t->max_ml);
        if (mode == AXL_GUARD_RUN) {
            if (t->per && now - now % t->per != t->start) { /* a new period: the clock here only goes forward */
                t->start = now - now % t->per;
                t->ran = t->ml = 0;
            }
            t->ran++;
            t->ml += bv;
        }
        assert(!t->max_n || t->ran <= t->max_n);
        assert(!t->max_ml || t->ml <= t->max_ml);
        if (t->ran) {
            assert(axl_budget_used(&t_bud, t->hash, &calls, sums) == AXL_OK);
            assert(calls == t->ran && (!t->max_ml || sums[0] == t->ml));
        }
    }
    /* the same call again, on the same approvals (two approvals by one person, or by a person and
     * a deputy, are two uses) */
    if (mode == AXL_GUARD_RUN && rep.approvers && !(na == 2 && (deputies || ak[0] % KEYS == ak[1] % KEYS))) {
        snapshot();
        assert(axl_guard_check(&guard, chain, n, holder, op, target, strlen(target), sargs, sext, now, mode, NULL) != AXL_OK);
        assert_untouched();
    }
    if (mode == AXL_GUARD_RUN && (bf & 0x40)) { /* a receipt of it holds, and only for this call */
        static const uint8_t RES[1] = {0xf5};
        axl_slice res = {RES, 1}, r;
        assert(axl_receipt_make(SK[5], holder, target, strlen(target), sargs, res, now, NULL, NULL, one, sizeof one, &on) == AXL_OK);
        r.p = one; r.n = on;
        assert(axl_receipt_verify(r, PK[5], target, strlen(target), sargs, res, holder, NULL) == AXL_OK);
        assert(axl_receipt_verify(r, PK[5], "pump.other", 10, sargs, res, holder, NULL) == AXL_E_TOKEN);
        assert(axl_receipt_verify(r, PK[4], target, strlen(target), sargs, res, holder, NULL) == AXL_E_TOKEN);
    }
}

static void withdraw(int at)
{
    pool[at].withdrawn = 1;
    for (int pass = 0; pass < POOL; pass++)
        for (int i = 0; i < POOL; i++)
            if (pool[i].used && pool[i].parent >= 0 && pool[pool[i].parent].withdrawn) pool[i].withdrawn = 1;
}

static void ev_revoke(void)
{
    int leaf = pick(), idx[DEEP], signer = take() % KEYS, flags = take(), known = 0;
    uint8_t rec[AXL_RECORD_MAX];
    axl_slice chain[DEEP], tok, r;
    axl_revoke_result out;
    size_t n, rn, sent;
    int rc, dry = flags & 1, owner = (flags & 2) != 0;
    if (leaf < 0) return;
    n = chain_of(leaf, chain, idx);
    tok.p = pool[leaf].raw; tok.n = pool[leaf].n;
    if (axl_revoke_make(SK[signer], tok, rec, sizeof rec, &rn) != AXL_OK) return;
    r.p = rec; r.n = rn;
    sent = (flags & 4) && n > 1 ? n - 1 : n; /* a chain that stops above the token names another right */
    snapshot();
    rc = axl_revoke_add(&t_rev, r, chain, sent, PK[0], (flags & 8) ? NULL : PK[5], owner, now, dry, &out);
    assert(!t_bud.dirty && !t_apr.dirty);
    if (rc != AXL_OK || dry || !out.stored) {
        assert_untouched();
        if (rc != AXL_OK) return;
    }
    if (damaged) return;
    assert(sent == n && n <= AXL_GUARD_CHAIN);
    for (size_t i = 0; i < n; i++)
        if (signer == (pool[idx[i]].parent < 0 ? 0 : pool[pool[idx[i]].parent].aud)) known = 1;
    if (signer == pool[leaf].aud) known = 1;
    assert(known); /* nobody withdraws a stranger's right */
    if (dry || !out.stored) return;
    assert(t_rev.dirty);
    if (out.did_collapse) {
        int hit = -1;
        for (size_t i = 0; i < n; i++)
            if (memcmp(pool[idx[i]].hash, out.collapsed, 32) == 0) hit = idx[i];
        assert(hit >= 0);
        withdraw(hit);
    } else {
        withdraw(leaf);
    }
    assert(axl_revoke_hit(&t_rev, chain, n, now, NULL) == AXL_E_REVOKED);
}

/* Power off and on: the rows are all that survives. The device goes on with what it reads back. */
static void ev_restart(void)
{
    uint8_t d0[3][32], d1[3][32];
    size_t a = axl_table_count(&t_rev, now), b = axl_table_count(&t_bud, now), c = axl_table_count(&t_apr, now);
    assert(axl_table_digest(&t_rev, d0[0]) == AXL_OK && axl_table_digest(&t_bud, d0[1]) == AXL_OK
           && axl_table_digest(&t_apr, d0[2]) == AXL_OK);
    memcpy(rev_copy, rev_rows, sizeof rev_rows);
    memcpy(bud_copy, bud_rows, sizeof bud_rows);
    memcpy(apr_copy, apr_rows, sizeof apr_rows);
    memset(rev_rows, 0xEE, sizeof rev_rows);
    memset(bud_rows, 0xEE, sizeof bud_rows);
    memset(apr_rows, 0xEE, sizeof apr_rows);
    memset(&t_rev, 0xEE, sizeof t_rev);
    memset(&t_bud, 0xEE, sizeof t_bud);
    memset(&t_apr, 0xEE, sizeof t_apr);
    memcpy(rev_rows, rev_copy, sizeof rev_rows);
    memcpy(bud_rows, bud_copy, sizeof bud_rows);
    memcpy(apr_rows, apr_copy, sizeof apr_rows);
    assert(axl_table_init(&t_rev, AXL_TABLE_REVOKED, rev_rows, REV, use_shares, 1) == AXL_OK && axl_table_count(&t_rev, now) == a);
    assert(axl_table_init(&t_bud, AXL_TABLE_BUDGETS, bud_rows, BUD, use_shares, 1) == AXL_OK && axl_table_count(&t_bud, now) == b);
    assert(axl_table_init(&t_apr, AXL_TABLE_APPROVALS, apr_rows, APR, use_shares, 1) == AXL_OK && axl_table_count(&t_apr, now) == c);
    assert(axl_table_digest(&t_rev, d1[0]) == AXL_OK && axl_table_digest(&t_bud, d1[1]) == AXL_OK
           && axl_table_digest(&t_apr, d1[2]) == AXL_OK && memcmp(d0, d1, sizeof d0) == 0);
    assert(a <= REV && b <= BUD && c <= APR);
}

/* Storage that comes back changed. The check value would show it; a device that goes on anyway
 * must still not read or write outside its rows, and a refusal must still change nothing. */
static void ev_damage(void)
{
    uint8_t which = take() % 3, off = take(), len = take();
    uint8_t *rows = which == 0 ? (uint8_t *)rev_rows : which == 1 ? (uint8_t *)bud_rows : (uint8_t *)apr_rows;
    size_t size = which == 0 ? sizeof rev_rows : which == 1 ? sizeof bud_rows : sizeof apr_rows;
    axl_table *t = which == 0 ? &t_rev : which == 1 ? &t_bud : &t_apr;
    int kind = which == 0 ? AXL_TABLE_REVOKED : which == 1 ? AXL_TABLE_BUDGETS : AXL_TABLE_APPROVALS;
    size_t at = ((size_t)off * 7) % size, count = which == 0 ? REV : which == 1 ? BUD : APR;
    uint8_t before[32], after[32];
    int changed = 0;
    assert(axl_table_digest(t, before) == AXL_OK);
    for (size_t i = 0; i < len && at + i < size; i++) {
        uint8_t v = take();
        if (rows[at + i] != v) changed = 1;
        rows[at + i] = v;
    }
    damaged = 1;
    assert(axl_table_digest(t, after) == AXL_OK && (memcmp(before, after, 32) != 0) == changed);
    if (axl_table_init(t, kind, rows, count, use_shares, 1) != AXL_OK) {
        assert(axl_table_count(t, now) == 0 && axl_table_digest(t, after) == AXL_E_ARG); /* unusable until started anew */
        assert(axl_table_init(t, kind, rows, count, use_shares, 0) == AXL_OK);
    }
}

static void ev_raw(void)
{
    int leaf = pick(), idx[DEEP];
    size_t len = take(), n, cn;
    axl_slice raw, chain[DEEP], rec, got[AXL_GUARD_CHAIN], none = {0, 0};
    axl_revoke_result out;
    axl_receipt seen;
    if (len > in_n - in_i) len = in_n - in_i;
    raw.p = in + in_i; raw.n = len;
    in_i += len;
    (void)axl_receipt_verify(raw, PK[5], NULL, 0, none, none, NULL, &seen);
    (void)axl_revoke_args(raw, &rec, got, AXL_GUARD_CHAIN, &cn);
    if (leaf < 0) return;
    n = chain_of(leaf, chain, idx);
    snapshot();
    /* bytes nobody signed: never a withdrawal, never an approval */
    assert(axl_revoke_add(&t_rev, raw, chain, n, PK[0], PK[5], 1, now, 0, &out) != AXL_OK);
    if (axl_guard_check(&guard, chain, n, PK[pool[leaf].aud], AXL_OP_CALL, "pump.dose", 9, none, raw, now,
                        AXL_GUARD_DRY, NULL) == AXL_OK) {
        /* only a right that asks for nothing this call lacks: no approval rule in force, no counted argument */
        for (size_t i = 0; i < n; i++) assert(!pool[idx[i]].apr_always && !pool[idx[i]].max_ml);
    }
    assert_untouched();
}

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    static int ready;
    uint8_t b;
    if (!ready) {
        for (int i = 0; i < KEYS; i++) {
            uint8_t seed[32];
            memset(seed, 0x50 + i, 32);
            axl_ed25519_keypair(SK[i], PK[i], seed);
        }
        ready = 1;
    }
    in = data; in_n = size; in_i = 0;
    b = take();
    for (int d = 0; d < 4; d++) shares[d] = (uint16_t)(1 + ((b >> (2 * d)) & 3));
    use_shares = b == 0xA5 ? NULL : shares;
    memset(pool, 0, sizeof pool);
    now = 1800000000;
    damaged = 0;
    assert(axl_table_init(&t_rev, AXL_TABLE_REVOKED, rev_rows, REV, use_shares, 0) == AXL_OK);
    assert(axl_table_init(&t_bud, AXL_TABLE_BUDGETS, bud_rows, BUD, use_shares, 0) == AXL_OK);
    assert(axl_table_init(&t_apr, AXL_TABLE_APPROVALS, apr_rows, APR, use_shares, 0) == AXL_OK);
    guard.revoked = &t_rev; guard.budgets = &t_bud; guard.approvals = &t_apr;
    guard.root = PK[0]; guard.device = PK[5];
    for (int events = 0; events < 40 && in_i < in_n; events++) {
        switch (take() % 7) {
        case 0: ev_issue(); break;
        case 1: ev_call(); break;
        case 2: ev_revoke(); break;
        case 3: now += (int64_t)take() * 20; break;
        case 4: ev_restart(); break;
        case 5: ev_raw(); break;
        default: ev_damage(); break;
        }
        assert_room();
    }
    return 0;
}
