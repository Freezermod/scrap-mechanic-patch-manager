// Linux x86-64 diagnostic. Native code is limited to two verified row kernels.
// Only body indices are resolved. Pointers from game snapshots stay opaque.
#define _GNU_SOURCE
#include <immintrin.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "../runtime/waves.h"

typedef unsigned char Byte;
extern float __attribute__((ms_abi)) generic_row(void *, void *, void *);
extern float __attribute__((ms_abi)) contact_row(void *, void *, void *);
typedef struct { Byte *a, *b, *row, *normal; } RowTask;
#include "../runtime/joint_order.h"

enum { MAX_PASSES = 4096, MAX_RUNS = 101 };
typedef struct {
    uint32_t ordinal, bodies, joints, contacts;
} Header;

typedef struct {
    Header h;
    size_t bytes;
    unsigned count;
    Byte *raw, *serial, *parallel;
    RowTask *original, *ordered;
    float reference[MAX_PASSES];
} Scene;

typedef struct {
    _Alignas(64) atomic_uint done;
    _Alignas(64) uint64_t waited, elapsed;
    float peak[MAX_PASSES];
} Worker;

typedef struct {
    Scene *scene;
    WaveSchedule plan;
    unsigned lanes, passes, deps, instrument, check, pin, inline_rows;
    uint16_t previous[WAVE_SLOTS * WAVE_LANES];
    Worker workers[WAVE_LANES];
    _Alignas(64) atomic_uint released;
} Team;
typedef struct { Team *team; unsigned lane; } Param;

static void fail(const char *s)
{
    fprintf(stderr, "%s\n", s);
    exit(EXIT_FAILURE);
}

static uint64_t now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

static unsigned word(const Byte *p, unsigned i)
{
    uint32_t x;
    memcpy(&x, p + i, 4);
    return x;
}

// Deliberately retain every friction row, every sign bit and the fixed body.
// As in the game, skip a friction row only for a nonpositive normal impulse.
__attribute__((noinline)) static float solve(const RowTask *rows, int pass, unsigned start, unsigned end)
{
    float peak = 0;
    for (unsigned i = start; i < end; ++i) {
        const RowTask *task = rows + i;
        Byte *r = task->row;
        if (task->normal == r) {
            if (pass >= (int)word(r, 0xa8)) continue;
        } else if (task->normal) {
            float n, mu;
            memcpy(&n, task->normal + 0x70, 4);
            if (!(n > 0)) continue;
            memcpy(&mu, r + 0x80, 4);
            float hi = n * mu, lo = -hi;
            memcpy(r + 0x90, &lo, 4);
            memcpy(r + 0x94, &hi, 4);
        }
        float v = task->normal ? generic_row(task->a, task->b, r) :
                                 contact_row(task->a, task->b, r);
        if (v*v > peak) peak = v*v;
    }
    return peak;
}

#include "../runtime/inline_rows.h"

static RowTask make_task(const Scene *s, Byte *base, unsigned i)
{
    const Header h = s->h;
    Byte *r = base + 256*h.bodies + 192*i;
    unsigned a = word(r, 0xb0), b = word(r, 0xb4);
    if (a >= h.bodies || b >= h.bodies) fail("Invalid body index");
    Byte *normal = i < h.joints ? r : NULL;
    if (i >= h.joints + h.contacts) {
        normal = r - 192*h.contacts;
        if (word(normal, 0xb0) != a || word(normal, 0xb4) != b)
            fail("Unexpected friction/normal mapping");
    }
    return (RowTask){base + 256*a, base + 256*b, r, normal};
}

static void *alloc(size_t bytes)
{
    void *p = calloc(1, bytes);
    if (!p) fail("Allocation failed");
    return p;
}

