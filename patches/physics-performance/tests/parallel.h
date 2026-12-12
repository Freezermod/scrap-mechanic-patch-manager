#include <pthread.h>
#include "../runtime/islands.h"

typedef struct {
    const IslandJob *job;
    int begin, end;
} Task;

static void *run_chunk(void *arg)
{
    Task *task = arg;
    task->job->worker->run(task->job, task->begin, task->end);
    return NULL;
}

static int dispatches;

static void GAME_ABI shuffled(int first, int end, int grain, const IslandJob *job)
{
    if (first || end != CHUNKS || grain != 1) exit(1);
    ++dispatches;
    pthread_t threads[4];
    Task tasks[4];
    // Give workers unequal ranges in reverse submission order.
    const int split[] = {0, 1, 12, 15, CHUNKS};
    for (int i = 3; i >= 0; --i) {
        tasks[i] = (Task){job, split[i], split[i+1]};
        if (pthread_create(&threads[i], NULL, run_chunk, tasks + i)) exit(1);
    }
    for (int i = 0; i < 4; ++i)
        if (pthread_join(threads[i], NULL)) exit(1);
}

static void check_parallel(void)
{
    const int sizes[] = {PARALLEL_MIN-1, PARALLEL_MIN, PARALLEL_MIN+1, 180002};
    for (unsigned s = 0; s < sizeof sizes / sizeof sizes[0]; ++s) {
        int n = sizes[s];
        size_t bytes = (size_t)n * sizeof(Body);
        Body *a = malloc(bytes), *b = malloc(bytes);
        Body **old = malloc(n * sizeof *old), **new = malloc(n * sizeof *new);
        Link *x = malloc(n * sizeof *x), *y = malloc(n * sizeof *y);
        if (!a || !b || !old || !new || !x || !y) exit(1);
        for (int mode = 0; mode <= 7; ++mode) {
            int dynamic = 0;
            memset(a, 0x57, bytes);
            for (int i = 0; i < n; ++i) {
                int body = (int)((int64_t)i * (n-1) % n);
                old[i] = a + body;
                new[i] = b + body;
                sample();
                int chunk = (int)(((int64_t)(i+1)*CHUNKS - 1) / n);
                int local = i - chunk * n / CHUNKS;
                int last = (chunk + 1) * n / CHUNKS - 1;
                // Spread the saved indices out. Put the first overflow
                // at the very end of each range to test the resume point.
                int moving = mode == 0 ? 0 : mode == 1 ? 1 :
                    mode == 2 ? local < SAVED : mode == 3 ? local <= SAVED :
                    mode == 7 ? (local % 11 == 0 && local / 11 < SAVED) || i == last :
                    mode == 4 ? i % 541 == 0 : (seed & 7) < 3;
                dynamic += moving;
                old[i]->words[FLAGS / 4] = moving ? 4 : (1 + seed % 3);
                static const unsigned fractions[] = {
                    0x3f800000, 0x3f800001, 0x3f7fffff, 0x7fc00001, 0x80000000
                };
                old[i]->words[FRACTION / 4] = fractions[i % 5];
                x[i] = (Link){seed % (i + 1), -3};
            }
            memcpy(b, a, bytes);
            memcpy(y, x, n * sizeof *x);
            List before = {.items = old, .count = n}, after = {.items = new, .count = n};
            parallel_for = mode == 6 ? NULL : shuffled;
            dispatches = 0;
            if (old_islands(&before) != dynamic || new_islands(&after) != dynamic ||
                memcmp(a, b, bytes)) {
                fprintf(stderr, "Parallel initialization mismatch %d mode %d\n", n, mode);
                exit(1);
            }
            old_scatter(&(Forest){.links = x}, &before);
            new_scatter(&(Forest){.links = y}, &after);
            if (dispatches != (n >= PARALLEL_MIN && parallel_for ? 2 : 0) ||
                memcmp(a, b, bytes) || memcmp(x, y, n * sizeof *x)) {
                fprintf(stderr, "Parallel assignment mismatch %d mode %d\n", n, mode);
                exit(1);
            }
        }
        free(a); free(b); free(old); free(new); free(x); free(y);
    }
    parallel_for = NULL;
    puts("Parallel and serial island scans matched across 32 large worlds.");
}
