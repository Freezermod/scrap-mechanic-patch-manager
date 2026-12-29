// Compare complete updates to the verified game functions linked by replay.py.
// Finite inputs include negative zero, subnormals, equality at either limit,
// a shared endpoint, and extra data in the fourth component of each vector.
#include <immintrin.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef unsigned char Byte;
typedef struct { Byte *a, *b, *row, *normal; } RowTask;
static uint32_t word(const Byte *base, unsigned i)
{
    uint32_t v;
    memcpy(&v, base+i, 4);
    return v;
}
#include "../runtime/inline_rows.h"
extern float __attribute__((ms_abi)) generic_row(void *, void *, void *);
extern float __attribute__((ms_abi)) contact_row(void *, void *, void *);

typedef struct {
    _Alignas(16) Byte bodies[2][256], row[192];
} Sample;

static uint32_t seed = 291;
static float value(void)
{
    seed ^= seed << 13;
    seed ^= seed >> 17;
    seed ^= seed << 5;
    switch (seed & 15) {
    case 0: return 0.0f;
    case 1: return -0.0f;
    case 2: return 0x1p-140f;
    default: return (int32_t)seed * 0x1p-30f;
    }
}

static void put(Byte *p, float v) { memcpy(p, &v, 4); }

int main(void)
{
    if (!__builtin_cpu_supports("fma") || !__builtin_cpu_supports("sse4.1")) return 1;
    unsigned saved = _mm_getcsr();
    for (unsigned mode = 0; mode < 8; ++mode) {
        _mm_setcsr(0x1f80 | ((mode & 3) << 13) | (mode >= 4 ? 0x8040 : 0));
        for (unsigned i = 0; i < 32768; ++i) {
            Sample a, b;
            for (unsigned j = 0; j < sizeof a; j += 4) put((Byte *)&a+j, value());
            put(a.row+0x84, 0.25f + (i%17)*0.125f);
            put(a.row+0x90, -0.5f);
            put(a.row+0x94, 0.5f);
            if (i & 2) {
                memset(a.row, 0, 0x40);
                memset(a.row+0x70, 0, 16);
                put(a.row+0x88, (i & 4) ? 0.5f : -0.5f);
            }
            if (i & 8) {
                put(a.row+0x90, -0.0f);
                put(a.row+0x94, 0.0f);
            }
            uint32_t passes = 2;
            memcpy(a.row+0xa8, &passes, 4);
            b = a;
            unsigned second = i % 23 != 0;
            float v = (i & 1) ? generic_row(a.bodies[0], a.bodies[second], a.row)
                              : contact_row(a.bodies[0], a.bodies[second], a.row);
            float expected = v*v;
            RowTask task = {b.bodies[0], b.bodies[second], b.row, (i & 1) ? b.row : NULL};
            float peak = solve_inline(&task, 1, 0, 1);
            if (memcmp(&peak, &expected, 4) || memcmp(&a, &b, sizeof a)) {
                fprintf(stderr, "Row comparison failed at mode %u sample %u\n", mode, i);
                return 1;
            }
        }
    }
    _mm_setcsr(saved);
    fprintf(stderr, "262144 inline row comparisons passed.\n");
}