static int read_scene(Scene *s, FILE *f)
{
    Header h;
    size_t n = fread(&h, 1, sizeof h, f);
    if (!n && feof(f)) return 0;
    if (n != sizeof h || !h.bodies || h.bodies > 8192 || h.joints > 32768 ||
        h.contacts > 32768 || !(h.contacts || h.joints)) fail("Invalid snapshot header");
    s->h = h;
    s->count = h.joints + 2*h.contacts;
    s->bytes = 256*h.bodies + 192*s->count;
    s->raw = alloc(s->bytes);
    s->serial = alloc(s->bytes);
    s->parallel = alloc(s->bytes);
    if (fread(s->raw, s->bytes, 1, f) != 1) fail("Truncated snapshot");
    s->original = alloc(sizeof(RowTask)*s->count);
    s->ordered = alloc(sizeof(RowTask)*s->count);
    memcpy(s->serial, s->raw, s->bytes);
    memcpy(s->parallel, s->raw, s->bytes);
    for (unsigned i = 0; i < s->count; ++i)
        s->original[i] = make_task(s, s->serial, i);
    return 1;
}

// Save the latest necessary predecessor batch per other lane for the optional
// dependency-only protocol. The normal row shares the same two bodies.
static void prepare(Team *t, unsigned capacity)
{
    Scene *s = t->scene;
    unsigned nb = s->h.bodies;
    uint32_t *last = alloc(nb * sizeof *last);
    unsigned *assignment = alloc(s->count * sizeof *assignment);
    unsigned lanes = t->lanes;
    for (unsigned i = 0; i < s->count; ++i) {
        Byte *r = s->original[i].row;
        unsigned a = word(r, 0xb0), b = word(r, 0xb4);
        unsigned prior[2] = {last[a], last[b]};
        unsigned cost = i < s->h.joints ? 10 : i < s->h.joints + s->h.contacts ? 9 : 4;
        int slot = wave_assign(&t->plan, last, a, b, cost, lanes, capacity);
        if (slot < 0) fail("Plan exceeds batch limit");
        assignment[i] = (unsigned)slot;
        for (int j = 0; j < 2; ++j) {
            if (!prior[j]) continue;
            unsigned k = prior[j] - 1;
            if (k == (unsigned)slot) continue;
            if (k / lanes >= (unsigned)slot / lanes) fail("Unordered body access");
            wave_link(t->previous, lanes, slot, prior[j]);
        }
    }
    unsigned slots = lanes * t->plan.batches;
    unsigned cursor[WAVE_SLOTS] = {0};
    for (unsigned k = 1; k < slots; ++k) {
        cursor[k] = t->plan.ends[k-1];
        t->plan.ends[k] += cursor[k];
    }
    for (unsigned i = 0; i < s->count; ++i)
        s->ordered[cursor[assignment[i]]++] = make_task(s, s->parallel, i);
    for (unsigned k = 0, begin = 0; k < slots; begin = t->plan.ends[k++]) {
        unsigned end = begin;
        while (end < t->plan.ends[k] && s->ordered[end].row == s->ordered[end].normal)
            ++end;
        order_joints(s->ordered + begin, end - begin, s->parallel, last, nb);
    }
    free(last);
    free(assignment);
}

static void compare_bytes(const Scene *s, unsigned pass)
{
    if (!memcmp(s->serial, s->parallel, s->bytes)) return;
    size_t n = 0;
    while (s->serial[n] == s->parallel[n]) ++n;
    fprintf(stderr, "Snapshot %u, pass %u, byte %zu differs (%02x vs %02x)\n",
            s->h.ordinal, pass, n, s->serial[n], s->parallel[n]);
    exit(EXIT_FAILURE);
}

static void check_peak(const Team *t, unsigned pass)
{
    float best = 0;
    for (unsigned j = 0; j < t->lanes; ++j) {
        float v = t->workers[j].peak[pass];
        if (v > best) best = v;
    }
    if (memcmp(&best, &t->scene->reference[pass], sizeof best)) {
        fprintf(stderr, "Snapshot %u, pass %u, squared residual %a vs %a\n",
                t->scene->h.ordinal, pass, t->scene->reference[pass], best);
        exit(EXIT_FAILURE);
    }
}

static inline void await(atomic_uint *seq, unsigned value)
{
    while (atomic_load_explicit(seq, memory_order_acquire) < value) _mm_pause();
}

static int cpus[WAVE_LANES];

