/* The game rebuilds bounds for active bodies, or for all bodies when
 * explicitly requested. Re-read the list, length and mode after each
 * callback. The parallel search is read-only and stays inside the array. */
typedef void (__attribute__((ms_abi)) *UpdateBounds)(void *, void *);
void __attribute__((ms_abi, noinline)) update_bounds(void *list, UpdateBounds update)
{
    enum { LOOKAHEAD = 80 };
    unsigned char *world = list;
    int count;
    memcpy(&count, world + 12, sizeof count);
    for (int i = 0; i < count; ++i) {
        unsigned char **items;
        memcpy(&items, world + 24, sizeof items);
        // Process a short prefix serially, then locate the next live
        // object once. No callbacks run while workers examine the list.
        if (i == 256 && parallel_for && count - i >= PARALLEL_MIN && !world[0x78]) {
            i += first_candidate(items + i, count - i, 0);
            if (i == count) return;
        }
        if (count - i > LOOKAHEAD)
            __builtin_prefetch(items[i + LOOKAHEAD] + 0xf8, 0, 3);
        unsigned char *body = items[i];
        if (!world[0x78]) {
            int state;
            memcpy(&state, body + 0xf8, sizeof state);
            if (state == 2 || state == 5)
                continue;
        }
        update(world, body);
        memcpy(&count, world + 12, sizeof count);
    }
}
