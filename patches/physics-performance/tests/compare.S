/* Linux SysV wrappers for the two isolated straight-line math blocks.
 * Inputs and outputs are test data. Unchanged registers are supplied as
 * they would be by the surrounding game code. */
.intel_syntax noprefix
.text
.macro overlap original
.if \original
    /* Relocate the sole RIP-relative load (absolute value mask). */
    .incbin "bounds.bin", 0, 0x135
    .long abs_mask - . - 4
    .incbin "bounds.bin", 0x139
.else
    .incbin "tree_code.bin"
.endif
.endm

.macro bounds name, original
.p2align 6
.global \name
\name:
    push rbp
    push r12
    push r14
    push r15
    sub rsp, 0xa08
    lea rbp, [rsp+0x90]
    mov r11, rdi
    lea r15, [rdi+96]
    lea rax, [rdi+64]
    mov [rsp], rax
    movss xmm5, [rdi+128]
    movss [rbp+0x930], xmm5
    movss xmm5, [rip+half]
    mov rdi, rsi
    mov rsi, rsp
    xor r14d, r14d
    mov [rsp+8], r15
    mov [rsp+0x80], rbx
.if !\original
    mov r14, rsp
    /* Only two boxes exist in this fixture. Route an overlap to
     * the capacity check before the walk can read child pointers. */
    mov [rsp+0x88], r13
    mov r13d, -1
    mov ebx, 1
.endif
    overlap \original
.if !\original
    mov r13, [rsp+0x88]
.endif
    mov rbx, [rsp+0x80]
    setne al
    movzx eax, al
    movaps xmm0, [rbp-0x80]
    movaps xmm1, [rbp-0x70]
    movups [rdi], xmm0
    movups [rdi+16], xmm1
    add rsp, 0xa08
    pop r15
    pop r14
    pop r12
    pop rbp
    ret
.endm

.macro children name, original
.p2align 6
.global \name
\name:
    push rbp
    sub rsp, 0x200
    lea rbp, [rsp+0x100]
    mov rax, rdi
    lea r8, [rdi+64-96]
    mov r9d, 96
    mov r10, rsp
    lea r11, [rsp+0x20]
    lea rdx, [rdi+128]
    mov [r10+0x18], rdx
    lea rdx, [rdi+192-192]
    mov [r11+0x30], rdx
    mov ecx, 192
.if \original
    .incbin "children.bin"
.else
    .incbin "children_code.bin"
.endif
    mov rdi, rsi
    lea rsi, [rbp+0x80]
    mov ecx, 16
    rep movsq
    add rsp, 0x200
    pop rbp
    ret
.endm

bounds old_bounds, 1
bounds new_bounds, 0
children old_children, 1
children new_children, 0
half: .float 0.5
abs_mask: .long 0x7fffffff
.section .note.GNU-stack,"",@progbits

/* Original depth-first tree walk. Supply two roots, relative transform
 * and a result cursor. Replace the leaf callback with a recorder. Route
 * allocation calls to the test harness for trees deeper than the local stack. */
.text
.macro tree name, original
.p2align 6
.global \name
\name:
    push rbp
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 0xa48
    lea rbp, [rsp+0x100]
    mov r8, rdx
    mov r9, rcx
    mov rcx, rdi
    mov rdx, rsi
    mov dword ptr [rbp+0x930], 0
.Lstart\@:
    .incbin "tree.bin", 0x7f, 0xd6-0x7f
.if \original
    .incbin "tree.bin", 0xd6, 4
    .long half - . - 4
    .incbin "tree.bin", 0xde, 0x104-0xde
.endif
    overlap \original
    .incbin "tree.bin", 0x37f, 0x3b7-0x37f
    call allocate_pairs
    .incbin "tree.bin", 0x3bc, 0x3fe-0x3bc
    call free_pairs
    .incbin "tree.bin", 0x403, 0x465-0x403
.if \original
    .incbin "tree.bin", 0x465, 0x56c-0x465
.else
    .incbin "expand_code.bin"
.endif
    .incbin "tree.bin", 0x56c, 0x575-0x56c
    call .Lrecord
    .incbin "tree.bin", 0x57a, 0x580-0x57a
    .long half - . - 4
    .incbin "tree.bin", 0x584, 0x59d-0x584
    .if (. - .Lstart\@) != 0x59d-0x7f
    .error "Tree loop branch offsets changed"
    .endif
    test r8b, r8b
    jz 1f
    mov rcx, r14
    call free_pairs