static void pin_thread(unsigned lane)
{
    cpu_set_t allowed;
    CPU_ZERO(&allowed);
    CPU_SET(cpus[lane], &allowed);
    if (sched_setaffinity(0, sizeof allowed, &allowed)) fail("Could not pin CPU");
}

static void *run(void *arg)
{
    const Param *p = arg;
    Team *t = p->team;
    unsigned id = p->lane;
    Scene *s = t->scene;
    Worker *me = t->workers + id;
    if (id) {
        if (t->pin) pin_thread(id);
        atomic_store_explicit(&me->done, 1, memory_order_release);
        await(&t->released, 1);
    }
    uint64_t started = t->instrument ? now() : 0;
    for (unsigned pass = 1; pass < t->passes; ++pass) {
        unsigned epoch = 1 + (pass-1)*t->plan.batches;
        float peak = 0;
        for (unsigned batch = 0; batch < t->plan.batches; ++batch) {
            unsigned slot = batch * t->lanes + id;
            if (t->deps && batch) {
                uint64_t a = t->instrument ? now() : 0;
                for (unsigned j = 0; j < t->lanes; ++j) {
                    unsigned need = t->previous[slot*t->lanes + j];
                    if (need) await(&t->workers[j].done, epoch+need);
                }
                if (t->instrument) me->waited += now() - a;
            }
            unsigned first = slot ? t->plan.ends[slot-1] : 0;
            float v = t->inline_rows ? solve_inline(s->ordered, pass, first, t->plan.ends[slot]) :
                                       solve(s->ordered, pass, first, t->plan.ends[slot]);
            if (v > peak) peak = v;
            int final = batch + 1 == t->plan.batches;
            if (final) me->peak[pass] = peak;
            unsigned seq = epoch + batch + 1;
            uint64_t a = t->instrument ? now() : 0;
            atomic_store_explicit(&me->done, seq, memory_order_release);
            if (!t->deps || final) {
                if (id) {
                    await(&t->released, seq);
                } else {
                    for (unsigned j = 1; j < t->lanes; ++j) await(&t->workers[j].done, seq);
                    if (final && t->check) {
                        s->reference[pass] = solve(s->original, pass, 0, s->count);
                        check_peak(t, pass);
                        compare_bytes(s, pass);
                    }
                    atomic_store_explicit(&t->released, seq, memory_order_release);
                }
            }
            if (t->instrument) me->waited += now() - a;
        }
    }
    if (t->instrument) me->elapsed = now() - started;
    return NULL;
}

static uint64_t attempt(Team *t)
{
    Scene *s = t->scene;
    memcpy(s->parallel, s->raw, s->bytes);
    if (t->check) memcpy(s->serial, s->raw, s->bytes);
    Param params[WAVE_LANES];
    pthread_t threads[WAVE_LANES];
    atomic_init(&t->released, 0);
    for (unsigned i = 0; i < t->lanes; ++i) {
        atomic_init(&t->workers[i].done, 0);
        t->workers[i].waited = 0;
        params[i] = (Param){t, i};
        if (i && pthread_create(&threads[i], NULL, run, &params[i]))
            fail("Cannot start worker");
    }
    for (unsigned i = 1; i < t->lanes; ++i) await(&t->workers[i].done, 1);
    uint64_t started = now();
    atomic_store_explicit(&t->released, 1, memory_order_release);
    run(&params[0]);
    uint64_t elapsed = now() - started;
    for (unsigned i = 1; i < t->lanes; ++i)
        if (pthread_join(threads[i], NULL)) fail("Cannot join worker");
    for (unsigned pass = 1; pass < t->passes; ++pass) check_peak(t, pass);
    compare_bytes(s, t->passes-1);
    return elapsed;
}

static int compare(const void *a, const void *b)
{
    uint64_t u = *(const uint64_t *)a, v = *(const uint64_t *)b;
    return (u > v) - (u < v);
}

static double median_ms(uint64_t *times, unsigned n)
{
    qsort(times, n, sizeof *times, compare);
    return 0.5e-6 * (times[n/2] + times[(n-1)/2]);
}

