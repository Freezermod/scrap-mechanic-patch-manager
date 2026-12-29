// Exercise the solver dispatcher with synthetic body, manifold and joint arrays.
#include <assert.h>
#include <pthread.h>
#include <stdio.h>
#include "../runtime/islands.h"
#include "../runtime/groups.h"

enum { N = BODY_LIMIT };
static Part bodies[N][0x140], terrain[0x140], joints[LINK_LIMIT][0x38], contacts[LINK_LIMIT][0x360];
static Part pool[0x70], info[0x68], *b[N], *c[LINK_LIMIT], *m[LINK_LIMIT];
static int seen_body[N], seen_joint[LINK_LIMIT], seen_contact[LINK_LIMIT], expected, calls;
static int use_threads;

static void link_to(Part *record, int offset, Part *a, Part *d)
{
    memcpy(record + offset, &a, 8);
    memcpy(record + offset + 8, &d, 8);
}

static void make_groups(int n, int stride)
{
    memset(terrain, 0, sizeof terrain);
    terrain[FLAGS] = 1;
    for (int k = 0; k < n; k++) {
        b[k] = bodies[k];
        c[k] = joints[k];
        m[k] = contacts[k];
        set_field(b[k], 0, k);
        set_field(c[k], 0, k);
        set_field(m[k], 0, k);
        // Interleave creations. All share one piece of static terrain.
        link_to(c[k], JOINT_BODIES, b[k], k < stride ? terrain : b[k - stride]);
        link_to(m[k], MANIFOLD_BODIES, terrain, b[k]);
    }
}

static int belongs(Part *object, Part **list, int n)
{
    if (object == terrain) return 1;
    for (int k = 0; k < n; ++k) if (list[k] == object) return 1;
    return 0;
}

static void check_list(Part **items, int count, int *seen, int offset, Part **members, int n)
{
    int prev = -1;
    for (int k = 0; k < count; ++k) {
        int index = read_int(items[k], 0);
        assert(index > prev && index < (offset ? LINK_LIMIT : N));
        assert(__atomic_add_fetch(&seen[index], 1, __ATOMIC_RELAXED) == 1);
        prev = index;
        if (offset) {
            Part *pair[2];
            memcpy(pair, items[k] + offset, sizeof pair);
            assert(belongs(pair[0], members, n) && belongs(pair[1], members, n));
        }
    }
}

static float GAME_ABI original(void *p, Part **bs, int n, Part **ms, int nm,
                               Part **js, int nj, void *cfg, void *dbg, void *disp)
{
    assert(p == pool && cfg == info && dbg == &expected && disp == &calls);
    __atomic_add_fetch(&calls, 1, __ATOMIC_RELAXED);
    if (!expected) {
        assert(bs == b && js == c && ms == m);
        return 27.0f;
    }
    assert(n >= 16 && nm && nj);
    check_list(bs, n, seen_body, 0, bs, n);
    check_list(ms, nm, seen_contact, MANIFOLD_BODIES, bs, n);
    check_list(js, nj, seen_joint, JOINT_BODIES, bs, n);
    return 0;
}

static void *second(void *arg)
{
    const IslandJob *job = arg;
    job->worker->run(job, 1, 2);
    return NULL;
}

static void GAME_ABI dispatch(int first, int end, int grain, const IslandJob *job)
{
    assert(first == 0 && end == 2 && grain == 1);
    if (use_threads) {
        pthread_t thread;
        assert(!pthread_create(&thread, NULL, second, (void *)job));
        job->worker->run(job, 0, 1);
        assert(!pthread_join(thread, NULL));
    } else {
        job->worker->run(job, 0, 2);
    }
}

static void check_counts(int n, int nm, int nj, int split)
{
    expected = split;
    calls = 0;
    memset(seen_body, 0, sizeof seen_body);
    memset(seen_joint, 0, sizeof seen_joint);
    memset(seen_contact, 0, sizeof seen_contact);
    float ret = solve_group(pool, b, n, m, nm, c, nj, info, &expected, &calls);
    assert(calls == (split ? 2 : 1));
    assert(ret == (split ? 0 : 27));
    if (!split) return;
    for (int k = 0; k < n; ++k) assert(seen_body[k] && b[k] == bodies[k]);
    for (int k = 0; k < nm; ++k) assert(seen_contact[k] && m[k] == contacts[k]);
    for (int k = 0; k < nj; ++k) assert(seen_joint[k] && c[k] == joints[k]);
}

static void check(int n, int split)
{
    check_counts(n, n, n, split);
}

