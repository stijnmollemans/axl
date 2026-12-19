/* AXL C core micro-benchmarks. Compares the assembly hot paths with their C
 * fallbacks (when built with ASM=1) and times the main operations.
 * Originated by Stijn Mollemans. Apache-2.0. */
#include <stdio.h>
#include <string.h>
#include "axl.h"
#include "../tests/vectors.h"

#if defined(_WIN32)
#  include <windows.h>
static double now_ns(void)
{
    LARGE_INTEGER f, c;
    QueryPerformanceFrequency(&f);
    QueryPerformanceCounter(&c);
    return (double)c.QuadPart * 1e9 / (double)f.QuadPart;
}
#else
#  include <time.h>
static double now_ns(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec * 1e9 + (double)ts.tv_nsec;
}
#endif

int axl_ct_equal_c(const uint8_t *a, const uint8_t *b, size_t n);
size_t axl_ascii_prefix_c(const uint8_t *s, size_t n);
#ifdef AXL_ASM
int axl_ct_equal_asm(const uint8_t *a, const uint8_t *b, size_t n);
size_t axl_ascii_prefix_asm(const uint8_t *s, size_t n);
#endif

static volatile size_t sink;
static uint8_t A[4096], B[4096], buf[70000], buf2[70000];

#define BENCH(label, iters, stmt) do {                                   \
        double t0 = now_ns();                                            \
        for (long it_ = 0; it_ < (iters); it_++) { stmt; }               \
        double t1 = now_ns();                                            \
        printf("  %-38s %10.1f ns/op\n", label, (t1 - t0) / (double)(iters)); \
    } while (0)

int main(void)
{
    size_t n, pn;
    memset(A, 'a', sizeof A);
    memcpy(B, A, sizeof B);
    printf("AXL %s benchmarks, hot paths: %s\n", AXL_LIB_VERSION, axl_asm_backend());

    printf("hot paths (C fallback vs assembly):\n");
    BENCH("ct_equal 32 B, C", 2000000, sink += (size_t)axl_ct_equal_c(A, B, 32));
    BENCH("ct_equal 4 KiB, C", 50000, sink += (size_t)axl_ct_equal_c(A, B, 4096));
    BENCH("ascii_prefix 4 KiB, C", 50000, sink += axl_ascii_prefix_c(A, 4096));
#ifdef AXL_ASM
    BENCH("ct_equal 32 B, asm", 2000000, sink += (size_t)axl_ct_equal_asm(A, B, 32));
    BENCH("ct_equal 4 KiB, asm", 50000, sink += (size_t)axl_ct_equal_asm(A, B, 4096));
    BENCH("ascii_prefix 4 KiB, asm", 50000, sink += axl_ascii_prefix_asm(A, 4096));
#else
    printf("  (built without ASM=1: no assembly numbers)\n");
#endif

    printf("protocol operations:\n");
    {
        axl_msg m;
        BENCH("decode+validate 29 B call", 1000000,
              sink += (size_t)axl_msg_decode(&m, ENC[2].p, ENC[2].n, AXL_NANO_MAX));
        axl_msg_decode(&m, ENC[2].p, ENC[2].n, AXL_NANO_MAX);
        BENCH("encode+self-check 29 B call", 1000000,
              sink += (size_t)axl_msg_encode(&m, buf, sizeof buf, &n, AXL_NANO_MAX));
    }
    {
        axl_handshake hi, hr;
        axl_transport ti, tr;
        BENCH("NN handshake (both sides)", 2000, {
            axl_hs_init(&hi, AXL_NOISE_NN, 1, NULL, NULL);
            axl_hs_init(&hr, AXL_NOISE_NN, 0, NULL, NULL);
            axl_hs_write(&hi, NULL, 0, buf, sizeof buf, &n);
            axl_hs_read(&hr, buf, n, NULL, 0, &pn);
            axl_hs_write(&hr, NULL, 0, buf, sizeof buf, &n);
            axl_hs_read(&hi, buf, n, NULL, 0, &pn);
            axl_hs_split(&hi, &ti);
            axl_hs_split(&hr, &tr);
        });
        BENCH("encrypt 64 B (stream)", 200000, axl_tr_encrypt(&ti, A, 64, buf, sizeof buf, &n));
        BENCH("encrypt 1 KiB (stream)", 50000, axl_tr_encrypt(&ti, A, 1024, buf, sizeof buf, &n));
        axl_tr_encrypt(&ti, A, 64, buf, sizeof buf, &n);
        BENCH("decrypt 64 B (auth fail path)", 200000, axl_tr_decrypt(&tr, buf, n, buf2, sizeof buf2, &pn));
    }
    for (size_t i = 0; i < sizeof TOKENS / sizeof TOKENS[0]; i++) {
        const vec_token *t = &TOKENS[i];
        if (t->n != 2 || !t->ok) continue;
        BENCH("verify 2-token capability chain", 1000,
              sink += (size_t)axl_token_verify(t->chain, 2, t->root.p, t->holder.p, t->op, t->target,
                                               strlen(t->target), t->args, t->now, t->verifier.p, NULL));
        break;
    }
    printf("struct sizes (RAM): handshake %u B, transport %u B, datagram %u B, message %u B\n",
           (unsigned)sizeof(axl_handshake), (unsigned)sizeof(axl_transport),
           (unsigned)sizeof(axl_datagram), (unsigned)sizeof(axl_msg));
    return sink == 0xFFFFFFFF;
}
