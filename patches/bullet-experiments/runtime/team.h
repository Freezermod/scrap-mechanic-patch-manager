// Parallelism across separate groups is already handled by the game. Use
// spare slots for independent work *inside* a group. Never wait for capacity.
static volatile LONG active_teams;
static volatile LONG recent_overlap;

static void release_team(PassState *state)
{
    // Tell all awake helpers to park before waiting for any single one.
    unsigned ids[WAVE_LANES-1];
    for (unsigned i = 0; i < state->helpers; ++i)
        ids[i] = dispatch(state->team[i], NULL);
    while (state->helpers) {
        unsigned i = --state->helpers;
        join_rows(state->team[i], ids[i]);
        InterlockedExchange(&state->team[i]->busy, 0);
    }
    InterlockedDecrement(&active_teams);
}

// Fixed profiles set a ceiling, never a minimum reservation. For the two
// adaptive profiles, hold the narrow choice for about seven physics ticks
// after seeing overlapping groups so the first group cannot take every slot.
static unsigned team_target(Profile profile, unsigned passes, uint32_t joints,
                            uint32_t contacts, DWORD since_overlap)
{
    if (profile == EIGHT_ROWS) return 8;
    if (profile == SIX_ROWS) return 6;
    if (profile == FOUR_ROWS) return 4;
    if (since_overlap < 180) return 2;
    // In replay, dense contacts serialize on the same few bodies. Reserve
    // wider teams for expensive articulated solves with enough independent work.
    if (profile == DYNAMIC_ROWS && passes >= 340 && joints >= 1024 &&
        joints >= 2*contacts) return 6;
    return 4;
}

static void prepare_team(PassState *state, void *solver, uint32_t passes)
{
    Profile profile = state->profile;
    if (!state->size || !worker_limit ||
        !parallel_candidate(profile, passes, word(solver, 0x4c), state->size, state->kept)) return;
    unsigned concurrent = InterlockedIncrement(&active_teams);
    DWORD last = (DWORD)InterlockedCompareExchange(&recent_overlap, 0, 0);
    DWORD now = GetTickCount();
    if (concurrent > 1) InterlockedExchange(&recent_overlap, (LONG)now);
    unsigned target = team_target(profile, passes, word(solver, 0x4c), state->size,
                                  concurrent > 1 ? 0 : now - last);
    while (state->helpers + 1 < target) {
        RowWorker *next = acquire_worker(profile);
        if (!next) break;
        state->team[state->helpers++] = next;
    }
    if (state->helpers) state->plan = plan_rows(solver, state, passes);
    // Claim slots before constructing the plan but leave them asleep until
    // it succeeds. If a wake fails, no work has been published yet.
    unsigned awake = 0;
    if (state->plan) {
        while (awake < state->helpers && SetEvent(state->team[awake]->wake)) ++awake;
        if (awake == state->helpers) return;
        free(state->plan);
        state->plan = NULL;
    }
    while (state->helpers > awake)
        InterlockedExchange(&state->team[--state->helpers]->busy, 0);
    release_team(state);
}

// A dependency always points to an earlier batch on another lane. Waiting
// for its latest writer orders both reads and writes to each body. Do not
// move even a short batch to another lane. All lanes rejoin at pass end.
static float solve_lane(RowPlan *p, int iteration, unsigned lane)
{
    const unsigned lanes = p->lanes, batches = p->waves->batches;
    const unsigned epoch = (unsigned)iteration * batches;
    const uint32_t *ends = p->waves->ends;
    float peak = 0;
    for (unsigned batch = 0; batch < batches; ++batch) {
        unsigned slot = batch*lanes + lane;
        const uint16_t *needs = p->needs + slot*lanes;
        for (unsigned j = 0; j < lanes; ++j) {
            if (!needs[j]) continue;
            while (atomic_load_explicit(&p->progress[j].through, memory_order_acquire) <
                   epoch + needs[j]) _mm_pause();
        }
        float local = solve_range(p, iteration, slot ? ends[slot-1] : 0, ends[slot]);
        if (local > peak) peak = local;
        atomic_store_explicit(&p->progress[lane].through, epoch + batch + 1,
                              memory_order_release);
    }
    return peak;
}

static float wave_pass(PassState *state, int iteration)
{
    RowPlan *p = state->plan;
    unsigned ids[WAVE_LANES-1];
    unsigned mxcsr = _mm_getcsr();
    for (unsigned j = 0; j < state->helpers; ++j) {
        RowWorker *worker = state->team[j];
        worker->iteration = iteration;
        worker->mxcsr = mxcsr;
        worker->begin = j+1;
        ids[j] = dispatch(worker, p);
    }
    float peak = solve_lane(p, iteration, 0);
    for (unsigned j = 0; j < state->helpers; ++j) {
        RowWorker *worker = state->team[j];
        join_rows(worker, ids[j]);
        if (worker->result > peak) peak = worker->result;
    }
    state->stats.refreshes += state->helpers;
    state->stats.visits += state->size;
    state->stats.omitted += state->size - state->kept;
    return peak;
}
