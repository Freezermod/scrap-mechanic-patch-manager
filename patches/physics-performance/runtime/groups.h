/* The broadphase can join two trains long before there is a constraint
 * between them. Only subdivide the solve, after the game has handled wakeups
 * and built the final joint and manifold lists. Never modify its islands. */
#include <stdlib.h>

typedef unsigned char Part;
typedef float (GAME_ABI *SolveGroup)(void *, Part **, int, Part **, int, Part **, int,
                                     void *, void *, void *);
static SolveGroup original_solve;

enum {
    BODY_LIMIT = 1024, LINK_LIMIT = 32768, TABLE_SIZE = 2 * BODY_LIMIT,
    MANIFOLD_BODIES = 0x350, JOINT_BODIES = 0x28,
    UNKNOWN_BODY = -1, FIXED_BODY = -2, TOO_LARGE = -3, MIN_BATCH = 16
};

typedef struct {
    Part **bodies, **contacts, **joints;
    int nb, nm, nj;
} SolveBatch;

typedef struct {
    IslandJob job;
    SolveBatch batch[2];
    void *pool, *info, *debug, *dispatcher;
} SolveJob;

typedef struct {
    Part **bodies;
    // One-based indices into the input list. Zero marks an empty slot.
    uint16_t indices[TABLE_SIZE];
    int parent[BODY_LIMIT], size[BODY_LIMIT];
    unsigned char side[BODY_LIMIT];
    // One dynamic endpoint per link. The pointer lists are allocated separately.
    uint16_t owner[];
} Components;
_Static_assert(BODY_LIMIT <= UINT16_MAX, "body indices must fit in the scratch table");

static inline int read_int(const void *base, int offset)
{
    int value;
    memcpy(&value, (const Part *)base + offset, sizeof value);
    return value;
}

// At most 1024 insertions in 2048 slots. An absent static endpoint is
// immovable terrain or another fixed object. Do not guess for moving platforms.
static int body_index(Components *set, Part *body, int insert)
{
    if (!body) return UNKNOWN_BODY;
    uint32_t hash = (uint32_t)((uintptr_t)body >> 4) * 2654435761u;
    unsigned k = hash >> 21;
    while (set->indices[k]) {
        int i = set->indices[k] - 1;
        if (set->bodies[i] == body) return i;
        k = (k + 1) & (TABLE_SIZE - 1);
    }
    if (insert < 0) return (body[FLAGS] & 3) == 1 ? FIXED_BODY : UNKNOWN_BODY;
    set->indices[k] = insert + 1;
    return insert;
}

static int component(Components *set, int i)
{
    while (i != set->parent[i]) {
        set->parent[i] = set->parent[set->parent[i]];
        i = set->parent[i];
    }
    return i;
}

static int connect_bodies(Components *set, const Part *link, int offset, int limit)
{
    if (!link) return UNKNOWN_BODY;
    Part *pair[2];
    memcpy(pair, link + offset, sizeof pair);
    int a = body_index(set, pair[0], -1), b = body_index(set, pair[1], -1);
    if (a == UNKNOWN_BODY || b == UNKNOWN_BODY) return UNKNOWN_BODY;
    if (a == FIXED_BODY) return b;
    if (b >= 0) {
        int x = component(set, a), y = component(set, b);
        if (x != y) {
            set->parent[y] = x;
            set->size[x] += set->size[y];
            // Components can only grow. If fewer than MIN_BATCH bodies remain
            // outside this one, no later edge can make a split possible.
            if (set->size[x] > limit) return TOO_LARGE;
        }
    }
    return a;
}

