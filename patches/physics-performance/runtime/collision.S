/* Scrap Mechanic 0.7.3.776, x86-64. Both blocks run inside the existing
 * stack frames. No calls, external addresses, AVX or fused operations.
 * Keep the original order of additions, including the two different
 * expressions for world-space centers and child translations. */
.intel_syntax noprefix
.text
.global bounds_code, bounds_end, children_code, children_end

/* Compare A with B transformed into A's local coordinates. r11 points
 * to the relative transform, r15 to B, and xmm5 holds 0.5 in lane 0. */
bounds_code:
    mov r12, [rsi+r14]
    pcmpeqd xmm15, xmm15
    psrldq xmm15, 4                  /* xyz mask */
    movaps xmm14, xmm15
    psrld xmm14, 1                   /* absolute value mask */

    movups xmm0, [r15]
    movups xmm1, [r15+16]
    andps xmm0, xmm15
    andps xmm1, xmm15
    shufps xmm5, xmm5, 0
    movaps xmm2, xmm1
    subps xmm2, xmm0
    addps xmm0, xmm1
    mulps xmm2, xmm5                 /* half extents */
    mulps xmm0, xmm5                 /* center */

    /* Transpose rotation into three columns. */
    movups xmm3, [r11]
    movups xmm4, [r11+16]
    movups xmm5, [r11+32]
    movups xmm6, [r11+48]
    andps xmm6, xmm15
    movaps xmm7, xmm3
    unpcklps xmm3, xmm4
    unpckhps xmm7, xmm4
    xorps xmm8, xmm8
    movaps xmm9, xmm5
    unpcklps xmm5, xmm8
    unpckhps xmm9, xmm8
    movaps xmm4, xmm3
    movlhps xmm3, xmm5
    movhlps xmm5, xmm4
    movlhps xmm7, xmm9

    /* Center = (X*cx + Z*cz) + (Y*cy + origin). */
    pshufd xmm8, xmm0, 0
    pshufd xmm9, xmm0, 0x55
    pshufd xmm10, xmm0, 0xaa
    mulps xmm8, xmm3
    mulps xmm9, xmm5
    mulps xmm10, xmm7
    addps xmm8, xmm10
    addps xmm9, xmm6
    addps xmm8, xmm9

    /* Extents = (abs(X)*ex + abs(Y)*ey) + abs(Z)*ez. */
    andps xmm3, xmm14
    andps xmm5, xmm14
    andps xmm7, xmm14
    pshufd xmm9, xmm2, 0
    pshufd xmm10, xmm2, 0x55
    pshufd xmm11, xmm2, 0xaa
    mulps xmm3, xmm9
    mulps xmm5, xmm10
    mulps xmm7, xmm11
    addps xmm3, xmm5
    addps xmm3, xmm7

    movss xmm0, [rbp+0x930]          /* original contact threshold */
    shufps xmm0, xmm0, 0
    andps xmm0, xmm15
    movaps xmm1, xmm8
    subps xmm1, xmm3
    subps xmm1, xmm0
    addps xmm8, xmm3
    addps xmm8, xmm0
    movaps [rbp-0x80], xmm1
    movaps [rbp-0x70], xmm8
    movups xmm4, [r12+16]
    cmpltps xmm4, xmm1
    cmpltps xmm8, [r12]
    orps xmm4, xmm8
    movmskps eax, xmm4
    test eax, 7                      /* original JNE rejects separated boxes */
    jmp .Lbounds_resume
    .org bounds_code+0x27b, 0x90
.Lbounds_resume:
bounds_end:

/* Pack child translation into column four so each row computes three
 * rotation elements and one translation element at the same time. */
.macro pack row, offset, shuffle
    movups \row, [rdx+\offset]
    movaps xmm4, \row
    shufps xmm4, xmm3, \shuffle
    shufps \row, xmm4, 0x84
.endm
.macro product row, offset
    movups xmm4, [rax+\offset]
    pshufd \row, xmm4, 0
    pshufd xmm5, xmm4, 0x55
    pshufd xmm6, xmm4, 0xaa
    mulps \row, xmm0
    mulps xmm5, xmm1
    mulps xmm6, xmm2
    addps \row, xmm5
    addps \row, xmm6
.endm
.macro compose output
    movups xmm3, [rdx+48]
    pack xmm0, 0, 0x02
    pack xmm1, 16, 0x12
    pack xmm2, 32, 0x22
    product xmm7, 0
    product xmm8, 16
    product xmm9, 32
    movaps xmm10, xmm7
    unpckhps xmm10, xmm8
    movaps xmm11, xmm9
    xorps xmm12, xmm12
    unpckhps xmm11, xmm12
    shufps xmm10, xmm11, 0xee
    movups xmm3, [rax+48]
    andps xmm3, xmm15
    addps xmm3, xmm10
    andps xmm7, xmm15
    andps xmm8, xmm15
    andps xmm9, xmm15
    movaps [rbp+\output], xmm7
    movaps [rbp+\output+16], xmm8
    movaps [rbp+\output+32], xmm9
    movaps [rbp+\output+48], xmm3
.endm

children_code:
    pcmpeqd xmm15, xmm15
    psrldq xmm15, 4
    lea rdx, [r8+r9]
    compose 0x80
    mov rax, [r10+0x18]
    mov rdx, [r11+0x30]
    add rdx, rcx
    compose 0xc0
    jmp .Lchildren_resume
    .org children_code+0x641, 0x90
.Lchildren_resume:
children_end:
