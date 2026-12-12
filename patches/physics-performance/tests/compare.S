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
    .incbin "packed.bin", 0, 0x27b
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
    overlap \original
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
    .incbin "packed.bin", 0x27b, 0x641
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
 * and a result cursor. Replace the leaf callback with a recorder. Trees
 * are six levels deep, so the 128-entry stack cannot require growth. */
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
    .incbin "tree.bin", 0x7f, 0xda-0x7f
    .long half - . - 4
    .incbin "tree.bin", 0xde, 0x104-0xde
    overlap \original
    .incbin "tree.bin", 0x37f, 0x38e-0x37f
    ud2
    .fill 0x465-0x38e-2, 1, 0xcc
    .incbin "tree.bin", 0x465, 0x575-0x465
    call .Lrecord
    .incbin "tree.bin", 0x57a, 0x580-0x57a
    .long half - . - 4
    .incbin "tree.bin", 0x584, 0x59d-0x584
    .if (. - .Lstart\@) != 0x59d-0x7f
    .error "Tree loop branch offsets changed"
    .endif
    add rsp, 0xa48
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
    ret
tree old_tree, 1
tree new_tree, 0
