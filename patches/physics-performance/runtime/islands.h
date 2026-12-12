/* Scrap Mechanic 0.7.3.776 uses a synchronous Bullet parallel-for. Its job
 * object has two virtual slots (destructor, range callback). The caller owns
 * it and all scratch space until the scheduler returns. */
#include <stdint.h>
#include <string.h>

#define GAME_ABI __attribute__((ms_abi))
enum { CHUNKS = 32, SAVED = 63, PARALLEL_MIN = 32768 };
enum { FLAGS = 0xe8, TAG = 0xec, COMPANION = 0xf0, FRACTION = 0x130 };
typedef struct IslandJob IslandJob;
typedef struct {
    void *unused_destructor;
    void (GAME_ABI *run)(const IslandJob *, int, int);
} IslandWorker;
typedef void (GAME_ABI *ParallelFor)(int, int, int, const IslandJob *);
static ParallelFor parallel_for;

typedef struct {
    int count;
    int indices[SAVED];
} DynamicList;
struct IslandJob {
    const IslandWorker *worker;
    unsigned char **items;
    int count;
    DynamicList *lists;
};

static inline void set_field(unsigned char *body, int field, int value)
{
    memcpy(body + field, &value, sizeof value);
}

static inline int boundary(const IslandJob *job, int chunk)
{
    return (int)((int64_t)job->count * chunk / CHUNKS);
}

/* Each entry in Bullet's world array owns a distinct collision object.
 * Neither pass calls out or changes the array. Only perform independent
 * writes here. Workers never touch the union-find tree or assign indices. */
static inline void reset_body(unsigned char *body, int scatter, int dynamic)
{
    if (!scatter) {
        set_field(body, COMPANION, -1);
        // The hit fraction often already holds 1.0 on sleeping scenery.
        // Compare its bits so a different value always gets reset.
        int fraction;
        memcpy(&fraction, body + FRACTION, sizeof fraction);
        if (fraction != 0x3f800000) set_field(body, FRACTION, 0x3f800000);
    } else if (!dynamic) {
        set_field(body, TAG, -1);
        set_field(body, COMPANION, -2);
    }
}

static inline void reset_ranges(const IslandJob *job, int first, int end, int scatter)
{
    for (int k = first; k < end; ++k) {
        DynamicList *list = job->lists + k;
        int n = 0, stop = boundary(job, k + 1);
        for (int i = boundary(job, k); i < stop; ++i) {
            if (stop - i > 48) __builtin_prefetch(job->items[i + 48] + FLAGS);
            unsigned char *body = job->items[i];
            int dynamic = !(body[FLAGS] & 3);
            if (dynamic) {
                if (n < SAVED) list->indices[n] = i;
                ++n;
            }
            reset_body(body, scatter, dynamic);
        }
        list->count = n;
    }
}

static void GAME_ABI prepare_range(const IslandJob *job, int first, int end)
{
    reset_ranges(job, first, end, 0);
}

static void GAME_ABI scatter_range(const IslandJob *job, int first, int end)
{
    reset_ranges(job, first, end, 1);
}

/* Follow the game's parent -> grandparent path shortening in body order. */
static inline void assign_dynamic(unsigned char *body, unsigned char *links, int next, int index)
{
    int root = next;
    if (links) {
        for (;;) {
            int parent, grandparent;
            unsigned char *node = links + (size_t)root * 8;
            memcpy(&parent, node, 4);
            if (parent == root) break;
            memcpy(&grandparent, links + (size_t)parent * 8, 4);
            memcpy(node, &grandparent, 4);
            root = grandparent;
        }
        memcpy(links + (size_t)next * 8 + 4, &index, 4);
        set_field(body, COMPANION, -1);
    }
    set_field(body, TAG, root);
}

static __attribute__((noinline)) int parallel_islands(unsigned char **items, int count,
                                                      unsigned char *links, int scatter)
{
    static const IslandWorker prepare = {NULL, prepare_range}, finish = {NULL, scatter_range};
    DynamicList output[CHUNKS];
    IslandJob job = {scatter ? &finish : &prepare, items, count, output};
    parallel_for(0, CHUNKS, 1, &job);

    // Commit in array order regardless of worker order. If the buffer
    // filled, resume after its last saved index and read only the suffix.
    int next = 0;
    for (int k = 0; k < CHUNKS; ++k) {
        const DynamicList *list = output + k;
        if (list->count > SAVED) {
            int stop = boundary(&job, k + 1);
            for (int p = 0; p < SAVED; ++p) {
                int i = list->indices[p];
                assign_dynamic(items[i], links, next++, i);
            }
            for (int i = list->indices[SAVED - 1] + 1; i < stop; ++i) {
                if (stop - i > 48) __builtin_prefetch(items[i + 48] + FLAGS);
                if (!(items[i][FLAGS] & 3)) assign_dynamic(items[i], links, next++, i);
            }
        } else {
            for (int p = 0; p < list->count; ++p) {
                int i = list->indices[p];
                assign_dynamic(items[i], links, next++, i);
            }
        }
    }
    return next;
}

static inline int scan_islands(void *world, void *forest)
{
    int count;
    memcpy(&count, (unsigned char *)world + 12, 4);
    if (count <= 0) return 0;
    unsigned char **items, *links = NULL;
    memcpy(&items, (unsigned char *)world + 24, sizeof items);
    if (forest) memcpy(&links, (unsigned char *)forest + 24, sizeof links);
    if (parallel_for && count >= PARALLEL_MIN)
        return parallel_islands(items, count, links, forest != NULL);

    int next = 0;
    for (int i = 0; i < count; ++i) {
        if (count - i > 80) __builtin_prefetch(items[i + 80] + FLAGS);
        unsigned char *body = items[i];
        int dynamic = !(body[FLAGS] & 3);
        reset_body(body, forest != NULL, dynamic);
        if (dynamic) assign_dynamic(body, links, next++, i);
    }
    return next;
}

int GAME_ABI prepare_islands(void *world)
{
    return scan_islands(world, NULL);
}

void GAME_ABI scatter_islands(void *forest, void *world)
{
    scan_islands(world, forest);
}
