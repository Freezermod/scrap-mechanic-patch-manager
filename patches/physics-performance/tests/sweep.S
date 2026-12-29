/* Use the complete verified Win64 traversal. Replace external calls with
 * local test helpers, keeping the original relative branches intact. */
.text
.macro walk name, file
.p2align 6
.globl \name
\name:
    .incbin "\file", 0, 0x19
    .long cookie - . - 4
    .incbin "\file", 0x1d, 0x9b-0x1d
    call allocate_nodes
    .incbin "\file", 0xa0, 0xd3-0xa0
    call release_nodes
    .incbin "\file", 0xd8, 0x160-0xd8
    call clear_nodes
    .incbin "\file", 0x165, 0x3d1-0x165
    call allocate_nodes
    .incbin "\file", 0x3d6, 0x411-0x3d6
    call release_nodes
    .incbin "\file", 0x416, 0x482-0x416
    call clear_nodes
    .incbin "\file", 0x487, 0x533-0x487
    call visit
    .incbin "\file", 0x538, 0x592-0x538
    call check_cookie
    .incbin "\file", 0x597
.endm
walk original, old_ca4e90.bin
walk preview, new_ca4e90.bin
/* The address is used solely for pointer equality, never dereferenced. */
.globl sensor_table
.set sensor_table, preview + (0xfcb858 - 0xca4e90)
.section .note.GNU-stack,"",@progbits