1:  add rsp, 0xa48
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    pop rbp
    ret
.endm
.Lrecord:
    mov rax, [rcx]
    mov [rax], rdx
    mov [rax+8], r8
    add qword ptr [rcx], 16
    cmp byte ptr [rip+move_leaf], 0
    je 1f
    mov dword ptr [r8], 0x41800000
    mov dword ptr [r8+16], 0x41900000
1:  pxor xmm3, xmm3
    pxor xmm4, xmm4
    ret
tree old_tree, 1
tree new_tree, 0

.macro cached name, file
.p2align 6
.global \name
\name:
    push rbp
    sub rsp, 0x200
    lea rbp, [rsp+0x100]
    mov rax, rdi
    lea rcx, [rdi+64-96]
    mov edx, 96
    .incbin "\file"
    mov rdi, rsi
    lea rsi, [rbp+0x50]
    mov ecx, 8
    rep movsq
    add rsp, 0x200
    pop rbp
    ret
.endm
cached old_cached_a, 0xccb1af.bin
cached old_cached_b, 0xccb55c.bin
cached new_cached, cached_code.bin

.macro routine name
.p2align 6
.global \name
\name:
    .incbin "\name\().bin"
.endm
routine old_cee2a0
routine new_cee2a0
routine old_cee880
routine new_cee880

.macro residual name, file
.global \name
\name:
    push rbp
    sub rsp, 256
    lea rbp, [rsp+128]
    movaps xmm6, xmm1
    movaps xmm9, xmm1
    movss [rbp-0x69], xmm6
    .incbin "\file"
    movaps xmm0, xmm6
    add rsp, 256
    pop rbp
    ret
.endm
residual old_max, 0xcf29a4.bin
residual old_snapshot, 0xcf2bf5.bin
residual new_max, residual_code.bin

.macro islands name, file
.global \name
\name:
    xor edx, edx
    xor r8d, r8d
    xor r9d, r9d
    .incbin "\file"
    mov eax, edx
    ret
.endm
islands old_islands, 0xd4bab2.bin
/* Supply the same shadow space and stack alignment as the game. */
.global new_islands
new_islands:
    sub rsp, 40
    .incbin "islands_code.bin",0,3
    lea rax,[rip+prepare_islands]
    .incbin "islands_code.bin",13
    mov eax,edx
    add rsp,40
    ret

/* RCX and RSI both hold the world when the production loop starts.
 * Keep the output pointer in a nonvolatile register over the helper. */
.macro activation name, file, offset, replacement
.global \name
\name:
    push rbx
    push r12
    sub rsp, 40
    mov r12, rsi
    mov rsi, rdi
    mov rcx, rdi
    xor ebx, ebx
.if \replacement
    lea rax,[rip+activation_start]
    .incbin "\file",10,\offset-10
.else
    .incbin "\file",0,\offset
.endif
    .long .Lvisit - . - 4
    .incbin "\file", \offset+4
    mov rax, r12
    add rsp,40
    pop r12
    pop rbx
    ret
.endm
.Lvisit:
    mov [r12], rcx
    add r12, 8
    ret
activation old_activation, 0xcf89f1.bin, 0x39, 0
activation new_activation, activation_code.bin, 0x3c, 1
routine old_scatter
.global new_scatter
new_scatter:
    lea rax,[rip+scatter_islands]
    .incbin "scatter_code.bin",10

.text
/* Invoke both loop bodies with a test callback in place of the game's
 * bounds update. The wrapper reserves the Windows ABI shadow space. */
.macro walk name, original
.global \name
\name:
    push rbx
    push rsi
    push rdi
    sub rsp,32
    mov rbx,rdi
.if \original
    .incbin "0xcab984.bin",0,0x2d
    call record_update
    .incbin "0xcab984.bin",0x32
.else
    .incbin "update_code.bin",0,3
    lea rdx,[rip+record_update]
    lea rax,[rip+update_bounds]
    .incbin "update_code.bin",20
.endif
    add rsp,32
    pop rdi
    pop rsi
    pop rbx
    ret
.endm
walk old_update,1
walk new_update,0

/* Execute the game's small-hull support function with up to nine
 * vertices. The larger-hull branch calls an external game helper. */
