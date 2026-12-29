#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <xmmintrin.h>

typedef struct {
    _Alignas(16) uint32_t body[0x1d0 / 4];
    uint32_t contact[16];
} State;
typedef void Check(const void *, const void *, void *);
extern Check base_a, base_b, new_a, new_b;
static uint32_t s = 0x5f2aba4;
static uint32_t next(void)
{
    s ^= s << 13;
    s ^= s >> 17;
    s ^= s << 5;
    return s;
}
static uint32_t value(unsigned style)
{
    uint32_t u = next();
    static const uint32_t edges[] = {0, 0x80000000, 1, 0x80000001, 0x7fc01234, 0x7fa01234,
                                     0x7f800000, 0xff800000, 0x3f800000, 0xbf800000};
    if (style == 0) return (u & 0x807fffff) | ((116 + (u >> 28)) << 23);
    if (style == 1) return u;
    return edges[u % (sizeof edges/sizeof *edges)];
}
static void generate(State *state, unsigned style)
{
    for (int j = 0; j < 4; ++j) {
        state->body[0x40/4+j] = value(style);
        state->body[0x1b0/4+j] = value(style);
        state->body[0x1c0/4+j] = value(style);
        state->contact[0x20/4+j] = value(style);
        state->contact[0x30/4+j] = value(style);
    }
}
static uint64_t now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec*1000000000ULL+t.tv_nsec;
}
int main(void)
{
    State state = {0};
    Check *before[] = {base_a, base_b}, *after[] = {new_a, new_b};
    uint32_t a[20], b[20];
    unsigned saved = _mm_getcsr();
    for (unsigned mode = 0; mode < 8; ++mode) {
        unsigned bits = 0x1f80 | ((mode & 3) << 13) | ((mode & 4) ? 0x8040 : 0);
        for (unsigned i = 0; i < 50000; ++i) {
            generate(&state, i % 3);
            for (int j = 0; j < 2; ++j) {
                _mm_setcsr(bits);
                before[j](state.body, state.contact, a);
                unsigned result = _mm_getcsr();
                _mm_setcsr(bits);
                after[j](state.body, state.contact, b);
                assert(result == _mm_getcsr());
                assert(!memcmp(a,b,sizeof a));
            }
        }
    }
    _mm_setcsr(saved);
    puts("800000 contact velocity comparisons passed.");
    static State cases[256];
    for (int i = 0; i < 256; ++i) generate(cases+i,0);
    for (int trial = 0; trial < 8; ++trial) {
        int changed = (trial + 1) / 2 % 2;
        Check **pair = changed ? after : before;
        uint64_t start = now();
        for (int i = 0; i < 500000; ++i) {
            State *scene = cases + (i & 255);
            pair[i & 1](scene->body, scene->contact, b);
        }
        printf("%s %.2f ns/endpoint\n", changed ? "packed" : "original", (now()-start)/500000.);
    }
}
