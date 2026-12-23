/* Pico profile example: a freezer thermometer on an 8-bit chip (ATmega328P class: 32 kB of
 * program memory, 2 kB of RAM) that speaks AXL itself.
 *
 * The chip is too small for a handshake with public keys. A 32-byte key was written into it
 * once, over a cable, when it was paired with its gateway (SPEC 5.7). It obeys whoever holds
 * that key, inside limits that are fixed in this program: the alarm limit can never be set
 * warmer than -12.0 degrees, whatever the gateway asks. Rights, signed limits and the log are
 * the gateway's work (python/volmandaat/pico.py, add_pico_tools).
 *
 * The device knows two things, with short names to keep the packets small:
 *     "t"            -> {"c": temperature in tenths of a degree, "door": 0 or 1}
 *     "a" {"c": n}   -> set the alarm limit, n in tenths of a degree, -300..-120
 *
 * The device part (freezer_*) is the firmware. On a PC, main() plays the gateway too:
 *     make -C c example
 * The same code, built for an ATmega328P and run in a simulator against packets from the
 * Python reference: make -C c avr-pico (tools/avr_pico.c).
 * Originated by Stijn Mollemans. Apache-2.0. */
#include <string.h>
#include "axl.h"

/* ------------------------------------------------------------------ device */

#define FREEZER_ALARM_MIN (-300) /* tenths of a degree: -30.0 */
#define FREEZER_ALARM_MAX (-120) /*                     -12.0 */

typedef struct {
    axl_pico pico;
    int16_t alarm_c;
} freezer;

/* Before this: read the boot counter from permanent memory, add one, store it, read it back.
 * The counter must never be used twice with the same key (see axl.h). */
static int freezer_start(freezer *f, const uint8_t kid[AXL_PICO_KID], const uint8_t key[AXL_PICO_KEY],
                         uint32_t boot)
{
    f->alarm_c = -150;
    return axl_pico_device(&f->pico, kid, key, boot);
}

static int16_t freezer_probe(void) { return -187; } /* the real one reads the sensor */
static uint8_t freezer_door(void) { return 0; }

static int is_name(const axl_msg *m, const char *name)
{
    size_t n = strlen(name);
    return !m->to_is_index && m->to_text.n == n && memcmp(m->to_text.p, name, n) == 0;
}

/* args must be exactly {"c": whole number}; returns 0 and the number, or -1 */
static int one_number(const axl_msg *m, int32_t *value)
{
    axl_reader r;
    axl_item it;
    if (!(m->fields & AXL_F_ARGS)) return -1;
    axl_r_init(&r, m->args.p, m->args.n);
    if (axl_r_next(&r, &it) || it.type != AXL_T_MAP || it.u != 1) return -1;
    if (axl_r_next(&r, &it) || it.type != AXL_T_TEXT || it.len != 1 || it.s[0] != 'c') return -1;
    if (axl_r_next(&r, &it) || it.u > 100000) return -1;
    if (it.type == AXL_T_UINT) *value = (int32_t)it.u;
    else if (it.type == AXL_T_NEGINT) *value = -1 - (int32_t)it.u;
    else return -1;
    return 0;
}

/* One packet in, at most one packet out (*out_len == 0: nothing to say). pkt is overwritten.
 * A packet that is not genuine gets no answer at all. */
static void freezer_handle(freezer *f, uint8_t *pkt, size_t n, uint8_t *out, size_t cap, size_t *out_len)
{
    uint8_t body[24];
    axl_writer w;
    axl_msg m;
    size_t mn, rn;
    int32_t v;
    int op = AXL_OP_RESULT;

    *out_len = 0;
    if (cap < AXL_PICO_MAX + AXL_PICO_OVERHEAD) return;
    if (n == AXL_PICO_OPEN && pkt[0] == 0x50) {
        if (axl_pico_accept(&f->pico, pkt, n, out) == AXL_OK) *out_len = AXL_PICO_ACCEPT;
        return;
    }
    if (axl_pico_unseal(&f->pico, pkt, n, pkt + 5, n, &mn) != AXL_OK) return; /* in place */
    if (axl_msg_decode(&m, pkt + 5, mn, AXL_PICO_MAX) != AXL_OK) return;

    axl_w_init(&w, body, sizeof body);
    if (m.op == AXL_OP_CALL && is_name(&m, "t")) {
        axl_w_map(&w, 2);
        axl_w_str(&w, "c"); axl_w_int(&w, freezer_probe());
        axl_w_str(&w, "door"); axl_w_uint(&w, freezer_door());
    } else if (m.op == AXL_OP_CALL && is_name(&m, "a")) {
        if (one_number(&m, &v) == 0 && v >= FREEZER_ALARM_MIN && v <= FREEZER_ALARM_MAX) {
            f->alarm_c = (int16_t)v; /* the limit is this program's, not the caller's */
            axl_w_map(&w, 1);
            axl_w_str(&w, "c"); axl_w_int(&w, v);
        } else {
            op = AXL_OP_ERROR;
            axl_w_map(&w, 2);
            axl_w_str(&w, "msg"); axl_w_str(&w, "");
            axl_w_str(&w, "code"); axl_w_str(&w, "invalid");
        }
    } else {
        op = AXL_OP_ERROR;
        axl_w_map(&w, 2);
        axl_w_str(&w, "msg"); axl_w_str(&w, "");
        axl_w_str(&w, "code"); axl_w_str(&w, "not_found");
    }
    if (w.err) return;
    if (axl_msg_simple(op, m.id, NULL, 0, body, w.len, out + 5, cap - 5, &rn, AXL_PICO_MAX) != AXL_OK) return;
    if (axl_pico_seal(&f->pico, out + 5, rn, out, cap, out_len) != AXL_OK) *out_len = 0; /* in place */
}

/* --------------------------------------------------- the gateway, on a PC */
#ifndef PICO_FREEZER_FIRMWARE
#include <stdio.h>

static freezer dev;
static axl_pico gw;
static uint8_t wire[AXL_PICO_MAX + AXL_PICO_OVERHEAD], back[AXL_PICO_MAX + AXL_PICO_OVERHEAD];
static uint8_t text[AXL_PICO_MAX];

/* send one call, print what comes back; returns the op of the reply or -1 */
static int ask(uint64_t id, const char *to, int with_c, int c)
{
    uint8_t args[16], copy[sizeof wire];
    axl_writer w;
    axl_msg m;
    size_t n, bn, tn;
    axl_w_init(&w, args, sizeof args);
    if (with_c) { axl_w_map(&w, 1); axl_w_str(&w, "c"); axl_w_int(&w, c); }
    if (axl_msg_simple(AXL_OP_CALL, id, to, strlen(to), with_c ? args : NULL, w.len, text, sizeof text, &n, AXL_PICO_MAX)) return -1;
    if (axl_pico_seal(&gw, text, n, wire, sizeof wire, &n)) return -1;
    memcpy(copy, wire, n);
    freezer_handle(&dev, copy, n, back, sizeof back, &bn);
    printf("  call %-2s%s -> %3u bytes out, %3u back: ", to, with_c ? " {c}" : "    ", (unsigned)n, (unsigned)bn);
    if (!bn) { printf("no answer\n"); return -1; }
    if (axl_pico_unseal(&gw, back, bn, text, sizeof text, &tn) || axl_msg_decode(&m, text, tn, AXL_PICO_MAX)) {
        printf("answer refused\n");
        return -1;
    }
    printf("%s\n", axl_op_name(m.op));
    return m.op;
}

int main(void)
{
    uint8_t kid[AXL_PICO_KID], key[AXL_PICO_KEY], open[AXL_PICO_OPEN], accept[sizeof wire], copy[sizeof wire];
    size_t n, bn;
    int ok = 1;

    /* pairing: the gateway makes the key and writes it into the device over a cable */
    if (axl_random(kid, sizeof kid) || axl_random(key, sizeof key)) { printf("no random source\n"); return 1; }
    ok &= freezer_start(&dev, kid, key, 1 /* boot counter, from permanent memory */) == AXL_OK;
    ok &= axl_pico_gateway(&gw, kid, key) == AXL_OK;

    ok &= axl_pico_open(&gw, NULL, open) == AXL_OK;
    memcpy(copy, open, sizeof open);
    freezer_handle(&dev, copy, sizeof open, accept, sizeof accept, &n);
    ok &= n == AXL_PICO_ACCEPT && axl_pico_finish(&gw, accept, n) == AXL_OK;
    printf("session open: %u + %u bytes, no public-key arithmetic\n", (unsigned)sizeof open, (unsigned)n);

    ok &= ask(1, "t", 0, 0) == AXL_OP_RESULT;
    ok &= ask(2, "a", 1, -160) == AXL_OP_RESULT && dev.alarm_c == -160;
    ok &= ask(3, "a", 1, -50) == AXL_OP_ERROR && dev.alarm_c == -160;  /* warmer than the program allows */
    ok &= ask(4, "x", 0, 0) == AXL_OP_ERROR;

    {   /* a recorded packet played again: no answer, nothing happens */
        uint8_t again[sizeof wire];
        size_t an;
        ok &= axl_msg_simple(AXL_OP_CALL, 5, "t", 1, NULL, 0, text, sizeof text, &an, AXL_PICO_MAX) == AXL_OK;
        ok &= axl_pico_seal(&gw, text, an, again, sizeof again, &an) == AXL_OK;
        memcpy(copy, again, an);
        freezer_handle(&dev, copy, an, back, sizeof back, &bn);
        ok &= bn > 0;
        memcpy(copy, again, an);
        freezer_handle(&dev, copy, an, back, sizeof back, &bn);
        printf("  the same packet a second time: %s\n", bn ? "ANSWERED" : "no answer");
        ok &= bn == 0;
    }
    printf("%s\n", ok ? "ok" : "FAILED");
    return ok ? 0 : 1;
}
#endif
