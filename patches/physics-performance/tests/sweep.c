// Differential tests for compound convex sweeps, using the full Win64 walk.
#define _GNU_SOURCE
#include <assert.h>
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#define ABI __attribute__((ms_abi))
typedef struct Node Node;
struct Node {
    _Alignas(16) float lo[4], hi[4];
    Node *parent;
    union { Node *left; uintptr_t index; };
    Node *right;
};
typedef struct { int unused, size, capacity, pad; Node **nodes; char owns; } Stack;
typedef struct { void *unused; unsigned type; } Shape;
typedef struct { unsigned transform[16]; Shape *shape; char pad[24]; } Child;
typedef struct { char pad[0x30]; Child *parts; } Compound;
typedef struct { char pad[0x10]; void *object; } Wrapper;
typedef struct { const void *table; char pad[0x68]; void *owner; int index; } Callback;
typedef struct { Wrapper *wrapper; char pad[0x20]; Compound *body; void *unused; Callback *cb; } Policy;
_Static_assert(offsetof(Node, index)==0x28 && offsetof(Stack, nodes)==0x10 &&
               sizeof(Child)==0x60 && offsetof(Policy, cb)==0x38 &&
               offsetof(Callback, index)==0x78, "game offsets");

typedef void ABI Walk(void *, Node *, float *, void *, float *, unsigned *, float,
                      float *, float *, Stack *, Policy *);
extern Walk original, preview;
extern const char sensor_table[];
const uintptr_t cookie = 0xacdeb873;
void ABI check_cookie(uintptr_t value) { assert(value == cookie); }
void *ABI allocate_nodes(size_t size, int alignment)
{
    assert(alignment == 16 && size >= 1024 && size <= 8192);
    void *p = aligned_alloc(16, size);
    assert(p);
    return p;
}
void ABI release_nodes(void *p) { free(p); }
void *ABI clear_nodes(void *p, int c, size_t size) { return memset(p, c, size); }

enum { PARTS = 320 };
static Node nodes[2*PARTS];
static Shape shapes[PARTS];
static Child parts[PARTS];
static Compound body = {.parts=parts};
static Wrapper wrapper = {.object=&body};
static Callback cb = {.table=sensor_table, .owner=&body};
static Policy policy = {.wrapper=&wrapper, .body=&body, .cb=&cb};
static unsigned order[PARTS], count, expected, skipped, checking, walks, total;

void ABI visit(Policy *p, unsigned index, const void *transform, Shape *shape)
{
    assert(p == &policy && index < PARTS && shape == &shapes[index]);
    assert(!memcmp(transform, parts[index].transform, 64));
    if (!checking && cb.table == sensor_table && cb.owner == wrapper.object &&
        cb.index == (int)index && shape->type < 20) {
        // Only the original should visit this child. The sensor already
        // rejects this exact object and part at the end of the narrow phase.
        ++skipped;
        return;
    }
    assert(count < PARTS);
    if (checking) assert(count < expected && order[count] == index);
    else order[count] = index;
    ++count;
}

static float *origin, *inverse, *lo, *hi, limit;
static unsigned *signs;

static void compare(Node *root)
{
    Stack st[2] = {0};
    for (int k=0;k<3;++k) signs[k] = inverse[k] < 0;
    for (checking=0; checking<=1; ++checking) {
        count=0;
        (checking?preview:original)(NULL,root,origin,NULL,inverse,signs,limit,
                                    lo,hi,&st[checking],&policy);
        if (!checking) expected=count;
        else assert(count == expected);
        free(st[checking].nodes);
    }
    assert(st[0].size == st[1].size && st[0].capacity == st[1].capacity);
    total+=expected;
    ++walks;
}

static unsigned seed = 5053939;
static unsigned draw(void)
{
    seed ^= seed<<13;
    seed ^= seed>>17;
    seed ^= seed<<5;
    return seed;
}
static float sample(void) { return (int32_t)draw() * 0x1p-29f; }

static Node *tree(unsigned first, unsigned last)
{
    if (last==first+1) {
        Node *n=&nodes[first];
        for (int k=0;k<3;++k) {
            n->lo[k]=sample();
            n->hi[k]=n->lo[k]+fabsf(sample());
        }
        return n;
    }
    unsigned split=first+1+draw()%(last-first-1);
    Node *n=&nodes[PARTS+split];
    n->left=tree(first,split);
    n->right=tree(split,last);
    for (int k=0;k<3;++k) {
        n->lo[k]=fminf(n->left->lo[k],n->right->lo[k]);
        n->hi[k]=fmaxf(n->left->hi[k],n->right->hi[k]);
    }
    return n;
}

