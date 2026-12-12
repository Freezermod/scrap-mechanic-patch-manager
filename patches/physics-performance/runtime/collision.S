/* 0.7.3.776, x86-64. Each block runs in its existing frame. All local
 * branches resolve at assembly time. Only the bounds scan calls back into the DLL. */
.intel_syntax noprefix
.text

/* The relative transform, absolute rotation and contact threshold are
 * invariant throughout a single tree walk. Keep them in XMM6-15, saved
 * by this function's existing prologue and preserved by Win64 callees. */
.global tree_code, tree_end
tree_code:
    jmp .Lsetup
    .org tree_code+10, 0x90
.Lpop:
    mov r9d, ebx
    mov [rsp+0x40], ebx
    dec ebx
    movsxd rsi, ebx
    shl rsi, 4
    mov [rsp+0x70], rsi
    mov r12, [rsi+r14]
    mov r15, [rsi+r14+8]

    movups xmm0, [r15]
    movups xmm1, [r15+16]
    andps xmm0, xmm15
    andps xmm1, xmm15
    movaps xmm2, xmm1
    subps xmm2, xmm0
    addps xmm0, xmm1
    mulps xmm2, xmm14
    mulps xmm0, xmm14

    /* Center = (X*cx + Z*cz) + (Y*cy + origin). */
    pshufd xmm3, xmm0, 0
    pshufd xmm4, xmm0, 0x55
    pshufd xmm5, xmm0, 0xaa
    mulps xmm3, xmm6
    mulps xmm4, xmm7
    mulps xmm5, xmm8
    addps xmm3, xmm5
    addps xmm4, xmm9
    addps xmm3, xmm4

    /* Extents = (abs(X)*ex + abs(Y)*ey) + abs(Z)*ez. */
    pshufd xmm0, xmm2, 0
    pshufd xmm1, xmm2, 0x55
    pshufd xmm5, xmm2, 0xaa
    mulps xmm0, xmm10
    mulps xmm1, xmm11
    mulps xmm5, xmm12
    addps xmm0, xmm1
    addps xmm0, xmm5

    movaps xmm4, xmm3
    subps xmm4, xmm0
    subps xmm4, xmm13
    addps xmm3, xmm0
    addps xmm3, xmm13
    movaps [rbp-0x80], xmm4
    movaps [rbp-0x70], xmm3
    movups xmm1, [r12+16]
    cmpltps xmm1, xmm4
    cmpltps xmm3, [r12]
    orps xmm1, xmm3
    movmskps eax, xmm1
    test eax, 7
    jmp .Lresume

.Lsetup:
    pcmpeqd xmm15, xmm15
    psrldq xmm15, 4
    movaps xmm14, xmm15
    psrld xmm14, 1
    movss xmm13, [rbp+0x930]
    shufps xmm13, xmm13, 0
    andps xmm13, xmm15
    movups xmm6, [r11]
    movups xmm7, [r11+16]
    movups xmm8, [r11+32]
    movups xmm9, [r11+48]
    andps xmm9, xmm15
    movaps xmm0, xmm6
    unpcklps xmm6, xmm7
    unpckhps xmm0, xmm7
    xorps xmm1, xmm1
    movaps xmm2, xmm8
    unpcklps xmm8, xmm1
    unpckhps xmm2, xmm1
    movaps xmm7, xmm8
    movhlps xmm7, xmm6
    movlhps xmm6, xmm8
    movlhps xmm0, xmm2
    movaps xmm8, xmm0
    movaps xmm10, xmm6
    movaps xmm11, xmm7
    movaps xmm12, xmm8
    andps xmm10, xmm14
    andps xmm11, xmm14
    andps xmm12, xmm14
    mov eax, 0x3f000000
    movd xmm14, eax
    shufps xmm14, xmm14, 0
    jmp .Lpop
    .org tree_code+0x2a9, 0x90
.Lresume:
tree_end:
.global children_code, children_end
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

/* The cleanup pass uses a different association for translation than
 * the leaf callback. Preserve (z + x) + (y + origin), even on contact. */
