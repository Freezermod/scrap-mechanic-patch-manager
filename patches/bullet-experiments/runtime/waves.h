#ifndef BULLET_WAVES_H
#define BULLET_WAVES_H

#include <stdint.h>

enum { WAVE_LANES = 8, WAVE_BATCHES = 256, WAVE_SLOTS = WAVE_BATCHES * WAVE_LANES };

typedef struct {
    uint32_t batches, weights[WAVE_SLOTS], ends[WAVE_SLOTS];
    uint32_t first_open;
} WaveSchedule;

// Measured on single-group captures. A capacity is in weighted row units.
static inline unsigned wave_capacity(unsigned lanes)
{
    return lanes <= 2 ? 2400 : lanes >= 7 ? 1750 : 1450;
}

// Two lanes often share an articulated solve with several other groups.
// Allow a slightly longer joint run before crossing lanes on those plans.
static inline unsigned dynamic_capacity(unsigned lanes, unsigned passes, uint32_t joints,
                                        uint32_t contacts)
{
    if (lanes == 2 && passes >= 340 && joints >= 1024 && joints >= 2*contacts) return 2550;
    return wave_capacity(lanes);
}

// Add rows in solver order. Both endpoints include the fixed body. last[body]
// stores one plus the most recent slot. A body can have only one owner per
// batch. Crossing owners or exceeding a lane budget requires a later batch.
// Initialize s and last to zero and keep lanes and capacity fixed throughout.
static int wave_assign(WaveSchedule *s, uint32_t *last, uint32_t a, uint32_t b,
                       uint32_t cost, unsigned lanes, unsigned capacity)
{
    if (!lanes || lanes > WAVE_LANES || !capacity) return -1;
    uint32_t x = last[a], y = last[b];
    uint32_t owner = x > y ? x : y;
    uint32_t batch = owner ? (owner - 1) / lanes : 0;
    if (x && y && x != y && (x - 1) / lanes == (y - 1) / lanes) {
        ++batch;
        owner = 0;
    }
    if (batch < s->first_open) {
        batch = s->first_open;
        owner = 0;
    }
    for (; batch < WAVE_BATCHES; ++batch, owner = 0) {
        uint32_t base = batch * lanes;
        uint32_t slot = base;
        if (owner) {
            slot = owner - 1;
        } else {
            for (unsigned j = 1; j < lanes; ++j)
                if (s->weights[base + j] < s->weights[slot]) slot = base + j;
        }
        if (s->weights[slot] >= capacity) {
            // Only the lightest lane being full proves the entire batch full.
            if (!owner && batch == s->first_open) ++s->first_open;
            continue;
        }
        s->weights[slot] += cost;
        ++s->ends[slot];
        if (s->batches <= batch) s->batches = batch + 1;
        last[a] = last[b] = slot + 1;
        return (int)slot;
    }
    return -1;
}

// Call for each endpoint with its last[] value saved before wave_assign.
// needs[slot * lanes + other] is one plus the last batch that the owner of
// this slot must observe as finished on lane "other". Same-lane work is
// already ordered. Keep a team barrier between complete solver passes.
static inline void wave_link(uint16_t *needs, unsigned lanes, unsigned slot, uint32_t last)
{
    if (!last) return;
    unsigned preceding = last - 1;
    unsigned other = preceding % lanes;
    if (other == slot % lanes) return;
    uint16_t *prev = &needs[slot * lanes + other];
    unsigned required = 1 + preceding / lanes;
    if (*prev < required) *prev = (uint16_t)required;
}

#endif
