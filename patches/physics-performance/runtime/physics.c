#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <string.h>
#include "islands.h"
#include "scan.h"
#include "bodies.h"
#include "groups.h"

#define BLOCK(name) extern const BYTE name##_code[], name##_end[]
BLOCK(update);
extern const BYTE update_address[], islands_address[], scatter_address[], activation_address[];
BLOCK(initial);
BLOCK(difference);
BLOCK(extents);
BLOCK(corner);
BLOCK(vertices);
BLOCK(tail);
BLOCK(axes);
BLOCK(points);
BLOCK(tree);
BLOCK(workers);
BLOCK(expand);
BLOCK(children);
BLOCK(cached);
BLOCK(residual);
BLOCK(islands);
BLOCK(scatter);
BLOCK(activation);
BLOCK(limits);
BLOCK(contact);
BLOCK(point_a);
BLOCK(point_b);
BLOCK(broadphase);
BLOCK(sweep);

typedef struct {
    DWORD rva, size, fingerprint;
} Region;

// The scheduler and solver dependencies are checked but never rewritten.
enum { SCHEDULER_RVA = 0xca2210 };
static const Region regions[] = {
    {0xcdd080, 0x2f8, 0xca1b469b},
    {0xcaf8b0, 0x163, 0x0c5242d8},
    {0xca3220, 0x47f, 0x29b8458b},
    {0xca2ee0, 0x1eb, 0xc627d2dd},
    {0xcde6b0, 0x19b8, 0x280e99f3},
    {0xcab960, 0x7b, 0xe6f221fb},
    {0x7ac010, 0x3fb, 0x022d6c5d},
    {0xcc9b00, 0x1fc9, 0xf439d55e},
    {0xcf26f0, 0x77c, 0xf6f4e941},
    {0xd4b9b0, 0x27e, 0xc119dbb0},
    {0xcf89d0, 0x80, 0xf5764d7e},
    {0xcee2a0, 0x15e, 0x3cf2381c},
    {0xcee880, 0x104, 0x7e7038b6},
    {0xcad1b0, 0x435, 0xa3d01d1d},
    {0x89ed77, 0x668, 0x1c9b557e},
    {0xca4e90, 0x5a2, 0x8055ec1d},
    {0xca2210, 0x27, 0x08d5d094},
    {0x968880, 0x96, 0x6c49d7df},
    {0xca6a60, 0x42, 0xc143d319},
    {0xca5be0, 0x435, 0xff8e8875},
    {0xca8470, 0x1704, 0xaefa6af7},
    {0xa5b7d0, 0x2867, 0xdc36009a},
    {0xcf20d0, 0x12c, 0x8e170e09},
    {0xcf4510, 0x110, 0x4ff28747},
    {0xcec140, 0x28, 0x91ac2730},
    {0xced180, 0x60, 0x93aa7f96},
    {0xceeec0, 0x91a, 0x6bace70b},
};

typedef struct {
    DWORD rva, size;
    const BYTE *start, *end;
} Edit;

#define EDIT(name, rva, size) {rva, size, name##_code, name##_end}
static const Edit edits[] = {
    EDIT(update, 0xcab984, 0x3d),
    EDIT(workers, 0x7ac03f, 6),
    EDIT(initial, 0xcdd0ca, 0x106),
    EDIT(difference, 0xcdd1e7, 0x175),
    EDIT(extents, 0xcaf8e4, 0x109),
    EDIT(corner, 0xca3273, 0x4d),
    EDIT(vertices, 0xca2f25, 0x10d),
    EDIT(tail, 0xca3048, 0x3c),
    EDIT(axes, 0xcdecf1, 0x14c),
    EDIT(points, 0xcdee53, 0x158),
    EDIT(tree, 0xcc9bd6, 0x2a9),
    EDIT(expand, 0xcc9f65, 0x107),
    EDIT(children, 0xcca1ee, 0x641),
    EDIT(cached, 0xccb1af, 0x305),
    EDIT(cached, 0xccb55c, 0x305),
    EDIT(residual, 0xcf29a4, 33),
    EDIT(residual, 0xcf2ace, 33),
    EDIT(residual, 0xcf2b61, 33),
    EDIT(residual, 0xcf2bf5, 34),
    EDIT(residual, 0xcf2c7b, 33),
    EDIT(residual, 0xcf2d3c, 33),
    EDIT(residual, 0xcf2dfa, 33),
    EDIT(scatter, 0xd4b9b0, 0xc),
    EDIT(islands, 0xd4bab2, 0x48),
    EDIT(activation, 0xcf89f1, 0x48),
    EDIT(limits, 0xcee315, 0xdf),
    EDIT(contact, 0xcee8d1, 0xae),
    EDIT(point_a, 0x89ee24, 0xad),
    EDIT(point_b, 0x89ef28, 0xad),
    EDIT(sweep, 0xca5070, 0x1bc),
    EDIT(broadphase, 0xcad3aa, 0x1d8),
};