.macro cached_row row, offset
    movups xmm4, [rax+\offset]
    pshufd \row, xmm4, 0
    pshufd xmm5, xmm4, 0x55
    pshufd xmm6, xmm4, 0xaa
    mulps \row, xmm0
    mulps xmm5, xmm1
    mulps xmm6, xmm2
    addps \row, xmm5
    addps \row, xmm6
    andps \row, xmm15
    movaps [rbp+0x50+\offset], \row
.endm

.global cached_code, cached_end
cached_code:
    add rdx, rcx
    pcmpeqd xmm15, xmm15
    psrldq xmm15, 4
    movups xmm0, [rdx]
    movups xmm1, [rdx+16]
    movups xmm2, [rdx+32]
    andps xmm0, xmm15
    andps xmm1, xmm15
    andps xmm2, xmm15
    cached_row xmm7, 0
    cached_row xmm8, 16
    cached_row xmm9, 32
    movups xmm0, [rax]
    movups xmm1, [rax+16]
    movups xmm2, [rax+32]
    movups xmm3, [rax+48]
    andps xmm3, xmm15
    movaps xmm4, xmm0
    unpcklps xmm0, xmm1
    unpckhps xmm4, xmm1
    xorps xmm5, xmm5
    movaps xmm6, xmm2
    unpcklps xmm2, xmm5
    unpckhps xmm6, xmm5
    movaps xmm1, xmm2
    movhlps xmm1, xmm0
    movlhps xmm0, xmm2
    movlhps xmm4, xmm6
    movups xmm5, [rdx+48]
    pshufd xmm6, xmm5, 0
    pshufd xmm7, xmm5, 0x55
    pshufd xmm8, xmm5, 0xaa
    mulps xmm0, xmm6
    mulps xmm1, xmm7
    mulps xmm4, xmm8
    addps xmm4, xmm0
    addps xmm1, xmm3
    addps xmm4, xmm1
    andps xmm4, xmm15
    movaps [rbp+0x80], xmm4
    jmp .Lcached_end
    .org cached_code+0x305, 0x90
.Lcached_end:
cached_end:

/* The solver tracks its largest squared residual in XMM6. MAXSS has
 * exactly the old second-operand preference on ties and unordered inputs.
 * No solver rows are skipped. The fourth site compares the XMM9 snapshot
 * of XMM6. The snapshot always equals XMM6 at this point. */
.global residual_code, residual_end
residual_code:
    mulss xmm0, xmm0
    maxss xmm6, xmm0
    jmp .Lresidual_end
    .org residual_code+33, 0x90
.Lresidual_end:
residual_end:

/* Hide scattered loads during the island initialization pass. The extra
 * pointer read is bounded by the current array count, including the tail. */
.global islands_code, islands_end
islands_code:
    mov r9, [rdi+0x18]
    lea eax, [r8+80]
    cmp eax, [rdi+12]
    jae .Ltail
    mov rax, [r9+rax*8]
    prefetcht0 [rax+0xe8]
.Ltail:
    mov rcx, [r9+r8*8]
    sub rcx, -128
    test byte ptr [rcx-128+0xe8], 3
    jnz .Lfixed
    mov [rcx-128+0xec], edx
    inc edx
.Lfixed:
    inc r8d
    mov dword ptr [rcx-128+0xf0], -1
    mov dword ptr [rcx-128+0x130], 0x3f800000
    cmp r8d, [rdi+12]
    jl islands_code
    .org islands_code+0x48, 0x90
islands_end:

/* Activation scan. Preserve the original call target, all predicates
 * and the visitor order. An inactive tail still needs no lookahead. */
.global activation_code, activation_end
activation_code:
    mov rax, [rsi+0x18]
    lea edi, [rbx+80]
    cmp edi, [rsi+12]
    jae .Lcurrent
    mov rdi, [rax+rdi*8]
    prefetcht0 [rdi+0x118]
.Lcurrent:
    mov rcx, [rax+rbx*8]
    test byte ptr [rcx+0x118], 2
    jz .Lnext
    cmp dword ptr [rcx+0xf8], 2
    je .Lnext
    test byte ptr [rcx+0xe8], 2
    jz .Lnext
    movaps xmm1, xmm6
    .org activation_code+0x3b, 0x90
    .byte 0xe8
    .long 0xcea040-0xcf8a31
.Lnext:
    inc ebx
    cmp ebx, [rsi+12]
    jl activation_code
    .org activation_code+0x48, 0x90
activation_end:

/* The game dispatches these paths only for AVX + FMA capable CPUs.
 * Keep the original dot products and FMA boundaries. Use independent
 * blend masks and start the residual divide while updating velocities. */
.global limits_code, limits_end, contact_code, contact_end
limits_code:
    vmovups xmm0, [r8+0x30]
    vdpps xmm0, xmm0, [rdx+0x40], 0x7f
    vbroadcastss xmm9, [r8+0x90]
    vaddps xmm2, xmm2, xmm0
    vshufps xmm7, xmm7, xmm7, 0
    vshufps xmm3, xmm3, xmm3, 0
    vfnmadd231ps xmm6, xmm1, xmm3
    vfnmadd231ps xmm6, xmm2, xmm3
    vmovups xmm3, [r8+0x70]
    vsubps xmm1, xmm7, xmm3
    vaddps xmm5, xmm3, xmm6
    vcmpltps xmm4, xmm9, xmm5
    vcmpltps xmm2, xmm5, xmm7
    vblendvps xmm1, xmm1, xmm6, xmm2
    vblendvps xmm7, xmm7, xmm5, xmm2
    vsubps xmm6, xmm9, xmm3
    vblendvps xmm6, xmm6, xmm1, xmm4
    vblendvps xmm9, xmm9, xmm7, xmm4
    vmovaps xmm7, [rsp+0x20]
    vmovups [r8+0x70], xmm9
    vmulps xmm8, xmm8, [rcx+0x80]
    vmovaps xmm9, [rsp]
    vdivss xmm0, xmm6, [r8+0x84]
    vfmadd213ps xmm8, xmm6, [rcx+0x40]
    vmovups [rcx+0x40], xmm8
    vmovups xmm2, [r8+0x40]
    vfmadd213ps xmm2, xmm6, [rcx+0x50]
    vmovaps xmm8, [rsp+0x10]
    vmovups [rcx+0x50], xmm2
    vmovups xmm1, [rdx+0x80]
    vmulps xmm1, xmm1, [r8+0x30]
    vfmadd213ps xmm1, xmm6, [rdx+0x40]
    vmovups [rdx+0x40], xmm1
    vmovups xmm1, [r8+0x50]
    vfmadd213ps xmm1, xmm6, [rdx+0x50]
    vmovups [rdx+0x50], xmm1
    jmp .Llimits
    .org limits_code+0xdf, 0x90
.Llimits:
limits_end:

contact_code:
    movups xmm6, [r8+0x10]
    vdpps xmm0, xmm6, [rcx+0x40], 0x7f
    vshufps xmm5, xmm5, xmm5, 0
    vaddps xmm1, xmm1, xmm0
    vshufps xmm4, xmm4, xmm4, 0
    movups xmm0, [r8+0x30]
    vdpps xmm0, xmm0, [rdx+0x40], 0x7f
    vaddps xmm2, xmm2, xmm0
    vfnmadd231ps xmm4, xmm1, xmm3
    vfnmadd231ps xmm4, xmm2, xmm3
    movups xmm2, [r8+0x70]
    vsubps xmm3, xmm5, xmm2
    vaddps xmm2, xmm2, xmm4
    vcmpltps xmm0, xmm5, xmm2
    vblendvps xmm3, xmm3, xmm4, xmm0
    vblendvps xmm5, xmm5, xmm2, xmm0
    movups [r8+0x70], xmm5
    vmulps xmm6, xmm6, [rcx+0x80]
    vdivss xmm0, xmm3, [r8+0x84]
    vfmadd213ps xmm6, xmm3, [rcx+0x40]
    movups [rcx+0x40], xmm6
    movups xmm2, [r8+0x40]
    vfmadd213ps xmm2, xmm3, [rcx+0x50]
    movaps xmm6, [rsp]
    movups [rcx+0x50], xmm2
    movups xmm1, [rdx+0x80]
    vmulps xmm1, xmm1, [r8+0x30]
    vfmadd213ps xmm1, xmm3, [rdx+0x40]
    movups [rdx+0x40], xmm1
    movups xmm1, [r8+0x50]
    vfmadd213ps xmm1, xmm3, [rdx+0x50]
    movups [rdx+0x50], xmm1
    .org contact_code+0xae, 0x90
contact_end:

/* Scatter island indices back to bodies. R11 is the body index, R9
 * counts only dynamic bodies. Follow the same parent -> grandparent
 * links and shorten the path in the same order as the game. */
.global scatter_code, scatter_end
scatter_code:
    mov rax, [rbp+0x18]
    lea edx, [r11+80]
    cmp edx, [rbp+12]
    jae .Lscatter_tail
    mov rdx, [rax+rdx*8]
    prefetcht0 [rdx+0xe8]
.Lscatter_tail:
    mov r10, [rax+r11*8]
    test byte ptr [r10+0xe8], 3
    jnz .Lstatic_body
    mov rax, [rbx+0x18]
    mov edx, r9d
.Lfind:
    movsxd rcx, dword ptr [rax+rdx*8]
    cmp ecx, edx
    je .Lfound
    mov ecx, [rax+rcx*8]
    mov [rax+rdx*8], ecx
    mov edx, ecx
    jmp .Lfind
.Lfound:
    mov [r10+0xec], edx
    mov [rax+r9*8+4], r11d
    inc r9d
    mov eax, -1
    jmp .Lassign
.Lstatic_body:
    mov dword ptr [r10+0xec], -1
    mov eax, -2
.Lassign:
    mov [r10+0xf0], eax
    inc r11d
    cmp r11d, [rbp+12]
    jl scatter_code
    jmp .Lscatter_done
    .org scatter_code+0x9c, 0x90
.Lscatter_done:
scatter_end:

/* A pair that passed the bounds check expands to four or two child
 * pairs, or one leaf callback. Write the traversal stack directly in
 * its original order. Keep the capacity guard and callback unchanged. */
.global expand_code, expand_end
expand_code:
    mov rax, [r12+0x30]
    mov rcx, [r15+0x30]
    test rax, rax
    jz .Lsingle_a
    mov r11, [r12+0x28]
    test rcx, rcx
    jz .Lsingle_b
    mov r9, [r15+0x28]
    lea rsi, [r14+rsi]
    mov [rsi], r11
    mov [rsi+8], r9
    mov [rsi+16], rax
    mov [rsi+24], r9
    mov [rsi+32], r11
    mov [rsi+40], rcx
    mov [rsi+48], rax
    mov [rsi+56], rcx
    add ebx, 4
    jmp .Lnext_pair
.Lsingle_a:
    test rcx, rcx
    jz .Lleaf
    mov rax, [r15+0x28]
    lea rsi, [r14+rsi]
    mov [rsi], r12
    mov [rsi+8], rax
    mov [rsi+16], r12
    mov [rsi+24], rcx
    add ebx, 2
    jmp .Lnext_pair
.Lsingle_b:
    lea rsi, [r14+rsi]
    mov [rsi], r11
    mov [rsi+8], r15
    mov [rsi+16], rax
    mov [rsi+24], r15
    add ebx, 2
    jmp .Lnext_pair
    .org expand_code+0x107, 0x90
.Lleaf:
expand_end:
    .set .Lnext_pair, .Lleaf+14

/* Only the contraption scheduler uses this result. The loader selects
 * this block exclusively for a full eight-core, sixteen-thread layout. */
.global workers_code, workers_end
workers_code:
    mov eax, 8
    nop
workers_end:

/* Pass the original update callback as argument two. The installer fills
 * in the DLL function address after checking the instruction boundaries. */
.global update_code, update_end, update_address
update_code:
    mov rcx, rbx
    lea rdx, [rip+0x52] /* original callback at 0xcab9e0 */
    .byte 0x48, 0xb8 /* movabs rax, imm64 */
update_address:
    .quad 0
    call rax
    jmp .Lbounds_done
    .org update_code+0x3d,0x90
.Lbounds_done:
update_end:
