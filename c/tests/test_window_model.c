/* Brute-force model check of the datagram replay window for the configured
 * AXL_REPLAY_WINDOW (audit round 2). Build with -DAXL_REPLAY_WINDOW=<n> for other sizes:
 * make -C c window-model */
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "axl.h"
#define NSEEN 200000
static uint64_t seen[NSEEN]; static size_t nseen; static int has_max; static uint64_t mx;
static int was_seen(uint64_t c) { for (size_t i = 0; i < nseen; i++) if (seen[i] == c) return 1; return 0; }
static uint64_t rnd(void) { uint64_t x = 0; for (int i = 0; i < 5; i++) x = x << 15 ^ (uint64_t)rand(); return x; }
int main(void)
{
    uint64_t starts[] = {0, 1, AXL_REPLAY_WINDOW - 1, AXL_REPLAY_WINDOW, 3 * AXL_REPLAY_WINDOW + 5, 1ull << 32, (1ull << 63) - 3,
                         0xFFFFFFFFFFFFFFFEull - 3 * AXL_REPLAY_WINDOW, 0xFFFFFFFFFFFFFFFEull};
    long total = 0, acc = 0;
    for (size_t si = 0; si < sizeof starts / sizeof *starts; si++)
    for (int seed = 0; seed < 6; seed++) {
        axl_transport ts, tr; axl_datagram ds, dr; uint8_t pkt[64], out[32]; size_t n, on;
        memset(&ts, 0, sizeof ts); memset(&tr, 0, sizeof tr);
        memset(ts.send.k, 5, 32); ts.send.has_k = ts.recv.has_k = 1; ts.initiator = 1;
        memset(tr.recv.k, 5, 32); tr.recv.has_k = tr.send.has_k = 1;
        axl_dg_init(&ds, &ts); axl_dg_init(&dr, &tr);
        nseen = 0; has_max = 0; mx = 0; srand((unsigned)(seed * 977 + si));
        uint64_t base = starts[si];
        for (int it = 0; it < 6000; it++) {
            uint64_t c; int k = rand() % 100; int64_t span = 3 * (int64_t)AXL_REPLAY_WINDOW;
            if (!has_max) c = base;
            else if (k < 70) c = mx + (uint64_t)(rand() % (2 * span) - span) ;   /* around max, both directions */
            else if (k < 80) c = mx + 1;
            else if (k < 85) c = mx - (uint64_t)AXL_REPLAY_WINDOW + (uint64_t)(rand() % 3) - 1; /* window edge */
            else if (k < 90) c = mx + (uint64_t)AXL_REPLAY_WINDOW + (uint64_t)(rand() % 3) - 1;
            else if (k < 95) c = rnd();
            else c = seen[rand() % (nseen ? nseen : 1)];
            /* model */
            int expect;
            if (c == 0xFFFFFFFFFFFFFFFFull) expect = AXL_E_REPLAY;
            else if (has_max && c <= mx && (mx - c >= AXL_REPLAY_WINDOW || was_seen(c))) expect = AXL_E_REPLAY;
            else expect = AXL_OK;
            ds.send_n = c;
            if (c == 0xFFFFFFFFFFFFFFFFull) { ds.send_n = 0; axl_dg_encrypt(&ds, (const uint8_t *)"hi", 2, pkt, sizeof pkt, &n); memset(pkt, 0xFF, 8); }
            else if (axl_dg_encrypt(&ds, (const uint8_t *)"hi", 2, pkt, sizeof pkt, &n)) { printf("encrypt failed\n"); return 1; }
            int rc = axl_dg_decrypt(&dr, pkt, n, out, sizeof out, &on);
            total++;
            if (rc != expect) { printf("W=%d MISMATCH c=%llu max=%llu rc=%d expect=%d\n", AXL_REPLAY_WINDOW, (unsigned long long)c, (unsigned long long)mx, rc, expect); return 1; }
            if (rc == AXL_OK) { acc++; if (nseen < NSEEN) seen[nseen++] = c; if (!has_max || c > mx) { mx = c; has_max = 1; } }
        }
    }
    printf("W=%d: %ld packets, %ld accepted, model and implementation agree\n", AXL_REPLAY_WINDOW, total, acc);
    return 0;
}
