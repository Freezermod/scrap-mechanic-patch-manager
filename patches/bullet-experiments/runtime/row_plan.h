// Two lanes per batch. A body can have only one owner within a batch,
// including the fixed body. Preserve input order within each lane.
#ifndef BULLET_ROW_PLAN_H
#define BULLET_ROW_PLAN_H

#include <stdint.h>

enum { MAX_BATCHES = 256, MAX_LANES = 2 * MAX_BATCHES, LANE_WEIGHT = 2400 };

typedef struct {
    uint32_t batches, weights[MAX_LANES], ends[MAX_LANES];
} Schedule;

// last[body] is one plus its last lane, or zero before its first row.
// Joining different owners of the same batch requires a barrier.
static int assign_lane(Schedule *s, uint32_t *last, uint32_t a, uint32_t b, uint32_t cost)
{
    uint32_t x = last[a], y = last[b], owner = x > y ? x : y;
    uint32_t batch = owner ? (owner - 1) / 2 : 0;
    if (x && y && x != y && (x - 1) / 2 == (y - 1) / 2) {
        ++batch;
        owner = 0;
    }
    for (; batch < MAX_BATCHES; ++batch, owner = 0) {
        uint32_t lane = 2 * batch;
        if (owner) lane = owner - 1;
        else if (s->weights[lane] > s->weights[lane + 1]) ++lane;
        if (s->weights[lane] >= LANE_WEIGHT) continue;
        s->weights[lane] += cost;
        ++s->ends[lane];
        if (s->batches <= batch) s->batches = batch + 1;
        last[a] = last[b] = lane + 1;
        return (int)lane;
    }
    return -1;
}

#endif