// A split requires checking every manifold, even those with zero current points.
// Rebuild the graph on every call so the first real contact re-couples the solve.
static int divide_group(Components *set, SolveBatch in)
{
    int limit = in.nb - MIN_BATCH;
    set->bodies = in.bodies;
    memset(set->indices, 0, sizeof set->indices);
    for (int i = 0; i < in.nb; ++i) {
        Part *body = in.bodies[i];
        if (!body || (body[FLAGS] & 3) || body_index(set, body, i) != i) return 0;
        set->parent[i] = i;
        set->size[i] = 1;
    }
    for (int i = 0; i < in.nj; ++i) {
        Part *joint = in.joints[i];
        if (!joint || read_int(joint, 0x20) > 0) return 0; // Custom iteration budget.
        int owner = connect_bodies(set, joint, JOINT_BODIES, limit);
        if (owner < 0) return 0;
        set->owner[in.nm + i] = owner;
    }
    for (int i = 0; i < in.nm; ++i) {
        int owner = connect_bodies(set, in.contacts[i], MANIFOLD_BODIES, limit);
        if (owner < 0) return 0;
        set->owner[i] = owner;
    }

    // Count in body order to preserve the original tie break between
    // equal-size components, regardless of their root or last union.
    memset(set->size, 0, in.nb * sizeof(int));
    int largest = 0;
    for (int i = 0; i < in.nb; ++i) {
        int k = component(set, i);
        ++set->size[k];
        if (set->size[k] > set->size[largest]) largest = k;
    }
    // Balance whole components, keeping the largest on side zero.
    set->side[largest] = 0;
    int sizes[2] = {set->size[largest], 0};
    for (int i = 0; i < in.nb; ++i) {
        if (!set->size[i] || i == largest) continue;
        int side = sizes[1] <= sizes[0];
        sizes[side] += set->size[i];
        set->side[i] = side;
    }
    for (int i = 0; i < in.nb; ++i) set->side[i] = set->side[component(set, i)];
    return 1;
}

// Stable partition. Keep each solver's original body, contact and constraint order.
static int separate_lists(SolveBatch *batch, const Components *set, SolveBatch in, Part **storage)
{
    for (int i = 0; i < in.nb; ++i) ++batch[set->side[i]].nb;
    for (int i = 0; i < in.nm; ++i) ++batch[set->side[set->owner[i]]].nm;
    for (int i = 0; i < in.nj; ++i) ++batch[set->side[set->owner[in.nm + i]]].nj;
    for (int k = 0; k < 2; ++k) {
        SolveBatch *s = &batch[k];
        if (!s->nm || !s->nj || s->nb < MIN_BATCH) return 0;
        s->bodies = storage;
        s->contacts = s->bodies + s->nb;
        s->joints = s->contacts + s->nm;
        storage = s->joints + s->nj;
        s->nb = s->nm = s->nj = 0;
    }
    for (int i = 0; i < in.nb; ++i) {
        SolveBatch *s = &batch[set->side[i]];
        s->bodies[s->nb++] = in.bodies[i];
    }
    for (int i = 0; i < in.nm; ++i) {
        SolveBatch *s = &batch[set->side[set->owner[i]]];
        s->contacts[s->nm++] = in.contacts[i];
    }
    for (int i = 0; i < in.nj; ++i) {
        SolveBatch *s = &batch[set->side[set->owner[in.nm + i]]];
        s->joints[s->nj++] = in.joints[i];
    }
    return 1;
}

static void GAME_ABI solve_range(const IslandJob *base, int first, int end)
{
    const SolveJob *job = (const SolveJob *)base;
    for (int k = first; k < end; ++k) {
        const SolveBatch *s = &job->batch[k];
        original_solve(job->pool, s->bodies, s->nb, s->contacts, s->nm, s->joints, s->nj,
                       job->info, job->debug, job->dispatcher);
    }
}

static float GAME_ABI solve_group(void *pool, Part **b, int n, Part **m, int p, Part **c, int j,
                                  void *info, void *debug, void *dispatcher)
{
    // Fixed Simple levels only. Skip Smart's per-group quality selection,
    // reordered rows, nonzero residual tolerances and custom iteration limits.
    if (parallel_for && n >= 48 && n <= BODY_LIMIT && p >= 2 && p <= LINK_LIMIT &&
        j >= 16 && j <= LINK_LIMIT && b && m && c && pool && info &&
        read_int(pool, 0x68) == 1 && (unsigned)read_int(pool, 0x6c) < 8 &&
        read_int(info, 0x48) == 256 && read_int(info, 0x5c) == 0) {
        static const IslandWorker worker = {NULL, solve_range};
        SolveJob job = {.job.worker = &worker, .pool = pool, .info = info,
                        .debug = debug, .dispatcher = dispatcher};
        SolveBatch in = {b, m, c, n, p, j};
        Components *set = malloc(sizeof *set + (p + j) * sizeof set->owner[0]);
        if (set) {
            Part **storage = divide_group(set, in) ? malloc((n + p + j) * sizeof *storage) : NULL;
            int ready = storage && separate_lists(job.batch, set, in, storage);
            free(set);
            if (ready) {
                parallel_for(0, 2, 1, &job.job);
                free(storage);
                return 0.0f; // SolverPool's fixed-quality path always returns zero.
            }
            free(storage);
        }
    }
    return original_solve(pool, b, n, m, p, c, j, info, debug, dispatcher);
}
