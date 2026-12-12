/* Run the game's unmodified and patched instructions on local inputs.
 * Linux SysV wrapper around the Windows leaf function and the inline
 * test. For the latter, turn the two branch destinations into booleans. */
.intel_syntax noprefix
.text
.macro sphere name, file
.p2align 6
.global \name
\name:
    mov rcx, rdi
    lea rdx, [rsi+24]
    .incbin "\file"
.endm
.macro mesh name, file
.p2align 6
.global \name
\name:
    push r13
    mov r13, rdi
    mov rdx, rsi
.Lstart\@:
    .incbin "\file"
    .if (. - .Lstart\@) != 0x52
    .error "Mesh fallthrough changed"
    .endif
    mov eax, 1
    pop r13
    ret
    .org .Lstart\@ + 0xd0, 0xcc
    xor eax, eax
    pop r13
    ret
.endm
sphere old_sphere, original_sphere.bin
sphere new_sphere, patched_sphere.bin
mesh old_mesh, original_mesh.bin
mesh new_mesh, patched_mesh.bin
/* Set up the registers at the start of the nonempty group loop.
 * The local test binary includes the original queue append. */
.macro check name,bin
.global \name
\name:
    push rbx
    push r14
    push rsi
    mov rbx,rsi
    mov r11,rdx
    mov rsi,rcx
    mov r14,r8
    xor r10d,r10d
    mov ecx,[r11]
    xorps xmm3,xmm3
    .incbin "\bin"
    pop rsi
    pop r14
    pop rbx
    ret
.endm
check old_batch,original_batch.bin
check new_batch,patched_batch.bin
.section .note.GNU-stack,"",@progbits
