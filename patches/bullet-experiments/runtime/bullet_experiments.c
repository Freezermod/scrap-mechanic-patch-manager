#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

typedef unsigned char Byte;
typedef float (*SolveGroup)(void *, void **, int, void **, int, void **, int,
                            const void *, void *, void *);
typedef float (*SolvePass)(void *, int, void **, int, void **, int, void **, int,
                           const void *, void *);

enum {
    FIXED_RETURN_RVA = 0xa5dfc9,
    SOLVER_VTABLE = 0xf2a7c8,
    SOLVE_SLOT = SOLVER_VTABLE + 0x10,
    PASS_SLOT = SOLVER_VTABLE + 0x58,
    SOLVE_RVA = 0xcf1a50,
    PASS_RVA = 0xcf26f0,
    ITERATIONS_RVA = 0xcf20d0,
    BODY_LOOKUP_RVA = 0xceeec0,
    EMPTY_CALLBACK_RVA = 0x24a0c0,
    INFO_SIZE = 0x68,
    INFO_DT = 0x0c,
    INFO_ITERATIONS = 0x14,
    INFO_MODE = 0x48,
    INFO_RESIDUAL_THRESHOLD = 0x5c,
    CAPACITY = 1 << 20
};

#include "simple_quality.h"
#include "waves.h"

typedef struct {
    int64_t started, duration;
    uint32_t bodies, manifolds, joints;
    uint32_t original, budget, passes, mode;
    float residual;
} Record;

typedef struct {
    uint32_t version, record_size, capacity, cap;
    volatile LONG count;
    uint32_t reserved;
    int64_t frequency;
    Record records[CAPACITY];
    volatile LONG64 contact_passes_skipped;
    volatile LONG64 callback_passes_skipped;
    volatile LONG64 warm_groups;
} Trace;

// Append diagnostics after the v1 counters. A negative sample marks a joint-only pass.
enum { DETAIL_LIMIT = 4096, PASSES = 210 };
typedef struct {
    uint32_t contacts, joint_rows, friction, rolling;
    float residual[PASSES];
} Detail;

typedef struct {
    uint32_t visits, omitted, refreshes;
} ContactStats;

typedef struct {
    struct RowPlan *plan;
    float *history;
    struct RowWorker *worker;
    struct RowWorker *team[WAVE_LANES-1];
    unsigned helpers;
#ifdef SM_COMPARE_NATIVE
    struct NativeCheck *check;
#endif
    uint32_t *indices;
    uint32_t size, kept, rounds;
    ContactStats stats;
    Detail *detail;
    Record *record;
    Profile profile;
    unsigned contact_passes_skipped, callback_passes_skipped;
    BOOL callbacks_ready;
} PassState;

static SolveGroup original_solve;
static SolvePass original_pass;
static Profile selected;
static const Byte *empty_callback, *fixed_return;
static Trace *trace;
static _Thread_local PassState *active;

static uint32_t word(const void *base, size_t offset)
{
    uint32_t value;
    memcpy(&value, (const Byte *)base + offset, sizeof value);
    return value;
}

static void put_word(void *base, size_t offset, uint32_t value)
{
    memcpy((Byte *)base + offset, &value, sizeof value);
}

static Byte *pointer(const void *base, size_t offset)
{
    Byte *value;
    memcpy(&value, (const Byte *)base + offset, sizeof value);
    return value;
}

static uint32_t fingerprint(const Byte *data, size_t size)
{
    uint32_t hash = 2166136261u;
    for (size_t i = 0; i < size; ++i) hash = (hash ^ data[i]) * 16777619u;
    return hash;
}

static int64_t counter(void)
{
    LARGE_INTEGER stamp;
    QueryPerformanceCounter(&stamp);
    return stamp.QuadPart;
}

static BOOL mapped_body(void *solver, const Byte *body)
{
    if (!body || !(word(body, 0x118) & 2)) return FALSE;
    const uint32_t flags = word(body, 0xe8);
    if (flags & 2) return FALSE;
    const uint32_t count = word(solver, 0x0c);
    if (flags & 1) return word(solver, 0x12c) < count;
    const uint32_t index = word(body, 0xf0);
    const Byte *storage = pointer(solver, 0x18);
    return storage && index < count && pointer(storage + (size_t)index * 0x100, 0xf0) == body;
}

