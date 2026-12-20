/* Nano profile example: a dosing pump that keeps count (SPEC 5.9, 5.11, 5.12).
 *
 * The owner gives an agent the right "pump.dose", at most 50 ml per call (lim), and at most
 * four calls and 100 ml in total (bud). The pump counts on its own, in rows it writes to flash,
 * so the total holds across a restart and no gateway has to be trusted with it. On request it
 * signs a receipt of what it dosed, and it takes in a signed withdrawal of the right.
 *
 * The device part (pump_*) is what runs on a microcontroller. To keep it short it starts where
 * nano_lamp.c stops: a message has been decrypted and the caller's key was proven by its hello.
 * The order inside pump_handle is the point of the example:
 *
 *     check and count  ->  write the changed tables to flash  ->  only then run the motor
 *
 * If the write fails the motor does not run and the answer is "unavailable". What the device
 * has in memory is then never behind what it did. The tables go to flash with a check value
 * (axl_table_digest), so that a table that was half written is not read back as "nothing used".
 *
 * A message of the Nano profile (512 bytes) holds one right of this kind, not a chain of two:
 * this pump takes rights straight from its owner. A device that takes rights that were passed
 * on needs larger messages and more rows (see the note on room in axl.h).
 *
 * A demonstration, not a medical device and not a safety function: a real pump has its own
 * hardware limits that no message can lift.
 *
 * On a PC, main() plays the owner and the agent: make -C c example && c/build/nano_pump
 * Originated by Stijn Mollemans. Apache-2.0. */
#include <stdio.h>
#include <string.h>
#include "axl.h"

/* ------------------------------------------------------------------ device */

#define PUMP_BUDGETS 8   /* rights with a budget this pump can count at the same time */
#define PUMP_REVOKED 8   /* withdrawn rights it can remember (until each would have ended anyway) */

typedef struct {
    uint8_t ed_sk[64], ed_pk[32];        /* device Ed25519 identity */
    uint8_t owner_ed[32];                /* root of trust for capabilities */
    axl_budget_row budgets[PUMP_BUDGETS];
    axl_row revoked[PUMP_REVOKED];
    axl_table t_budgets, t_revoked;
    axl_guard guard;
    unsigned dosed_ml;                   /* what the motor has moved since power-on */
    /* storage: the application's own. Two functions that copy a table and its check value to
     * and from flash; they return 0 when every byte was written and read back. A real device
     * writes the new copy beside the old one and switches over last, so that a power cut leaves
     * one whole table. */
    int (*save)(int kind, const void *rows, size_t bytes, const uint8_t digest[32]);
    int (*load)(int kind, void *rows, size_t bytes, uint8_t digest[32]);
} pump_device;

/* Write what changed. 0 only if nothing is left unsaved. */
static int pump_save(pump_device *d)
{
    uint8_t digest[32];
    if (d->t_budgets.dirty) {
        if (axl_table_digest(&d->t_budgets, digest) ||
            d->save(AXL_TABLE_BUDGETS, d->budgets, sizeof d->budgets, digest)) return -1;
        d->t_budgets.dirty = 0;
    }
    if (d->t_revoked.dirty) {
        if (axl_table_digest(&d->t_revoked, digest) ||
            d->save(AXL_TABLE_REVOKED, d->revoked, sizeof d->revoked, digest)) return -1;
        d->t_revoked.dirty = 0;
    }
    return 0;
}

/* After power-on: read the tables back. A table that cannot be read or is damaged stops the
 * device here (it must not start counting from zero again). first = 1 for a new device. */
