#include "../runtime/scan.h"
#include "../runtime/bodies.h"

typedef struct {
    int pad[3], count;
    void *reserved;
    unsigned char **items;
    unsigned char padding[88], force;
    int seen, mode;
    unsigned char *order[512];
    unsigned char **alternate;
} UpdateWorld;
extern void old_update(UpdateWorld *), new_update(UpdateWorld *);
void __attribute__((ms_abi)) record_update(void *world, void *body)
{
    UpdateWorld *w = world;
    if (w->seen >= 512) exit(1);
    w->order[w->seen++] = body;
    if (w->mode == 5 && w->seen == 1) {
        int awake = 1;
        memcpy(w->items[w->count - 1] + 0xf8, &awake, 4);
    }
    if (w->mode == 1 && w->seen == 2) w->count -= 1;
    if (w->mode == 2 && w->seen == 3) w->force = !w->force;
    if (w->mode == 3 && w->seen == 4) w->items = w->alternate;
    if (w->mode == 4 && w->seen == 5 && w->count < 512) ++w->count;
}
static void check_updates(void)
{
    unsigned char data[512][320], *items[512], *reverse[512];
    for (int i = 0; i < 512; ++i) {
        items[i] = reverse[511 - i] = data[i];
        int state = i % 8;
        memcpy(items[i] + 0xf8, &state, sizeof state);
    }
    for (int n = 0; n <= 512; ++n) {
        for (int f = 0; f < 10; ++f) {
            UpdateWorld a = {.count = n, .items = items, .mode = f / 2, .force = f % 2, .alternate = reverse};
            UpdateWorld b = a;
            old_update(&a);
            new_update(&b);
            if (a.count != b.count || a.force != b.force || a.items != b.items ||
                a.seen != b.seen || memcmp(a.order, b.order, sizeof a.order)) {
                fprintf(stderr, "Update order mismatch for %d bodies in mode %d\n", n, f);
                exit(1);
            }
        }
    }
    puts("Bounds callback order matched at sizes 0 through 512.");
}

/* Isolate pointer chasing from the cost of rebuilding a shape. Mix two
 * inactive states and a few active bodies in a shuffled working set. */
static void benchmark_updates(void)
{
    enum { BODIES = 262144, STRIDE = 320 };
    unsigned char *storage = malloc((size_t)BODIES * STRIDE);
    unsigned char **items = malloc(BODIES * sizeof *items);
    if (!storage || !items) exit(1);
    uint32_t random = 1234;
    for (int i = 0; i < BODIES; ++i) {
        unsigned char *body = storage + (size_t)i * STRIDE;
        int state = (i % 1024 == 0) ? 1 : (i % 2 ? 2 : 5);
        memcpy(body + 0xf8, &state, sizeof state);
        random = random * 1664525u + 1013904223u;
        int j = random % (i + 1);
        if (i != j) items[i] = items[j];
        items[j] = body;
    }
    double times[2][RUNS];
    for (int run = 0; run <= RUNS; ++run) {
        for (int i = 0; i < 2; ++i) {
            int variant = (run & 1) ^ i;
            UpdateWorld world = {.count = BODIES, .items = items};
            double start = now();
            (variant ? new_update : old_update)(&world);
            double elapsed = now() - start;
            if (world.seen != BODIES / 1024) exit(1);
            if (run) times[variant][run - 1] = elapsed / BODIES;
        }
    }
    for (int i = 0; i < 2; ++i) qsort(times[i], RUNS, sizeof(double), order);
    printf("Bounds scan median ns per body: %.2f -> %.2f\n", times[0][RUNS/2], times[1][RUNS/2]);
    free(items);
    free(storage);
}

/* Exercise the prefix searches with actual worker threads. Include jobs
 * with no matches, the first or last item, and changes after dispatch. */
static void check_searches(void)
{
    enum { MAX = 180002 };
    Body *storage = calloc(MAX, sizeof *storage);
    Body **items = malloc(MAX * sizeof *items), **old = malloc(MAX * sizeof *old),
         **new = malloc(MAX * sizeof *new), **reverse = malloc(MAX * sizeof *reverse);
    if (!storage || !items || !old || !new || !reverse) exit(1);
    parallel_for = shuffled;
    int sizes[] = {PARALLEL_MIN-1, PARALLEL_MIN, PARALLEL_MIN+255, PARALLEL_MIN+256, MAX};
    for (int s = 0; s < 5; ++s) {
        int n = sizes[s];
        int starts[] = {0, 256, n/32, n/2, n-1, n};
        for (int z = 0; z < 6; ++z) {
            for (int i = 0; i < n; ++i) {
                Body *b = items[i] = reverse[n-1-i] = storage + i;
                int match = i >= starts[z] && (i-starts[z]) % 701 == 0;
                b->words[FLAGS/4] = match ? 2 : i & 3;
                b->words[0x118/4] = match ? 2 : (i/4) & 2;
                b->words[0xf8/4] = match ? 1 : 2;
            }
            List list = {.items = items, .count = n};
            dispatches = 0;
            size_t length = old_activation(&list, old) - old;
            if (new_activation(&list, new) != new + length || dispatches != (n >= PARALLEL_MIN) ||
                memcmp(old, new, length * sizeof *old)) exit(4);
            for (int mode = 0; mode <= 5; ++mode) {
                UpdateWorld a = {.count=n, .items=(unsigned char **)items,
                                 .mode=mode, .force=(mode == 2), .alternate=(unsigned char **)reverse};
                UpdateWorld b = a;
                unsigned saved = storage[n-1].words[0xf8/4];
                old_update(&a);
                storage[n-1].words[0xf8/4] = saved;
                new_update(&b);
                if (a.count != b.count || a.items != b.items || a.seen != b.seen ||
                    memcmp(a.order, b.order, sizeof a.order)) exit(5);
                storage[n-1].words[0xf8/4] = saved;
            }
        }
    }
    parallel_for = NULL;
    free(storage); free(items); free(old); free(new); free(reverse);
    puts("Parallel scans matched callback order on 30 kinematic and 180 bounds cases.");
}
