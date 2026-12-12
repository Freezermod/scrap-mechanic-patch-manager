typedef float *GAME_ABI Hull(float *, const float *, const float *, int, const float *);
extern Hull old_hull, new_hull;
typedef void Corner(const float *, const float *, float *);
typedef void Query(const Transform *, const float *, float *);
extern Corner old_corner, new_corner;
extern Query old_query, new_query;

typedef void Initial(const Transform *, const float *, float *, int);
typedef void Extents(const Transform *, const float *, float *, float);
extern Initial old_initial, new_initial;
extern Extents old_extents, new_extents;

static void check_support_mode(void)
{
    static const float special[] = {0, -0.0f, 1, -1, INFINITY, -INFINITY, NAN, 0x1p-145f};
    _Alignas(16) float dir[12], vertices[9 * 4], shape[16] = {0}, left[22], right[22];
    _Alignas(16) Transform frames[2];
    uint32_t previous = seed;
    for (int n = 0; n < 250000; ++n) {
        for (int i = 0; i < 12; ++i) dir[i] = sample();
        for (int i = 0; i < 36; ++i) vertices[i] = sample();
        for (int i = 0; i < 8; ++i) shape[8 + i] = sample();
        int count = 1 + n % 9;
        if (n % 2) dir[(n / 9) % 3] = special[(n / 2) % 8];
        if (n % 7 == 0) {
            // All vertices tie even when their coordinates differ.
            dir[0] = dir[1] = dir[2] = 0;
        } else if (n % 11 == 0 && count >= 3) {
            // Tie a later maximum with the last vertex across a group
            // or tail boundary. The other coordinates identify the winner.
            dir[0] = shape[8] = 1;
            dir[1] = dir[2] = 0;
            vertices[4] = vertices[4 * (count - 1)] = 2;
        }
        if (n % 5 == 0) vertices[(n / 5) % (4 * count)] = NAN;
        old_hull(left, dir, vertices, count, shape + 8);
        new_hull(right, dir, vertices, count, shape + 8);
        if (memcmp(left, right, 16)) {
            fprintf(stderr, "Hull mismatch at %d (%d points)\n", n, count);
            exit(1);
        }
        old_corner(shape, dir, left);
        new_corner(shape, dir, right);
        if (memcmp(left, right, 16)) {
            fprintf(stderr, "Box mismatch at %d\n", n);
            exit(1);
        }
        transform(frames, n);
        transform(frames + 1, n + 1);
        old_initial(frames, dir, left, n & 1);
        new_initial(frames, dir, right, n & 1);
        if (memcmp(left, right, 20 * sizeof(float))) {
            fprintf(stderr, "Initial support mismatch at %d\n", n);
            exit(1);
        }
        old_extents(frames, shape, left, shape[9]);
        new_extents(frames, shape, right, shape[9]);
        if (memcmp(left, right, 8 * sizeof(float))) {
            fprintf(stderr, "Shape bounds mismatch at %d\n", n);
            exit(1);
        }
        old_query(frames, dir, left);
        new_query(frames, dir, right);
        if (memcmp(left, right, sizeof left)) {
            fprintf(stderr, "GJK mismatch at %d\n", n);
            exit(1);
        }
    }
    seed = previous;
}

static void check_support(void)
{
    unsigned flags = _mm_getcsr();
    _mm_setcsr(flags & ~0x8040);
    check_support_mode();
    _mm_setcsr(flags | 0x8040);
    check_support_mode();
    _mm_setcsr(flags);
    puts("250,000 support cases matched with denormal handling enabled and disabled.");
}

/* Compare the individual operations on the same inputs, alternating
 * which implementation runs first. Times include the ABI test wrappers. */
static void benchmark_support(void)
{
    enum { SETS = 256, LOOPS = 200000 };
    typedef struct {
        Transform frames[2];
        float dir[12], vertices[9 * 4], shape[16];
    } Input;
    _Alignas(16) static Input data[SETS];
    _Alignas(16) float result[22];
    for (int i = 0; i < SETS; ++i) {
        Input *d = data + i;
        transform(d->frames, i);
        transform(d->frames + 1, i + 1);
        for (int j = 0; j < 12; ++j) d->dir[j] = sample();
        for (int j = 0; j < 36; ++j) d->vertices[j] = sample();
        for (int j = 8; j < 16; ++j) d->shape[j] = sample();
    }
    const char *labels[] = {"Box support", "Small hull support", "Initial transform",
                            "GJK transform", "Bounds projection"};
    for (int op = 0; op < 5; ++op) {
        double times[2][RUNS];
        for (int run = 0; run < RUNS; ++run) {
            for (int i = 0; i < 2; ++i) {
                int k = (run & 1) ^ i;
                double t = now();
                for (int j = 0; j < LOOPS; ++j) {
                    Input *d = data + (j % SETS);
                    switch (op) {
                    case 0:
                        (k ? new_corner : old_corner)(d->shape, d->dir, result);
                        break;
                    case 1:
                        (k ? new_hull : old_hull)(result, d->dir, d->vertices, 6 + 2 * (j & 1),
                                                  d->shape + 8);
                        break;
                    case 2:
                        (k ? new_initial : old_initial)(d->frames, d->dir, result, 0);
                        break;
                    case 3:
                        (k ? new_query : old_query)(d->frames, d->dir, result);
                        break;
                    case 4:
                        (k ? new_extents : old_extents)(d->frames, d->shape, result, 0.04f);
                        break;
                    }
                }
                times[k][run] = (now() - t) / LOOPS;
            }
        }
        for (int k = 0; k < 2; ++k) qsort(times[k], RUNS, sizeof(double), order);
        printf("%s median ns per call: %.2f -> %.2f\n", labels[op],
               times[0][RUNS / 2], times[1][RUNS / 2]);
    }
}
