/* AXL hot paths for x86-64 (SSE2, baseline on every x86-64 CPU).
 * System V (Linux, BSD, macOS) and Microsoft x64 (Windows, MinGW) ABIs.
 * Only non-cryptographic helpers live here; the C fallbacks in src/axl_util.c
 * define the behaviour. Originated by Stijn Mollemans. Apache-2.0. */
#if defined(__APPLE__)
#  define SYM(x) _##x
#else
#  define SYM(x) x
#endif
#if defined(_WIN32)
#  define A0 %rcx
#  define A1 %rdx
#  define A2 %r8
#else
#  define A0 %rdi
#  define A1 %rsi
#  define A2 %rdx
#endif

        .text

/* int axl_ct_equal_asm(const uint8_t *a, const uint8_t *b, size_t n)
 * 1 if equal, 0 if not. Timing depends only on n (constant time in the data). */
        .globl SYM(axl_ct_equal_asm)
        .p2align 4
SYM(axl_ct_equal_asm):
        pxor    %xmm0, %xmm0            /* vector difference accumulator */
        xorl    %eax, %eax              /* scalar difference accumulator */
        movq    A2, %r9
        shrq    $4, %r9                 /* number of 16-byte blocks */
        jz      2f
1:      movdqu  (A0), %xmm1
        movdqu  (A1), %xmm2
        pxor    %xmm2, %xmm1
        por     %xmm1, %xmm0
        addq    $16, A0
        addq    $16, A1
        decq    %r9
        jnz     1b
2:      andq    $15, A2
        jz      4f
3:      movzbl  (A0), %r10d
        movzbl  (A1), %r11d
        xorl    %r11d, %r10d
        orl     %r10d, %eax
        incq    A0
        incq    A1
        decq    A2
        jnz     3b
4:      pxor    %xmm1, %xmm1
        pcmpeqb %xmm1, %xmm0            /* 0xFF where the accumulated byte is zero */
        pmovmskb %xmm0, %r10d
        xorl    $0xFFFF, %r10d          /* 0 iff all vector bytes matched */
        orl     %r10d, %eax
        subl    $1, %eax                /* negative iff everything matched */
        shrl    $31, %eax
        ret

/* size_t axl_ascii_prefix_asm(const uint8_t *s, size_t n)
 * Length of the leading run of bytes < 0x80. */
        .globl SYM(axl_ascii_prefix_asm)
        .p2align 4
SYM(axl_ascii_prefix_asm):
        xorl    %eax, %eax              /* index */
1:      movq    A1, %r9
        subq    %rax, %r9
        cmpq    $16, %r9
        jb      3f
        movdqu  (A0,%rax), %xmm0
        pmovmskb %xmm0, %r10d           /* top bit of each byte (rcx is an argument on Win64) */
        testl   %r10d, %r10d
        jnz     2f
        addq    $16, %rax
        jmp     1b
2:      bsfl    %r10d, %r10d
        addq    %r10, %rax
        ret
3:      cmpq    A1, %rax
        jae     4f
        cmpb    $0, (A0,%rax)
        js      4f
        incq    %rax
        jmp     3b
4:      ret

#if defined(__linux__) && defined(__ELF__)
        .section .note.GNU-stack,"",@progbits
#endif
