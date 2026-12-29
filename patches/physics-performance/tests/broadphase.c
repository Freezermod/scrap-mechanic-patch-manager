// Exercise the complete Win64 traversal with synthetic, aligned BVHs.
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

#define ABI __attribute__((ms_abi))
typedef struct Node Node;
struct Node {
    _Alignas(16) float lo[4], hi[4];
    Node *parent, *child[2];
};
typedef struct { Node *a, *b; } Pair;
typedef struct {
    uint8_t pad[0x24];
    int size, capacity, reserved;
    Pair *data;
    uint8_t owns;
} Stack;
typedef struct Target Target;
typedef void ABI (*Notify)(Target *, Node *, Node *);
struct Target { Notify *table; };
typedef struct {
    uint8_t pad[0xa0];
    Target *target;
    uint8_t pad2[0x14];
    int count;
} World;
typedef void ABI Walk(Stack *, Node *, Node *, World **);
extern Walk original, preview;
_Static_assert(offsetof(Node, child)==0x28 && offsetof(Stack, data)==0x30 &&
               offsetof(World, count)==0xbc, "game offsets");

enum { MAX_NODES = 2048, MAX_PAIRS = 1024*1024 };
static Node nodes[MAX_NODES];
static unsigned used, calls, allocs, frees, seed = 421759;
static unsigned long total;
static Pair results[MAX_PAIRS];
static Stack *current;
static int checking, relocate, measuring;
static Node *move_leaf;

void *ABI alloc_pairs(size_t bytes, int align)
{
    assert(align == 16 && bytes >= sizeof(Pair)*128 && bytes <= sizeof(Pair)*4096);
    void *p = aligned_alloc(16, bytes);
    assert(p);
    ++allocs;
    return p;
}

void ABI free_pairs(void *data) { ++frees; free(data); }

static void ABI notify(Target *target, Node *a, Node *b)
{
    assert(target->table[1] == notify);
    assert(calls < MAX_PAIRS);
    if (!measuring) {
        if (checking) assert(results[calls].a == a && results[calls].b == b);
        else results[calls] = (Pair){a,b};
    }
    if (++calls != 1) return;
    if (move_leaf) move_leaf->lo[0] = move_leaf->hi[0] = 10000;
    if (relocate) {
        Pair *old = current->data;
        size_t bytes = current->capacity * sizeof(Pair);
        current->data = alloc_pairs(bytes,16);
        memcpy(current->data, old, bytes);
        free_pairs(old);
    }
}

static Notify table[] = { NULL, notify };
static Target target = {table};
static World world = {.target=&target};
static World *owner = &world;
static unsigned draw(void)
{
    seed ^= seed<<13;
    seed ^= seed>>17;
    seed ^= seed<<5;
    return seed;
}

static Node *leaf(int dense)
{
    assert(used < MAX_NODES);
    Node *n = &nodes[used++];
    *n = (Node){0};
    for (int i = 0; i < 3; ++i) {
        n->lo[i] = dense ? 0 : draw()%8;
        n->hi[i] = n->lo[i] + 1 + draw()%4;
    }
    // No overlap on the unused fourth component.
    n->lo[3] = n->hi[3] = used;
    n->child[0] = n;
    return n;
}

static Node *tree(unsigned leaves, int dense, int skew)
{
    if (leaves == 1) return leaf(dense);
    unsigned split = skew ? 1 : 1 + draw()%(leaves-1);
    Node *a = tree(split,dense,skew), *b = tree(leaves-split,dense,skew);
    Node *n = leaf(dense);
    a->parent = b->parent = n;
    n->child[0]=a;
    n->child[1]=b;
    for (int k=0;k<3;++k) {
        n->lo[k]=a->lo[k]<b->lo[k]?a->lo[k]:b->lo[k];
        n->hi[k]=a->hi[k]>b->hi[k]?a->hi[k]:b->hi[k];
    }
    return n;
}

static void compare(Node *a, Node *b)
{
    Stack st[2] = {0};
    unsigned expected=0, allocations=0, releases=0;
    float lo=0, hi=0;
    if (move_leaf) { lo=move_leaf->lo[0];hi=move_leaf->hi[0]; }
    for (checking=0; checking<=1; ++checking) {
        current=&st[checking];
        calls=allocs=frees=world.count=0;
        (checking?preview:original)(current,a,b,&owner);
        assert((int)calls == world.count);
        if (move_leaf) { move_leaf->lo[0]=lo;move_leaf->hi[0]=hi; }
        if (!checking) {
            expected=calls;
            allocations=allocs;
            releases=frees;
        } else {
            assert(expected==calls && allocations==allocs && releases==frees);
            assert(st[0].size==st[1].size && st[0].capacity==st[1].capacity &&
                   st[0].owns==st[1].owns);
        }
    }
    total+=expected;
    free(st[0].data);
    free(st[1].data);
}

static uint64_t elapsed(Walk *walk, Node *a, Node *b, unsigned n)
{
    Stack stack={0};
    current=&stack;
    struct timespec t,u;
    calls=world.count=0;
    walk(&stack,a,b,&owner);
    clock_gettime(CLOCK_MONOTONIC, &t);
    for (unsigned i=0;i<n;++i) {
        calls=0;
        walk(&stack,a,b,&owner);
    }
    clock_gettime(CLOCK_MONOTONIC, &u);
    free(stack.data);
    return (u.tv_sec-t.tv_sec)*1000000000ull+u.tv_nsec-t.tv_nsec;
}

int main(void)
{
    compare(NULL,NULL);
    Node *x=leaf(1), *y=leaf(1);
    compare(x,NULL);
    compare(NULL,y);
    compare(x,x); assert(!calls);
    for(int axis=0;axis<3;++axis) {
        y->lo[axis]=x->hi[axis];
        y->hi[axis]=x->hi[axis]+1;
        compare(x,y); assert(calls==1);
        y->lo[axis]+=0.5f;
        compare(x,y); assert(!calls);
        compare(y,x); assert(!calls);
        y->lo[axis]=0;
    }
    y->lo[0]=__builtin_nanf("");
    compare(x,y); assert(calls==1);
    used=0;
    x=tree(321,1,1);
    y=tree(321,1,1);
    compare(x,y);
    assert(calls==321*321 && allocs==4 && frees==3);
    compare(x,x);
    assert(calls==321*320/2);
    compare(x,&nodes[0]);
    compare(&nodes[0],y);
    used=0;
    x=tree(32,1,1);
    y=tree(32,1,1);
    relocate=1;
    move_leaf=&nodes[0];
    compare(x,y);
    assert(calls==31*32);
    relocate=0;
    move_leaf=NULL;
    for (int i=0;i<2000;++i) {
        used=0;
        x=tree(1+draw()%64,i%23==0,0);
        y=tree(1+draw()%64,i%23==0,0);
        compare(x,i%5?y:x);
    }
    printf("Dynamic broad phase: %lu ordered pairs matched, including self, growth and relocation.\n",total);
    if (getenv("SM_BENCH_BROADPHASE")) {
        measuring=1;
        used=0;
        x=tree(400,0,0);
        y=tree(400,0,0);
        for(int i=0;i<4;++i) {
            int fast=i==1||i==2;
            uint64_t ns=elapsed(fast?preview:original,x,y,12);
            printf("%s: %.3f ms per walk, %u callbacks\n",fast?"preview":"original",ns/12000000.,calls);
        }
    }
}