int main(void)
{
    // Place each three-element input immediately before an inaccessible page.
    size_t page = sysconf(_SC_PAGESIZE);
    char *base = mmap(NULL,10*page,PROT_READ|PROT_WRITE,MAP_ANONYMOUS|MAP_PRIVATE,-1,0);
    assert(base != MAP_FAILED);
    for (int i=1;i<10;i+=2) assert(!mprotect(base+i*page,page,PROT_NONE));
    origin=(float *)(base+page-12);
    inverse=(float *)(base+3*page-12);
    signs=(unsigned *)(base+5*page-12);
    lo=(float *)(base+7*page-12);
    hi=(float *)(base+9*page-12);

    // Equal distances in a skewed tree exercise the original callback order
    // and two stack growths. Surround the excluded leaf with other hits.
    Node *root=nodes;
    for (unsigned i=0;i<PARTS;++i) {
        parts[i].shape=&shapes[i];
        parts[i].transform[0]=i;
        nodes[i]=(Node){.lo={-1,-1,-1,NAN},.hi={1,1,1,NAN},.index=i};
        if (i) {
            Node *branch=&nodes[PARTS+i];
            *branch=(Node){.lo={-1,-1,-1,NAN},.hi={1,1,1,NAN},.left=&nodes[i],.right=root};
            root=branch;
        }
    }
    inverse[0]=inverse[1]=inverse[2]=limit=1;
    cb.index=77;
    compare(NULL);
    compare(root); assert(count==PARTS-1 && skipped==1);
    cb.owner=&wrapper;
    compare(root); assert(count==PARTS);
    cb.owner=&body;
    cb.table=&wrapper;
    compare(root); assert(count==PARTS);
    cb.table=sensor_table;
    unsigned types[]={0, 19, 20, 21, 31, UINT32_MAX};
    for (int i=0;i<6;++i) {
        shapes[77].type=types[i];
        compare(root);
        assert(count==PARTS-(types[i]<20));
    }

    cb.index=-1;
    Node *leaf=nodes;
    for (int k=0;k<3;++k) {
        leaf->lo[k]=1;
        compare(leaf); assert(!count);
        leaf->lo[k]=nextafterf(1,0);
        compare(leaf); assert(count);
        leaf->lo[k]=-1;
        leaf->hi[k]=-0.0f;
        compare(leaf); assert(!count);
        leaf->hi[k]=0x1p-126f;
        compare(leaf); assert(count);
        leaf->hi[k]=1;
    }
    const float edge[]={0,-0.0f,1,-1,INFINITY,-INFINITY,NAN,0x1p-149f,1e18f};
    for (unsigned i=0;i<500000;++i) {
        limit=fabsf(sample());
        for (int k=0;k<3;++k) {
            origin[k]=sample();
            inverse[k]=sample();
            lo[k]=-fabsf(sample())/4;
            hi[k]=fabsf(sample())/4;
            leaf->lo[k]=sample();
            leaf->hi[k]=leaf->lo[k]+fabsf(sample());
        }
        if (i%2) {
            float *inputs[]={origin,inverse,lo,hi,leaf->lo,leaf->hi};
            inputs[draw()%6][draw()%3]=edge[draw()%9];
            if (i%5==0) limit=edge[draw()%9];
        }
        compare(leaf);
    }
    for (unsigned i=0;i<10000;++i) {
        unsigned n=2+draw()%(PARTS-1);
        root=tree(0,n);
        for (int k=0;k<3;++k) {
            origin[k]=sample();
            inverse[k]=sample();
            lo[k]=-fabsf(sample())/4;
            hi[k]=fabsf(sample())/4;
        }
        limit=fabsf(sample());
        cb.index=draw()%n;
        shapes[cb.index].type=types[draw()%6];
        compare(root);
    }
    assert(munmap(base,10*page)==0);
    printf("Compound sweeps: %u walks, %u ordered visits matched, %u convex self skips.\n",
           walks,total,skipped);
}
