/* 0.7.3.776, x86-64. Each block runs in its existing frame. All local
 * branches resolve at assembly time. Scan helpers live in the pinned DLL. */
.intel_syntax noprefix
.text

/* The relative transform, absolute rotation and contact threshold are
 * invariant throughout a single tree walk. Keep them in XMM6-15, saved
 * by this function's existing prologue and preserved by Win64 callees. */
.global tree_code, tree_end
tree_code:
    jmp .Lsetup
    .org tree_code+10, 0x90
/* The original loop jumps here after any callback or stack growth.
 * Reload both nodes. No transformed bounds survive a call. */
.Lpop:
    dec ebx
    movsxd rsi, ebx
    shl rsi, 4
    mov r12, [rsi+r14]
    mov r15, [rsi+r14+8]

.Ltransform:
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
/* R12 is the first node, R15 the second. Keep the second node's
 * bounds intact in XMM4 and XMM3 while only the first node changes. */
.Lcompare:
    movups xmm1, [r12+16]
    cmpltps xmm1, xmm4
    movaps xmm2, xmm3
    cmpltps xmm2, [r12]
    orps xmm1, xmm2
    movmskps eax, xmm1
    test eax, 7
    jnz .Lmiss
    /* The same four free slots must be available as in the game.
     * EBX counts pending pairs and RSI is their byte length. */
    cmp ebx, r13d
    jg .Lgrow
    mov rax, [r12+0x30]
    mov rcx, [r15+0x30]
    test rax, rax
    jz .Lleft_leaf
    /* In a four-way split, queue (0,0), (1,0), (0,1) and visit
     * (1,1) directly. One-sided splits likewise visit child 1 first. */
    mov r11, [r12+0x28]
    mov [r14+rsi], r11
    test rcx, rcx
    jz .Lright_leaf
    mov r11, [r15+0x28]
    mov [r14+rsi+8], r11
    mov [r14+rsi+16], rax
    mov [r14+rsi+24], r11
    mov r11, [r12+0x28]
    mov [r14+rsi+32], r11
    mov [r14+rsi+40], rcx
    add ebx, 3
    add rsi, 48
    mov r12, rax
    mov r15, rcx
    jmp .Ltransform
.Lleft_leaf:
    test rcx, rcx
    jz .Lresume
    mov r11, [r15+0x28]
    mov [r14+rsi], r12
    mov [r14+rsi+8], r11
    inc ebx
    add rsi, 16
    mov r15, rcx
    jmp .Ltransform
.Lright_leaf:
    mov [r14+rsi+8], r15
    inc ebx
    add rsi, 16
    mov r12, rax
    jmp .Lcompare
/* A rejected pair made no callback. If its pending sibling shares
 * R15 the exact same box can be tested against a different R12. */
.Lmiss:
    test ebx, ebx
    jz .Lfinal
    dec ebx
    sub rsi, 16
    mov r12, [rsi+r14]
    cmp r15, [rsi+r14+8]
    je .Lcompare
    mov r15, [rsi+r14+8]
    jmp .Ltransform
.Lfinal:
    test eax, 7
    jmp .Lresume
/* Reconstruct the spills consumed by the game's allocation path.
 * Set ZF to resume at the original overlap and capacity branches. */
.Lgrow:
    lea r9d, [rbx+1]
    mov [rsp+0x40], r9d
    mov [rsp+0x70], rsi
    xor eax, eax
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

/* The island setup loop has a Win64 frame and shadow space. Return
 * the count in EDX for the original union-find initialization. */
.global islands_code, islands_end, islands_address
islands_code:
    mov rcx, rdi
    .byte 0x48,0xb8
islands_address:
    .quad 0
    call rax
    mov edx, eax
    jmp .Linitialized
    .org islands_code+0x48, 0x90
.Linitialized:
islands_end:

/* RCX still holds the world at this point. Find the first candidate
 * before invoking any callbacks. Re-read the array for all later bodies. */
