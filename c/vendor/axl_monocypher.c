/* Monocypher as one translation unit, with one function added: the check of an Ed25519 signature
 * that gives the same answer as the Python reference (OpenSSL). Build this file in place of
 * third_party/monocypher/monocypher.c, which stays as it was published.
 *
 * Both forms are allowed by RFC 8032. Monocypher tests [8](sB - hA - R) = 0, so it also accepts a
 * signature whose R was moved by a point of small order. OpenSSL tests sB - hA = R on the bytes of
 * R and refuses that signature. AXL needs one answer: a receipt, a token, an approval or a
 * withdrawal that a chip accepts must not be refused by the host that reads it afterwards.
 *
 * The steps below are those of crypto_eddsa_check_equation (Monocypher 4, Loup Vaillant,
 * BSD-2-Clause or CC0-1.0, see third_party/monocypher/LICENCE.md) without its last part. With
 * -ffunction-sections and --gc-sections the original drops out, so firmware does not grow. */
#include "monocypher.c"

int axl_eddsa_check_equation(const uint8_t sig[64], const uint8_t pk[32], const uint8_t h[32]);

/* 0 when sB - hA is the point whose encoding is the first half of sig, and 0 <= s < L. */
int axl_eddsa_check_equation(const uint8_t sig[64], const uint8_t pk[32], const uint8_t h[32])
{
    ge sum; /* first -A, then the sum */
    ge_cached a_table[P_W_SIZE];
    slide_ctx h_slide, s_slide;
    const u8 *s = sig + 32;
    u32 s32[8];
    u8 check[32];
    int i;

    load32_le_buf(s32, s, 8);
    if (is_above_l(s32) || ge_frombytes_neg_vartime(&sum, pk)) return -1;
    {
        ge twice, tmp;
        ge_double(&twice, &sum, &tmp);
        ge_cache(&a_table[0], &sum);
        for (i = 1; i < P_W_SIZE; i++) {
            ge_add(&tmp, &twice, &a_table[i - 1]);
            ge_cache(&a_table[i], &tmp);
        }
    }
    slide_init(&h_slide, h);
    slide_init(&s_slide, s);
    ge_zero(&sum);
    for (i = MAX(h_slide.next_check, s_slide.next_check); i >= 0; i--) {
        ge tmp;
        fe t1, t2;
        int hd, sd;
        ge_double(&sum, &sum, &tmp);
        hd = slide_step(&h_slide, P_W_WIDTH, i, h);
        sd = slide_step(&s_slide, B_W_WIDTH, i, s);
        if (hd > 0) ge_add(&sum, &sum, &a_table[hd / 2]);
        if (hd < 0) ge_sub(&sum, &sum, &a_table[-hd / 2]);
        if (sd > 0) ge_madd(&sum, &sum, b_window + sd / 2, t1, t2);
        if (sd < 0) ge_msub(&sum, &sum, b_window + -sd / 2, t1, t2);
    }
    ge_tobytes(check, &sum);
    return crypto_verify32(check, sig);
}