// Leave custom affinity masks, other CPU layouts and incomplete topology
// reports alone. Never set processor affinity or change the rendering pool.
static BOOL use_physical_cores(void)
{
    DWORD_PTR process, system;
    if (GetEnvironmentVariableW(L"SM_PHYSICS_KEEP_WORKERS", NULL, 0) ||
        !GetProcessAffinityMask(GetCurrentProcess(), &process, &system) ||
        process != system) return FALSE;
    SYSTEM_LOGICAL_PROCESSOR_INFORMATION info[128];
    DWORD bytes = sizeof info;
    if (!GetLogicalProcessorInformation(info, &bytes)) return FALSE;
    DWORD_PTR seen = 0;
    unsigned cores = 0;
    for (size_t i = 0; i < bytes / sizeof *info; ++i) {
        if (info[i].Relationship != RelationProcessorCore) continue;
        DWORD_PTR mask = info[i].ProcessorMask;
        if ((seen & mask) || !mask) return FALSE;
        seen |= mask;
        mask &= mask - 1;
        if (!mask || (mask & (mask - 1))) return FALSE;
        ++cores;
    }
    return cores == 8 && seen == process;
}

// The pool owns the workers. Only change its dispatch slot if it still
// points directly at the supported implementation.
static void install_groups(BYTE *game)
{
    if (!parallel_for || GetEnvironmentVariableW(L"SM_PHYSICS_SERIAL_GROUPS", NULL, 0)) return;
    void **slot = (void **)(game + 0xfaee30);
    void *expected = game + 0xa5b880;
    DWORD previous, unused;
    if (*slot != expected || !VirtualProtect(slot, sizeof *slot, PAGE_READWRITE, &previous)) return;
    original_solve = (SolveGroup)expected;
    InterlockedCompareExchangePointer(slot, (void *)solve_group, expected);
    VirtualProtect(slot, sizeof *slot, previous, &unused);
}

static void install(BYTE *game)
{
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)game;
    const IMAGE_NT_HEADERS64 *nt = (const IMAGE_NT_HEADERS64 *)(game + dos->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != 0x675841f5 ||
        nt->OptionalHeader.SizeOfImage < 0x13e9000) return;

    // The convex self test depends on both callbacks using the original
    // result handling. A different vtable target invalidates that assumption.
    if (*(BYTE **)(game + 0xfcb868) != game + 0x968880 ||
        *(BYTE **)(game + 0xf28e08) != game + 0xca6a60) return;

    // Validate every enclosing routine before changing any pages. The installer
    // additionally checks the SHA-256 of each region on disk.
    for (size_t i = 0; i < ARRAYSIZE(regions); ++i) {
        const Region *r = &regions[i];
        const BYTE *data = game + r->rva;
        uint32_t hash = 2166136261u;
        for (size_t n = 0; n < r->size; ++n) hash = (hash ^ data[n]) * 16777619u;
        if (hash != r->fingerprint) return;
    }
    for (size_t i = 0; i < ARRAYSIZE(edits); ++i) {
        const Edit *edit = &edits[i];
        size_t length = (uintptr_t)edit->end - (uintptr_t)edit->start;
        if (length != edit->size && !(edit->rva == 0xcf2bf5 && length == 33)) return;
    }

    if ((uintptr_t)activation_address - (uintptr_t)activation_code != 2 ||
        (uintptr_t)update_address - (uintptr_t)update_code != 12 ||
        (uintptr_t)islands_address - (uintptr_t)islands_code != 5 ||
        (uintptr_t)scatter_address - (uintptr_t)scatter_code != 2) return;
    if (!GetEnvironmentVariableW(L"SM_PHYSICS_SERIAL_ISLANDS", NULL, 0))
        parallel_for = (ParallelFor)(game + SCHEDULER_RVA);
    // Some routines share a page. Restore protections in reverse order, also
    // when any request fails before the first write.
    const BOOL cap_workers = use_physical_cores();
    DWORD previous[ARRAYSIZE(regions)];
    size_t protected = 0;
    while (protected < ARRAYSIZE(regions)) {
        const Region *r = &regions[protected];
        if (r->rva == SCHEDULER_RVA) break;
        if (!VirtualProtect(game + r->rva, r->size, PAGE_EXECUTE_READWRITE,
                            &previous[protected])) goto restore;
        ++protected;
    }
    // The scans call into this module. Keep it loaded until process exit.
    HMODULE pinned;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                            (LPCWSTR)update_code, &pinned)) goto restore;
    for (size_t i = 0; i < ARRAYSIZE(edits); ++i) {
        const Edit *edit = &edits[i];
        size_t length = (uintptr_t)edit->end - (uintptr_t)edit->start;
        if (edit->start == workers_code && !cap_workers) continue;
        memcpy(game + edit->rva, edit->start, length);
        uintptr_t target = 0;
        const BYTE *slot = NULL;
        if (edit->start == update_code) {
            target = (uintptr_t)update_bounds;
            slot = update_address;
        } else if (edit->start == activation_code) {
            target = (uintptr_t)activation_start;
            slot = activation_address;
        } else if (edit->start == islands_code) {
            target = (uintptr_t)prepare_islands;
            slot = islands_address;
        } else if (edit->start == scatter_code) {
            target = (uintptr_t)scatter_islands;
            slot = scatter_address;
        }
        if (slot) {
            size_t offset = (uintptr_t)slot - (uintptr_t)edit->start;
            memcpy(game + edit->rva + offset, &target, sizeof target);
        }
        // One COMISS uses an extended XMM register and occupies an extra byte.
        if (length < edit->size) game[edit->rva + length] = 0x90;
        FlushInstructionCache(GetCurrentProcess(), game + edit->rva, edit->size);
    }
    install_groups(game);
restore:
    while (protected) {
        const Region *r = &regions[--protected];
        DWORD unused;
        VirtualProtect(game + r->rva, r->size, previous[protected], &unused);
    }
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        install((BYTE *)GetModuleHandleW(NULL));
    }
    return TRUE;
}