.text
.Lminus_max: .long 0xff7fffff
.Lnegative: .long 0x80000000
.macro hull name, file
.p2align 5
.global \name
\name:
    .incbin "\file", 0, 0x41
    .long .Lminus_max - . - 4
    .incbin "\file", 0x45
.endm
hull old_hull, old_ca2ee0.bin
hull new_hull, new_ca2ee0.bin

.macro corner name, original
.global \name
\name:
    mov r10, rdi
    mov r8, rsi
.if \original
    .incbin "0xca3273.bin", 0, 0x12
    .long .Lnegative - . - 4
    .incbin "0xca3273.bin", 0x16
.else
    .incbin "corner_code.bin"
.endif
    ret
.endm
corner old_corner, 1
corner new_corner, 0

/* The harness supplies the two support results directly. Save both
 * the stack vectors and the scalar inputs of the next GJK step. */
.macro query name, axes, points
.global \name
\name:
    push rbx
    push rbp
    sub rsp, 0x208
    lea rbp, [rsp+0x100]
    mov rbx, rdi
    mov r11, rdx
    xor eax, eax
1:  movups xmm0, [rdi+rax]
    movaps [rbp+rax+0x60], xmm0
    add eax, 16
    cmp eax, 128
    jb 1b
    movss xmm12, [rip+.Lnegative]
    .incbin "\axes"
    movaps xmm0, [rbp-0x60]
    movaps xmm1, [rbp-0x70]
    movups [r11], xmm0
    movups [r11+16], xmm1
    movups xmm0, [rsi+16]
    movups xmm1, [rsi+32]
    movaps [rbp-0x30], xmm0
    movaps [rbp-0x20], xmm1
    .incbin "\points"
    movaps xmm0, [rbp-0x50]
    movaps xmm1, [rbp-0x10]
    movups [r11+32], xmm0
    movups [r11+48], xmm1
    movss [r11+64], xmm5
    movss [r11+68], xmm6
    movss [r11+72], xmm4
    movss [r11+76], xmm8
    movss [r11+80], xmm9
    movss [r11+84], xmm7
    add rsp, 0x208
    pop rbp
    pop rbx
    ret
.endm
query old_query, 0xcdecf1.bin, 0xcdee53.bin
query new_query, axes_code.bin, points_code.bin

/* Supply the initial support function's Win64 frame. The fourth
 * argument enables projection onto the XY plane. */
.macro initial name, original, difference
.global \name
\name:
    sub rsp, 0xf8
    mov rax, rsi
    mov [rsp+0xc0], rax
    mov [rsp+0xc8], ecx
    mov [rsp+0xd0], rdx
    lea rcx, [rdx+16]
    mov [rsp+0xd8], rcx
    lea rcx, [rdx+32]
    mov [rsp+0xe0], rcx
    mov rdx, rdi
    lea rsi, [rdi+64]
    mov r9, rsi
    xorps xmm8, xmm8
    movaps [rsp+0x20], xmm8
    movaps [rsp+0x30], xmm8
.if \original
    .incbin "0xcdd0ca.bin", 0, 0x78
    .long .Lnegative - . - 4
    .incbin "0xcdd0ca.bin", 0x7c
.else
    .incbin "initial_code.bin"
.endif
    mov rax, [rsp+0xc0]
    mov rcx, [rsp+0xd0]
    movups xmm1, [rax+16]
    movups xmm2, [rax+32]
    movaps [rsp+0x40], xmm1
    movaps [rsp+0x50], xmm2
    movaps xmm1, [rsp+0x20]
    movaps xmm2, [rsp+0x30]
    movups [rcx+48], xmm1
    movups [rcx+64], xmm2
    .incbin "\difference"
    add rsp, 0xf8
    ret
.endm
initial old_initial, 1, 0xcdd1e7.bin
initial new_initial, 0, difference_code.bin

.macro extents name, original
.global \name
\name:
    push rbp
    push rbx
    mov rbx, rsi
    mov rsi, rdx
    lea rbp, [rdx+16]
.if \original
    .incbin "0xcaf8e4.bin", 0, 4
    .long .Labsolute - . - 4
    .incbin "0xcaf8e4.bin", 8
.else
    .incbin "extents_code.bin"
.endif
    pop rbx
    pop rbp
    ret
.endm
.Labsolute: .long 0x7fffffff
extents old_extents, 1
extents new_extents, 0