.global activation_code, activation_end, activation_address
activation_code:
    .byte 0x48,0xb8
activation_address:
    .quad 0
    call rax
    mov ebx, eax
    cmp ebx, [rsi+12]
    jge .Ldone
.Lcurrent:
    mov rax, [rsi+0x18]
    mov rcx, [rax+rbx*8]
    test byte ptr [rcx+0xe8], 2
    jz .Lnext
    cmp dword ptr [rcx+0xf8], 2
    je .Lnext
    test byte ptr [rcx+0x118], 2
    jz .Lnext
    movaps xmm1, xmm6
    .org activation_code+0x3b, 0x90
    .byte 0xe8
    .long 0xcea040-0xcf8a31
.Lnext:
    inc ebx
    cmp ebx, [rsi+12]
    jl .Lcurrent
.Ldone:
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

/* Tail call at function entry, before any registers have been saved. */
.global scatter_code, scatter_end, scatter_address
scatter_code:
    .byte 0x48,0xb8
scatter_address:
    .quad 0
    jmp rax
scatter_end:

/* After stack growth, use the normal push/pop path with the new
 * buffer. Leaf pairs arrive here too, for the original callback. */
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

/* A box selects its support corner by negating the extent on each
 * strictly negative axis. An unordered comparison or -0 selects +. */
.global corner_code, corner_end
corner_code:
    movq xmm0, [r8]
    movss xmm1, [r8+8]
    movlhps xmm0, xmm1
    xorps xmm1, xmm1
    cmpltps xmm0, xmm1
    pslld xmm0, 31
    movups xmm2, [r10+0x30]
    xorps xmm2, xmm0
    pcmpeqd xmm1, xmm1
    psrldq xmm1, 4
    andps xmm2, xmm1
    movups [rdx], xmm2
    jmp .Lcorner_done
    .org corner_code+0x4d, 0x90
.Lcorner_done:
corner_end:

/* Four hull vertices at once. Transpose the products and sum (x+y)+z
 * per vertex. Keep the original first-wins reduction in vertex order.
 * The scalar tail handles the final 0..3 vertices. */
.macro consider lane
    pshufd xmm0, xmm5, \lane*0x55
    lea eax, [rcx+\lane]
    comiss xmm0, xmm2
    cmova edx, eax
    maxss xmm0, xmm2
    movaps xmm2, xmm0
.endm
.global vertices_code, vertices_end
vertices_code:
    mov edx, -1
    xor ecx, ecx
    xor r8d, r8d
    cmp r10d, 4
    jl .Ltail
    lea r11d, [r10-3]
    movaps [rsp+0x40], xmm6
    movaps [rsp+0x30], xmm7
    mov r9, rdi
.Lvertices:
    movaps xmm0, xmm4
    movaps xmm1, xmm4
    movaps xmm3, xmm4
    movaps xmm5, xmm4
    mulps xmm0, [r9]
    mulps xmm1, [r9+16]
    mulps xmm3, [r9+32]
    mulps xmm5, [r9+48]
    movaps xmm6, xmm0
    movaps xmm7, xmm3
    unpcklps xmm0, xmm1
    unpcklps xmm3, xmm5
    unpckhps xmm6, xmm1
    unpckhps xmm7, xmm5
    movaps xmm5, xmm0
    movlhps xmm5, xmm3
    movhlps xmm3, xmm0
    movlhps xmm6, xmm7
    addps xmm5, xmm3
    addps xmm5, xmm6
    consider 0
    consider 1
    consider 2
    consider 3
    add r9, 64
    add ecx, 4
    cmp ecx, r11d
    jl .Lvertices
    movaps xmm7, [rsp+0x30]
    movaps xmm6, [rsp+0x40]
    mov r8d, ecx
.Ltail:
    jmp .Lvertices_done
    .org vertices_code+0x10d, 0x90
.Lvertices_done:
vertices_end:

