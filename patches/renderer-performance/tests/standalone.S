.text
.p2align 5
.globl native
native:
.incbin "original_standalone.bin"
.p2align 5
.globl fast
fast:
.incbin "patched_standalone.bin"
.section .note.GNU-stack,"",@progbits
