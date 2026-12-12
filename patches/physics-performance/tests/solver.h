typedef float __attribute__((ms_abi)) Solve(float *, float *, float *);
extern Solve old_cee2a0, new_cee2a0, old_cee880, new_cee880;
extern float old_max(float, float), old_snapshot(float, float), new_max(float, float);
extern void old_cached_a(const Bodies *, Transform *), old_cached_b(const Bodies *, Transform *),
    new_cached(const Bodies *, Transform *);

typedef struct {
    float a[48], b[48], row[48];
} State;

static void check_solver(int n)
{
    _Alignas(16) State initial, before, after;
    for (int i = 0; i < 48; ++i) {
        initial.a[i] = sample();
        initial.b[i] = sample();
        initial.row[i] = sample();
    }
    initial.row[33] = n % 19 ? 0.5f + sample() : 0.25f;
    initial.row[36] = -fabsf(sample());
    initial.row[37] = fabsf(sample());
    if (n % 8 == 0)
        initial.row[36] = initial.row[37] = 0;
    Solve *rows[] = {old_cee2a0, new_cee2a0, old_cee880, new_cee880};
    for (int r = 0; r < 4; r += 2) {
        before = after = initial;
        for (int it = 0; it < 4; it++) {
            float x = rows[r](before.a, n % 5 ? before.b : before.a, before.row);
            float y = rows[r + 1](after.a, n % 5 ? after.b : after.a, after.row);
            if (memcmp(&before, &after, sizeof before) || memcmp(&x, &y, sizeof x)) {
                fprintf(stderr, "Solver mismatch on case %d row %d iteration %d\n", n, r, it);
                exit(1);
            }
        }
    }
}

static void check_extra(int n, const Bodies *body)
{
    Transform a, b, c;
    old_cached_a(body, &a);
    old_cached_b(body, &b);
    new_cached(body, &c);
    if (memcmp(&a, &c, sizeof a) || memcmp(&b, &c, sizeof b)) {
        fprintf(stderr, "Cached transform mismatch at %d\n", n);
        exit(1);
    }
    float f = n % 101 ? sample() : NAN;
    float g = n % 103 ? sample() : NAN;
    float x = old_max(f, g), y = old_snapshot(f, g), z = new_max(f, g);
    if (memcmp(&x, &z, sizeof x) || memcmp(&y, &z, sizeof y)) {
        fprintf(stderr, "Maximum mismatch at %d\n", n);
        exit(1);
    }
}

typedef struct {
    uint32_t words[80];
} Body;
typedef struct {
    int padding[3], count;
    void *reserved;
    Body **items;
} List;
extern int old_islands(List *), new_islands(List *);
extern Body **old_activation(List *, Body **), **new_activation(List *, Body **);
static void check_lists(void)
{
    Body a[128] = {0}, b[128], *items[128], *old[128], *patched[128];
    List list = {.items = items};
    for (int size = 1; size <= 128; size++) {
        list.count = size;
        for (int i = 0; i < size; i++) {
            a[i].words[0xe8 / 4] = seed & 3;
            sample();
            a[i].words[0xf8 / 4] = seed % 6;
            sample();
            a[i].words[0x118 / 4] = seed & 2;
            sample();
            items[i] = a + i;
        }
        memcpy(b, a, sizeof b);
        int count = old_islands(&list);
        for (int i = 0; i < size; i++)
            items[i] = b + i;
        if (count != new_islands(&list) || memcmp(a, b, sizeof a))
            exit(2);
        size_t length = old_activation(&list, old) - old;
        if (new_activation(&list, patched) != patched + length ||
            memcmp(old, patched, length * sizeof(*old)))
            exit(3);
    }
    puts("Body state and callback order matched for array sizes 1 through 128.");
}

/* Alternate stock and replacement routines on the same synthetic
 * constraint data. Include both independent rows and dependency chains. */
static void benchmark_rows(void)
{
    _Alignas(16) State start[64] = {0}, working[64];
    for (int n = 0; n < 64; ++n) {
        State *s = &start[n];
        for (int i = 0; i < 48; ++i) {
            s->a[i] = sample();
            s->b[i] = sample();
            s->row[i] = sample() * 0.1f;
        }
        s->row[33] = 0.1f;
        s->row[35] = 0.05f;
        s->row[36] = -1;
        s->row[37] = 1;
    }
    Solve *rows[] = {old_cee2a0, new_cee2a0, old_cee880, new_cee880};
    for (int mask = 0; mask <= 63; mask += 63) {
        double times[4][RUNS];
        for (int run = 0; run < RUNS; ++run) {
            for (int i = 0; i < 4; ++i) {
                int which = i ^ (run & 1);
                memcpy(working, start, sizeof start);
                double t = now();
                for (int j = 0; j < REPS; ++j) {
                    State *s = &working[j & mask];
                    rows[which](s->a, s->b, working[j & 63].row);
                }
                times[which][run] = (now() - t) / REPS;
            }
        }
        for (int i = 0; i < 4; ++i)
            qsort(times[i], RUNS, sizeof(double), order);
        for (int i = 0; i < 4; i += 2)
            printf("%s %s median ns per row: %.2f -> %.2f\n", mask ? "Independent" : "Chained",
                   i ? "contact" : "limits", times[i][RUNS / 2], times[i + 1][RUNS / 2]);
    }
}

typedef struct {
    int parent, body;
} Link;
typedef struct {
    char pad[24];
    Link *links;
} Forest;
extern void __attribute__((ms_abi)) old_scatter(Forest *, List *), new_scatter(Forest *, List *);

static void check_scatter(void)
{
    Body a[512] = {0}, b[512], *items[512];
    Link x[512] = {0}, y[512];
    List list = {.items = items};
    for (int size = 0; size <= 512; ++size) {
        list.count = size;
        for (int i = 0; i < size; i++) {
            sample();
            a[i].words[0xe8 / 4] = (seed % 6) & 3;
            items[i] = a + i;
            x[i].parent = i == 0 ? 0 : (int)(seed % (i + 1));
        }
        memcpy(y, x, sizeof x);
        memcpy(b, a, sizeof a);
        old_scatter(&(Forest){.links = x}, &list);
        for (int i = 0; i < size; i++)
            items[i] = b + i;
        new_scatter(&(Forest){.links = y}, &list);
        if (memcmp(a, b, sizeof a) || memcmp(x, y, sizeof x)) {
            fprintf(stderr, "Island assignment mismatch at size %d\n", size);
            exit(1);
        }
    }
    puts("Island assignments and parent links matched for sizes 0 through 512.");
}
