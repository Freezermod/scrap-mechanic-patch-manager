// Diagnostic build only. Clone the solver arrays after native setup, run
// each following pass with the original function, and compare before the
// game consumes the result. Mode 256 uses immutable order tables. The plan
// has already checked the empty callbacks, joint/row order and array sizes.
typedef struct NativeCheck {
    uint32_t sample, lanes, passes, budget;
    uint32_t body, normal, joint, friction, residual, signed_zero;
    _Alignas(16) Byte copy[];
} NativeCheck;

static void begin_check(PassState *state, void *solver, const void *info)
{
    static volatile LONG sequence;
    NativeCheck *c = state->check;
    if (!c) {
        LONG sample = InterlockedIncrement(&sequence);
        if ((sample & 31) != 1) return;
        size_t bytes = 0x180;
        for (unsigned k = 0; k < 4; ++k)
            bytes += word(solver, 12+32*k) * (k ? 192 : 256);
        c = calloc(1, sizeof *c + bytes);
        if (!c) return;
        state->check = c;
        c->sample = (uint32_t)sample;
        c->lanes = 1 + state->helpers;
        c->budget = word(info, INFO_ITERATIONS);
        memcpy(c->copy, solver, 0x178);
        Byte *next = c->copy + 0x180;
        for (unsigned k = 0; k < 4; ++k) {
            size_t size = word(solver, 12+32*k) * (k ? 192 : 256);
            if (size) memcpy(next, pointer(solver, 24+32*k), size);
            memcpy(c->copy + 24+32*k, &next, sizeof next);
            next += size;
        }
    }
}

static void compare_native(NativeCheck *c, void *solver, int iteration,
                           void **bodies, int nb, void **manifolds, int nm,
                           void **joints, const void *info, void *debug, float result)
{
    if (!c) return;
    float expected = original_pass(c->copy, iteration, bodies, nb, manifolds, nm,
                                   joints, 0, info, debug);
    uint32_t *counts[] = {&c->body, &c->normal, &c->joint, &c->friction};
    for (unsigned k = 0; k < 4; ++k) {
        Byte *a = pointer(solver, 24+32*k), *b = pointer(c->copy, 24+32*k);
        size_t size = word(solver, 12+32*k) * (k ? 192 : 256);
        if (!size || !memcmp(a, b, size)) continue;
        for (size_t i = 0; i < size; i += 4) {
            uint32_t x = word(a, i), y = word(b, i);
            if (x == y) continue;
            ++*counts[k];
            if (!((x | y) & 0x7fffffff)) ++c->signed_zero;
        }
    }
    c->residual += word(&result, 0) != word(&expected, 0);
    ++c->passes;
}

static void close_check(NativeCheck *c)
{
    if (!c) return;
    HANDLE out = CreateFileW(L"bullet-native-check.bin", FILE_APPEND_DATA,
        FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (out != INVALID_HANDLE_VALUE) {
        DWORD written;
        WriteFile(out, c, 10*sizeof(uint32_t), &written, NULL);
        CloseHandle(out);
    }
    free(c);
}