static BOOL callbacks_are_empty(void *solver, void **joints, int count)
{
    if (count <= 0 || !joints) return FALSE;
    for (int i = 0; i < count; ++i) {
        const Byte *joint = joints[i];
        if (!joint || pointer(pointer(joint, 0), 0x28) != empty_callback) return FALSE;
        if (!mapped_body(solver, pointer(joint, 0x28)) ||
            !mapped_body(solver, pointer(joint, 0x30))) return FALSE;
    }
    return TRUE;
}

static BOOL uses_callbacks(Profile profile)
{
    return profile >= TRACTION || profile == CALLBACKS || profile == CONTINUOUS ||
           profile == COMBINED || profile == ALL_EXPERIMENTS ||
           profile == PERFORMANCE || profile == ADAPTIVE || profile == TURBO || profile == SPRINT;
}

static BOOL uses_contact_schedule(Profile profile)
{
    return profile == CONTACT160 || profile == COMBINED || profile == ALL_EXPERIMENTS ||
           profile == PERFORMANCE || profile == ADAPTIVE || profile == TURBO || profile == SPRINT;
}

static BOOL uses_warm_start(Profile profile)
{
    return profile == WARMSTART || profile == ALL_EXPERIMENTS;
}

static uint32_t pass_budget(Profile profile, uint32_t original)
{
    if (profile == CAP190 || profile == ALL_EXPERIMENTS) return 190;
    if (profile == PERFORMANCE || profile == ADAPTIVE || profile == EXPRESS || profile == MOMENTUM) return 150;
    if (profile == MOMENTUM120) return 120;
    if (profile == TURBO || profile == SPRINT) return 105;
    if (profile == CONTINUOUS) return 90;
    if (profile == CAP200) return 200;
    return original;
}

static BOOL skip_contacts(Profile profile, int iteration)
{
    // Keep full contact solving for the first and last 20 passes of the planned budget.
    const int middle = iteration - 20;
    if (middle < 0) return FALSE;
    if (profile == ALL_EXPERIMENTS) return middle < 150 && middle % 5 == 4;
    // Spread 40 omissions evenly, preserving both end windows and all joint passes.
    if (profile == TURBO || profile == SPRINT)
        return middle < 65 && (middle + 1) * 30 / 65 != middle * 30 / 65;
    if (profile == PERFORMANCE || profile == ADAPTIVE) {
        const int span = (int)pass_budget(profile, 210) - 40;
        return middle < span && (middle + 1) * 40 / span != middle * 40 / span;
    }
    return middle < 170 && ((middle + 1) * 50 / 170 != middle * 50 / 170);
}

#include "friction.h"

// Revisit all rows every sixth contact pass. Keep the first and last 20
// iterations intact. Only omit pairs whose previous normal impulse is zero.
static BOOL reduce_contacts(PassState *state, void *solver, int iteration)
{
    if (iteration == 0) prepare_indices(state, solver);
    const uint32_t n = state->size;
    if (!n || n != word(solver, 0x2c) || n != word(solver, 0x6c)) return FALSE;
    state->stats.visits += n;
    if (iteration < 20 || iteration >= (int)pass_budget(state->profile, 210) - 20) return FALSE;
    if (state->rounds++ % 6 == 0) return FALSE;
    if (state->rounds % 6 == 2) {
        const Byte *rows = pointer(solver, 0x38);
        uint32_t kept = 0;
        for (uint32_t i = 0; i < n; ++i) {
            if (word(rows, 0xc0*i + 0x70) & 0x7fffffff) state->indices[kept++] = i;
        }
        state->kept = kept;
        ++state->stats.refreshes;
    }
    if (state->kept == n) return FALSE;
    state->stats.omitted += n - state->kept;
    return TRUE;
}

#include "parallel_rows.h"
#include "momentum.h"
#ifdef SM_COMPARE_NATIVE
#include "native_check.h"
#endif