static int pump_boot(pump_device *d, int first)
{
    uint8_t want[2][32], got[32];
    int rc;
    if (!first && (d->load(AXL_TABLE_BUDGETS, d->budgets, sizeof d->budgets, want[0]) ||
                   d->load(AXL_TABLE_REVOKED, d->revoked, sizeof d->revoked, want[1])))
        return AXL_E_STATE;
    if ((rc = axl_table_init(&d->t_budgets, AXL_TABLE_BUDGETS, d->budgets, PUMP_BUDGETS, NULL, !first))) return rc;
    if ((rc = axl_table_init(&d->t_revoked, AXL_TABLE_REVOKED, d->revoked, PUMP_REVOKED, NULL, !first))) return rc;
    if (!first) { /* what was read is what was written, whole */
        if (axl_table_digest(&d->t_budgets, got) || !axl_ct_equal(got, want[0], 32)) return AXL_E_STATE;
        if (axl_table_digest(&d->t_revoked, got) || !axl_ct_equal(got, want[1], 32)) return AXL_E_STATE;
    }
    d->guard.budgets = &d->t_budgets;
    d->guard.revoked = &d->t_revoked;
    d->guard.approvals = NULL;           /* this pump has no four-eyes rule: such a right is refused */
    d->guard.root = d->owner_ed;
    d->guard.device = d->ed_pk;
    if (first) { /* a new device writes its empty tables once, so that "empty" is a state it can tell from "lost" */
        d->t_budgets.dirty = d->t_revoked.dirty = 1;
        if (pump_save(d)) return AXL_E_STATE;
    }
    return AXL_OK;
}

static int pump_error(uint64_t id, const char *code, uint8_t *out, size_t cap, size_t *out_len)
{
    uint8_t pairs[64], e[64];
    axl_writer p, q;
    axl_w_init(&p, pairs, sizeof pairs);
    axl_w_str(&p, "code"); axl_w_str(&p, code);
    axl_w_str(&p, "msg"); axl_w_str(&p, "not done");
    axl_w_init(&q, e, sizeof e);
    axl_w_map_sorted(&q, pairs, p.len, 2);
    if (q.err) return q.err;
    return axl_msg_simple(AXL_OP_ERROR, id, NULL, 0, e, q.len, out, cap, out_len, AXL_NANO_MAX);
}

static const char *pump_code(int rc)
{
    switch (rc) {
    case AXL_E_BUDGET: return "over_budget";
    case AXL_E_REVOKED: return "revoked";
    case AXL_E_FULL: return "unavailable";
    case AXL_E_MSG: return "invalid_args";
    default: return "denied";
    }
}

/* 1 if the message's meta has `key`: true; 0 if the key is absent; -1 for any other value */
static int meta_flag(const axl_msg *m, const char *key)
{
    axl_slice raw;
    axl_item it;
    if (!(m->fields & AXL_F_META) || axl_map_get(m->meta, key, &raw) != AXL_OK) return 0;
    return axl_item_of(raw, &it) == AXL_OK && it.type == AXL_T_TRUE ? 1 : -1;
}

/* Does meta hold nothing but the `known` keys this device found? What it does not offer it must
 * refuse: a caller that sends meta.idem counts on a retry not running twice. */
static int meta_only(const axl_msg *m, int known)
{
    axl_item it;
    if (!(m->fields & AXL_F_META)) return 1;
    return axl_item_of(m->meta, &it) == AXL_OK && it.type == AXL_T_MAP && it.u == (uint64_t)known;
}

/* A call to "axl.revoke": a signed withdrawal. It needs no capability: the record and the
 * chain prove themselves, so a gateway or the next visitor can deliver it. */
static int pump_revoke(pump_device *d, const axl_msg *m, int64_t now, uint8_t *out, size_t cap, size_t *out_len)
{
    axl_slice rec, chain[AXL_GUARD_CHAIN];
    axl_revoke_result r;
    uint8_t res[112];
    axl_writer w;
    size_t cn;
    int rc, dry = meta_flag(m, "dry");
    if (dry < 0 || !meta_only(m, dry) || !(m->fields & AXL_F_ARGS))
        return pump_error(m->id, "invalid_args", out, cap, out_len);
    if ((rc = axl_revoke_args(m->args, &rec, chain, AXL_GUARD_CHAIN, &cn)) != AXL_OK ||
        (rc = axl_revoke_add(&d->t_revoked, rec, chain, cn, d->owner_ed, d->ed_pk, 1, now, dry, &r)) != AXL_OK)
        return pump_error(m->id, pump_code(rc), out, cap, out_len);
    /* not saved = not answered: the sender tries again, and the right stays withdrawn in memory */
    if (pump_save(d)) return pump_error(m->id, "unavailable", out, cap, out_len);
    axl_w_init(&w, res, sizeof res);
    axl_w_map(&w, 2u + (dry ? 1u : 0u) + (r.did_collapse ? 1u : 0u)); /* keys in canonical order */
    if (dry) { axl_w_str(&w, "dry"); axl_w_bool(&w, 1); }
    axl_w_str(&w, "stored"); axl_w_bool(&w, r.stored);
    axl_w_str(&w, "revoked"); axl_w_bytes(&w, r.revoked, 32);
    /* no room beneath a right above it: that right was withdrawn in its place. The sender must know. */
    if (r.did_collapse) { axl_w_str(&w, "collapsed"); axl_w_bytes(&w, r.collapsed, 32); }
    if (w.err) return w.err;
    return axl_msg_simple(AXL_OP_RESULT, m->id, NULL, 0, res, w.len, out, cap, out_len, AXL_NANO_MAX);
}

/* One decrypted request in, one plaintext response out. peer: the caller's Ed25519 key, proven
 * by its hello on this channel. now: the device's clock, epoch seconds. */
static int pump_handle(pump_device *d, const uint8_t peer[32], const uint8_t *in, size_t n, int64_t now,
                       uint8_t *out, size_t cap, size_t *out_len)
{
    size_t cn;
    axl_msg m, reply;
    axl_slice chain[AXL_GUARD_CHAIN], ml, none = {0, 0};
    axl_item v;
    uint8_t res[16], meta[AXL_RECORD_MAX + 16];
    static uint8_t rcpt[AXL_RECORD_MAX];
    axl_writer w;
    int rc, dry, want_receipt, known, meta_ok, args_ok, run;

    if ((rc = axl_msg_decode(&m, in, n, AXL_NANO_MAX))) return rc;
    if (m.op != AXL_OP_CALL || m.to_is_index) return pump_error(m.id, "unsupported", out, cap, out_len);
    if (m.to_text.n == 10 && memcmp(m.to_text.p, "axl.revoke", 10) == 0)
        return pump_revoke(d, &m, now, out, cap, out_len);

    /* What is wrong with the request itself is found first and SAID last: the capability comes
     * before every other answer, so a peer without rights learns nothing, not even whether a
     * tool exists. Until all of it is in order the check runs as a dry run and counts nothing. */
    known = m.to_text.n == 9 && memcmp(m.to_text.p, "pump.dose", 9) == 0;
    dry = meta_flag(&m, "dry");
    want_receipt = meta_flag(&m, "rcpt");
    meta_ok = dry >= 0 && want_receipt >= 0 && meta_only(&m, (dry > 0) + (want_receipt > 0));
    /* the device's own range holds whatever a token says */
    args_ok = (m.fields & AXL_F_ARGS) && axl_map_get(m.args, "ml", &ml) == AXL_OK &&
              axl_item_of(ml, &v) == AXL_OK && v.type == AXL_T_UINT && v.u >= 1 && v.u <= 50;
    if (!(m.fields & AXL_F_CAP) || axl_cap_chain(m.cap, chain, AXL_GUARD_CHAIN, &cn))
        return pump_error(m.id, "denied", out, cap, out_len);
    run = known && meta_ok && args_ok && dry == 0;

    /* the right, the withdrawals and the budget, in one call; with RUN the dose is counted */
    rc = axl_guard_check(&d->guard, chain, cn, peer, m.op, (const char *)m.to_text.p, m.to_text.n,
                         (m.fields & AXL_F_ARGS) ? m.args : none, (m.fields & AXL_F_EXT) ? m.ext : none, now,
                         run ? AXL_GUARD_RUN : AXL_GUARD_DRY, NULL);
    if (rc != AXL_OK) return pump_error(m.id, pump_code(rc), out, cap, out_len);
    if (!known) return pump_error(m.id, "unknown-tool", out, cap, out_len);
    if (!meta_ok) return pump_error(m.id, "unsupported", out, cap, out_len);
    if (!args_ok) return pump_error(m.id, "invalid_args", out, cap, out_len);
    axl_w_init(&w, res, sizeof res);
    if (dry) {                           /* {"ok": true, "dry": true}: nothing counted, nothing moved */
        axl_w_map(&w, 2); axl_w_str(&w, "ok"); axl_w_bool(&w, 1); axl_w_str(&w, "dry"); axl_w_bool(&w, 1);
        return axl_msg_simple(AXL_OP_RESULT, m.id, NULL, 0, res, w.len, out, cap, out_len, AXL_NANO_MAX);
    }
    /* the count goes to flash BEFORE the motor runs */
    if (pump_save(d)) return pump_error(m.id, "unavailable", out, cap, out_len);

    d->dosed_ml += (unsigned)v.u;        /* here the real firmware runs the motor */

    axl_w_map(&w, 1); axl_w_str(&w, "ml"); axl_w_uint(&w, v.u);
    axl_msg_init(&reply, AXL_OP_RESULT, m.id);
    reply.res.p = res; reply.res.n = w.len; reply.fields |= AXL_F_RES;
    if (want_receipt) {
        /* a receipt that cannot be made never undoes a finished dose: the answer then goes without */
        size_t rn;
        axl_writer mw;
        if (axl_receipt_make(d->ed_sk, peer, "pump.dose", 9, m.args, reply.res, now, NULL, NULL,
                             rcpt, sizeof rcpt, &rn) == AXL_OK) {
            axl_w_init(&mw, meta, sizeof meta);
            axl_w_map(&mw, 1); axl_w_str(&mw, "rcpt"); axl_w_bytes(&mw, rcpt, rn);
            if (!mw.err) { reply.meta.p = meta; reply.meta.n = mw.len; reply.fields |= AXL_F_META; }
        }
    }
    return axl_msg_encode(&reply, out, cap, out_len, AXL_NANO_MAX);
}

