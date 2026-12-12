#define _POSIX_C_SOURCE 200809L
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <xmmintrin.h>

typedef struct {
    float row[4][4];
} Transform;
typedef struct {
    float lo[4], hi[4];
} Box;
typedef struct {
    Transform frame;
    Box a, b;
    float margin, pad[3];
} Pair;
typedef struct {
    Transform a, b, c, d;
} Bodies;
extern int old_bounds(const Pair *, Box *), new_bounds(const Pair *, Box *);
extern void old_children(const Bodies *, Transform *), new_children(const Bodies *, Transform *);

static uint32_t seed = 2818381;
static float sample(void)
{
    seed ^= seed << 13;
    seed ^= seed >> 17;
    seed ^= seed << 5;
    return (int32_t)seed * 0x1p-31f;
}

static void transform(Transform *m, int n)
{
    for (int i = 0; i < 4; i++) {
        for (int k = 0; k < 3; k++)
            m->row[i][k] = i == 3 ? sample() * 32 : sample();
        m->row[i][3] = NAN; // Padding must never contribute.
    }
    if (n % 3 == 0) {
        float a = n % 6 ? sample() * 3.14f : 0;
        *m = (Transform){{{cosf(a), -sinf(a)}, {sinf(a), cosf(a)}, {0, 0, 1}, {0, 0, 0}}};
    }
}

static void box(Box *b)
{
    for (int k = 0; k < 3; k++) {
        b->lo[k] = sample() * 20;
        b->hi[k] = b->lo[k] + fabsf(sample()) * 20;
    }
    b->lo[3] = b->hi[3] = 0;
}

enum { COUNT = 128, RUNS = 11, REPS = 1000000 };
_Alignas(16) static Pair pairs[COUNT];
static Bodies bodies[COUNT];
static double now(void);
static int order(const void *, const void *);
#include "solver.h"
#include "parallel.h"

static void compare(int n)
{
    Pair *p = &pairs[n % COUNT];
    Bodies *b = &bodies[n % COUNT];
    transform(&p->frame, n);
    box(&p->a);
    box(&p->b);
    p->margin = (n & 1) ? fabsf(sample()) : 0;
    if (n % 6 == 0) {
        int k = (n / 6) % 3;
        p->a = (Box){{-1, -1, -1}, {1, 1, 1}};
        p->b = p->a;
        p->b.lo[k] = n % 12 == 0 ? 1 : nextafterf(1, 2);
        p->b.hi[k] = p->b.lo[k];
        if (n % 24 == 0)
            p->a.lo[0] = -0.0f;
    }
    Box x, y;
    int a = old_bounds(p, &x), c = new_bounds(p, &y);
    if (a != c || memcmp(&x, &y, sizeof x) || (n % 6 == 0 && a != (n % 12 != 0))) {
        fprintf(stderr, "Bounds or branch mismatch at %d (%d vs %d)\n", n, a, c);
        exit(1);
    }
    transform(&b->a, n);
    transform(&b->b, n + 1);
    transform(&b->c, n + 2);
    transform(&b->d, n + 3);
    Transform u[2], v[2];
    check_extra(n, b);
    old_children(b, u);
    new_children(b, v);
    if (memcmp(u, v, sizeof u)) {
        fprintf(stderr, "Child transform mismatch at %d\n", n);
        exit(1);
    }
}

static double now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e9 + t.tv_nsec;
}

static int order(const void *a, const void *b)
{
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

#include "scene.h"
#include "update.h"
#include "support.h"

int main(void)
{
    check_support();
    check_lists();
    check_updates();
    check_scatter();
    check_parallel();
    check_searches();
    if (__builtin_cpu_supports("avx") && __builtin_cpu_supports("fma")) {
        for (int i = 0; i < 250000; i++)
            check_solver(i);
        puts("2,000,000 solver row updates matched bitwise.");
        benchmark_rows();
    } else
        puts("AVX/FMA comparison skipped.");
    unsigned flags = _mm_getcsr();
    for (int mode = 0; mode < 2; mode++) {
        _mm_setcsr(mode ? flags | 0x8040 : flags & ~0x8040);
        for (int n = 0; n < 500000; n++)
            compare(n);
    }
    _mm_setcsr(flags);
    puts("1,000,000 cases matched for transforms, bounds, overlap and residual maxima.");
    double times[4][RUNS];
    Box box_out;
    Transform out[2];
    for (int run = 0; run < RUNS; run++) {
        for (int i = 0; i < 4; i++) {
            int which = i ^ (run & 1);
            double start = now();
            switch (which) {
            case 0:
                for (int n = 0; n < REPS; n++)
                    old_bounds(&pairs[n % COUNT], &box_out);
                break;
            case 1:
                for (int n = 0; n < REPS; n++)
                    new_bounds(&pairs[n % COUNT], &box_out);
                break;
            case 2:
                for (int n = 0; n < REPS; n++)
                    old_children(&bodies[n % COUNT], out);
                break;
            case 3:
                for (int n = 0; n < REPS; n++)
                    new_children(&bodies[n % COUNT], out);
                break;
            }
            times[which][run] = (now() - start) / REPS;
        }
    }
    benchmark_scene();
    benchmark_updates();
    benchmark_support();
    for (int i = 0; i < 4; i++)
        qsort(times[i], RUNS, sizeof(double), order);
    for (int i = 0; i < 4; i += 2)
        printf("%s median ns per call including wrapper: %.2f -> %.2f\n", i ? "Children" : "Bounds",
               times[i][RUNS / 2], times[i + 1][RUNS / 2]);
}
