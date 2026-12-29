#ifndef BULLET_INLINE_ROWS_H
#define BULLET_INLINE_ROWS_H
#include <immintrin.h>

// Used only after the game has selected its AVX/FMA row functions.
// Keep the multiply and subtraction separate before the two fused steps.
#define ROW_TARGET __attribute__((target("avx,fma,sse4.1")))
#define LOAD(p) _mm_loadu_ps((const float *)(p))
#define SAVE(p,v) _mm_storeu_ps((float *)(p), (v))
#define BROADCAST(p) _mm_broadcast_ss((const float *)(p))
static inline ROW_TARGET float update_row(Byte *a, Byte *b, Byte *r, int bounded)
{
    __m128 dir_a = LOAD(r+0x10), dir_b = LOAD(r+0x30);
    __m128 va = _mm_add_ps(_mm_dp_ps(LOAD(r), LOAD(a+0x50), 0x7f),
                           _mm_dp_ps(dir_a, LOAD(a+0x40), 0x7f));
    __m128 vb = _mm_add_ps(_mm_dp_ps(LOAD(r+0x20), LOAD(b+0x50), 0x7f),
                           _mm_dp_ps(dir_b, LOAD(b+0x40), 0x7f));
    __m128 prior = LOAD(r+0x70), diag = BROADCAST(r+0x84);
    __m128 delta = _mm_sub_ps(BROADCAST(r+0x88), _mm_mul_ps(BROADCAST(r+0x8c), BROADCAST(r+0x70)));
    delta = _mm_fnmadd_ps(va, diag, delta);
    delta = _mm_fnmadd_ps(vb, diag, delta);

    // A normal contact only has a lower bound. Equality takes the bound
    // branch, including the sign of zero. The lower bound has precedence.
    __m128 lo = BROADCAST(r+0x90), next = _mm_add_ps(prior, delta);
    __m128 above = _mm_cmplt_ps(lo, next);
    if (bounded) {
        __m128 hi = BROADCAST(r+0x94), below = _mm_cmplt_ps(next, hi);
        delta = _mm_blendv_ps(_mm_sub_ps(hi, prior), delta, below);
        next = _mm_blendv_ps(hi, next, below);
    }
    delta = _mm_blendv_ps(_mm_sub_ps(lo, prior), delta, above);
    SAVE(r+0x70, _mm_blendv_ps(lo, next, above));
    SAVE(a+0x40, _mm_fmadd_ps(_mm_mul_ps(dir_a, LOAD(a+0x80)), delta, LOAD(a+0x40)));
    SAVE(a+0x50, _mm_fmadd_ps(LOAD(r+0x40), delta, LOAD(a+0x50)));
    SAVE(b+0x40, _mm_fmadd_ps(_mm_mul_ps(LOAD(b+0x80), dir_b), delta, LOAD(b+0x40)));
    SAVE(b+0x50, _mm_fmadd_ps(LOAD(r+0x50), delta, LOAD(b+0x50)));
    return _mm_cvtss_f32(_mm_div_ss(delta, diag));
}
#undef SAVE
#undef LOAD
#undef BROADCAST

// plan_rows emits joints, contacts, then friction in each slot.
static ROW_TARGET float solve_inline(const RowTask *rows, int iteration, unsigned i, unsigned end)
{
    float peak = 0;
    for (; i < end && rows[i].normal == rows[i].row; ++i) {
        const RowTask *t = rows + i;
        if (iteration >= (int)word(t->row, 0xa8)) continue;
        float v = update_row(t->a, t->b, t->row, 1);
        if (v*v > peak) peak = v*v;
    }
    for (; i < end && !rows[i].normal; ++i) {
        const RowTask *t = rows + i;
        float v = update_row(t->a, t->b, t->row, 0);
        if (v*v > peak) peak = v*v;
    }
    for (; i < end; ++i) {
        const RowTask *t = rows + i;
        float n, mu;
        memcpy(&n, t->normal + 0x70, 4);
        if (!(n > 0)) continue;
        memcpy(&mu, t->row + 0x80, 4);
        float hi = n * mu, lo = -hi;
        memcpy(t->row + 0x90, &lo, 4);
        memcpy(t->row + 0x94, &hi, 4);
        float v = update_row(t->a, t->b, t->row, 1);
        if (v*v > peak) peak = v*v;
    }
    return peak;
}
#undef ROW_TARGET
#endif
