// Exercise the actual planner, workers and both dispatch paths without the game.
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "../runtime/simple_quality.h"
#include "../runtime/waves.h"
#include "worker_win32_shim.h"

typedef unsigned char Byte;
typedef struct {
    struct RowPlan *plan;
    struct RowWorker *worker, *team[WAVE_LANES-1];
    unsigned helpers, size, kept;
    uint32_t *indices;
    struct { unsigned visits, omitted, refreshes; } stats;
    Profile profile;
} PassState;
static Profile selected;

static uint32_t word(const void *base, size_t offset)
{
    uint32_t n;
    memcpy(&n, (const Byte *)base + offset, sizeof n);
    return n;
}

static Byte *pointer(const void *base, size_t offset)
{
    Byte *p;
    memcpy(&p, (const Byte *)base + offset, sizeof p);
    return p;
}

// Stub only the identity check. The test replaces the two row functions
// before publication and never executes bytes in the placeholder image.
static Byte image[0xcee984];
static Byte *GetModuleHandleW(void *path) { assert(!path); return image; }
static uint32_t fingerprint(const Byte *address, size_t length)
{
    if (address == image + 0xcee2a0 && length == 0x15e) return 0x3cf2381c;
    assert(address == image + 0xcee880 && length == 0x104);
    return 0x7e7038b6;
}

static int fail_alloc;
static HANDLE GetProcessHeap(void) { return NULL; }
static void *HeapAlloc(HANDLE heap, DWORD flags, size_t bytes)
{
    assert(!heap && !flags);
    return fail_alloc ? NULL : malloc(bytes);
}
#include "../runtime/friction.h"

#include "../runtime/parallel_rows.h"

enum { NB = 128, NJ = 256, NC = 1024, TOTAL = NJ + 2*NC, BUDGET = 1440 };
typedef struct {
    Byte solver[0x180], bodies[NB * 256], rows[TOTAL * 0xc0];
    uint32_t order[NJ], contacts[NC];
} Fixture;

static void put(void *base, size_t offset, uint32_t value)
{
    memcpy((Byte *)base + offset, &value, sizeof value);
}

static void put_ptr(Byte *base, size_t offset, void *value)
{
    memcpy(base + offset, &value, sizeof value);
}

static Fixture *fixture(unsigned seed)
{
    Fixture *f = calloc(1, sizeof *f);
    assert(f);
    Byte *s = f->solver;
    put(s, 0xc, NB);
    put(s, 0x2c, NC);
    put(s, 0x4c, NJ);
    put(s, 0x6c, NC);
    put(s, 0xcc, NJ);
    put_ptr(s, 0x18, f->bodies);
    put_ptr(s, 0x38, f->rows + NJ*0xc0);
    put_ptr(s, 0x58, f->rows);
    put_ptr(s, 0x78, f->rows + (NJ+NC)*0xc0);
    put_ptr(s, 0xd8, f->order);
    put(s, 0xac, NC);
    put(s, 0xec, NC);
    put_ptr(s, 0xb8, f->contacts);
    put_ptr(s, 0xf8, f->contacts);
    for (unsigned i = 0; i < NC; ++i) f->contacts[i] = i;
    put_ptr(s, 0x150, image + 0xcee2a0);
    put_ptr(s, 0x158, image + 0xcee880);
    for (unsigned i = 0; i < NJ; ++i) f->order[i] = i;
    // Record the exact ordinal of each update on both endpoints. Repeated
    // contacts change partners to force dependencies across lane boundaries.
    unsigned next[NB] = {0};
    for (unsigned i = 0; i < TOTAL; ++i) {
        Byte *r = f->rows + 0xc0*i;
        unsigned k = i < NJ+NC ? i : i-NC;
        unsigned a = (k + seed) % NB;
        unsigned b = (a + 1 + 2*(k/NB)) % NB;
        put(r, 4, i+1);
        put(r, 8, next[a]++);
        put(r, 12, next[b]++);
        put(r, 16, _mm_getcsr() & 0x6000);
        put(r, 0x80, 0x3f000000); // 0.5
        put(r, 0xa8, BUDGET);
        put(r, 0x84, 0x3f800000);
        if (i >= NJ+NC) put(r, 0xac, i-NJ-NC);
        put(r, 0xb0, a);
        put(r, 0xb4, b);
    }
    return f;
}

