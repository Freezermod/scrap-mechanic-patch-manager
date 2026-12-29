.intel_syntax noprefix
.text
/* Evaluate six planes in pairs. With W=1, two horizontal sums produce
 * (x*nx + y*ny) + (z*nz + d), including the original rounding points.
 * The final lanes repeat planes 4 and 5. Reject unordered comparisons. */
.macro sphere planes, offset, standalone
    mov eax, 0x3f800000
    vmovd xmm1, eax
    vbroadcastf128 ymm0, [rdx+\offset]
.if \standalone
    .org sphere_code + 0x17, 0x90
    vmovaps [rsp], xmm6
.endif
    vbroadcastss ymm1, xmm1
    vshufps ymm2, ymm0, ymm0, 255
    vblendps ymm0, ymm0, ymm1, 0x88
    vmulps ymm3, ymm0, [\planes]
    vmulps ymm4, ymm0, [\planes+32]
    vmulps ymm5, ymm0, [\planes+64]
    vhaddps ymm0, ymm3, ymm4
    vhaddps ymm1, ymm5, ymm5
    vhaddps ymm0, ymm0, ymm1
    vcmpnleps ymm0, ymm2, ymm0
    vmovmskps eax, ymm0
    vzeroupper
    test eax, eax
.endm

.global sphere_code, sphere_end
sphere_code:
    sub rsp, 0x18
    sphere rcx, 0, 1
    sete al
    movaps xmm6, [rsp]
    add rsp, 0x18
    ret
    .org sphere_code + 0x6b, 0x90
sphere_end:

.global mesh_code, mesh_end
mesh_code:
    sphere r13, 24, 0
    jne .Lskip
    .org mesh_code + 0x52, 0x90
mesh_end:
.set .Lskip, mesh_code+0xd0

.global box_code,box_end
box_code:
    /* The caller has already checked the group count and zeroed r10d.
     * Transpose six planes once per group. Each coefficient vector holds
     * planes 0,2,4,4,1,3,5,5. Repeating two planes avoids reading past
     * the last row. No calls are made while these registers are live. */
    vmovups ymm0,[rbx]
    vmovups ymm1,[rbx+32]
    vmovups ymm2,[rbx+64]
    vunpcklps ymm5,ymm0,ymm1
    vunpckhps ymm6,ymm0,ymm1
    vunpcklps ymm7,ymm2,ymm2
    vunpckhps ymm8,ymm2,ymm2
    vshufps ymm11,ymm5,ymm7,0x44
    vshufps ymm12,ymm5,ymm7,0xee
    vshufps ymm13,ymm6,ymm8,0x44
    vshufps ymm14,ymm6,ymm8,0xee
    vxorps ymm3,ymm3,ymm3
.Lnext:
    /* Keep the scalar grouping (y + x) + (z + d) for the sphere. */
    mov ecx,r10d
    shl rcx,4
    add rcx,[r11+0x28]
    vbroadcastss ymm0,[rcx]
    vbroadcastss ymm1,[rcx+4]
    vbroadcastss ymm2,[rcx+8]
    vbroadcastss ymm4,[rcx+12]
    vmulps ymm0,ymm0,ymm11
    vmulps ymm1,ymm1,ymm12
    vmulps ymm2,ymm2,ymm13
    vaddps ymm0,ymm1,ymm0
    vaddps ymm2,ymm2,ymm14
    vaddps ymm0,ymm0,ymm2
    vcmpnleps ymm0,ymm4,ymm0
    vmovmskps eax,ymm0
    test eax,eax
    jne .Lskipbox
    /* For each plane take the largest ordered product on each axis.
     * Rounded addition is monotone. If opposite infinities meet at any
     * addition, every lesser choice there gives -Inf or NaN, and no
     * remaining term can make that corner pass. Keep (z+d)+y, then x. */
    lea rcx,[r10+r10*2]
    mov rax,[r11+0x30]
    lea rcx,[rax+rcx*8]
    vbroadcastss ymm0,[rcx]
    vbroadcastss ymm1,[rcx+4]
    vbroadcastss ymm2,[rcx+8]
    vbroadcastss ymm4,[rcx+12]
    vbroadcastss ymm5,[rcx+16]
    vbroadcastss ymm6,[rcx+20]
    vmulps ymm0,ymm0,ymm11
    vmulps ymm1,ymm1,ymm12
    vmulps ymm2,ymm2,ymm13
    vmulps ymm4,ymm4,ymm11
    vmulps ymm5,ymm5,ymm12
    vmulps ymm6,ymm6,ymm13
    /* MAXPS selects its second argument on unordered inputs. Restore
     * the first whenever the second is a NaN. Two NaNs stay unordered. */
