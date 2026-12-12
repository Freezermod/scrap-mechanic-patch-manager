/* Scrap Mechanic 0.7.3.776, x64. Both spans run in the game's frame update.
 * Keep these blocks free of DLL-relative references. The game owns the stack,
 * fixed timestep (xmm2), accumulator (xmm0) and player state (rcx). */
.intel_syntax noprefix
.section .rdata,"dr"
.global sync_ticks, sync_ticks_end, sync_inputs, sync_inputs_end

sync_ticks:
    xor edx, edx
.Lstep:
    inc edx
    subss xmm0, xmm2
    comiss xmm0, xmm2
    jb .Ldone
    cmp edx, 2
    jb .Lstep
    ja .Ldone
    /* The same server pointer selects the host path just below this block. */
    cmp QWORD PTR [rdi + 0x120], 0
    je .Lstep
.Ldone:
    mov [rcx + 0x318], edx
    add [rcx + 0x30c], edx
    mov eax, [rcx + 0x30c]
    /* Publish the new game tick at the original RIP-relative destination. */
    .byte 0x89, 0x05
    .long 0x126763c - (0x42e3be + (. - sync_ticks) + 4)
    movaps xmm1, xmm0
    movss [rcx + 0x310], xmm0
sync_ticks_end:

/* The stock guest path sends at most the last two ticks. Keep its one-send
 * fallback for a changed tick with count zero, and send in ascending order. */
sync_inputs:
    test ebx, ebx
    jne .Lsend
    inc ebx
.Lsend:
    lea edx, [rsi + 1]
    sub edx, ebx
    mov rcx, [rdi + 0x130]
    .byte 0xe8
    .long 0x405600 - (0x42e573 + (. - sync_inputs) + 4)
    dec ebx
    jne .Lsend
sync_inputs_end:
