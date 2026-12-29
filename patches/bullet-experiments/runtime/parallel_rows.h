// Included after the solver layout helpers in bullet_experiments.c.
#include <stdatomic.h>
#include <xmmintrin.h>
#include "row_plan.h"

typedef float (*SolveRow)(void *, void *, void *);
typedef struct {
    Byte *a, *b, *row, *normal;
} RowTask;

#include "joint_order.h"
#include "inline_rows.h"

// Helpers may advance independently between barriers. Each lane has one
// writer. Separate progress counters to avoid cache-line ping-pong.
typedef struct {
    atomic_uint through;
    unsigned char padding[64 - sizeof(atomic_uint)];
} LaneProgress;

typedef struct RowPlan {
    Schedule schedule;
    WaveSchedule *waves;
    uint16_t *needs;
    LaneProgress progress[WAVE_LANES];
    unsigned lanes;
    BOOL inline_rows;
    SolveRow generic, contact;
    Byte *bodies, *joints, *contacts, *friction;
    uint32_t nj, nc, nb;
    RowTask tasks[];
} RowPlan;

static Byte *task_row(RowPlan *p, uint32_t i)
{
    if (i < p->nj) return p->joints + i * 0xc0;
    i -= p->nj;
    if (i < p->nc) return p->contacts + i * 0xc0;
    return p->friction + (i - p->nc) * 0xc0;
}

static RowPlan *plan_rows(void *solver, PassState *state, uint32_t passes)
{
    uint32_t nc = state->size, nj = word(solver, 0x4c), nb = word(solver, 0x0c);
    Byte *game = (Byte *)GetModuleHandleW(NULL);
    if (state->profile == AUTO_ROWS && !auto_candidate(nj, nc, state->kept)) return NULL;
    if (!nc || !nb || nb > 8192 || nj > 32768 ||
        !parallel_candidate(state->profile, passes, nj, nc, state->kept) ||
        pointer(solver, 0x150) != game + 0xcee2a0 || pointer(solver, 0x158) != game + 0xcee880 ||
        !pointer(solver, 0x18) || (nj && (!pointer(solver, 0x58) ||
        !pointer(solver, 0xd8) || word(solver, 0xcc) < nj))) return NULL;
    // Only the verified stock and Physics Performance 0.9/0.10 kernels are
    // known to operate exclusively on this row and its two solver bodies.
    uint32_t generic = fingerprint(game + 0xcee2a0, 0x15e);
    uint32_t contact = fingerprint(game + 0xcee880, 0x104);
    if (!((generic == 0x3cf2381c && contact == 0x7e7038b6) ||
          (generic == 0x4b40538f && contact == 0xf92fb9bf))) return NULL;
    uint32_t total = nj + 2*nc;
    unsigned lanes = state->helpers ? state->helpers + 1 : 2;
    unsigned capacity = state->profile == DYNAMIC_ROWS ?
        dynamic_capacity(lanes, passes, nj, nc) : wave_capacity(lanes);
    RowPlan *p = calloc(1, sizeof *p + total * sizeof(RowTask) +
                        (state->helpers ? sizeof(WaveSchedule) +
                         lanes*lanes*WAVE_BATCHES*sizeof(uint16_t) : 0));
    uint32_t *scratch = calloc(nb + total, sizeof(uint32_t));
    if (!p || !scratch) goto fail;
    uint32_t *assignment = scratch + nb;
    if (state->helpers) {
        p->waves = (WaveSchedule *)(p->tasks + total);
        p->needs = (uint16_t *)(p->waves + 1);
        p->lanes = lanes;
        for (unsigned i = 0; i < lanes; ++i) atomic_init(&p->progress[i].through, 0);
    }
    // The selected game functions use the same AVX, FMA and SSE4.1 features.
    // Leave Native Parallel and fixed-width control profiles on those functions.
    p->inline_rows = state->profile == DYNAMIC_ROWS;
    p->nj = nj;
    p->nc = nc;
    p->nb = nb;
    p->generic = (SolveRow)(game + 0xcee2a0);
    p->contact = (SolveRow)(game + 0xcee880);
    p->bodies = pointer(solver, 0x18);
    p->joints = pointer(solver, 0x58);
    p->contacts = pointer(solver, 0x38);
    p->friction = pointer(solver, 0x78);
    Schedule *s = &p->schedule;
    for (uint32_t i = 0; i < total; ++i) {
        Byte *row = task_row(p, i);
        uint32_t a = word(row, 0xb0), b = word(row, 0xb4);
        if (a >= nb || b >= nb) goto fail;
        if (i < nj && word(pointer(solver, 0xd8), 4*i) != i) goto fail;
        if (i >= nj + nc) {
            // Friction reads the paired normal. Sharing the same two bodies
            // makes that read ordered even when other rows change lanes.
            Byte *normal = p->contacts + (i - nj - nc) * 0xc0;
            if (word(normal, 0xb0) != a || word(normal, 0xb4) != b) goto fail;
            if (state->profile != NATIVE_ROWS && zero_friction(row)) {
                assignment[i] = UINT32_MAX;
                continue;
            }
        }
        unsigned cost = i < nj ? 10 : i < nj + nc ? 9 : 4;
        uint32_t x = scratch[a], y = scratch[b];
        int lane = p->waves ? wave_assign(p->waves, scratch, a, b, cost, lanes, capacity) :
                              assign_lane(s, scratch, a, b, cost);
        if (lane < 0) goto fail;
        if (p->waves) {
            wave_link(p->needs, lanes, lane, x);
            wave_link(p->needs, lanes, lane, y);
        }
        assignment[i] = (uint32_t)lane;
    }
    if (state->profile == AUTO_ROWS && !auto_profitable(s)) goto fail;
    uint32_t slots = lanes * (p->waves ? p->waves->batches : s->batches);
    uint32_t *ends = p->waves ? p->waves->ends : s->ends;
    uint32_t cursor[WAVE_SLOTS] = {0};
    for (uint32_t k = 1; k < slots; ++k) {
        cursor[k] = ends[k-1];
        ends[k] += cursor[k];
    }
    for (uint32_t i = 0; i < total; ++i) {
        if (assignment[i] == UINT32_MAX) continue;
        Byte *row = task_row(p, i);
        Byte *a = p->bodies + 256*word(row, 0xb0), *b = p->bodies + 256*word(row, 0xb4);
        Byte *normal = i < nj ? row : i < nj + nc ? NULL : p->contacts + (i - nj - nc)*0xc0;
        p->tasks[cursor[assignment[i]]++] = (RowTask){a, b, row, normal};
    }
    if (state->profile == PARALLEL_ROWS || p->waves) {
        uint32_t start = 0;
        for (uint32_t k = 0; k < slots; ++k) {
            uint32_t end = start;
            while (end < ends[k] && p->tasks[end].normal == p->tasks[end].row)
                ++end;
            order_joints(p->tasks + start, end - start, p->bodies, scratch, p->nb);
            start = ends[k];
        }
    }
    free(scratch);
    return p;
fail:
    free(scratch);
    free(p);
    return NULL;
}

static BOOL plan_matches(const RowPlan *p, void *solver)
{
    return p->nb == word(solver, 0xc) && p->bodies == pointer(solver, 0x18) &&
           p->nj == word(solver, 0x4c) && p->joints == pointer(solver, 0x58) &&
           p->nc == word(solver, 0x2c) && p->contacts == pointer(solver, 0x38) &&
           p->nc == word(solver, 0x6c) && p->friction == pointer(solver, 0x78) &&
           !word(solver, 0x8c) && (Byte *)p->generic == pointer(solver, 0x150) &&
           (Byte *)p->contact == pointer(solver, 0x158);
}

static float solve_range(const RowPlan *p, int iteration, uint32_t begin, uint32_t end)
{
    if (p->inline_rows) return solve_inline(p->tasks, iteration, begin, end);
    float peak = 0;
    for (uint32_t i = begin; i < end; ++i) {
        const RowTask *task = p->tasks + i;
        Byte *r = task->row;
        if (task->normal == r) {
            if (iteration >= (int)word(r, 0xa8)) continue;
        } else if (task->normal) {
            float impulse, coefficient;
            memcpy(&impulse, task->normal + 0x70, 4);
            if (!(impulse > 0)) continue;
            memcpy(&coefficient, r + 0x80, 4);
            float hi = impulse * coefficient, lo = -hi;
            memcpy(r + 0x90, &lo, 4);
            memcpy(r + 0x94, &hi, 4);
        }
        SolveRow fn = task->normal ? p->generic : p->contact;
        float residual = fn(task->a, task->b, r);
        float squared = residual * residual;
        if (squared > peak) peak = squared;
    }
    return peak;
}