.macro ordered_max a,b,mask
    vcmpunordps \mask,\b,\b
    vmaxps \b,\a,\b
    vblendvps \a,\b,\a,\mask
.endm
    ordered_max ymm2,ymm6,ymm7
    ordered_max ymm1,ymm5,ymm8
    ordered_max ymm0,ymm4,ymm9
    vaddps ymm2,ymm2,ymm14
    vaddps ymm2,ymm2,ymm1
    vaddps ymm2,ymm2,ymm0
    vcmpleps ymm5,ymm3,ymm2
    vmovmskps eax,ymm5
    cmp al,255
    jne .Lskipbox
    jmp .Lemit
.Lskipbox:
    inc r10d
    cmp r10d,[r11]
    jb .Lnext
    jmp .Lleave
    .org box_code + 0x173,0x90
/* The original atomic queue append occupies [0x173,0x1b8). Keep
 * its instructions intact. Only redirect the loop back edge. */
.Lemit:
box_end:
    .org box_code + 0x1b8,0x90
.global tail_code,tail_end
tail_code:
    jmp .Lskipbox
.Lleave:
    vzeroupper
    .org box_code + 0x1c4,0x90
tail_end:

/* At RVA 72251f the game has saved xmm6 through xmm14 and loaded
 * the box coordinates. Leave the original prologue and epilogue intact.
 * rcx points to six planes, rdx to six box coordinates. */
.global standalone_code, standalone_end
standalone_code:
    vmovups ymm0,[rcx]
    vmovups ymm1,[rcx+32]
    vmovups ymm2,[rcx+64]
    vunpcklps ymm5,ymm0,ymm1
    vunpckhps ymm6,ymm0,ymm1
    vunpcklps ymm7,ymm2,ymm2
    vunpckhps ymm8,ymm2,ymm2
    vshufps ymm11,ymm5,ymm7,0x44
    vshufps ymm12,ymm5,ymm7,0xee
    vshufps ymm13,ymm6,ymm8,0x44
    vshufps ymm14,ymm6,ymm8,0xee
    vxorps ymm3,ymm3,ymm3
    vbroadcastss ymm0,[rdx]
    vbroadcastss ymm1,[rdx+4]
    vbroadcastss ymm2,[rdx+8]
    vbroadcastss ymm4,[rdx+12]
    vbroadcastss ymm5,[rdx+16]
    vbroadcastss ymm6,[rdx+20]
    vmulps ymm0,ymm0,ymm11
    vmulps ymm1,ymm1,ymm12
    vmulps ymm2,ymm2,ymm13
    vmulps ymm4,ymm4,ymm11
    vmulps ymm5,ymm5,ymm12
    vmulps ymm6,ymm6,ymm13
    ordered_max ymm2,ymm6,ymm7
    ordered_max ymm1,ymm5,ymm8
    ordered_max ymm0,ymm4,ymm9
    vaddps ymm2,ymm2,ymm14
    vaddps ymm2,ymm2,ymm1
    vaddps ymm2,ymm2,ymm0
    vcmpleps ymm5,ymm3,ymm2
    vmovmskps eax,ymm5
    cmp al,255
    sete al
    vzeroupper
    .org standalone_code + 0xc9,0x90
standalone_end:
