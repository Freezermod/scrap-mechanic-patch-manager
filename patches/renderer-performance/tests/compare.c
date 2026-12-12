#define _POSIX_C_SOURCE 200809L
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

typedef struct {
    float box[6];
    float center[3], threshold;
} Item;
typedef uint8_t Check(const float *, const Item *);
extern Check old_sphere, new_sphere, old_mesh, new_mesh;

static float sample(void)
{
    static uint32_t x = 123456;
    x = x * 1664525 + 1013904223;
    return (int32_t)x * 0x1p-31f;
}

static void check(float *planes, Item *item, int n)
{
    uint8_t result = old_sphere(planes, item);
    if (result != new_sphere(planes, item) || result != old_mesh(planes, item) ||
        result != new_mesh(planes, item)) {
        fprintf(stderr, "Visibility mismatch in case %d\n", n);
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

static void benchmark(float scale)
{
    enum { COUNT = 16384, REPS = 32, RUNS = 7 };
    static Item items[COUNT];
    float planes[24] = {1,0,0,50, -1,0,0,50, 0,1,0,50, 0,-1,0,50, 0,0,1,50, 0,0,-1,50};
    for (int i = 0; i < COUNT; ++i) {
        for (int j = 0; j < 3; ++j)
            items[i].center[j] = sample() * scale;
        items[i].threshold = -1;
    }
    Check *functions[] = {old_sphere, new_sphere};
    double times[2][RUNS];
    int visible = 0;
    for (int run = 0; run < RUNS; ++run) {
        for (int j = 0; j < 2; ++j) {
            int w = j ^ (run & 1);
            double start = now();
            int count = 0;
            for (int n = 0; n < REPS; ++n)
                for (int i = 0; i < COUNT; ++i)
                    count += functions[w](planes, &items[i]);
            times[w][run] = (now() - start) / (REPS * COUNT);
            if ((run || j) && visible != count) exit(1);
            visible = count;
        }
    }
    for (int i = 0; i < 2; ++i)
        qsort(times[i], RUNS, sizeof(double), order);
    printf("%.1f%% visible, median ns per sphere %.2f -> %.2f\n",
           visible * 100.0 / (REPS * COUNT), times[0][RUNS/2], times[1][RUNS/2]);
}

int main(void)
{
    for (int n = 0; n < 1000000; ++n) {
        float planes[24];
        Item item = {0};
        for (int j = 0; j < 3; ++j)
            item.center[j] = sample() * 2048;
        for (int j = 0; j < 24; ++j)
            planes[j] = sample() * (j % 4 == 3 ? 2048 : 1);
        item.threshold = -fabsf(sample()) * 2048;
        if (n % 4) {
            // Put one plane on a rounding boundary while all others pass.
            int k = ((n / 4) % 6) * 4;
            for (int j = 0; j < 24; j += 4)
                if (j != k) planes[j+3] = 32768;
            float *p = planes + k;
            float d = (item.center[0]*p[0] + item.center[1]*p[1]) +
                      (item.center[2]*p[2] + p[3]);
            item.threshold = n % 4 == 1 ? d : nextafterf(d, n % 4 == 2 ? INFINITY : -INFINITY);
        }
        if (n % 997 == 0) planes[n % 24] = NAN;
        if (n % 991 == 0) item.threshold = NAN;
        if (n % 983 == 0) item.center[n % 3] = INFINITY;
        check(planes, &item, n);
    }
    puts("Both sphere checks matched all 1,000,000 cases.");
    benchmark(45);
    benchmark(60);
    benchmark(100);
}
