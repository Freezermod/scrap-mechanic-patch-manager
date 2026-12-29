#include <assert.h>
#include <stdio.h>
#include "runtime/simple_quality.h"

int main(void)
{
    const uint32_t levels[] = {50, 80, 130, 210, 340, 550, 890, 1440};
    const uint32_t tick = 0x3ccccccd;
    for (unsigned i = 0; i < sizeof levels / sizeof *levels; ++i) {
        uint32_t n = levels[i];
        for (Profile p = BASELINE; p <= EIGHT_ROWS; ++p) {
            if (p == 8) continue;
            int allowed = n == 210 || p == PARALLEL_ROWS || p == TRACTION ||
                          p == AUTO_ROWS || p >= NATIVE_ROWS;
            assert(simple_profile(p, 1, n, 256, tick, 0) == (allowed ? p : BASELINE));
            assert(simple_profile(p, 0, n, 256, tick, 0) == BASELINE);
            assert(simple_profile(p, 1, n, 0x315, tick, 0) == BASELINE);
            assert(simple_profile(p, 1, n, 256, tick-1, 0) == BASELINE);
            assert(simple_profile(p, 1, n, 256, tick, 1) == BASELINE);
            assert(simple_profile(p, 1, n+1, 256, tick, 0) == BASELINE);
            assert(simple_profile(p, 1, 20, 0x315, tick, 0) == BASELINE);
        }
    }
    // The 0.8 gate stays unchanged at Simple 4 and for other profiles.
    for (Profile p = BASELINE; p <= AUTO_ROWS; ++p) {
        if (p == 8) continue;
        assert(parallel_candidate(p, 210, 1024, 512, 0));
        assert(!parallel_candidate(p, 210, 1023, 512, 512));
        assert(parallel_candidate(p, 550, 1182, 364, 44) == (p == PARALLEL_ROWS));
    }
    assert(parallel_candidate(PARALLEL_ROWS, 340, 1024, 384, 128));
    assert(!parallel_candidate(PARALLEL_ROWS, 340, 1023, 384, 129));
    assert(!parallel_candidate(PARALLEL_ROWS, 340, 1024, 384, 127));
    for (Profile p = NATIVE_ROWS; p <= EIGHT_ROWS; ++p) {
        assert(parallel_candidate(p, 50, 1024, 256, 0));
        assert(!parallel_candidate(p, 50, 1023, 256, 256));
    }
    puts("Simple quality selection passed.");
}
