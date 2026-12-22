/* How much stack and state the handshakes and the guard (SPEC 5.9 to 5.12) need, measured by
 * painting the stack.
 * Build for the target you care about, for example:
 *   arm-none-eabi-gcc -Os -mcpu=cortex-m4 -mthumb -DAXL_NO_OS_RNG -DAXL_HYBRID -Iinclude -Isrc \
 *     -Ithird_party/monocypher -Ithird_party/blake2 -Ithird_party/mlkem-native bench/stack.c src/*.c \
 *     vendor/axl_monocypher.c third_party/monocypher/monocypher-ed25519.c third_party/blake2/axl_blake2s.c \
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
    (void)axl_hs_set_psk(&hi, sk); /* only the psk patterns take it */
    (void)axl_hs_set_psk(&hr, sk);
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

/* The guard: a right passed on once, with a budget and an approval rule, checked and counted;
 * a withdrawal taken in; a receipt signed. */
static void measure_guard(void)
{
    static axl_row rev_rows[8], apr_rows[4];
    static axl_budget_row bud_rows[8];
    static axl_table rev, bud, apr;
    static uint8_t tok[2][440], one[AXL_RECORD_MAX], ext[AXL_RECORD_MAX + 16], args[16], b[40], a[48];
    static const uint8_t RES[1] = {0xf5};
    uint8_t sk[4][64], pk[4][32], seed[32];
    axl_slice chain[2], sargs, sext, sb, sa, rec, res = {RES, 1}, none = {0, 0};
    axl_guard g;
    axl_revoke_result out;
    axl_writer w;
    size_t n, u;
    const int64_t now = 1800000000;
    int rc;
    for (int i = 0; i < 4; i++) { memset(seed, 0x60 + i, 32); axl_ed25519_keypair(sk[i], pk[i], seed); }
    rc = axl_table_init(&rev, AXL_TABLE_REVOKED, rev_rows, 8, NULL, 0);
    rc |= axl_table_init(&bud, AXL_TABLE_BUDGETS, bud_rows, 8, NULL, 0);
    rc |= axl_table_init(&apr, AXL_TABLE_APPROVALS, apr_rows, 4, NULL, 0);
    g.revoked = &rev; g.budgets = &bud; g.approvals = &apr; g.root = pk[0]; g.device = pk[3];
    axl_w_init(&w, b, sizeof b);
    axl_w_map(&w, 2); axl_w_str(&w, "n"); axl_w_uint(&w, 9);
    axl_w_str(&w, "sum"); axl_w_map(&w, 1); axl_w_str(&w, "ml"); axl_w_uint(&w, 500);
    sb.p = b; sb.n = w.len;
    axl_w_init(&w, a, sizeof a);
    axl_w_map(&w, 1); axl_w_str(&w, "k"); axl_w_bytes(&w, pk[2], 32);
    sa.p = a; sa.n = w.len;
    rc |= axl_token_issue_terms(sk[0], pk[1], "pump.*", 1u << AXL_OP_CALL, now + 600, AXL_NO_NBF, pk[3], NULL,
                                none, sb, sa, NULL, tok[0], sizeof tok[0], &n);
    chain[0].p = tok[0]; chain[0].n = n;
    rc |= axl_token_issue_terms(sk[1], pk[2], "pump.dose", 1u << AXL_OP_CALL, now + 600, AXL_NO_NBF, pk[3], NULL,
                                none, sb, none, &chain[0], tok[1], sizeof tok[1], &n);
    chain[1].p = tok[1]; chain[1].n = n;
    axl_w_init(&w, args, sizeof args);
    axl_w_map(&w, 1); axl_w_str(&w, "ml"); axl_w_uint(&w, 40);
    sargs.p = args; sargs.n = w.len;
    rc |= axl_approval_make(sk[2], "pump.dose", 9, sargs, pk[2], pk[3], now + 300, NULL, one, sizeof one, &n);
    axl_w_init(&w, ext, sizeof ext);
    axl_w_map(&w, 1); axl_w_str(&w, "apr"); axl_w_array(&w, 1); axl_w_bytes(&w, one, n);
    sext.p = ext; sext.n = w.len;
    printf("guard  row of a withdrawal or a used approval: %u B, row of a budget: %u B (chains of %u, %u sums)\n",
           (unsigned)sizeof(axl_row), (unsigned)sizeof(axl_budget_row), (unsigned)AXL_GUARD_CHAIN, (unsigned)AXL_GUARD_SUMS);
    paint();
    rc |= axl_guard_check(&g, chain, 2, pk[2], AXL_OP_CALL, "pump.dose", 9, sargs, sext, now, AXL_GUARD_RUN, NULL);
    u = used();
    printf("       call with two rights, two budgets and one approval: %5u B stack\n", (unsigned)u);
    paint();
    rc |= axl_receipt_make(sk[3], pk[2], "pump.dose", 9, sargs, res, now, NULL, NULL, one, sizeof one, &n);
    u = used();
    printf("       receipt signed (%u B): %5u B stack\n", (unsigned)n, (unsigned)u);
    rc |= axl_revoke_make(sk[0], chain[1], one, sizeof one, &n);
    rec.p = one; rec.n = n;
    paint();
    rc |= axl_revoke_add(&rev, rec, chain, 2, pk[0], pk[3], 1, now, 0, &out);
    u = used();
    printf("       withdrawal taken in (%u B): %5u B stack\n", (unsigned)n, (unsigned)u);
    if (rc || !out.stored) printf("       FAILED\n");
}

int main(void)
{
    uint8_t probe[1];
    if (axl_random(probe, 1) != AXL_OK) axl_set_random(test_rng, NULL);
    printf("handshake state (axl_handshake): %u B, hybrid patterns: %s\n",
           (unsigned)sizeof(axl_handshake), axl_hybrid_available() ? "yes" : "no");
    measure("XX", AXL_NOISE_XX);
    measure("XXpsk3", AXL_NOISE_XXPSK3);
    measure("XXhfs", AXL_NOISE_XXHFS);
    measure_guard();
    return 0;
}
