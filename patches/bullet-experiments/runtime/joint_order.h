#ifndef BULLET_JOINT_ORDER_H
#define BULLET_JOINT_ORDER_H

// Group independent joints together to hide data dependencies in the CPU.
// Stable level order keeps the sequence of impulses on each body unchanged.
// The lane builder validates both indices, and emits joints before contacts.
// last[] is the planner's existing per-body scratch space.
enum { MAX_JOINT_BLOCK = 256 };

static void order_joints(RowTask *lane, unsigned length, Byte *bodies,
                         uint32_t *last, unsigned nb)
{
    if (length < 8 || length > MAX_JOINT_BLOCK) return;
    uint32_t level[MAX_JOINT_BLOCK], cursor[MAX_JOINT_BLOCK];
    RowTask ordered[MAX_JOINT_BLOCK];
    memset(last, 0, nb * sizeof *last);
    memset(cursor, 0, length * sizeof *cursor);
    uint32_t levels = 0;
    for (unsigned i = 0; i < length; ++i) {
        unsigned a = (unsigned)((lane[i].a - bodies) / 256);
        unsigned b = (unsigned)((lane[i].b - bodies) / 256);
        uint32_t d = last[a] > last[b] ? last[a] : last[b];
        level[i] = d;
        last[a] = last[b] = d + 1;
        if (levels <= d) levels = d + 1;
        ++cursor[d];
    }
    if (levels == length || levels == 1) return;

    uint32_t pos = 0;
    for (unsigned i = 0; i < levels; ++i) {
        uint32_t count = cursor[i];
        cursor[i] = pos;
        pos += count;
    }
    for (unsigned i = 0; i < length; ++i)
        ordered[cursor[level[i]]++] = lane[i];
    memcpy(lane, ordered, length * sizeof *lane);
}
#endif