static float row(void *a, void *b, void *record)
{
    Byte *r = record;
    assert((_mm_getcsr() & 0x6000) == word(r, 16));
    assert(word(a, 0) == word(r, 8) && word(b, 0) == word(r, 12));
    put(a, 0, word(a, 0)+1);
    put(b, 0, word(b, 0)+1);
    unsigned i = word(r, 4);
    unsigned count = word(r, 0)+1;
    put(r, 0, count);
    if (i > NJ && i <= NJ+NC) {
        float normal = 2.0f*count;
        memcpy(r + 0x70, &normal, sizeof normal);
    } else if (i > NJ+NC && word(r, 0x80) == 0) {
        // Native retains zero-coefficient rows, including the sign of -0.
        assert(word(r, 0x90) == 0x80000000 && word(r, 0x94) == 0);
    } else if (i > NJ+NC) {
        float lo, hi;
        memcpy(&lo, r + 0x90, sizeof lo);
        memcpy(&hi, r + 0x94, sizeof hi);
        assert(lo == -(float)count && hi == (float)count);
    }
    return (float)i;
}

static PassState prepare(Fixture *f, Profile profile)
{
    PassState st = {.profile = profile};
    if (profile == NATIVE_ROWS) {
        prepare_indices(&st, f->solver);
        st.kept = st.size;
    } else {
        prepare_friction(&st, f->solver);
    }
    assert(st.size == NC && st.kept == NC);
    free(st.indices);
    st.indices = NULL;
    if (profile == PARALLEL_ROWS) {
        st.plan = plan_rows(f->solver, &st, BUDGET);
        assert(st.plan);
        st.worker = acquire_worker(profile);
        assert(st.worker);
    } else {
        prepare_team(&st, f->solver, BUDGET);
        assert(!!st.plan == !!st.helpers);
    }
    if (st.plan) {
        assert(plan_matches(st.plan, f->solver));
        assert(st.plan->inline_rows == (profile == DYNAMIC_ROWS));
        st.plan->inline_rows = FALSE; // instrument the accesses through row()
        st.plan->generic = row;
        st.plan->contact = row;
    }
    return st;
}

static void exercise(PassState *st, Fixture *f)
{
    assert(st->plan);
    if (st->helpers) {
        const RowPlan *p = st->plan;
        unsigned links = 0;
        assert(p->lanes == 1+st->helpers && p->waves->batches > 1);
        for (unsigned i = 0; i < p->waves->batches*p->lanes*p->lanes; ++i)
            links += !!p->needs[i];
        assert(links);
    }
    const int passes[] = {1, 2, BUDGET-1};
    for (unsigned i = 0; i < ARRAYSIZE(passes); ++i) {
        memset(f->bodies, 0, sizeof f->bodies);
        float peak = st->worker ? parallel_pass(st, passes[i]) : wave_pass(st, passes[i]);
        assert(peak == (float)(TOTAL*TOTAL));
        for (unsigned j = 0; j < TOTAL; ++j)
            assert(word(f->rows + j*0xc0, 0) == i+1);
    }
    assert(st->stats.refreshes && st->stats.visits == NC*ARRAYSIZE(passes));
    if (st->worker) release_worker(st->worker);
    else release_team(st);
    free(st->plan);
    for (unsigned i = 0; i < TOTAL; ++i) put(f->rows + i*0xc0, 0, 0);
}

static void check_idle(void)
{
    assert(!active_teams);
    for (unsigned i = 0; i < ARRAYSIZE(workers); ++i) {
        assert(!workers[i].busy);
        assert(workers[i].completed == workers[i].requested);
    }
}

static void failure_cases(Fixture *f)
{
    // A published size requires writable storage, even for the wide planner.
    PassState st_fail = {.profile = DYNAMIC_ROWS};
    fail_alloc = 1;
    prepare_friction(&st_fail, f->solver);
    assert(!st_fail.indices && !st_fail.size && !st_fail.kept);
    fail_alloc = 0;
    Byte *first = f->rows + (NJ+NC)*0xc0;
    put(first, 0x80, 0);
    prepare_friction(&st_fail, f->solver);
    assert(st_fail.indices && st_fail.size == NC && st_fail.kept == NC-1);
    for (unsigned i = 0; i < NC-1; ++i) assert(st_fail.indices[i] == i+1);
    free(st_fail.indices);
    put(first, 0x80, 0x3f000000);
    fail_event = 1;
    assert(!prepare(f, EIGHT_ROWS).plan);
    fail_thread = 1;
    assert(!prepare(f, EIGHT_ROWS).plan);
    check_idle();
    fail_thread = 3; // two workers can still run after a partial reservation
    PassState st = prepare(f, EIGHT_ROWS);
    assert(st.helpers == 2);
    exercise(&st, f);
    f->order[2] = 0; // plan rejected after reservations, before helper wakeup
    assert(!prepare(f, EIGHT_ROWS).plan);
    f->order[2] = 2;
    check_idle();
    for (int i = 1; i < WAVE_LANES; ++i) {
        fail_signal = i;
        assert(!prepare(f, EIGHT_ROWS).plan);
        check_idle();
        st = prepare(f, EIGHT_ROWS);
        assert(st.helpers == WAVE_LANES-1 && !prepare(f, FOUR_ROWS).plan);
        exercise(&st, f);
        check_idle();
    }
}

