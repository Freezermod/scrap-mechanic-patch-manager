/* Use the verified function from the user's game, with just its four calls
 * to the aligned allocator and deallocator relocated to the test harness. */
.text
.macro traversal name file
.p2align 6
.globl \name
\name:
    .incbin "\file", 0, 0x74
    call alloc_pairs
    .incbin "\file", 0x79, 0xb6-0x79
    call free_pairs
    .incbin "\file", 0xbb, 0x16a-0xbb
    call alloc_pairs
    .incbin "\file", 0x16f, 0x1b8-0x16f
    call free_pairs
    .incbin "\file", 0x1bd, 0x435-0x1bd
.endm
traversal original, old_cad1b0.bin
traversal preview, new_cad1b0.bin
.section .note.GNU-stack,"",@progbits
