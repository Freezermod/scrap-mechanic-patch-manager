/* Twenty synthetic bodies with 64 unit cubes per body. Each node has
 * an aligned bounding box and two child pointers at offsets 40 and 48. */
typedef struct Node {
    Box box;
    void *parent;
    struct Node *child[2];
    long pad;
} Node;
typedef struct {
    Node *a, *b;
} Hit;
typedef void Walk(Node *, Node *, Transform *, Hit **);
extern Walk old_tree, new_tree;
enum { OBJECTS = 20, LEAVES = 64, MAX_HITS = 190 * LEAVES * LEAVES };
_Alignas(16) static Node trees[OBJECTS][2 * LEAVES];
static Hit hits[2][MAX_HITS];

static void split(Node *node, int axis)
{
    if (axis == 6)
        return;
    int k = axis % 3;
    for (int i = 0; i < 2; i++) {
        Node *child = node->child[i];
        child->box = node->box;
        float mid = (node->box.lo[k] + node->box.hi[k]) / 2;
        if (i)
            child->box.lo[k] = mid;
        else
            child->box.hi[k] = mid;
        split(child, axis + 1);
    }
}

static size_t scene(Walk *walk, Hit *out, float spacing)
{
    Hit *cursor = out;
    for (int i = 0; i < OBJECTS; i++) {
        for (int j = i + 1; j < OBJECTS; j++) {
            Transform t = {{{1},
                            {0, 1},
                            {0, 0, 1},
                            {(j % 5 - i % 5) * spacing, (j / 5 - i / 5) * spacing, 0}}};
            walk(&trees[i][1], &trees[j][1], &t, &cursor);
        }
    }
    return cursor - out;
}

/* Starting at different depths exercises both one-sided expansions.
 * The dense benchmark alone mostly expands two internal nodes together. */
static void check_subtrees(void)
{
    for (int n = 0; n < 10000; n++) {
        Node *a = &trees[0][1 << (n % 7)];
        Node *b = &trees[1][1 << ((n / 7) % 7)];
        Transform t;
        transform(&t, n);
        for (int i = 0; i < 3; ++i)
            t.row[3][i] *= 0.0625f;
        Hit *left = hits[0], *right = hits[1];
        old_tree(a, b, &t, &left);
        new_tree(a, b, &t, &right);
        size_t count = left - hits[0];
        if (right != hits[1] + count || memcmp(hits[0], hits[1], count * sizeof(Hit))) {
            fprintf(stderr, "Subtree traversal or pair order mismatch at %d\n", n);
            exit(1);
        }
    }
    puts("10,000 subtree walks matched in count and order.");
}

static int allocations, releases;
unsigned char move_leaf;

void GAME_ABI *allocate_pairs(size_t bytes, int alignment)
{
    if (alignment != 16 || !bytes || bytes % sizeof(Hit)) exit(1);
    ++allocations;
    void *memory = aligned_alloc(16, bytes);
    if (!memory) exit(1);
    return memory;
}

void GAME_ABI free_pairs(void *memory)
{
    ++releases;
    free(memory);
}

/* The rightmost path leaves one pending sibling at each level. Force
 * two stack expansions, then repeat with a callback moving the shared
 * leaf out of reach. No bounds may be reused across that callback. */
static void check_deep_tree(void)
{
    enum { DEPTH = 300 };
    _Alignas(16) Node nodes[2 * DEPTH + 1] = {0}, leaf = {0};
    Transform t = {{{1}, {0, 1}, {0, 0, 1}, {0}}};
    for (int i = 0; i < DEPTH; ++i) {
        nodes[i].child[0] = &nodes[DEPTH + 1 + i];
        nodes[i].child[1] = &nodes[i + 1];
    }
    Walk *walks[] = {old_tree, new_tree};
    for (int move = 0; move < 2; ++move) {
        move_leaf = move;
        size_t expected = move ? 1 : DEPTH + 1;
        for (int k = 0; k < 2; ++k) {
            allocations = releases = 0;
            leaf.box = (Box){{0}, {1, 1, 1}};
            Hit *cursor = hits[k];
            walks[k](nodes, &leaf, &t, &cursor);
            if (allocations != 2 || releases != 2 || cursor != hits[k] + expected) {
                fprintf(stderr, "Unexpected stack growth or hit count (walk %d, move %d)\n", k, move);
                exit(1);
            }
        }
        if (memcmp(hits[0], hits[1], expected * sizeof(Hit))) exit(1);
    }
    move_leaf = 0;
    puts("Deep traversal matched through stack growth and a moving leaf callback.");
}

static void benchmark_scene(void)
{
    for (int i = 0; i < OBJECTS; i++) {
        Node *tree = trees[i];
        tree[1].box = (Box){{0, 0, 0}, {4, 4, 4}};
        for (int j = 1; j < LEAVES; j++) {
            tree[j].child[0] = &tree[j * 2];
            tree[j].child[1] = &tree[j * 2 + 1];
        }
        split(&tree[1], 0);
    }
    check_subtrees();
    check_deep_tree();
    Walk *walks[] = {old_tree, new_tree};
    for (int spacing = 5; spacing >= 3; spacing--) {
        size_t count = scene(old_tree, hits[0], spacing);
        if (scene(new_tree, hits[1], spacing) != count ||
            memcmp(hits[0], hits[1], count * sizeof(Hit))) {
            fprintf(stderr, "Tree walk mismatch at spacing %d\n", spacing);
            exit(1);
        }
        double times[2][RUNS];
        int reps = spacing == 5 ? 500 : 20;
        for (int run = 0; run < RUNS; run++) {
            for (int i = 0; i < 2; i++) {
                int w = i ^ (run & 1);
                double start = now();
                for (int n = 0; n < reps; n++)
                    scene(walks[w], hits[w], spacing);
                times[w][run] = (now() - start) / reps / 1000;
            }
        }
        for (int i = 0; i < 2; i++)
            qsort(times[i], RUNS, sizeof(double), order);
        printf("Spacing %d, %zu leaf pairs, median us per tree search: %.2f -> %.2f\n", spacing,
               count, times[0][RUNS / 2], times[1][RUNS / 2]);
    }
}
