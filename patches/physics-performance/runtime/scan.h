/* Search only until the first callback. Anything it can change must
 * be read after the call. No pointers or decisions survive a tick. */
typedef struct {
    IslandJob ranges;
    int first[CHUNKS];
} Search;

static inline void search_ranges(const IslandJob *job, int first, int end, int kinematic)
{
    Search *search = (Search *)job;
    for (int k = first; k < end; k++) {
        int stop = boundary(job, k + 1);
        int i = boundary(job, k);
        for (; i < stop; ++i) {
            if (stop - i > 48)
                __builtin_prefetch(job->items[i + 48] + (kinematic ? FLAGS : 0xf8));
            unsigned char *body = job->items[i];
            if (kinematic && !(body[FLAGS] & 2)) continue;
            int state;
            memcpy(&state, body + 0xf8, sizeof state);
            if (state != 2 && (kinematic ? (body[0x118] & 2) : state != 5)) break;
        }
        search->first[k] = i < stop ? i : job->count;
    }
}

static void GAME_ABI find_kinematic(const IslandJob *job, int start, int end)
{
    search_ranges(job, start, end, 1);
}

static void GAME_ABI find_active(const IslandJob *job, int start, int end)
{
    search_ranges(job, start, end, 0);
}

static int first_candidate(unsigned char **items, int count, int kinematic)
{
    static const IslandWorker moving = {NULL, find_kinematic}, active = {NULL, find_active};
    Search search;
    search.ranges = (IslandJob){kinematic ? &moving : &active, items, count, NULL};
    parallel_for(0, CHUNKS, 1, &search.ranges);
    for (int k = 0; k < CHUNKS; ++k)
        if (search.first[k] < count) return search.first[k];
    return count;
}

int GAME_ABI activation_start(unsigned char *world)
{
    int count;
    memcpy(&count, world + 12, 4);
    if (!parallel_for || count < PARALLEL_MIN) return 0;
    unsigned char **items;
    memcpy(&items, world + 24, sizeof items);
    return first_candidate(items, count, 1);
}
