/* AXL hot paths for RISC-V RV64 (base integer ISA, no vector extension needed).
 * Word-at-a-time when both pointers are 8-byte aligned, bytewise otherwise
 * (misaligned loads may trap or be emulated on RISC-V).
 * Originated by Stijn Mollemans. Apache-2.0. */
        .text

/* int axl_ct_equal_asm(const uint8_t *a, const uint8_t *b, size_t n) */
        .globl axl_ct_equal_asm
        .p2align 2
axl_ct_equal_asm:
        li      t0, 0                   /* difference accumulator */
        or      t1, a0, a1
        andi    t1, t1, 7
        bnez    t1, 2f                  /* alignment is public, not secret */
1:      li      t2, 8
        bltu    a2, t2, 2f
        ld      t3, 0(a0)
        ld      t4, 0(a1)
        xor     t3, t3, t4
        or      t0, t0, t3
        addi    a0, a0, 8
        addi    a1, a1, 8
        addi    a2, a2, -8
        j       1b
2:      beqz    a2, 3f
        lbu     t3, 0(a0)
        lbu     t4, 0(a1)
        xor     t3, t3, t4
        or      t0, t0, t3
        addi    a0, a0, 1
        addi    a1, a1, 1
        addi    a2, a2, -1
        j       2b
3:      seqz    a0, t0                  /* branch-free result */
        ret

/* size_t axl_ascii_prefix_asm(const uint8_t *s, size_t n) */
        .globl axl_ascii_prefix_asm
        .p2align 2
axl_ascii_prefix_asm:
        li      t0, 0                   /* index */
        andi    t1, a0, 7
        bnez    t1, 3f
        li      t5, 0x80808080
        slli    t6, t5, 32
        or      t5, t5, t6              /* 0x8080808080808080 */
1:      sub     t2, a1, t0
        li      t3, 8
        bltu    t2, t3, 3f
        add     t4, a0, t0
        ld      t4, 0(t4)
        and     t4, t4, t5
        bnez    t4, 3f
        addi    t0, t0, 8
        j       1b
3:      bgeu    t0, a1, 4f
        add     t4, a0, t0
        lbu     t4, 0(t4)
        andi    t4, t4, 0x80
        bnez    t4, 4f
        addi    t0, t0, 1
        j       3b
4:      mv      a0, t0
        ret

#if defined(__linux__) && defined(__ELF__)
        .section .note.GNU-stack,"",%progbits
#endif
