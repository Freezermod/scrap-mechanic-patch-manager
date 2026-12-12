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