.global tail_code, tail_end
tail_code:
.Ltail_loop:
    movaps xmm1, xmm4
    mulps xmm1, [r8]
    movaps xmm0, xmm1
    shufps xmm0, xmm1, 0x55
    addss xmm0, xmm1
    movhlps xmm1, xmm1
    addss xmm0, xmm1
    comiss xmm0, xmm2
    cmova edx, ecx
    maxss xmm0, xmm2
    movaps xmm2, xmm0
    add r8, 16
    inc ecx
    cmp ecx, r10d
    jl .Ltail_loop
    .org tail_code+0x3c, 0x90
tail_end:

/* GJK transforms a direction into each shape's local coordinates,
 * then maps the chosen support points back into a common frame.
 * Keep the two original support calls, iteration and stopping rules. */
.macro local_axis matrix, output
    pshufd xmm0, xmm3, 0
    pshufd xmm1, xmm3, 0x55
    pshufd xmm2, xmm3, 0xaa
    movups xmm4, [\matrix]
    mulps xmm0, xmm4
    movups xmm4, [\matrix+16]
    mulps xmm1, xmm4
    movups xmm4, [\matrix+32]
    mulps xmm2, xmm4
    addps xmm1, xmm0
    addps xmm1, xmm2
    andps xmm1, xmm5
    movaps [\output], xmm1
.endm

.global axes_code, axes_end
axes_code:
    pcmpeqd xmm5, xmm5
    psrldq xmm5, 4
    movq xmm3, [rsi]
    movss xmm0, [rsi+8]
    movlhps xmm3, xmm0
    local_axis rbp+0x60, rbp-0x70
    pshufd xmm4, xmm12, 0
    xorps xmm3, xmm4
    local_axis rbp+0xa0, rbp-0x60
    mov rcx, [rbx+0x30]
    lea r8, [rbp-0x60]
    lea rdx, [rbp-0x30]
    jmp .Laxes_done
    .org axes_code+0x14c, 0x90
.Laxes_done:
axes_end:

.macro world_point matrix, input, output, point
    movaps xmm0, [\input]
    movaps xmm1, xmm0
    movaps xmm2, xmm0
    movups xmm4, [\matrix]
    mulps xmm0, xmm4
    movups xmm4, [\matrix+16]
    mulps xmm1, xmm4
    movups xmm4, [\matrix+32]
    mulps xmm2, xmm4
    movaps xmm3, xmm0
    unpcklps xmm0, xmm1
    unpckhps xmm3, xmm1
    xorps xmm1, xmm1
    movaps xmm4, xmm2
    unpcklps xmm2, xmm1
    unpckhps xmm4, xmm1
    movaps \point, xmm0
    movlhps \point, xmm2
    movhlps xmm2, xmm0
    movlhps xmm3, xmm4
    addps xmm2, \point
    addps xmm2, xmm3
    movups xmm4, [\matrix+48]
    addps xmm2, xmm4
    andps xmm2, xmm7
    movups [\output], xmm2
    movaps \point, xmm2
.endm

.global points_code, points_end
points_code:
    pcmpeqd xmm7, xmm7
    psrldq xmm7, 4
    world_point rbp+0xa0, rbp-0x30, rbp-0x50, xmm5
    world_point rbp+0x60, rbp-0x20, rbp-0x10, xmm8
    /* Restore the six scalar inputs of the original separation test. */
    pshufd xmm6, xmm5, 0x55
    pshufd xmm4, xmm5, 0xaa
    pshufd xmm9, xmm8, 0x55
    pshufd xmm7, xmm8, 0xaa
    jmp .Lpoints_done
    .org points_code+0x158, 0x90
.Lpoints_done:
points_end:

/* The initial support queries use the opposite direction convention
 * from the refinement loop. Preserve the planar mode and point order. */
