// Portable stress test. No game, Windows headers or worker threads required.
#include <assert.h>
#include <stdio.h>
#include "runtime/row_plan.h"

static uint32_t seed = 12345;
static uint32_t next_value(void)
{
    seed ^= seed << 13;
    seed ^= seed >> 17;
    seed ^= seed << 5;
    return seed;
}

static void check_graph(uint32_t bodies, uint32_t rows)
{
    Schedule schedule = {0};
    uint32_t last[1024] = {0}, expected[1024] = {0};
    uint32_t count = 0;
    for (uint32_t i = 0; i < rows; ++i) {
        uint32_t a = next_value() % bodies;
        uint32_t b = (i % 3) ? next_value() % bodies : 0;
        int lane = assign_lane(&schedule, last, a, b, 4 + next_value() % 7);
        if (lane < 0) break;
        assert(lane < MAX_LANES);
        for (unsigned side = 0; side < 2; ++side) {
            unsigned id = side ? a : b;
            unsigned previous = expected[id];
            // Sharing a body requires the same lane or a strictly later batch.
            assert(!previous || previous == (unsigned)lane + 1 ||
                   (previous - 1)/2 < (unsigned)lane/2);
            assert(last[id] == (unsigned)lane + 1);
            expected[id] = lane + 1;
        }
        ++count;
    }
    unsigned assigned = 0;
    assert(schedule.batches <= MAX_BATCHES);
    for (unsigned i = 0; i < 2*schedule.batches; ++i) {
        assert(schedule.weights[i] < LANE_WEIGHT + 10);
        assigned += schedule.ends[i];
    }
    assert(assigned == count);
    assert(count == rows || schedule.batches == MAX_BATCHES);
}

int main(void)
{
    assert(!auto_candidate(884, 587, 42));
    assert(auto_candidate(1182, 652, 61));
    assert(!auto_candidate(1000, 750, 41));
    assert(auto_candidate(1000, 750, 42));
    Schedule sample = {0};
    assert(!auto_profitable(&sample));
    sample.batches = 1;
    sample.ends[0] = 210;
    sample.weights[0] = 2100;
    assert(!auto_profitable(&sample));
    sample.ends[1] = 40;
    sample.weights[1] = 400;
    assert(!auto_profitable(&sample));
    sample.ends[1] = 210;
    sample.weights[1] = 2100;
    assert(auto_profitable(&sample));
    sample.batches = 5;
    for (unsigned k = 2; k < 10; k += 2) {
        sample.ends[k] = 230;
        sample.weights[k] = 2300;
    }
    assert(!auto_profitable(&sample));
    Schedule s = {0};
    uint32_t last[4] = {0};
    assert(assign_lane(&s, last, 0, 1, 10) == 0);
    assert(assign_lane(&s, last, 2, 3, 10) == 1);
    assert(assign_lane(&s, last, 1, 2, 10) >= 2);
    for (unsigned n = 1; n <= 1024; n *= 2)
        for (int k = 0; k < 25; ++k) check_graph(n, 12000);
    check_graph(1, 200000);
    puts("Row dependency and capacity checks passed.");
}
