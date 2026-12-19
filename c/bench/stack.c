/* How much stack and state the handshakes need, measured by painting the stack.
 * Build for the target you care about, for example:
 *   arm-none-eabi-gcc -Os -mcpu=cortex-m4 -mthumb -DAXL_NO_OS_RNG -DAXL_HYBRID -Iinclude -Isrc \
 *     -Ithird_party/monocypher -Ithird_party/blake2 -Ithird_party/mlkem-native bench/stack.c src/*.c \
 *     third_party/monocypher/monocypher*.c third_party/blake2/axl_blake2s.c \
 *     third_party/mlkem-native/axl_mlkem.c --specs=rdimon.specs -o stack.elf && qemu-arm -cpu cortex-m4 stack.elf
 * or on the host: make stack. Originated by Stijn Mollemans. Apache-2.0. */
#include "axl.h"
#include <stdio.h>
#include <string.h>

#define AREA 48000
#if defined(__GNUC__) || defined(__clang__)
#  define NOINLINE __attribute__((noinline))
#else
#  define NOINLINE
#endif

static NOINLINE void paint(void)
{
    volatile uint8_t a[AREA];
    for (size_t i = 0; i < AREA; i++) a[i] = 0xA5;
}

static NOINLINE size_t used(void)
{
    volatile uint8_t a[AREA]; /* same place as in paint(); deliberately read without writing */
    size_t i = 0;
    while (i < AREA && a[i] == 0xA5) i++;
    return AREA - i;
}

/* not a secure source: this program only measures */
static int test_rng(void *ctx, uint8_t *out, size_t n)
{
    static uint32_t x = 2463534242u;
    (void)ctx;
    for (size_t i = 0; i < n; i++) { x ^= x << 13; x ^= x >> 17; x ^= x << 5; out[i] = (uint8_t)x; }
    return 0;
}

static axl_handshake hi, hr;
static uint8_t msg[1400], pl[16];

static void measure(const char *name, int pattern)
{
    axl_keypair si, sr;
    size_t n, pn, worst = 0, total = 0, u;
    uint8_t sk[32];
    memset(sk, 3, 32); axl_keypair_from_private(&si, sk);
    memset(sk, 5, 32); axl_keypair_from_private(&sr, sk);
    if (axl_hs_init(&hi, pattern, 1, &si, NULL) || axl_hs_init(&hr, pattern, 0, &sr, NULL)) {
        printf("%-6s not in this build\n", name);
        return;
    }
    printf("%-6s", name);
    for (int s = 0; !axl_hs_done(&hi) || !axl_hs_done(&hr); s++) {
        axl_handshake *a = (s % 2 == 0) ? &hi : &hr, *b = (s % 2 == 0) ? &hr : &hi;
        int rc;
        paint();
        rc = axl_hs_write(a, 0, 0, msg, sizeof msg, &n);
        u = used(); if (u > worst) worst = u;
        printf("  write %u: %5u B stack, %4u B message;", s + 1, (unsigned)u, (unsigned)n);
        total += n;
        paint();
        rc |= axl_hs_read(b, msg, n, pl, sizeof pl, &pn);
        u = used(); if (u > worst) worst = u;
        printf(" read: %5u B stack", (unsigned)u);
        if (rc) { printf("  FAILED\n"); return; }
    }
    printf("\n       worst stack %u B, handshake %u B on the wire\n", (unsigned)worst, (unsigned)total);
}

int main(void)
{
    uint8_t probe[1];
    if (axl_random(probe, 1) != AXL_OK) axl_set_random(test_rng, NULL);
    printf("handshake state (axl_handshake): %u B, hybrid patterns: %s\n",
           (unsigned)sizeof(axl_handshake), axl_hybrid_available() ? "yes" : "no");
    measure("XX", AXL_NOISE_XX);
    {
        uint8_t k[32];
        memset(k, 9, 32);
        if (axl_hs_init(&hi, AXL_NOISE_XXPSK3, 1, NULL, NULL) == AXL_E_ARG) { /* needs a static key: expected */ }
        (void)k;
    }
    measure("XXhfs", AXL_NOISE_XXHFS);
    return 0;
}