.global initial_code, initial_end
initial_code:
    pcmpeqd xmm5, xmm5
    psrldq xmm5, 4
    movq xmm3, [rax]
    movss xmm0, [rax+8]
    movlhps xmm3, xmm0
    local_axis rdi, rsp+0x20
    pcmpeqd xmm4, xmm4
    pslld xmm4, 31
    xorps xmm3, xmm4
    local_axis rsi, rsp+0x30
    lea rdx, [rsp+0x40]
    jmp .Linitial_done
    .org initial_code+0x106, 0x90
.Linitial_done:
initial_end:

.global difference_code, difference_end
difference_code:
    mov rcx, [rsp+0xd0]
    mov rax, [rsp+0xd8]
    pcmpeqd xmm7, xmm7
    psrldq xmm7, 4
    cmp byte ptr [rsp+0xc8], 0
    je .Lspatial
    psrldq xmm7, 4
.Lspatial:
    world_point rdi, rsp+0x40, rcx, xmm5
    world_point rsi, rsp+0x50, rax, xmm6
    subps xmm5, xmm6
    mov rax, [rsp+0xe0]
    movups [rax], xmm5
    lea r11, [rsp+0x90]
    jmp .Ldifference_done
    .org difference_code+0x175, 0x90
.Ldifference_done:
difference_end:

/* Boxes and cylinders have local half-extents and a dynamic margin.
 * Keep the virtual margin query in the game, and project all three
 * rows of the absolute basis with the same (x+y)+z association. */
.global extents_code, extents_end
extents_code:
    pcmpeqd xmm5, xmm5
    psrld xmm5, 1
    shufps xmm0, xmm0, 0
    movups xmm4, [rbx+0x30]
    addps xmm0, xmm4
    movups xmm1, [rdi]
    movups xmm2, [rdi+16]
    movups xmm3, [rdi+32]
    andps xmm1, xmm5
    andps xmm2, xmm5
    andps xmm3, xmm5
    mulps xmm1, xmm0
    mulps xmm2, xmm0
    mulps xmm3, xmm0
    movaps xmm4, xmm1
    unpcklps xmm1, xmm2
    unpckhps xmm4, xmm2
    xorps xmm2, xmm2
    movaps xmm0, xmm3
    unpcklps xmm3, xmm2
    unpckhps xmm0, xmm2
    movaps xmm5, xmm1
    movlhps xmm5, xmm3
    movhlps xmm3, xmm1
    movlhps xmm4, xmm0
    addps xmm5, xmm3
    addps xmm5, xmm4
    pcmpeqd xmm2, xmm2
    psrldq xmm2, 4
    movups xmm0, [rdi+48]
    andps xmm0, xmm2
    movaps xmm1, xmm0
    subps xmm0, xmm5
    addps xmm1, xmm5
    movups [rsi], xmm0
    movups [rbp], xmm1
    jmp .Lextents_done
    .org extents_code+0x109, 0x90
.Lextents_done:
extents_end:

/* Dynamic broad phase. Enter from the native pop after initial setup, a
 * callback or stack growth. RCX is valid until the next call. EDI counts
 * deferred pairs only, excluding RDX/R8. Keep even the current pair in the
 * backing array so a native resize copies exactly the same entries. */
.global broadphase_code, broadphase_end
broadphase_code:
.Lbp_entry:
    mov rdx, [rsp+0x20]
    mov r8, [rsp+0x28]
    mov rcx, [rbx+0x30]
    jmp .Lbp_test

.Lbp_pop:
    test edi, edi
    jz .Lbp_entry+(0xcad5a7-0xcad3aa)
    dec edi
    mov eax, edi
    shl rax, 4
    mov rdx, [rcx+rax]
    mov r8, [rcx+rax+8]
.Lbp_test:
    cmp rdx, r8
    je .Lbp_self
    movups xmm1, [r8+0x10]
    cmpltps xmm1, [rdx]
    movups xmm0, [rdx+0x10]
    cmpltps xmm0, [r8]
    orps xmm1, xmm0
    movmskps eax, xmm1
    test al, 7
    jnz .Lbp_pop

    mov eax, edi
    shl rax, 4
    add rax, rcx
    mov r9, [rdx+0x30]
    mov r10, [r8+0x30]
    test r9, r9
    jz .Lbp_left_leaf
    mov r11, [rdx+0x28]
    test r10, r10
    jnz .Lbp_both

    /* (A0,B) (A1,B) */
    mov [rax], r11
    mov [rax+8], r8
    mov [rax+16], r9
    mov [rax+24], r8
    mov rdx, r9
    inc edi
.Lbp_descend:
    cmp edi, r15d
    jle .Lbp_test
    /* Undo the fast pop. Let the original growth path handle this entry. */
    inc edi
    jmp .Lbp_entry+(0xcad2d0-0xcad3aa)

.Lbp_both:
    /* (A0,B0) (A1,B0) (A0,B1) (A1,B1) */
    mov r8, [r8+0x28]
    mov [rax], r11
    mov [rax+8], r8
    mov [rax+16], r9
    mov [rax+24], r8
    mov [rax+32], r11
    mov [rax+40], r10
    mov [rax+48], r9
    mov [rax+56], r10
    mov rdx, r9
    mov r8, r10
    add edi, 3
    jmp .Lbp_descend

.Lbp_left_leaf:
    test r10, r10
    jz .Lbp_callback
    /* (A,B0) (A,B1) */
    mov r8, [r8+0x28]
    mov [rax], rdx
    mov [rax+8], r8
    mov [rax+16], rdx
    mov [rax+24], r10
    mov r8, r10
    inc edi
    jmp .Lbp_descend

.Lbp_self:
    mov r8, [rdx+0x30]
    test r8, r8
    jz .Lbp_pop
    /* (A0,A0) (A1,A1) (A0,A1) */
    mov rdx, [rdx+0x28]
    mov eax, edi
    shl rax, 4
    add rax, rcx
    mov [rax], rdx
    mov [rax+8], rdx
    mov [rax+16], r8
    mov [rax+24], r8
    mov [rax+32], rdx
    mov [rax+40], r8
    add edi, 2
    jmp .Lbp_descend
    .org broadphase_code+0x1d8, 0x90
.Lbp_callback:
broadphase_end:


/* Velocity reported for each endpoint of a contact. Use the same
 * coordinate products and the same order as the scalar game code.
 * The fourth component is +0, regardless of padding or rounding.
 * Read three floats from position, contact and angular velocity. */
.macro point_velocity body, position, linear, result
    movq xmm0, [r13+\position]
    movss xmm1, [r13+\position+8]
    movq xmm2, [\body+0x40]
    movss xmm3, [\body+0x48]
    movq xmm4, [\body+0x1c0]
    movss xmm5, [\body+0x1c8]
    movlhps xmm0, xmm1
    movlhps xmm2, xmm3
    movlhps xmm4, xmm5
    subps xmm0, xmm2
    pcmpeqd xmm5, xmm5
    psrldq xmm5, 4
    pshufd \result, xmm0, 0xd2
    pshufd xmm1, xmm4, 0xc9
    pshufd xmm2, xmm0, 0xc9
    pshufd xmm3, xmm4, 0xd2
    mulps \result, xmm1
    mulps xmm2, xmm3
    movaps xmm0, \linear
    andps xmm0, xmm5
    subps \result, xmm2
    addps \result, xmm0
    andps \result, xmm5
    movaps [rbp-0x39], \result
.endm

.global point_a_code, point_a_end, point_b_code, point_b_end
point_a_code:
    point_velocity rsi, 0x30, xmm11, xmm9
    jmp .Lpoint_a
    .org point_a_code+0xad, 0x90
.Lpoint_a:
point_a_end:
point_b_code:
    point_velocity rbx, 0x20, xmm10, xmm8
    jmp .Lpoint_b
    .org point_b_code+0xad, 0x90
.Lpoint_b:
point_b_end:

/* Compound convex sweeps. Keep Bullet's two subtractions separate, use
 * the caller's signs, and preserve the operand order for unordered values.
 * No cross-tick state. XYZ inputs may end immediately after the third float. */
