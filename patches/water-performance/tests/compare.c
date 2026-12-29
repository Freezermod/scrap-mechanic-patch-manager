#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#include "../runtime/first_query.h"

#define WINDOWS __attribute__((ms_abi))
extern WINDOWS void native_query(void *, const Node *, const float *, IntVector *);

WINDOWS void *query_alloc(size_t bytes, int alignment) {
    assert(alignment == 16);
    void *result = malloc(bytes);
    if (!result) abort();
    return result;
}

WINDOWS void query_free(void *p) { free(p); }

static void query(void *context, const Node *node, const float *bounds, IntVector *out) {
    native_query(context, node, bounds, out);
}

enum { N = 2048 };
static Node nodes[N];
static float bounds[8];
static unsigned paths[3];

static int native_first(const Node *root) {
    int indices[N];
    IntVector out = {indices, indices, indices + N};
    native_query(NULL, root, bounds, &out);
    return out.first == out.end ? -1 : *out.first;
}

static int check(const Node *root, enum QueryPath required_path) {
    enum QueryPath path;
    int indices[N];
    IntVector out = {indices, indices, indices + N};
    int result = find_first(NULL, root, bounds, &out, &path);
    assert(required_path == path);
    // Repeat the validation path with the original output storage.
    out.end = out.first;
    native_query(NULL, root, bounds, &out);
    int expected = out.first == out.end ? -1 : *out.first;
    assert(expected == native_first(root));
    assert(result == expected);
    paths[path]++;
    return expected;
}

// At the split, the outer stack must survive an empty subtree. A hit with
// index -1 inside that subtree must stop traversal like any other hit.
static void chain(int depth) {
    for (int i = 0; i < depth; i++) {
        nodes[i] = (Node){.left = nodes + depth + 1 + i, .right = nodes + i + 1};
        nodes[depth + 1 + i] = (Node){.index = i + 1};
    }
    nodes[depth] = (Node){.index = 777};
}

static uint32_t seed = 1123;
static uint32_t pick(void) {
    seed ^= seed << 13;
    seed ^= seed >> 17;
    return seed ^= seed << 5;
}

static void random_box(float *lo, float *hi) {
    const float special[] = {NAN, -INFINITY, INFINITY, 0};
    for (int a = 0; a < 4; a++) {
        lo[a] = (int)(pick() % 9) - 4;
        hi[a] = lo[a] + (pick() % 9);
        if (!(pick() % 8)) lo[a] = special[pick() % 4];
        if (!(pick() % 8)) hi[a] = special[pick() % 4];
    }
}

static double now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

static void benchmark(int depth) {
    enum { RUNS = 30000 };
    chain(depth);
    int indices[N];
    for (int mode = 0; mode < 2; mode++) {
        double start = now();
        int sum = 0;
        for (int i = 0; i < RUNS; i++) {
            if (!mode) {
                sum += native_first(nodes);
            } else {
                IntVector out = {indices, indices, indices + N};
                enum QueryPath path;
                sum += find_first(NULL, nodes, bounds, &out, &path);
            }
        }
        assert(sum == 777 * RUNS);
        printf("Depth %d, %s, %.1f ns/query\n", depth, mode ? "extended" : "native",
               (now() - start) * 1e9 / RUNS);
    }
}

int main(void) {
    original = query;
    assert(check(NULL, SHORT_QUERY) == -1);
    bounds[3] = 100;
    bounds[7] = -100;
    for (int depth = 1; depth <= 700; depth++) {
        enum QueryPath path = depth > 448 ? NATIVE_QUERY : depth > 256 ? EXTENDED_QUERY : SHORT_QUERY;
        chain(depth);
        assert(check(nodes, path) == 777);
        nodes[depth].index = -1;
        assert(check(nodes, path) == -1);
        nodes[depth].min[2] = 1;
        assert(check(nodes, path) == depth);
        for (int i = 2 * depth; i > depth + 1; i--) nodes[i].min[0] = 1;
        assert(check(nodes, path) == 1);
        nodes[depth + 1].max[1] = -1;
        assert(check(nodes, path) == -1);
    }
    // An empty native subtree followed by a second native subtree with a hit.
    chain(449);
    nodes[449].min[0] = 1;
    nodes[898].min[0] = 1;
    nodes[897] = (Node){.left = nodes + 899, .right = nodes + 900};
    nodes[899] = (Node){.index = 42};
    nodes[900] = (Node){.left = nodes + 901, .right = nodes + 902};
    nodes[901] = (Node){.index = 99};
    nodes[902] = (Node){.index = 23};
    assert(check(nodes, NATIVE_QUERY) == 23);
    for (int t = 0; t < 500; t++) {
        for (int i = 0; i < 255; i++) {
            Node *p = &nodes[i];
            if (i < 127) *p = (Node){.left = &nodes[i * 2 + 1], .right = &nodes[i * 2 + 2]};
            else *p = (Node){.index = (int)pick()};
            random_box(p->min, p->max);
        }
        for (int q = 0; q < 200; q++) {
            random_box(bounds, bounds + 4);
            check(nodes, SHORT_QUERY);
        }
    }
    printf("Compared %u short, %u extended, %u native fallbacks\n", paths[0], paths[1], paths[2]);
    for (int i = 0; i < 8; i++) bounds[i] = 0;
    benchmark(16);
    benchmark(256);
    benchmark(300);
    benchmark(500);
    benchmark(600);
}
