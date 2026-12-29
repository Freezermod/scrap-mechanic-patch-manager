// cc -std=c11 -O2 -Wall -Wextra -Werror test_joint_order.c -o /tmp/order
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef unsigned char Byte;
typedef struct { Byte *a, *b, *row, *normal; } RowTask;
#include "runtime/joint_order.h"

static uint32_t seed = 8027;
static unsigned sample(void)
{
    seed ^= seed << 13;
    seed ^= seed >> 17;
    seed ^= seed << 5;
    return seed;
}

int main(void)
{
    enum { NB = 64, LIMIT = MAX_JOINT_BLOCK + 1 };
    Byte bodies[NB*256], rows[LIMIT];
    RowTask lane[LIMIT], original[LIMIT];
    uint32_t scratch[NB];
    unsigned moved = 0;
    for (unsigned test = 0; test < 4000; ++test) {
        unsigned n = test % (LIMIT + 1);
        unsigned nb = 1 + sample() % NB;
        for (unsigned i = 0; i < n; ++i) {
            Byte *a = bodies + 256*(sample() % nb);
            Byte *b = bodies + 256*(test % 3 ? sample() % nb : 0);
            original[i] = lane[i] = (RowTask){a, b, rows + i, rows + i};
        }
        order_joints(lane, n, bodies, scratch, nb);
        unsigned last[NB] = {0}, seen[LIMIT] = {0};
        for (unsigned i = 0; i < n; ++i) {
            unsigned id = (unsigned)(lane[i].row - rows);
            assert(id < n && !seen[id]++);
            assert(lane[i].a == original[id].a && lane[i].b == original[id].b);
            assert(lane[i].normal == original[id].normal);
            unsigned a = (unsigned)((lane[i].a-bodies)/256);
            unsigned b = (unsigned)((lane[i].b-bodies)/256);
            assert(last[a] <= id && last[b] <= id);
            last[a] = last[b] = id+1;
            if (n < 8 || n > MAX_JOINT_BLOCK || test % 3 == 0) assert(id == i);
            moved += id != i;
        }
    }
    assert(moved);
    puts("Joint order checks passed.");
}