int main(int argc, char **argv)
{
    if (argc < 12 || (argc % 2)) fail("Run via replay.py");
    if (!__builtin_cpu_supports("fma") || !__builtin_cpu_supports("sse4.1"))
        fail("The native row kernels require FMA and SSE4.1");
    FILE *f = fopen(argv[1], "rb");
    if (!f) fail("Could not open capture");
    FILE *expected = *argv[2] ? fopen(argv[2], "rb") : NULL;
    if (*argv[2] && !expected) fail("Could not open recorded final states");
    unsigned passes = atoi(argv[3]), repeat = atoi(argv[4]), limit = atoi(argv[5]);
    int deps = atoi(argv[6]), check = atoi(argv[7]), pin = atoi(argv[8]);
    if (passes < 2 || passes > MAX_PASSES || !repeat || repeat > MAX_RUNS) fail("Invalid arguments");
    cpu_set_t available;
    unsigned ncpus = 0;
    if (sched_getaffinity(0, sizeof available, &available)) fail("Cannot get CPU affinity");
    for (int k = 0; k < CPU_SETSIZE && ncpus < WAVE_LANES; ++k)
        if (CPU_ISSET(k, &available)) cpus[ncpus++] = k;
    if (pin) pin_thread(0);
    Scene s = {0};
    uint64_t times[MAX_RUNS];
    unsigned count = 0;
    puts("snapshot,bodies,joints,contacts,passes,threads,capacity,batches,dependencies,full_check,serial_ms,parallel_ms,speedup,wait_pct");
    while ((!limit || count < limit) && read_scene(&s, f)) {
        ++count;
        for (unsigned k = 0; k < repeat; ++k) {
            memcpy(s.serial, s.raw, s.bytes);
            uint64_t started = now();
            for (unsigned pass = 1; pass < passes; ++pass)
                s.reference[pass] = solve(s.original, pass, 0, s.count);
            times[k] = now() - started;
        }
        double serial = median_ms(times, repeat);
        if (expected) {
            Header h;
            if (fread(&h, sizeof h, 1, expected) != 1 || memcmp(&h, &s.h, sizeof h) ||
                fread(s.parallel, s.bytes, 1, expected) != 1) fail("Recorded state does not match capture");
            compare_bytes(&s, passes-1);
            memcpy(s.parallel, s.raw, s.bytes);
        }
        for (int k = 10; k < argc; k += 2) {
            Team t = {.scene=&s, .lanes=atoi(argv[k]), .passes=passes, .deps=deps, .pin=pin,
                      .inline_rows=atoi(argv[9])};
            unsigned cap = atoi(argv[k+1]);
            if (t.lanes < 2 || t.lanes > WAVE_LANES || (pin && t.lanes > ncpus))
                fail("Unavailable thread count");
            if (!cap) cap = t.inline_rows ? dynamic_capacity(t.lanes, passes, s.h.joints, s.h.contacts) :
                                           wave_capacity(t.lanes);
            prepare(&t, cap);
            if (check) {
                t.check = 1;
                attempt(&t);
                t.check = 0;
            }
            for (unsigned j = 0; j < repeat; ++j) times[j] = attempt(&t);
            double ms = median_ms(times, repeat);
            t.instrument = 1;
            attempt(&t);
            uint64_t waiting = 0, elapsed = 0;
            for (unsigned j = 0; j < t.lanes; ++j) {
                waiting += t.workers[j].waited;
                elapsed += t.workers[j].elapsed;
            }
            printf("%u,%u,%u,%u,%u,%u,%u,%u,%u,%d,%.4f,%.4f,%.3f,%.2f\n",
                   s.h.ordinal, s.h.bodies, s.h.joints, s.h.contacts, passes-1,
                   t.lanes, cap, t.plan.batches, t.deps, check, serial, ms,
                   serial/ms, 100.0*waiting/elapsed);
            fflush(stdout);
        }
        free(s.raw);
        free(s.serial);
        free(s.parallel);
        free(s.original);
        free(s.ordered);
    }
    if (!count) fail("Empty capture");
    if (expected) {
        if (!limit && (fgetc(expected) != EOF || !feof(expected)))
            fail("Unexpected extra data in recorded final states");
        fclose(expected);
    }
    fclose(f);
}
