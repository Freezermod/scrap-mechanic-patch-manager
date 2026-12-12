/* The game rebuilds bounds for active bodies, or for all bodies when
 * explicitly requested. Re-read the list, length and mode after each
 * callback. Only the cache hint looks ahead and only within the array. */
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
