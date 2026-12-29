/* Compare against the verified game routine in an isolated Linux process.
 * Keep its stack and vector operations. Supply local memory allocation and
 * a local cookie for external references. Tests preallocate all outputs. */
.intel_syntax noprefix
.text
.p2align 4
.Lcookie:
    .quad 0x11335577
.Lcheck:
    cmp rcx, [rip+.Lcookie]
    jne abort
    ret
.p2align 4
.global native_query
native_query:
.macro original from, to
    .if (. - native_query) != \from
    .error "Query layout changed"
    .endif
    .incbin "query.bin", \from, \to - \from
.endm
    original 0, 0x37
    mov rax, [rip+.Lcookie]
    original 0x3e, 0x138
    call query_alloc
    original 0x13d, 0x17e
    call query_free
    original 0x183, 0x1e7
    call query_alloc
    original 0x1ec, 0x22e
    call query_free
    original 0x233, 0x287
    call abort
    original 0x28c, 0x2a1
    call query_free
    original 0x2a6, 0x2c8
    call .Lcheck
    original 0x2cd, 0x2f8
.section .note.GNU-stack,"",@progbits