static float traction_pass(PassState *state, void *solver, int iteration, void **bodies, int nb,
                           void **manifolds, int nm, void **joints, int nj, const void *info, void *debug)
{
    const uint32_t n = state->size;
    if (!n || n == state->kept || n != word(solver, 0x6c) || n != word(solver, 0x2c))
        return original_pass(solver, iteration, bodies, nb, manifolds, nm, joints, nj, info, debug);
    Byte *order = pointer(solver, 0xf8);
    memcpy((Byte *)solver + 0xf8, &state->indices, sizeof(void *));
    put_word(solver, 0x6c, state->kept);
    float residual = original_pass(solver, iteration, bodies, nb, manifolds, nm, joints, nj, info, debug);
    put_word(solver, 0x6c, n);
    memcpy((Byte *)solver + 0xf8, &order, sizeof(void *));
    state->stats.visits += n;
    state->stats.omitted += n - state->kept;
    return residual;
}

static float pass(void *solver, int iteration, void **bodies, int nb,
                        void **manifolds, int nm, void **joints, int nj,
                        const void *info, void *debug)
{
    PassState *state = active;
    const BOOL verified_contact_schedule = state && uses_contact_schedule(state->profile) &&
        nm > 0 && skip_contacts(state->profile, iteration);
    static const size_t contact_counts[] = {0x2c, 0x6c, 0x8c};
    uint32_t saved[ARRAYSIZE(contact_counts)];
    if (state && state->detail && iteration == 0) {
        state->detail->contacts = word(solver, 0x2c);
        state->detail->joint_rows = word(solver, 0x4c);
        state->detail->friction = word(solver, 0x6c);
        state->detail->rolling = word(solver, 0x8c);
    }
    if (verified_contact_schedule) {
        for (size_t i = 0; i < ARRAYSIZE(contact_counts); ++i) {
            saved[i] = word(solver, contact_counts[i]);
            put_word(solver, contact_counts[i], 0);
        }
        ++state->contact_passes_skipped;
    }
    const BOOL compact = state && !verified_contact_schedule &&
        (state->profile == ADAPTIVE || state->profile == TURBO) &&
        reduce_contacts(state, solver, iteration);
    Byte *normal = NULL, *friction = NULL;
    if (compact) {
        normal = pointer(solver, 0xb8);
        friction = pointer(solver, 0xf8);
        memcpy((Byte *)solver + 0xb8, &state->indices, sizeof(void *));
        memcpy((Byte *)solver + 0xf8, &state->indices, sizeof(void *));
        put_word(solver, 0x2c, state->kept);
        put_word(solver, 0x6c, state->kept);
    }
    int legacy_count = nj;
    if (state && state->callbacks_ready && iteration > 0 && nj > 0 &&
        (state->profile < NATIVE_ROWS || state->plan)) {
        legacy_count = 0;
        ++state->callback_passes_skipped;
    }
    float residual;
    if (state && state->plan && (!state->plan->waves || state->helpers) &&
        !legacy_count && iteration > 0 &&
        iteration < (int)word(info, INFO_ITERATIONS) && plan_matches(state->plan, solver)) {
        if (state->history)
            advance_impulses(state->plan, state->history, iteration, (int)word(info, INFO_ITERATIONS));
        if (state->helpers) {
#ifdef SM_COMPARE_NATIVE
            if (iteration == 1) begin_check(state, solver, info);
#endif
            residual = wave_pass(state, iteration);
#ifdef SM_COMPARE_NATIVE
            compare_native(state->check, solver, iteration, bodies, nb, manifolds,
                           nm, joints, info, debug, residual);
#endif
            // Any additional passes requested by individual joints run in
            // the game. Do not spin during those passes or group teardown.
            if (iteration + 1 == (int)word(info, INFO_ITERATIONS))
                release_team(state);
        } else if (state->worker) residual = parallel_pass(state, iteration);
        else {
            Schedule *s = &state->plan->schedule;
            residual = solve_range(state->plan, iteration, 0, s->ends[2*s->batches-1]);
            state->stats.visits += state->size;
            state->stats.omitted += state->size - state->kept;
        }
    } else if (state && state->profile >= TRACTION && state->profile < NATIVE_ROWS &&
               iteration < (int)word(info, INFO_ITERATIONS)) {
        residual = traction_pass(state, solver, iteration, bodies, nb, manifolds, nm,
                                 joints, legacy_count, info, debug);
        if (!iteration) prepare_friction(state, solver);
    } else {
        residual = original_pass(solver, iteration, bodies, nb, manifolds, nm,
                                 joints, legacy_count, info, debug);
    }
    if (compact) {
        memcpy((Byte *)solver + 0xb8, &normal, sizeof(void *));
        memcpy((Byte *)solver + 0xf8, &friction, sizeof(void *));
        put_word(solver, 0x2c, state->size);
        put_word(solver, 0x6c, state->size);
        if (residual == 0.0f) residual = 1.0f;
    }
    if (state && state->detail && (unsigned)iteration < PASSES)
        state->detail->residual[iteration] = verified_contact_schedule ? -residual : residual;
    if (verified_contact_schedule) {
        for (size_t i = 0; i < ARRAYSIZE(contact_counts); ++i) {
            put_word(solver, contact_counts[i], saved[i]);
        }
        // A joint-only pass cannot establish that the omitted contacts have converged.
        if (residual == 0.0f) residual = 1.0f;
    }
    if (state && iteration == 0 && uses_callbacks(state->profile) &&
        (state->profile < NATIVE_ROWS || (isfinite(residual) && residual > 0.0f))) {
        // Let the original path initialize any body mappings before dropping its empty calls.
        state->callbacks_ready = callbacks_are_empty(solver, joints, nj);
        if (state->profile >= PARALLEL_ROWS &&
            (!nj || state->callbacks_ready)) {
            if (state->profile >= NATIVE_ROWS) {
                // The first pass has established body mappings. Keep all friction
                // rows for Native, even when their coefficient is zero.
                if (state->profile == NATIVE_ROWS) {
                    prepare_indices(state, solver);
                    state->kept = state->size;
                } else prepare_friction(state, solver);
                prepare_team(state, solver, word(info, INFO_ITERATIONS));
            } else state->plan = plan_rows(solver, state, word(info, INFO_ITERATIONS));
            if (state->plan && !state->helpers) {
                state->worker = acquire_worker(state->profile);
                if (!state->worker && state->profile == AUTO_ROWS) {
                    free(state->plan);
                    state->plan = NULL;
                } else if ((state->profile == MOMENTUM || state->profile == MOMENTUM120) &&
                    word(info, INFO_ITERATIONS) < 210)
                    state->history = calloc(state->plan->nj + 2*state->plan->nc, sizeof(float));
            }
        }
    }
    if (state && state->record) {
        ++state->record->passes;
        state->record->residual = residual;
    }
    return residual;
}