/* ----------------------------------------------------------- host demo only */
#ifndef AXL_NANO_FIRMWARE
static struct {
    uint8_t budgets[sizeof(axl_budget_row) * PUMP_BUDGETS], revoked[sizeof(axl_row) * PUMP_REVOKED];
    uint8_t digest[2][32];
    int broken;
} flash;

static int flash_save(int kind, const void *rows, size_t bytes, const uint8_t digest[32])
{
    if (flash.broken) return -1;
    memcpy(kind == AXL_TABLE_BUDGETS ? flash.budgets : flash.revoked, rows, bytes);
    memcpy(flash.digest[kind == AXL_TABLE_BUDGETS ? 0 : 1], digest, 32);
    return 0;
}

static int flash_load(int kind, void *rows, size_t bytes, uint8_t digest[32])
{
    memcpy(rows, kind == AXL_TABLE_BUDGETS ? flash.budgets : flash.revoked, bytes);
    memcpy(digest, flash.digest[kind == AXL_TABLE_BUDGETS ? 0 : 1], 32);
    return 0;
}

static void seed_of(uint8_t s[32], const char *label) { axl_blake2s(s, (const uint8_t *)label, strlen(label)); }

static uint8_t tok[400], capb[420], wire[AXL_NANO_MAX], back[AXL_NANO_MAX];
static size_t cap_len;
static axl_slice chain1;
static uint8_t agent_pk[32];
static const int64_t now = 1800000000;
static int failures;

/* the agent's side of one dose; returns the error code text, or NULL for a result.
 * extra: 0 = nothing, 1 = ask for a receipt, 2 = meta.idem, which this pump does not offer */
