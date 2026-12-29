// The game selects the quality for each solve. Never cache it across worlds.
#ifndef BULLET_SIMPLE_QUALITY_H
#define BULLET_SIMPLE_QUALITY_H

#include <stdint.h>

typedef enum {
    BASELINE, CAP200, CAP190, CALLBACKS, CONTACT160, WARMSTART, COMBINED,
    ALL_EXPERIMENTS, PERFORMANCE = 9, ADAPTIVE, TURBO, SPRINT, CONTINUOUS,
    TRACTION, PARALLEL_ROWS, EXPRESS, MOMENTUM, MOMENTUM120, AUTO_ROWS,
    NATIVE_ROWS, DYNAMIC_ROWS, FOUR_ROWS, SIX_ROWS, EIGHT_ROWS
} Profile;

// Smart can request 1440 / 256 as well. Require the verified fixed pool
// call site, plus the normal mode to exclude its 20-pass Smart path.
static Profile simple_profile(Profile requested, int fixed_call, uint32_t iterations,
                              uint32_t mode, uint32_t dt, uint32_t tolerance)
{
    if (!fixed_call || mode != 256 || dt != 0x3ccccccd || tolerance != 0)
        return BASELINE;
    if (iterations == 210) return requested;
    if (requested != PARALLEL_ROWS && requested != AUTO_ROWS && requested != TRACTION &&
        requested < NATIVE_ROWS)
        return BASELINE;
    switch (iterations) {
    case 50: case 80: case 130: case 340: case 550: case 890: case 1440:
        return requested;
    default:
        return BASELINE;
    }
}
// High Simple levels spend hundreds of passes on the same rows. The
// additional window covers long trains with fewer contacts while stopped.
// Preserve all earlier decisions for large groups and for other profiles.
static int parallel_candidate(Profile profile, uint32_t passes, uint32_t joints,
                              uint32_t contacts, uint32_t kept)
{
    uint32_t raw = joints + 2*contacts;
    if (profile >= NATIVE_ROWS) return raw >= 1536 && passes >= 50;
    if (raw >= 2048) return 1;
    return profile == PARALLEL_ROWS && passes > 210 && raw >= 1792 &&
           joints + contacts + kept >= 1536;
}
#endif