static float experiment(void *solver, void **bodies, int nb, void **manifolds, int nm,
                        void **joints, int nj, const void *info, void *debug, void *dispatcher)
{
    const uint32_t original = word(info, INFO_ITERATIONS);
    const uint32_t mode = word(info, INFO_MODE);
    const Profile profile = simple_profile(selected, __builtin_return_address(0) == fixed_return,
        original, mode, word(info, INFO_DT), word(info, INFO_RESIDUAL_THRESHOLD));
    // Keep small mechanisms at full stiffness even in the faster profile.
    const BOOL prediction = profile == MOMENTUM || profile == MOMENTUM120;
    const uint32_t budget = (profile == EXPRESS || prediction) && (nb < 128 || nm < 2048 ||
        (prediction && nj < 128))
        ? original : pass_budget(profile, original);
    const BOOL warm_start = uses_warm_start(profile);
    _Alignas(16) Byte settings[INFO_SIZE];
    if (budget != original || warm_start) {
        memcpy(settings, info, sizeof settings);
        put_word(settings, INFO_ITERATIONS, budget);
        if (warm_start) put_word(settings, INFO_MODE, mode | 4);
        info = settings;
    }

    PassState *previous = active;
    Record *record = NULL;
    if (trace) {
        const LONG index = InterlockedIncrement(&trace->count) - 1;
        if ((unsigned)index < CAPACITY) {
            record = &trace->records[index];
            *record = (Record){.bodies = nb, .manifolds = nm, .joints = nj,
                               .original = original, .budget = budget, .mode = mode};
            record->started = counter();
        }
    }
    PassState state = {.record = record, .profile = profile};
    if (record && record - trace->records < DETAIL_LIMIT)
        state.detail = (Detail *)(trace + 1) + (record - trace->records);
    active = &state;
    const float result = original_solve(solver, bodies, nb, manifolds, nm, joints, nj,
                                        info, debug, dispatcher);
    active = previous;
    if (state.plan) {
        if (state.helpers) release_team(&state);
        if (state.worker) release_worker(state.worker);
#ifdef SM_COMPARE_NATIVE
        close_check(state.check);
#endif
        free(state.history);
        free(state.plan);
    }
    if (state.indices) HeapFree(GetProcessHeap(), 0, state.indices);
    if (state.detail) {
        ContactStats *stats = (ContactStats *)((Detail *)(trace + 1) + DETAIL_LIMIT);
        stats[record - trace->records] = state.stats;
    }
    if (record) record->duration = counter() - record->started;
    if (trace) {
        if (state.contact_passes_skipped) {
            InterlockedAdd64(&trace->contact_passes_skipped, state.contact_passes_skipped);
        }
        if (state.callback_passes_skipped) {
            InterlockedAdd64(&trace->callback_passes_skipped, state.callback_passes_skipped);
        }
        if (warm_start) InterlockedIncrement64(&trace->warm_groups);
    }
    return result;
}