static const char *dose(pump_device *d, uint64_t id, unsigned ml, int extra, axl_msg *answer)
{
    const int receipt = extra == 1;
    static char code[24];
    uint8_t args[16], meta[16];
    axl_writer a, mw;
    axl_msg call;
    axl_slice c;
    axl_item it;
    size_t n, bn;
    axl_w_init(&a, args, sizeof args);
    axl_w_map(&a, 1); axl_w_str(&a, "ml"); axl_w_uint(&a, ml);
    axl_msg_init(&call, AXL_OP_CALL, id);
    axl_msg_to(&call, "pump.dose");
    call.args.p = args; call.args.n = a.len; call.fields |= AXL_F_ARGS;
    call.cap.p = capb; call.cap.n = cap_len; call.fields |= AXL_F_CAP;
    if (extra) {
        axl_w_init(&mw, meta, sizeof meta);
        axl_w_map(&mw, 1);
        if (receipt) { axl_w_str(&mw, "rcpt"); axl_w_bool(&mw, 1); }
        else { axl_w_str(&mw, "idem"); axl_w_str(&mw, "k1"); }
        call.meta.p = meta; call.meta.n = mw.len; call.fields |= AXL_F_META;
    }
    if (axl_msg_encode(&call, wire, sizeof wire, &n, AXL_NANO_MAX) ||
        pump_handle(d, agent_pk, wire, n, now, back, sizeof back, &bn) ||
        axl_msg_decode(answer, back, bn, AXL_NANO_MAX))
        return "(no answer)";
    if (answer->op == AXL_OP_RESULT) {
        /* with a receipt: check it with nothing but the device's public key */
        if (receipt) {
            axl_slice r;
            axl_receipt seen;
            int ok = (answer->fields & AXL_F_META) && axl_map_get(answer->meta, "rcpt", &r) == AXL_OK &&
                     axl_item_of(r, &it) == AXL_OK && it.type == AXL_T_BYTES;
            r.p = it.s; r.n = it.len;
            ok = ok && axl_receipt_verify(r, d->ed_pk, "pump.dose", 9, call.args, answer->res, agent_pk, &seen) == AXL_OK;
            printf("    receipt of %u bytes, signed by the pump: %s\n", ok ? (unsigned)r.n : 0u, ok ? "holds" : "DOES NOT HOLD");
            if (!ok) failures++;
        }
        return NULL;
    }
    if (axl_map_get(answer->err, "code", &c) || axl_item_of(c, &it) || it.len >= sizeof code) return "(?)";
    memcpy(code, it.s, it.len);
    code[it.len] = 0;
    return code;
}

static void expect(pump_device *d, uint64_t id, unsigned ml, int extra, const char *want, unsigned total)
{
    axl_msg answer;
    const char *got = dose(d, id, ml, extra, &answer);
    int ok = (want == NULL ? got == NULL : got != NULL && strcmp(got, want) == 0) && d->dosed_ml == total;
    printf("dose %2u ml: %-12s pump has moved %3u ml%s\n", ml, got ? got : "done", d->dosed_ml, ok ? "" : "   <-- UNEXPECTED");
    if (!ok) failures++;
}