.macro sweep_xyz dst, tmp, ptr
    movq \dst, [\ptr]
    movss \tmp, [\ptr+8]
    movlhps \dst, \tmp
.endm
.global sweep_code, sweep_end
sweep_code:
.Lsweep:
    mov rax, [rsp+0x160]
    mov rdx, [rsp+0x158]
    mov r10, [rsp+0x148]
    mov r11, [rsp+0x140]
    sweep_xyz xmm2, xmm0, rax
    sweep_xyz xmm3, xmm0, rdx
    sweep_xyz xmm4, xmm0, r11
    sweep_xyz xmm5, xmm0, r10
    pslld xmm5, 31
    psrad xmm5, 31
    mov r8, [rdi]
.Lsweep_pop:
    dec r15
    dec r12d
    mov r13, [r8+r15*8]
    sweep_xyz xmm6, xmm7, rsi
    sweep_xyz xmm0, xmm1, r13
    movq xmm1, [r13+16]
    movss xmm7, [r13+24]
    movlhps xmm1, xmm7
    subps xmm0, xmm2
    subps xmm1, xmm3
    subps xmm0, xmm6
    subps xmm1, xmm6
    mulps xmm0, xmm4
    mulps xmm1, xmm4
    movaps xmm7, xmm0
    xorps xmm7, xmm1
    andps xmm7, xmm5
    xorps xmm0, xmm7
    xorps xmm1, xmm7
    /* near xyz in xmm0, far xyz in xmm1 */
    pshufd xmm6, xmm0, 0x55
    pshufd xmm7, xmm1, 0x55
    comiss xmm0, xmm7
    ja .Lsweep_miss
    comiss xmm6, xmm1
    ja .Lsweep_miss
    maxss xmm6, xmm0
    minss xmm7, xmm1
    movhlps xmm0, xmm0
    movhlps xmm1, xmm1
    comiss xmm6, xmm1
    ja .Lsweep_miss
    comiss xmm0, xmm7
    ja .Lsweep_miss
    maxss xmm0, xmm6
    minss xmm1, xmm7
    xorps xmm6, xmm6
    comiss xmm0, xmm8
    jae .Lsweep_miss
    comiss xmm1, xmm6
    jbe .Lsweep_miss
    cmp QWORD PTR [r13+0x30], 0
    je .Lsweep_child
    /* Reuse the query vectors only until stack growth or a callback.
     * Both paths return to the original loop entry and reload everything. */
    cmp r12d, r14d
    jg .Lsweep_branch
    movups xmm0, [r13+0x28]
    movups [r8+r15*8], xmm0
    add r15, 2
    add r12d, 2
    jmp .Lsweep_pop

.Lsweep_child:
    /* Only a direct convex child has an empty shape-info field which
     * the compound callback fills with this exact child index. Nested
     * compounds and triangle hits must keep their own shape information. */
    mov rcx, [rbx+0x38]
    lea rdx, [rip+.Lsweep+(0xfcb858-0xca5070)]
    cmp [rcx], rdx
    jne .Lsweep_leaf
    mov rax, [rbx]
    mov rdx, [rax+0x10]
    cmp [rcx+0x70], rdx
    jne .Lsweep_leaf
    movsxd rdx, DWORD PTR [r13+0x28]
    cmp [rcx+0x78], edx
    jne .Lsweep_leaf
    mov rax, [rbx+0x28]
    mov rax, [rax+0x30]
    imul rdx, rdx, 0x60
    mov rcx, [rax+rdx+0x40]
    cmp DWORD PTR [rcx+8], 20
    jb .Lsweep_miss
.Lsweep_leaf:
    jmp .Lsweep+(0xca536e-0xca5070)
.Lsweep_miss:
    test r15, r15
    jnz .Lsweep_pop
    jmp .Lsweep+(0xca53c8-0xca5070)
    .org sweep_code+0x1bc, 0x90
.Lsweep_branch:
sweep_end:
