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
    // Each Jacobian stores angular then linear terms. Pair each half with
    // the corresponding velocity. VDPPS still computes two separate dot
    // products per body and ignores the fourth component of each half.
    __m256 ja = _mm256_loadu_ps((const float *)r);
    __m256 jb = _mm256_loadu_ps((const float *)(r+0x20));
    __m128 dir_a = _mm256_extractf128_ps(ja, 1), dir_b = _mm256_extractf128_ps(jb, 1);

    __m256 qa = _mm256_dp_ps(ja,
        _mm256_loadu2_m128((const float *)(a+0x40), (const float *)(a+0x50)), 0x7f);
    __m256 qb = _mm256_dp_ps(jb,
        _mm256_loadu2_m128((const float *)(b+0x40), (const float *)(b+0x50)), 0x7f);
    __m128 va = _mm_add_ps(_mm256_castps256_ps128(qa), _mm256_extractf128_ps(qa, 1));
    __m128 vb = _mm_add_ps(_mm256_castps256_ps128(qb), _mm256_extractf128_ps(qb, 1));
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
        // Most articulated rows stay inside both bounds. Only omit the
        // blends when every lane would select its own unchanged value.
        if (__builtin_expect(_mm_movemask_ps(_mm_and_ps(above, below)) != 15, 0)) {
            delta = _mm_blendv_ps(_mm_sub_ps(hi, prior), delta, below);
            next = _mm_blendv_ps(hi, next, below);
            delta = _mm_blendv_ps(_mm_sub_ps(lo, prior), delta, above);
            next = _mm_blendv_ps(lo, next, above);
        }
    } else {
        delta = _mm_blendv_ps(_mm_sub_ps(lo, prior), delta, above);
        next = _mm_blendv_ps(lo, next, above);
    }
    SAVE(r+0x70, next);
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