enum { CALLERS = 9, ROUNDS = 16 };
static pthread_barrier_t barrier;
static atomic_uint reserved, teams;

static void *owner(void *arg)
{
    unsigned id = *(unsigned *)arg;
    _mm_setcsr((_mm_getcsr() & ~0x6000u) | (id % 4)*0x2000);
    Fixture *f = fixture(id);
    for (unsigned i = 0; i < ROUNDS; ++i) {
        pthread_barrier_wait(&barrier);
        PassState st = prepare(f, FOUR_ROWS);
        atomic_fetch_add(&reserved, st.helpers);
        atomic_fetch_add(&teams, !!st.plan);
        pthread_barrier_wait(&barrier);
        if (st.plan) exercise(&st, f);
    }
    free(f);
    return NULL;
}

int main(void)
{
    alarm(30);
    assert(team_target(NATIVE_ROWS, 550, 1182, 369, 300) == 4);
    assert(team_target(DYNAMIC_ROWS, 550, 1182, 369, 180) == 6);
    assert(team_target(DYNAMIC_ROWS, 550, 1182, 369, 179) == 2);
    assert(team_target(DYNAMIC_ROWS, 210, 1182, 369, 300) == 4);
    assert(team_target(DYNAMIC_ROWS, 550, 1653, 3500, 300) == 4);
    assert(team_target(EIGHT_ROWS, 550, 1653, 3500, 0) == 8);
    Fixture *f = fixture(0);
    selected = EIGHT_ROWS;
    assert(simple_profile(selected, 1, BUDGET, 256, 0x3ccccccd, 0) == selected);
    configure_workers(); // missing affinity mask
    assert(worker_limit == 1);
    affinity = 0xffff;
    configure_workers();
    failure_cases(f);
    for (unsigned i = 0; i < 4; ++i) {
        affinity = (1u << (2u << i))-1;
        configure_workers();
        assert(worker_limit == (1u << i)-1);
        if (!i) {
            assert(!prepare(f, EIGHT_ROWS).plan);
        } else {
            PassState st = prepare(f, EIGHT_ROWS);
            assert(st.helpers == worker_limit);
            exercise(&st, f);
        }
    }
    for (Profile p = NATIVE_ROWS; p <= EIGHT_ROWS; ++p) {
        Byte *first = f->rows + (NJ+NC)*0xc0;
        if (p == NATIVE_ROWS) put(first, 0x80, 0);
        PassState st = prepare(f, p);
        if (p == FOUR_ROWS) assert(st.helpers == 3);
        if (p == SIX_ROWS) assert(st.helpers == 5);
        if (p == EIGHT_ROWS) assert(st.helpers == 7);
        exercise(&st, f);
        put(first, 0x80, 0x3f000000);
    }
    selected = PARALLEL_ROWS;
    configure_workers();
    assert(worker_limit == 2);
    fail_signal = 1;
    assert(!acquire_worker(PARALLEL_ROWS));
    PassState legacy = prepare(f, PARALLEL_ROWS);
    exercise(&legacy, f);
    free(f);
    selected = FOUR_ROWS;
    configure_workers();
    assert(!pthread_barrier_init(&barrier, NULL, CALLERS));
    pthread_t owners[CALLERS];
    unsigned ids[CALLERS];
    for (unsigned i = 0; i < CALLERS; ++i) {
        ids[i] = i;
        assert(!pthread_create(&owners[i], NULL, owner, &ids[i]));
    }
    for (unsigned i = 0; i < CALLERS; ++i) assert(!pthread_join(owners[i], NULL));
    assert(!pthread_barrier_destroy(&barrier));
    assert(reserved == ROUNDS*(WAVE_LANES-1));
    assert(teams >= 3*ROUNDS && teams <= (WAVE_LANES-1)*ROUNDS);
    check_idle();

    assert(created == WAVE_LANES-1);
    for (unsigned i = 0; i < created; ++i) {
        Event *e = workers[i].wake;
        assert(!pthread_mutex_lock(&e->lock));
        e->stopped = 1;
        assert(!pthread_cond_signal(&e->cond));
        assert(!pthread_mutex_unlock(&e->lock));
    }
    for (unsigned i = 0; i < created; ++i) assert(!pthread_join(threads[i], NULL));
    for (unsigned i = 0; i < created; ++i) CloseHandle(workers[i].wake);
    printf("%d racing callers, %u reservations across %u teams, %u fallbacks. Pool checks passed.\n",
           CALLERS, reserved, teams, CALLERS*ROUNDS - teams);
}
