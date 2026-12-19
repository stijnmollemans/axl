/* AXL hot paths for AArch64 (NEON/ASIMD, baseline on every ARMv8-A CPU).
 * AAPCS64 (Linux, macOS, Windows on Arm with a GNU-syntax assembler).
 * Originated by Stijn Mollemans. Apache-2.0. */
#if defined(__APPLE__)
#  define SYM(x) _##x
#else
#  define SYM(x) x
#endif
        .text

/* int axl_ct_equal_asm(const uint8_t *a, const uint8_t *b, size_t n) */
        .globl SYM(axl_ct_equal_asm)
        .p2align 4
SYM(axl_ct_equal_asm):
        movi    v0.16b, #0
        mov     w9, #0
        lsr     x10, x2, #4
        cbz     x10, 2f
1:      ld1     {v1.16b}, [x0], #16
        ld1     {v2.16b}, [x1], #16
        eor     v1.16b, v1.16b, v2.16b
        orr     v0.16b, v0.16b, v1.16b
        subs    x10, x10, #1
        b.ne    1b
2:      ands    x2, x2, #15
        b.eq    4f
3:      ldrb    w11, [x0], #1
        ldrb    w12, [x1], #1
        eor     w11, w11, w12
        orr     w9, w9, w11
        subs    x2, x2, #1
        b.ne    3b
4:      umaxv   b0, v0.16b
        fmov    w10, s0
        orr     w9, w9, w10
        cmp     w9, #0
        cset    w0, eq                  /* branch-free result */
        ret

/* size_t axl_ascii_prefix_asm(const uint8_t *s, size_t n) */
        .globl SYM(axl_ascii_prefix_asm)
        .p2align 4
SYM(axl_ascii_prefix_asm):
        mov     x9, #0
1:      sub     x10, x1, x9
        cmp     x10, #16
        b.lo    3f
        add     x11, x0, x9
        ld1     {v0.16b}, [x11]
        umaxv   b1, v0.16b
        fmov    w12, s1
        cmp     w12, #0x80
        b.hs    3f                      /* a high byte in this block: finish bytewise */
        add     x9, x9, #16
        b       1b
3:      cmp     x9, x1
        b.hs    4f
        ldrb    w12, [x0, x9]
        tbnz    w12, #7, 4f
        add     x9, x9, #1
        b       3b
4:      mov     x0, x9
        ret

#if defined(__linux__) && defined(__ELF__)
        .section .note.GNU-stack,"",%progbits
#endif
