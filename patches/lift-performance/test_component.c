#include <assert.h>
#include <stdio.h>
#include "runtime/component.h"

enum { N = 15 };
static unsigned char bodies[N][0x190], shapes[N][2][0x88], joints[N][0x68];
static Node nodes[N], sentinel;
static Link ends[N], links[N][2];
static int32_t owner[4];

static void put(unsigned char *base, size_t offset, void *value)
{
    memcpy(base + offset, &value, sizeof value);
}

static Node *subtree(int start, int end, Node *parent)
{
    if (start >= end) return &sentinel;
    int i = (start + end) / 2;
    nodes[i].parent = parent;
    nodes[i].left = subtree(start, i, nodes + i);
    nodes[i].right = subtree(i + 1, end, nodes + i);
    nodes[i].item = (Shared){bodies[i], owner};
    return nodes + i;
}

static void connect(int i, int a, int b)
{
    int indices[] = {a, b};
    for (int j = 0; j < 2; ++j) {
        int k = indices[j];
        put(shapes[i][j], 0x80, bodies[k]);
        put(joints[i], 0x50 + j * 0x10, shapes[i][j]);
        links[i][j] = (Link){ends[k].next, NULL, joints[i]};
        ends[k].next = &links[i][j];
    }
}

int main(void)
{
    sentinel.nil = 1;
    sentinel.left = nodes;
    sentinel.parent = subtree(0, N, &sentinel);
    Tree group = {&sentinel, N};
    for (int i = 0; i < N; ++i) {
        ends[i].next = ends + i;
        put(bodies[i], 0x188, ends + i);
    }
    assert(!reciprocal(&group));
    for (int i = 0; i < N - 1; ++i) connect(i, i, i + 1);
    assert(reciprocal(&group));
    connect(N - 1, N - 1, 0);
    assert(reciprocal(&group));
    // Simulate a pending removal on just one end of a joint.
    Link *saved = ends[0].next;
    ends[0].next = saved->next;
    assert(!reciprocal(&group));
    ends[0].next = saved;
    put(shapes[0][0], 0x80, NULL);
    assert(!reciprocal(&group));
    put(shapes[0][0], 0x80, joints[0]);
    assert(!reciprocal(&group));
    put(shapes[0][0], 0x80, bodies[0]);
    assert(reciprocal(&group));
    group.count = N - 1;
    assert(!reciprocal(&group));
    group.count = N;
    links[0][0].next = &links[0][0];
    assert(!reciprocal(&group));
    puts("Lift component checks passed.");
}