// Slots are shared across concurrent solves. A solve releases its workers
// only after the last barrier. Never wait for a slot held by another group.
typedef struct RowWorker {
    atomic_uint requested;
    RowPlan *plan;
    uint32_t begin, end, mxcsr;
    int iteration;
    _Alignas(64) atomic_uint completed;
    float result;
    HANDLE wake;
    volatile LONG busy;
} RowWorker;
static RowWorker workers[WAVE_LANES - 1];
static unsigned worker_limit = 1;

static void configure_workers(void)
{
    DWORD_PTR available, system;
    if (!GetProcessAffinityMask(GetCurrentProcess(), &available, &system)) return;
    unsigned count = 0;
    for (; available; available &= available - 1) ++count;
    if (selected == PARALLEL_ROWS) worker_limit = count >= 8 ? 2 : 1;
    else worker_limit = count >= 16 ? 7 : count >= 12 ? 5 : count >= 8 ? 3 : count >= 4 ? 1 : 0;
}

static float solve_lane(RowPlan *p, int iteration, unsigned lane);

static DWORD WINAPI run_worker(void *arg)
{
    RowWorker *worker = arg;
    unsigned previous = 0;
    while (WaitForSingleObject(worker->wake, INFINITE) == WAIT_OBJECT_0) {
        for (;;) {
            unsigned current;
            while ((current = atomic_load_explicit(&worker->requested, memory_order_acquire)) == previous)
                _mm_pause();
            previous = current;
            RowPlan *p = worker->plan;
            if (p) {
                _mm_setcsr(worker->mxcsr);
                worker->result = p->waves ? solve_lane(p, worker->iteration, worker->begin) :
                                            solve_range(p, worker->iteration, worker->begin, worker->end);
            }
            atomic_store_explicit(&worker->completed, current, memory_order_release);
            if (!p) break;
        }
    }
    return 0;
}

static RowWorker *acquire_worker(Profile profile)
{
    const unsigned limit = profile == PARALLEL_ROWS || profile >= NATIVE_ROWS ? worker_limit : 1;
    for (unsigned i = 0; i < limit; ++i) {
        RowWorker *worker = &workers[i];
        if (InterlockedCompareExchange(&worker->busy, 1, 0)) continue;
        if (!worker->wake) {
            worker->wake = CreateEventW(NULL, FALSE, FALSE, NULL);
            if (!worker->wake) goto fail;
            HANDLE thread = CreateThread(NULL, 0, run_worker, worker, 0, NULL);
            if (!thread) {
                CloseHandle(worker->wake);
                worker->wake = NULL;
                goto fail;
            }
            CloseHandle(thread);
        }
        if (profile >= NATIVE_ROWS || SetEvent(worker->wake)) return worker;
fail:
        InterlockedExchange(&worker->busy, 0);
        return NULL;
    }
    return NULL;
}

static unsigned dispatch(RowWorker *worker, RowPlan *plan)
{
    worker->plan = plan;
    unsigned id = atomic_load_explicit(&worker->requested, memory_order_relaxed) + 1;
    atomic_store_explicit(&worker->requested, id, memory_order_release);
    return id;
}

static void join_rows(RowWorker *worker, unsigned id)
{
    while (atomic_load_explicit(&worker->completed, memory_order_acquire) != id) _mm_pause();
}

static void release_worker(RowWorker *worker)
{
    join_rows(worker, dispatch(worker, NULL));
    InterlockedExchange(&worker->busy, 0);
}

static float parallel_pass(PassState *state, int iteration)
{
    RowPlan *p = state->plan;
    RowWorker *worker = state->worker;
    const Schedule *s = &p->schedule;
    float peak = 0;
    worker->iteration = iteration;
    worker->mxcsr = _mm_getcsr();
    uint32_t start = 0;
    for (uint32_t k = 0; k < 2*s->batches; k += 2) {
        uint32_t mid = s->ends[k], end = s->ends[k+1];
        float local;
        if (mid - start < MIN_LANE_ROWS || end - mid < MIN_LANE_ROWS) {
            local = solve_range(p, iteration, start, end);
        } else {
            worker->begin = mid;
            worker->end = end;
            unsigned id = dispatch(worker, p);
            local = solve_range(p, iteration, start, mid);
            join_rows(worker, id);
            if (worker->result > peak) peak = worker->result;
            ++state->stats.refreshes;
        }
        if (local > peak) peak = local;
        start = end;
    }
    state->stats.visits += state->size;
    state->stats.omitted += state->size - state->kept;
    return peak;
}

#include "team.h"