int main(void)
{
    static pump_device dev;
    uint8_t s[32], owner_sk[64], owner_pk[32], agent_sk[64], lim[32], bud[48], rec[AXL_RECORD_MAX], args[700];
    axl_slice l, b, none = {0, 0};
    axl_writer w;
    axl_msg call, answer;
    uint64_t calls, sums[AXL_GUARD_SUMS];
    uint8_t h[32];
    size_t tn, rn, n, bn;
    unsigned before;

    /* pairing: keys the device stores in flash */
    seed_of(s, "pump-ed"); axl_ed25519_keypair(dev.ed_sk, dev.ed_pk, s);
    seed_of(s, "owner"); axl_ed25519_keypair(owner_sk, owner_pk, s);
    seed_of(s, "agent"); axl_ed25519_keypair(agent_sk, agent_pk, s);
    memcpy(dev.owner_ed, owner_pk, 32);
    dev.save = flash_save; dev.load = flash_load;
    if (pump_boot(&dev, 1)) return 1;

    /* the owner's right: pump.dose on this pump, 1 to 50 ml per call, four calls and 100 ml in all */
    axl_w_init(&w, lim, sizeof lim);
    axl_w_map(&w, 1); axl_w_str(&w, "ml"); axl_w_array(&w, 2); axl_w_uint(&w, 1); axl_w_uint(&w, 50);
    l.p = lim; l.n = w.len;
    axl_w_init(&w, bud, sizeof bud);
    axl_w_map(&w, 2); axl_w_str(&w, "n"); axl_w_uint(&w, 4);
    axl_w_str(&w, "sum"); axl_w_map(&w, 1); axl_w_str(&w, "ml"); axl_w_uint(&w, 100);
    b.p = bud; b.n = w.len;
    if (axl_token_issue_terms(owner_sk, agent_pk, "pump.dose", 1u << AXL_OP_CALL, now + 3600, AXL_NO_NBF,
                              dev.ed_pk, NULL, l, b, none, NULL, tok, sizeof tok, &tn)) return 1;
    chain1.p = tok; chain1.n = tn;
    axl_w_init(&w, capb, sizeof capb);
    axl_w_map(&w, 1); axl_w_str(&w, "chain"); axl_w_array(&w, 1); axl_w_bytes(&w, tok, tn);
    cap_len = w.len;
    axl_token_hash(h, chain1);
    printf("right of %u bytes: pump.dose, at most 50 ml per call, 4 calls and 100 ml in total\n\n", (unsigned)tn);

    expect(&dev, 1, 40, 1, NULL, 40);
    flash.broken = 1;
    printf("  (the flash refuses to write)\n");
    expect(&dev, 2, 40, 0, "unavailable", 40);
    flash.broken = 0;
    before = dev.dosed_ml;
    memset(&dev.budgets, 0, sizeof dev.budgets);
    if (pump_boot(&dev, 0)) return 1;     /* power off and on: the count comes back from flash */
    dev.dosed_ml = before;                /* (the demo keeps its own total to show what moved) */
    if (axl_budget_used(&dev.t_budgets, h, &calls, sums)) return 1;
    printf("  (restart) the pump still knows: %u call, %u ml\n", (unsigned)calls, (unsigned)sums[0]);
    if (calls != 1 || sums[0] != 40) failures++;
    expect(&dev, 3, 40, 0, NULL, 80);
    expect(&dev, 4, 40, 0, "over_budget", 80);
    expect(&dev, 5, 60, 0, "denied", 80);        /* above the 50 ml per call of the right */
    expect(&dev, 6, 10, 2, "unsupported", 80);   /* meta.idem: not offered, so not run and not counted */
    expect(&dev, 6, 20, 0, NULL, 100);
    expect(&dev, 7, 1, 0, "over_budget", 100);

    /* the owner withdraws the right; anyone may deliver the record */
    if (axl_revoke_make(owner_sk, chain1, rec, sizeof rec, &rn)) return 1;
    axl_w_init(&w, args, sizeof args);
    axl_w_map(&w, 2);
    axl_w_str(&w, "rec"); axl_w_bytes(&w, rec, rn);
    axl_w_str(&w, "chain"); axl_w_array(&w, 1); axl_w_bytes(&w, tok, tn);
    axl_msg_init(&call, AXL_OP_CALL, 8);
    axl_msg_to(&call, "axl.revoke");
    call.args.p = args; call.args.n = w.len; call.fields |= AXL_F_ARGS;
    if (w.err || axl_msg_encode(&call, wire, sizeof wire, &n, AXL_NANO_MAX)) return 1;
    for (int attempt = 0; attempt < 2; attempt++) { /* the first time the flash refuses: not saved, not confirmed */
        flash.broken = attempt == 0;
        if (pump_handle(&dev, agent_pk, wire, n, now, back, sizeof back, &bn) ||
            axl_msg_decode(&answer, back, bn, AXL_NANO_MAX) || (answer.op == AXL_OP_RESULT) != (attempt == 1)) {
            printf("withdrawal: UNEXPECTED\n");
            failures++;
        } else if (attempt == 0)
            printf("\nwithdrawal of %u bytes in a message of %u bytes, flash refuses: not confirmed\n", (unsigned)rn, (unsigned)n);
        else
            printf("the same withdrawal again: taken in\n");
    }
    expect(&dev, 9, 1, 0, "revoked", 100);

    /* a table that comes back from flash damaged: the pump does not start on it */
    flash.budgets[40] ^= 1;
    if (pump_boot(&dev, 0) != AXL_E_STATE) { printf("damaged flash: UNEXPECTED\n"); failures++; }
    else printf("(restart on a damaged table) the pump refuses to start\n");

    printf("\ndevice RAM for the tables: %u bytes (%u budgets of %u bytes, %u withdrawals of %u bytes)\n",
           (unsigned)(sizeof dev.budgets + sizeof dev.revoked), PUMP_BUDGETS, (unsigned)sizeof(axl_budget_row),
           PUMP_REVOKED, (unsigned)sizeof(axl_row));
    return failures ? 1 : 0;
}
#endif
