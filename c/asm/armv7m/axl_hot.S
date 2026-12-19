/* AXL hot paths for ARMv7-M / ARMv7E-M / ARMv8-M Mainline (Cortex-M3, M4, M7,
 * M33, M55: Thumb-2). Cortex-M0/M0+/M23 (ARMv6-M/ARMv8-M Baseline) use the C
 * fallback. Word loads are used only on 4-byte aligned pointers.
 * Originated by Stijn Mollemans. Apache-2.0. */
#if !(defined(__ARM_ARCH_7M__) || defined(__ARM_ARCH_7EM__) || defined(__ARM_ARCH_8M_MAIN__) || defined(__ARM_ARCH_8_1M_MAIN__))
#  error "armv7m hot paths need Thumb-2 (Cortex-M3 or newer); build without ASM=1"
#endif
        .syntax unified
        .thumb
        .text

/* int axl_ct_equal_asm(const uint8_t *a, const uint8_t *b, size_t n) */
        .globl axl_ct_equal_asm
        .type axl_ct_equal_asm, %function
        .p2align 2
        .thumb_func
axl_ct_equal_asm:
        push    {r4, r5, lr}
        movs    r3, #0                  @ difference accumulator
        orr     r4, r0, r1
        tst     r4, #3
        bne     2f                      @ alignment is public, not secret
1:      cmp     r2, #4
        blo     2f
        ldr     r4, [r0], #4
        ldr     r5, [r1], #4
        eors    r4, r4, r5
        orrs    r3, r3, r4
        subs    r2, r2, #4
        b       1b
2:      cbz     r2, 3f
        ldrb    r4, [r0], #1
        ldrb    r5, [r1], #1
        eors    r4, r4, r5
        orrs    r3, r3, r4
        subs    r2, r2, #1
        b       2b
3:      clz     r3, r3                  @ 32 iff r3 == 0 (branch-free)
        lsrs    r0, r3, #5
        pop     {r4, r5, pc}
        .size axl_ct_equal_asm, . - axl_ct_equal_asm

/* size_t axl_ascii_prefix_asm(const uint8_t *s, size_t n) */
        .globl axl_ascii_prefix_asm
        .type axl_ascii_prefix_asm, %function
        .p2align 2
        .thumb_func
axl_ascii_prefix_asm:
        push    {r4, lr}
        movs    r2, #0                  @ index
        tst     r0, #3
        bne     3f
1:      subs    r3, r1, r2
        cmp     r3, #4
        blo     3f
        ldr     r4, [r0, r2]
        tst     r4, #0x80808080
        bne     3f
        adds    r2, r2, #4
        b       1b
3:      cmp     r2, r1
        bhs     4f
        ldrb    r4, [r0, r2]
        tst     r4, #0x80
        bne     4f
        adds    r2, r2, #1
        b       3b
4:      mov     r0, r2
        pop     {r4, pc}
        .size axl_ascii_prefix_asm, . - axl_ascii_prefix_asm
