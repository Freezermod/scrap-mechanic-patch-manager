.intel_syntax noprefix
.text
/* SysV, rdi=body, rsi=contact, rdx=output. Both in-game blocks operate
 * inside an existing frame, with RBP-0x39 aligned. Capture every byte of
 * each output and every vector that is still live across the blocks. */
.macro testpoint name, code, result
.p2align 5
.global \name
\name:
    push rbp
    push rbx
    push r13
    sub rsp, 0x50
    lea rbp, [rsp+0x39]
    mov r13, rsi
    mov rsi, rdi
    mov rbx, rdi
    movaps xmm10, [rdi+0x1b0]
    movaps xmm11, [rdi+0x1b0]
    movaps xmm8, [rdi+0x40]
    movaps xmm9, [rdi+0x40]
    movaps [rsp], xmm9
    .incbin "\code"
    movups [rdx], xmm8
    movups [rdx+16], xmm9
    movups [rdx+32], xmm10
    movups [rdx+48], xmm11
    movaps xmm1, [rsp]
    movups [rdx+64], xmm1
    add rsp, 0x50
    pop r13
    pop rbx
    pop rbp
    ret
.endm
testpoint base_a, 0x89ee24.bin, xmm9
testpoint base_b, 0x89ef28.bin, xmm8
testpoint new_a, point_a_code.bin, xmm9
testpoint new_b, point_b_code.bin, xmm8
.section .note.GNU-stack,"",@progbits