static void check_split_limit(void)
{
    enum { TOTAL = 64, FIRST = TOTAL - 16 };
    make_groups(TOTAL, 1);
    // Two chains with exactly 16 bodies on one side. Repeated edges inside
    // the larger component must not inflate its size.
    link_to(c[FIRST], JOINT_BODIES, b[FIRST], terrain);
    link_to(c[0], JOINT_BODIES, b[0], b[0]);
    for (int i = 0; i < FIRST; ++i)
        link_to(m[i], MANIFOLD_BODIES, b[i], b[0]);
    check(TOTAL, 1);

    SolveBatch in = {b, m, c, TOTAL, TOTAL, TOTAL};
    Components *set = malloc(sizeof *set + 2 * TOTAL * sizeof set->owner[0]);
    assert(set);
    // A single bridging manifold should stop the scan immediately.
    link_to(m[0], MANIFOLD_BODIES, b[0], b[FIRST]);
    set->owner[1] = UINT16_MAX;
    assert(!divide_group(set, in));
    assert(set->owner[1] == UINT16_MAX);
    check(TOTAL, 0);

    // With 15 bodies left over, even the last joints need not be inspected.
    link_to(m[0], MANIFOLD_BODIES, b[0], terrain);
    link_to(c[FIRST], JOINT_BODIES, b[FIRST], b[0]);
    link_to(c[FIRST + 1], JOINT_BODIES, b[FIRST + 1], terrain);
    set->owner[TOTAL + FIRST + 1] = set->owner[0] = UINT16_MAX;
    assert(!divide_group(set, in));
    assert(set->owner[TOTAL + FIRST + 1] == UINT16_MAX && set->owner[0] == UINT16_MAX);
    check(TOTAL, 0);
    free(set);
}

// Exercise unequal list lengths, including the final owner slot of each list.
static void check_large_lists(void)
{
    enum { TRAIN_A = 141, TOTAL = TRAIN_A + 136 };
    make_groups(TOTAL, 2);
    for (int i = 0; i < LINK_LIMIT; ++i) {
        int k = i % TOTAL;
        Part *anchor = b[k < TRAIN_A ? 0 : TRAIN_A];
        c[i] = joints[i];
        m[i] = contacts[i];
        set_field(c[i], 0, i);
        set_field(m[i], 0, i);
        link_to(c[i], JOINT_BODIES, b[k], b[k] == anchor ? terrain : anchor);
        link_to(m[i], MANIFOLD_BODIES, b[k], terrain);
    }
    check_counts(TOTAL, 5440, 293, 1);
    check_counts(TOTAL, 1, 293, 0); // Only one batch has contacts.
    check_counts(TOTAL, LINK_LIMIT, LINK_LIMIT, 1);
    check_counts(TOTAL, LINK_LIMIT + 1, 293, 0);
    check_counts(TOTAL, 5440, LINK_LIMIT + 1, 0);
    check_counts(TOTAL, 5440, 15, 0);
    link_to(m[LINK_LIMIT - 1], MANIFOLD_BODIES, b[0], b[TRAIN_A]);
    check_counts(TOTAL, LINK_LIMIT, 293, 0);
    link_to(c[LINK_LIMIT - 1], JOINT_BODIES, b[TRAIN_A], b[0]);
    check_counts(TOTAL, 5440, LINK_LIMIT, 0);
}

int main(void)
{
    original_solve = original;
    parallel_for = dispatch;
    set_field(pool, 0x68, 1);
    set_field(pool, 0x6c, 3);
    set_field(info, 0x48, 256);
    for (int n = 48; n <= N; n += 16) {
        use_threads = n % 32 == 0;
        make_groups(n, 2);
        check(n, 1);
        // The first cross-creation manifold must revert the entire solve, even
        // when it has no points. Removing it must allow splitting next tick.
        link_to(m[n-1], MANIFOLD_BODIES, b[n-1], b[0]);
        check(n, 0);
        link_to(m[n-1], MANIFOLD_BODIES, b[n-1], terrain);
        check(n, 1);
        link_to(c[0], JOINT_BODIES, b[0], b[n-1]);
        check(n, 0);
        make_groups(n, 3);
        link_to(m[n-1], MANIFOLD_BODIES, b[0], b[1]);
        check(n, 1);
        link_to(m[0], MANIFOLD_BODIES, b[1], b[2]);
        check(n, 0);
    }
    check_split_limit();
    check_large_lists();
    make_groups(64, 2);
    check(47, 0);
    check(N+1, 0);
    for (int flags = 0; flags < 4; ++flags) {
        terrain[FLAGS] = flags;
        check(64, flags == 1);
    }
    terrain[FLAGS] = 1;
    set_field(pool, 0x68, 0);
    check(64, 0);
    set_field(pool, 0x68, 1);
    b[7][FLAGS] = 2;
    check(64, 0);
    b[7][FLAGS] = 0;
    set_field(c[12], 0x20, 500);
    check(64, 0);
    set_field(c[12], 0x20, -1);
    set_field(pool, 0x6c, 9);
    check(64, 0);
    set_field(pool, 0x6c, 3);
    set_field(info, 0x48, 257);
    check(64, 0);
    set_field(info, 0x48, 256);
    set_field(info, 0x5c, 1);
    check(64, 0);
    set_field(info, 0x5c, 0);
    check(64, 1);
    b[63] = b[62];
    check(64, 0);
    b[63] = NULL;
    check(64, 0);
    make_groups(64, 2);
    m[3] = NULL;
    check(64, 0);
    make_groups(64, 2);
    parallel_for = NULL;
    check(64, 0);
    puts("Solver group tests passed");
}
