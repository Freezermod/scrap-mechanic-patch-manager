// No game files needed.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../runtime/waves.h"

static uint32_t random_state = 321654987;
static unsigned draw(void)
{
    random_state ^= random_state << 13;
    random_state ^= random_state >> 17;
    random_state ^= random_state << 5;
    return random_state;
}

static void check(unsigned lanes, unsigned capacity, uint32_t bodies)
{
    WaveSchedule s = {0};
    uint32_t prior[2048] = {0}, last[2048] = {0};
    uint32_t expected[WAVE_SLOTS] = {0}, weights[WAVE_SLOTS] = {0};
    for (unsigned i = 0; i < 25000; ++i) {
        unsigned a = draw() % bodies;
        unsigned b = i % 4 ? draw() % bodies : 0;
        unsigned cost = 4 + draw() % 7;
        int v = wave_assign(&s, last, a, b, cost, lanes, capacity);
        if (v < 0) {
            assert(s.batches == WAVE_BATCHES);
            break;
        }
        unsigned slot = (unsigned)v;
        assert(slot < s.batches * lanes && slot < WAVE_SLOTS);
        ++expected[slot];
        assert(weights[slot] < capacity);
        weights[slot] += cost;
        for (unsigned k = 0; k < 2; ++k) {
            unsigned id = k ? b : a;
            assert(!prior[id] || prior[id] == slot + 1 ||
                   (prior[id] - 1) / lanes < slot / lanes);
            assert(last[id] == slot + 1);
            prior[id] = last[id];
        }
    }
    assert(!memcmp(s.ends, expected, sizeof expected));
    assert(!memcmp(s.weights, weights, sizeof weights));
}

int main(void)
{
    assert(dynamic_capacity(2, 340, 1024, 512) == 2550);
    assert(dynamic_capacity(2, 210, 1182, 410) == 2400);
    assert(dynamic_capacity(2, 550, 1023, 510) == 2400);
    assert(dynamic_capacity(2, 550, 1024, 513) == 2400);
    assert(dynamic_capacity(4, 550, 1182, 410) == 1450);
    uint16_t needs[4 * 4 * 4] = {0};
    wave_link(needs, 4, 13, 0);  // unseen body
    wave_link(needs, 4, 13, 6);  // same owner
    wave_link(needs, 4, 13, 8);  // lane 3, batch 1
    wave_link(needs, 4, 13, 4);  // older prerequisite stays dominated
    wave_link(needs, 4, 13, 9);  // lane 0, batch 2
    assert(needs[13*4] == 3 && !needs[13*4+1] && !needs[13*4+2] && needs[13*4+3] == 2);
    WaveSchedule s = {0};
    uint32_t last[16] = {0};
    assert(wave_assign(&s, last, 0, 1, 10, 0, 2400) < 0);
    assert(wave_assign(&s, last, 0, 1, 10, WAVE_LANES+1, 2400) < 0);
    assert(wave_assign(&s, last, 0, 1, 10, 2, 0) < 0);
    for (unsigned i = 0; i < 8; ++i)
        assert(wave_assign(&s, last, 2*i, 2*i+1, 10, 8, 2400) == (int)i);
    assert(wave_assign(&s, last, 1, 15, 10, 8, 2400) == 8);
    assert(wave_assign(&s, last, 15, 14, 10, 8, 2400) == 8);
    for (unsigned n = 1; n <= WAVE_LANES; ++n) {
        for (unsigned bodies = 1; bodies <= 2048; bodies *= 2) {
            check(n, wave_capacity(n), bodies);
            check(n, 2400, bodies);
            check(n, 2550, bodies);
            check(n, 7, bodies);
        }
    }
    puts("Wave ownership and capacity checks passed.");
}
