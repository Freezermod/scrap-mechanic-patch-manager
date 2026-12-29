#include <float.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <xmmintrin.h>

static uint32_t state = 1234;
static uint32_t pick(void) {
    state ^= state << 13;
    state ^= state >> 17;
    return state ^= state << 5;
}
static float randf(void) { return ((int)(pick() % 201) - 100) * 0.125f; }
// Include arbitrary IEEE-754 values, including infinities and NaNs.
static float random_bits(void) {
    uint32_t a = pick();
    float f;
    memcpy(&f, &a, 4);
    return f;
}

enum { N = 2048 };
typedef struct {
    unsigned n, pad[9];
    float *spheres, *bounds;
} group;
typedef struct {
    void *pad[4];
    uint64_t *items;
    unsigned count, limit;
} queue;
typedef void Check(void **, float *, group *, long, long);
extern Check old_batch, new_batch;
static float spheres[N * 4], boxes[N * 6], planes[24];
static uint64_t out[2][N];
static group objects = {N, {0}, spheres, boxes};
static queue queues[2];

// The original code writes a packed identifier for each accepted object.
// Keep the actual queue format so the comparison checks ordering as well.
static int run(int j, int k) {
    queues[j] = (queue){{0}, out[j], 0, N};
    void *ctx[2] = {0, queues + j};
    (j ? new_batch : old_batch)(ctx, planes, &objects, k, k % 16384);
    return queues[j].count;
}

static double now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

// Exercise unordered products in either operand, opposite infinities,
// overflow and subnormal boundaries. Repeat a plane in every lane so a
// different plane cannot mask an error by rejecting the same box.
static int extreme_boxes(void) {
    const float values[] = {NAN, INFINITY, -INFINITY, FLT_MAX, -FLT_MAX,
                            -FLT_TRUE_MIN, 0, FLT_TRUE_MIN, 1};
    const float cases[][4] = {{1,1,1,0}, {1,-1,1,-1}, {2,2,-2,1}, {0,1,1,0}};
    const unsigned radix = sizeof values / sizeof *values;
    unsigned combinations = 1, total = 0;
    for (int i = 0; i < 6; i++) combinations *= radix;
    memset(spheres, 0, sizeof spheres);
    for (int i = 0; i < N; i++) spheres[4 * i + 3] = -1000;
    unsigned csr = _mm_getcsr();
    for (unsigned mode = 0; mode < 2; mode++) {
        // With and without flush-to-zero and denormals-are-zero.
        _mm_setcsr((csr & ~0x8040u) | (mode * 0x8040u));
        for (unsigned test = 0; test < sizeof cases / sizeof *cases; test++) {
            for (int k = 0; k < 6; k++)
                memcpy(planes + 4 * k, cases[test], sizeof cases[test]);
            for (unsigned base = 0; base < combinations; base += N) {
                objects.n = combinations - base < N ? combinations - base : N;
                for (unsigned k = 0; k < objects.n; k++) {
                    unsigned bits = base + k;
                    for (int a = 0; a < 6; a++, bits /= radix)
                        boxes[k * 6 + a] = values[bits % radix];
                }
                int count = run(0, test);
                if (run(1, test) != count || memcmp(out[0], out[1], count * sizeof out[0][0])) {
                    fprintf(stderr, "Extreme box mismatch at mode %u, case %u, base %u\n",
                            mode, test, base);
                    _mm_setcsr(csr);
                    return 1;
                }
                total += objects.n;
            }
        }
    }
    _mm_setcsr(csr);
    printf("Matched %u extreme boxes.\n", total);
    return 0;
}

int main(void) {
    long total = 0, kept = 0;
    // Mix normal and extreme coordinates, early exits and exact plane ties.
    for (int i = 0; i < 4500; i++) {
        objects.n = i % 2 ? N : 1 + pick() % N;
        for (int l = 0; l < 24; l++)
            planes[l] = i % 10 == 3 ? random_bits() : randf();
        if (i % 3 == 0) {
            memset(planes, 0, sizeof planes);
            for (int k = 0; k < 6; k++) {
                planes[k * 4 + k / 2] = (k & 1) ? -1 : 1;
                planes[k * 4 + 3] = i % 9 == 0 ? 0 : 6;
            }
        }
        for (unsigned k = 0; k < objects.n; k++) {
            for (int a = 0; a < 6; a++)
                boxes[k * 6 + a] = i % 10 == 2 ? random_bits() : randf();
            for (int a = 0; a < 4; a++)
                spheres[k * 4 + a] = i % 10 == 4 ? random_bits() : randf();
            if (i % 2 == 0) {
                memset(spheres + k * 4, 0, 16);
                spheres[k * 4 + 3] = -1000;
            }
            if (i % 12 == 0) {
                memset(boxes + k * 6, 0, 24);
                boxes[k * 6 + 2] = boxes[k * 6 + 5] =
                    k % 3 == 0 ? 0 : nextafterf(0, k % 3 == 1 ? 1 : -1);
            }
        }
        int n = run(0, i);
        int m = run(1, i);
        if (n != m || memcmp(out[0], out[1], n * sizeof out[0][0])) {
            fprintf(stderr, "Batch %d mismatch, original %d, patched %d\n", i, n, m);
            return 1;
        }
        total += objects.n;
        kept += n;
    }
    printf("Batch visibility matched %ld objects, kept %ld\n", total, kept);
    // Check every plane with all but one corner outside. Also exercise
    // boundaries and non-finite values in a single-object group.
    objects.n = 1;
    memset(spheres, 0, sizeof spheres);
    spheres[3] = -1000;
    const float values[] = {0, nextafterf(0, -1), nextafterf(0, 1), NAN, INFINITY, -INFINITY};
    for (int plane = 0; plane < 6; ++plane) {
        memset(planes, 0, sizeof planes);
        planes[4 * plane] = planes[4 * plane + 1] = planes[4 * plane + 2] = 1;
        for (int corner = 0; corner < 8; ++corner) {
            for (size_t i = 0; i < sizeof values / sizeof *values; ++i) {
                for (int axis = 0; axis < 3; ++axis) {
                    int selected = (corner >> axis) & 1;
                    boxes[axis + selected * 3] = axis == 0 ? values[i] : 0;
                    boxes[axis + (1 - selected) * 3] = -1;
                }
                int expected = run(0, plane);
                if (run(1, plane) != expected) {
                    fprintf(stderr, "Mismatch on plane %d, corner %d, case %zu\n", plane, corner,
                            i);
                    return 1;
                }
            }
        }
    }
    puts("All 288 single-corner comparisons matched.");
    if (extreme_boxes()) return 1;
    objects.n = N;
    memset(planes, 0, sizeof planes);
    for (int k = 0; k < 6; k++) {
        planes[k * 4 + k / 2] = (k & 1) ? -1 : 1;
        planes[k * 4 + 3] = 7;
    }
    for (int f = 0; f < 3; f++) {
        for (int k = 0; k < N; k++) {
            for (int a = 0; a < 6; a++)
                boxes[k * 6 + a] = randf() * (f == 2 ? 0.25 : 1);
            for (int a = 0; a < 4; a++)
                spheres[k * 4 + a] = f == 0 ? randf() : 0;
        }
        for (int j = 0; j < 2; j++) {
            double start = now();
            int n = 0;
            for (int k = 0; k < 5000; k++)
                n += run(j, k);
            printf("Scene %d, %s, %d accepted, %.2f ns/item\n", f, j ? "patched" : "original", n,
                   (now() - start) * 1e9 / (N * 5000));
        }
    }
}
