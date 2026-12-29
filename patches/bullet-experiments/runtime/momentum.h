// Predictor for large articulated groups. Sample only this solve. Never reuse
// impulses across frames. The native passes before and after it stay intact.
#include <immintrin.h>
#include <math.h>

static float row_float(const Byte *row, size_t offset)
{
    float v;
    memcpy(&v, row + offset, sizeof v);
    return v;
}

static inline __m128 load_vector(const Byte *p)
{
    return _mm_loadu_ps((const float *)p);
}

// The verified native kernels also require FMA. Use the same four velocity
// updates as a native row so an impulse correction affects both bodies.
__attribute__((target("fma")))
static void advance_impulses(RowPlan *p, float *history, int iteration, int budget)
{
    if (iteration < 20 || iteration > budget - 20 || iteration % 5) return;
    float gain = budget == 150 ? 0.5f : 0.9375f;
    const uint32_t total = p->nj + 2*p->nc;
    for (uint32_t i = 0; i < total; ++i) {
        Byte *row = task_row(p, i);
        float current = row_float(row, 0x70);
        if (iteration == 20) {
            history[i] = current;
            continue;
        }
        if (history[i] == current) continue;
        float next = current + gain * (current - history[i]);
        history[i] = current;
        if (!isfinite(next)) continue;
        if (i < p->nj) {
            if (word(row, 0xa8) != (uint32_t)budget) continue;
            const float lo = row_float(row, 0x90), hi = row_float(row, 0x94);
            if (!(lo <= hi)) continue;
            if (next < lo) next = lo;
            if (next > hi) next = hi;
        } else if (i < p->nj + p->nc) {
            const float lo = row_float(row, 0x90);
            if (next < lo) next = lo;
        } else {
            Byte *normal = p->contacts + (i - p->nj - p->nc)*0xc0;
            float limit = row_float(normal, 0x70) * row_float(row, 0x80);
            if (!(limit > 0)) continue;
            if (next < -limit) next = -limit;
            if (next > limit) next = limit;
        }
        if (next == current || !isfinite(next - current)) continue;
        __m128 impulse = _mm_set1_ps(current);
        if (_mm_movemask_ps(_mm_cmpeq_ps(impulse, load_vector(row + 0x70))) != 15) continue;
        history[i] = next;
        _mm_storeu_ps((float *)(row + 0x70), _mm_set1_ps(next));
        __m128 delta = _mm_set1_ps(next - current);
        for (unsigned side = 0; side < 2; ++side) {
            Byte *body = p->bodies + 256*word(row, 0xb0 + 4*side);
            __m128 linear = _mm_mul_ps(load_vector(row + 0x10 + 32*side), load_vector(body + 0x80));
            __m128 angular = load_vector(row + 0x40 + 16*side);
            _mm_storeu_ps((float *)(body + 0x40), _mm_fmadd_ps(linear, delta, load_vector(body + 0x40)));
            _mm_storeu_ps((float *)(body + 0x50), _mm_fmadd_ps(angular, delta, load_vector(body + 0x50)));
        }
    }
}