static BOOL trace_requested(void)
{
    wchar_t value[4];
    return GetEnvironmentVariableW(L"SM_BULLET_TRACE", value, ARRAYSIZE(value)) == 1 &&
           value[0] == L'1';
}

static Trace *open_trace(void)
{
    HANDLE file = CreateFileW(L"bullet-experiments.bin", GENERIC_READ | GENERIC_WRITE,
        FILE_SHARE_READ, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return NULL;
    HANDLE mapping = CreateFileMappingW(file, NULL, PAGE_READWRITE, 0, sizeof(Trace) + DETAIL_LIMIT * (sizeof(Detail) + sizeof(ContactStats)), NULL);
    CloseHandle(file);
    if (!mapping) return NULL;
    Trace *data = MapViewOfFile(mapping, FILE_MAP_WRITE, 0, 0, 0);
    CloseHandle(mapping);
    if (!data) return NULL;
    LARGE_INTEGER frequency;
    QueryPerformanceFrequency(&frequency);
    data->version = 1;
    data->record_size = sizeof(Record);
    data->capacity = CAPACITY;
    data->cap = pass_budget(selected, 0);
    data->reserved = selected;
    data->frequency = frequency.QuadPart;
    return data;
}

static BOOL replace(void **slot, void *expected, void *replacement)
{
    DWORD protection, unused;
    if (*slot != expected || !VirtualProtect(slot, sizeof *slot, PAGE_READWRITE, &protection))
        return FALSE;
    const void *previous = InterlockedCompareExchangePointer(slot, replacement, expected);
    VirtualProtect(slot, sizeof *slot, protection, &unused);
    return previous == expected;
}

static Profile parse_profile(const wchar_t *text)
{
    if (wcscmp(text, L"native") == 0) return NATIVE_ROWS;
    if (wcscmp(text, L"dynamic") == 0) return DYNAMIC_ROWS;
    if (wcscmp(text, L"parallel4") == 0) return FOUR_ROWS;
    if (wcscmp(text, L"parallel6") == 0) return SIX_ROWS;
    if (wcscmp(text, L"parallel8") == 0) return EIGHT_ROWS;
    if (wcscmp(text, L"auto") == 0) return AUTO_ROWS;
    if (wcscmp(text, L"momentum") == 0) return MOMENTUM;
    if (wcscmp(text, L"momentum120") == 0) return MOMENTUM120;
    if (wcscmp(text, L"parallel") == 0) return PARALLEL_ROWS;
    if (wcscmp(text, L"express") == 0) return EXPRESS;
    if (wcscmp(text, L"traction") == 0) return TRACTION;
    if (wcscmp(text, L"callbacks") == 0) return CALLBACKS;
    if (wcscmp(text, L"contact160") == 0) return CONTACT160;
    if (wcscmp(text, L"warmstart") == 0) return WARMSTART;
    if (wcscmp(text, L"sprint") == 0) return SPRINT;
    if (wcscmp(text, L"continuous") == 0) return CONTINUOUS;
    if (wcscmp(text, L"adaptive") == 0) return ADAPTIVE;
    if (wcscmp(text, L"turbo") == 0) return TURBO;
    if (wcscmp(text, L"performance") == 0) return PERFORMANCE;
    if (wcscmp(text, L"combined") == 0) return COMBINED;
    if (wcscmp(text, L"all") == 0) return ALL_EXPERIMENTS;
    if (wcscmp(text, L"190") == 0) return CAP190;
    if (wcscmp(text, L"200") == 0) return CAP200;
    return BASELINE;
}

static Profile configured_profile(void)
{
    wchar_t value[32];
    DWORD size = GetEnvironmentVariableW(L"SM_BULLET_PROFILE", value, ARRAYSIZE(value));
    if (size) return size < ARRAYSIZE(value) ? parse_profile(value) : BASELINE;
    size = GetEnvironmentVariableW(L"SM_BULLET_ITERATIONS", value, ARRAYSIZE(value));
    if (size) return size < ARRAYSIZE(value) ? parse_profile(value) : BASELINE;

    wchar_t path[MAX_PATH];
    const DWORD path_length = GetModuleFileNameW(NULL, path, ARRAYSIZE(path));
    if (!path_length || path_length >= ARRAYSIZE(path)) return BASELINE;
    wchar_t *name = wcsrchr(path, L'\\');
    const wchar_t mode_file[] = L"BulletExperiments.mode";
    if (!name || (size_t)(name + 1 - path) + ARRAYSIZE(mode_file) > ARRAYSIZE(path)) return BASELINE;
    memcpy(name + 1, mode_file, sizeof mode_file);
    HANDLE file = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_DELETE,
                              NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return BASELINE;
    char bytes[32];
    DWORD length = 0;
    BOOL read = ReadFile(file, bytes, sizeof bytes, &length, NULL);
    CloseHandle(file);
    if (!read || length == sizeof bytes) return BASELINE;
    while (length && (bytes[length - 1] == '\n' || bytes[length - 1] == '\r')) --length;
    for (DWORD i = 0; i < length; ++i) {
        if (!bytes[i]) return BASELINE;
        value[i] = (unsigned char)bytes[i];
    }
    value[length] = L'\0';
    return parse_profile(value);
}

static void install(HINSTANCE module)
{
    selected = configured_profile();
    const BOOL profile = trace_requested();
    if (selected == BASELINE && !profile) return;

    Byte *game = (Byte *)GetModuleHandleW(NULL);
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)game;
    const IMAGE_NT_HEADERS64 *pe = (const IMAGE_NT_HEADERS64 *)(game + dos->e_lfanew);
    if (pe->FileHeader.TimeDateStamp != 0x675841f5 || pe->OptionalHeader.SizeOfImage < 0x13e9000) return;
    const uint32_t pass_hash = fingerprint(game + PASS_RVA, 0x77c);
    // Physics Performance 0.9 and 0.10 replace seven residual updates in this function.
    if ((pass_hash != 0xf6f4e941 && pass_hash != 0xe035f4b2) ||
        fingerprint(game + 0xa5b7d0, 0x2867) != 0xdc36009a ||
        fingerprint(game + SOLVE_RVA, 0x102) != 0x2040cbf4 ||
        fingerprint(game + ITERATIONS_RVA, 0x12c) != 0x8e170e09 ||
        fingerprint(game + BODY_LOOKUP_RVA, 0x91a) != 0x6bace70b ||
        fingerprint(game + EMPTY_CALLBACK_RVA, 3) != 0x9b77e60d) return;
    fixed_return = game + FIXED_RETURN_RVA;
    empty_callback = game + EMPTY_CALLBACK_RVA;

    void **solve_slot = (void **)(game + SOLVE_SLOT);
    void **pass_slot = (void **)(game + PASS_SLOT);
    original_solve = (SolveGroup)(game + SOLVE_RVA);
    original_pass = (SolvePass)(game + PASS_RVA);
    if (*solve_slot != (void *)original_solve || *pass_slot != (void *)original_pass) return;
    HMODULE pinned;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                            (LPCWSTR)module, &pinned)) return;

    if (profile) {
        trace = open_trace();
        if (!trace) return;
    }
    if (selected == PARALLEL_ROWS || selected >= NATIVE_ROWS) configure_workers();
    const BOOL needs_pass = profile || uses_callbacks(selected) || uses_contact_schedule(selected);
    if (needs_pass && !replace(pass_slot, (void *)original_pass, (void *)pass)) return;
    if (!replace(solve_slot, (void *)original_solve, (void *)experiment) && needs_pass) {
        replace(pass_slot, (void *)pass, (void *)original_pass);
    }
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        install(module);
    }
    return TRUE;
}
