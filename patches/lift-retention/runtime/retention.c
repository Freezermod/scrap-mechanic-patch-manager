#define WIN32_LEAN_AND_MEAN
#include <math.h>
#include <stdint.h>
#include <string.h>
#include <windows.h>

static BYTE *game;
typedef struct {
    int x, y, radius[8];
    void *player, *owner;
} Entry;
typedef struct {
    Entry *first, *end, *capacity;
} Vector;
typedef struct {
    BYTE *object;
    void *owner;
} Shared;
typedef struct {
    void *head;
    size_t count;
} Tree;
_Static_assert(sizeof(Entry) == 0x38, "Unexpected streaming entry layout");
// Snapshot only the cell, world ID and timestamp. No object pointer survives a preview.
static volatile LONG64 selection;

static void release(void *owner)
{
    if (!owner)
        return;
    LONG *refs = (LONG *)owner + 2;
    typedef void (*Destroy)(void *);
    Destroy *vtable = *(Destroy **)owner;
    if (!InterlockedDecrement(refs)) {
        vtable[0](owner);
        if (!InterlockedDecrement(refs + 1))
            vtable[1](owner);
    }
}

// Replace the sentinel allocation and body collection in checkLiftCollision.
// Query the same physics transform as Body.getCenterOfMassPosition.
static void preview(BYTE *body, unsigned short world, Tree *tree)
{
    typedef void *(*Allocate)(size_t);
    typedef void (*Collect)(BYTE *, Tree *);
    typedef Shared *(*Lookup)(void *, Shared *, unsigned);
    tree->count = 0;
    void **head = ((Allocate)(game + 0xd3f368))(0x30);
    tree->head = head;
    head[0] = head[1] = head[2] = head;
    *(unsigned short *)(head + 3) = 0x101;
    uint64_t value = 0;
    if (body) {
        ((Collect)(game + 0x5f14d0))(body, tree);
        Shared ref = {0};
        ((Lookup)(game + 0x668930))(*(void **)(game + 0x1267740), &ref, *(unsigned *)(body + 0x20));
        if (ref.object) {
            float *p = (float *)(*(BYTE **)(ref.object + 0x18) + 0x40);
            if (p[0] >= -8192 && p[0] < 8192 && p[1] >= -8192 && p[1] < 8192) {
                unsigned x = (int)floorf(p[0] / 64) + 128, y = (int)floorf(p[1] / 64) + 128;
                value = ((uint64_t)GetTickCount() << 32) | ((unsigned)world << 16) | (y << 8) | x;
            }
        }
        release(ref.owner);
    }
    InterlockedExchange64(&selection, value);
}

static void append(Vector *v, Entry *e)
{
    typedef Entry *(*Grow)(Vector *, Entry *, Entry *);
    typedef Entry *(*Copy)(Entry *, Entry *);
    if (v->end == v->capacity)
        ((Grow)(game + 0x70d100))(v, v->end, e);
    else
        ((Copy)(game + 0x70f200))(v->end++, e);
}

static void stream(Vector *v, Entry *player, BYTE *world)
{
    int first = v->first == v->end;
    append(v, player);
    uint64_t value = InterlockedCompareExchange64(&selection, 0, 0);
    if (!first || !value || world[0x71] ||
        (unsigned short)(value >> 16) != *(unsigned short *)(world + 8) ||
        GetTickCount() - (DWORD)(value >> 32) > 1500)
        return;
    // Same radii and empty player reference as a temporary world:loadCell request.
    // Only one per world update. Expiry also covers switching tools without a final preview.
    Entry cell = {(int)(value & 255) - 128,
                  (int)((value >> 8) & 255) - 128,
                  {0, 1, 1, 1, 1, 1, 1, 1},
                  NULL,
                  NULL};
    append(v, &cell);
}

static void install(void)
{
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)game;
    const IMAGE_NT_HEADERS64 *nt = (const IMAGE_NT_HEADERS64 *)(game + dos->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != 0x675841f5 || nt->OptionalHeader.SizeOfImage < 0x13e9000)
        return;
    static const struct {
        unsigned rva, size, hash;
    } regions[] = {
        {0x46d0f0, 0x450, 0x2fb7f4c2}, {0x709830, 0x17b0, 0x8b7a9b11},
        {0x70d100, 0x1d0, 0x5a4bb127}, {0x70f200, 0x70, 0x0cd49790},
        {0x668930, 0x1c0, 0xc84efb26}, {0x5f14d0, 0xe0, 0xf3922e24},
        {0xd3f368, 0x10, 0x212c8728},
    };
    for (size_t i = 0; i < ARRAYSIZE(regions); ++i) {
        unsigned h = 2166136261u;
        for (unsigned j = 0; j < regions[i].size; ++j)
            h = (h ^ game[regions[i].rva + j]) * 16777619u;
        if (h != regions[i].hash)
            return;
    }
    // mov rcx,rbx / mov edx,r13d / lea r8,[rbp+7]
    BYTE a[0x38] = {0x48, 0x8b, 0xcb, 0x44, 0x89, 0xea, 0x4c, 0x8d, 0x45, 7, 0x48, 0xb8};
    // lea rcx,[rsp+70h] / lea rdx,[rbp-70h] / mov r8,rdi
    BYTE b[0x2e] = {0x48, 0x8d, 0x4c, 0x24, 0x70, 0x48, 0x8d,
                    0x55, 0x90, 0x49, 0x89, 0xf8, 0x48, 0xb8};
    void *f = preview, *g = stream;
    memcpy(a + 12, &f, 8);
    a[20] = 0xff;
    a[21] = 0xd0;
    memset(a + 22, 0x90, sizeof a - 22);
    memcpy(b + 14, &g, 8);
    b[22] = 0xff;
    b[23] = 0xd0;
    memset(b + 24, 0x90, sizeof b - 24);
    BYTE *p = game + 0x46d23c, *q = game + 0x709b99;
    DWORD old, other, unused;
    if (!VirtualProtect(p, sizeof a, PAGE_EXECUTE_READWRITE, &old))
        return;
    if (VirtualProtect(q, sizeof b, PAGE_EXECUTE_READWRITE, &other)) {
        memcpy(p, a, sizeof a);
        memcpy(q, b, sizeof b);
        FlushInstructionCache(GetCurrentProcess(), p, sizeof a);
        FlushInstructionCache(GetCurrentProcess(), q, sizeof b);
        VirtualProtect(q, sizeof b, other, &unused);
    }
    VirtualProtect(p, sizeof a, old, &unused);
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        game = (BYTE *)GetModuleHandleW(NULL);
        install();
    }
    return TRUE;
}
