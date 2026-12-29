#pragma once
#include <stddef.h>
#include <stdint.h>
#include <xmmintrin.h>

typedef struct Node {
    _Alignas(16) float min[4];
    float max[4];
    uint64_t reserved;
    union {
        const struct Node *left;
        int index;
    };
    const struct Node *right;
} Node;

_Static_assert(offsetof(Node, left) == 40 && offsetof(Node, right) == 48, "Unexpected tree layout");

enum QueryPath { SHORT_QUERY, EXTENDED_QUERY, NATIVE_QUERY };

typedef struct {
    const int *first;
    const int *end;
    const int *capacity;
} IntVector;

typedef void (*Query)(void *, const Node *, const float *, IntVector *);
static Query original;

// Keep the stack frame below one Windows page. Once full, ask the
// game to walk only the current subtree. On a miss, the game leaves
// its result vector empty and we resume the deferred left branches.
static int find_first(void *context, const Node *node, const float *bounds,
                      IntVector *out, enum QueryPath *path)
{
    *path = SHORT_QUERY;
    if (!node) return -1;
    const __m128 query_min = _mm_loadu_ps(bounds);
    const __m128 query_max = _mm_loadu_ps(bounds + 4);
    const Node *pending[448];
    unsigned depth = 0;
    unsigned limit = 256;
    for (;;) {
        const __m128 before = _mm_cmplt_ps(_mm_loadu_ps(node->max), query_min);
        const __m128 after = _mm_cmplt_ps(query_max, _mm_loadu_ps(node->min));
        // The fourth lane is padding in the native bounding box.
        if ((_mm_movemask_ps(_mm_or_ps(before, after)) & 7) == 0) {
            if (!node->right) return node->index;
            if (__builtin_expect(depth == limit, 0)) {
                if (limit == sizeof pending / sizeof *pending) {
                    *path = NATIVE_QUERY;
                    original(context, node, bounds, out);
                    if (out->first != out->end) return *out->first;
                    node = pending[--depth];
                    continue;
                }
                // Keep verifying every query that exceeded the old limit.
                *path = EXTENDED_QUERY;
                limit = sizeof pending / sizeof *pending;
            }
            pending[depth++] = node->left;
            node = node->right;
        } else {
            if (!depth) return -1;
            node = pending[--depth];
        }
    }
}
