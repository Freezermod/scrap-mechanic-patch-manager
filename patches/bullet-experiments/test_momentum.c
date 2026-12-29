// A tiny joint, contact and friction pair with two unit-mass bodies.
// Run on a CPU with FMA support. See README.md.
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef unsigned char Byte;
typedef struct {
    Byte *bodies, *rows, *contacts;
    uint32_t nj, nc;
} RowPlan;

static uint32_t word(const Byte *p, size_t offset)
{
    uint32_t value;
    memcpy(&value, p + offset, 4);
    return value;
}

static Byte *task_row(RowPlan *p, uint32_t i) { return p->rows + 0xc0*i; }

#include "runtime/momentum.h"

static void set_value(Byte *p, size_t offset, float value) { memcpy(p + offset, &value, 4); }
static void impulse(Byte *p, float value)
{
    for (int i = 0; i < 4; ++i) set_value(p, 0x70 + 4*i, value);
}

int main(void)
{
    Byte bodies[512] = {0}, rows[3*0xc0] = {0};
    RowPlan plan = {bodies, rows, rows + 0xc0, 1, 1};
    float previous[3] = {0};
    Byte *joint = rows, *normal = rows + 0xc0, *friction = normal + 0xc0;
    set_value(bodies, 0x80, 1);
    set_value(bodies + 256, 0x80, 1);
    joint[0xa8] = 150;
    set_value(joint, 0x90, -2);
    set_value(joint, 0x94, 2);
    set_value(friction, 0x80, .5f);
    for (unsigned i = 0; i < 3; ++i) {
        Byte *r = task_row(&plan, i);
        r[0xb4] = 1;
        set_value(r, 0x10, 1);
        set_value(r, 0x30, -1);
        impulse(r, 1);
    }
    advance_impulses(&plan, previous, 20, 150);
    assert(previous[0] == 1 && previous[1] == 1 && previous[2] == 1);
    impulse(joint, 1.75f);
    impulse(normal, .5f);
    impulse(friction, .75f);
    advance_impulses(&plan, previous, 24, 150);
    assert(previous[0] == 1);
    advance_impulses(&plan, previous, 25, 150);
    assert(row_float(joint, 0x70) == 2);
    assert(row_float(normal, 0x70) == .25f);
    assert(row_float(friction, 0x70) == .125f);
    assert(row_float(bodies, 0x40) == -.625f);
    assert(row_float(bodies + 256, 0x40) == .625f);
    impulse(normal, .01f);
    advance_impulses(&plan, previous, 30, 150);
    assert(row_float(normal, 0x70) == 0);
    impulse(joint, 1);
    advance_impulses(&plan, previous, 135, 150);
    assert(row_float(joint, 0x70) == 1);
    puts("Prediction windows, projection and velocity updates passed.");
}
