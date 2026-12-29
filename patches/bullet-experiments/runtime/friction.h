#ifndef BULLET_FRICTION_H
#define BULLET_FRICTION_H

// Mode 256 in 0.7.3.776 uses independent index arrays. Each friction row
// refers to the original normal row by index, so never move the rows themselves.
static void prepare_indices(PassState *state, void *solver)
{
    const uint32_t n = word(solver, 0x2c);
    if (n < 128 || n > 32768 || word(solver, 0x6c) != n || word(solver, 0x8c) ||
        word(solver, 0xac) < n || word(solver, 0xec) < n) return;
    const Byte *normal = pointer(solver, 0xb8), *friction = pointer(solver, 0xf8);
    const Byte *rows = pointer(solver, 0x78);
    if (!normal || !friction || !rows || !pointer(solver, 0x38)) return;
    for (uint32_t i = 0; i < n; ++i) {
        if (word(normal, 4*i) != i || word(friction, 4*i) != i ||
            word(rows, 0xc0*i + 0xac) != i) return;
    }
    state->indices = HeapAlloc(GetProcessHeap(), 0, n * sizeof(uint32_t));
    if (state->indices) state->size = n;
}

// A Coulomb interval [-mu*N, mu*N] is always zero for mu == 0.
// After one native pass, a zero accumulator cannot change the velocity.
// Keep all four lanes if any still needs an impulse correction.
static BOOL zero_friction(const Byte *row)
{
    const uint32_t diagonal = word(row, 0x84);
    if (word(row, 0x80) != 0 || diagonal < 0x00800000 || diagonal >= 0x7f800000)
        return FALSE;
    for (int lane = 0; lane < 4; ++lane)
        if (word(row, 0x70 + 4*lane) & 0x7fffffff) return FALSE;
    return TRUE;
}

static void prepare_friction(PassState *state, void *solver)
{
    prepare_indices(state, solver);
    const Byte *rows = pointer(solver, 0x78);
    for (uint32_t i = 0; i < state->size; ++i) {
        if (!zero_friction(rows + i * 0xc0)) state->indices[state->kept++] = i;
    }
}

#endif
