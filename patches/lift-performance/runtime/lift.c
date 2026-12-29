#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <string.h>
#include <stddef.h>

#include "component.h"
typedef void (*Collect)(BYTE *, Tree *);
typedef unsigned char (*Supported)(BYTE *, Shared *);

static Collect collect;
static Supported supported;

#ifdef MEASURE
static volatile LONG *counts;
static void report(void)
{
    HANDLE f = CreateFileA("lift-report.bin", GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ, NULL,
                           CREATE_ALWAYS, 0, NULL);
    if (f == INVALID_HANDLE_VALUE) return;
    HANDLE m = CreateFileMappingW(f, NULL, PAGE_READWRITE, 0, 4096, NULL);
    CloseHandle(f);
    if (!m) return;
    counts = MapViewOfFile(m, FILE_MAP_WRITE, 0, 0, 4096);
    CloseHandle(m);
}
#define LOG(i, v)                                                                                      \
    do {                                                                                               \
        if (counts) InterlockedAdd(counts + (i), (LONG)(v));                                           \
    } while (0)
#else
#define LOG(i, v) ((void)0)
#endif

// The stock loop removes a body from the lift on a negative support
// test, which can change the remaining tests. A positive result has no
// side effects. Only that case can finish at the iterator sentinel.
// The set and its shared references are still released by the caller.
static Node *component(BYTE *root, Tree *tree, Shared *lift)
{
    collect(root, tree);
    Node *head = tree->head;
    Node *first = head->left;
    LOG(1, 1);
    LOG(2, tree->count);
    if (first == head || !lift->body || !reciprocal(tree)) return first;
    Shared candidate = first->item;
    if (!candidate.body || !candidate.owner) return first;
    // The native test consumes one shared reference, as in the original loop.
    InterlockedIncrement((volatile LONG *)candidate.owner + 2);
    LOG(3, 1);
    if (!supported(lift->body, &candidate)) return first;
    LOG(4, 1);
    LOG(5, tree->count - 1);
    return head;
}

typedef struct {
    uint32_t rva, size, hash;
} Region;
static const Region regions[] = {
    {0x6706e0, 0x70a, 0x0c2b91e6}, {0x8ca640, 0x350, 0x840b47ce}, {0x5f14d0, 0xd1, 0x2c40eb78},
    {0x5f08b0, 0x14c, 0x9f4d384f}, {0x5f0a00, 0x329, 0x8a3a840a},
};

static void install(BYTE *game)
{
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)game;
    const IMAGE_NT_HEADERS64 *nt = (const IMAGE_NT_HEADERS64 *)(game + dos->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != 0x675841f5 || nt->OptionalHeader.SizeOfImage < 0x13e9000)
        return;
    for (size_t i = 0; i < ARRAYSIZE(regions); ++i) {
        Region r = regions[i];
        uint32_t h = 2166136261u;
        for (uint32_t j = 0; j < r.size; ++j)
            h = (h ^ game[r.rva + j]) * 16777619u;
        if (h != r.hash) return;
    }
    collect = (Collect)(game + 0x5f14d0);
    supported = (Supported)(game + 0x8ca640);
    // Preserve the original RCX and RDX inputs and use the existing stack frame.
    // clang-format off
    BYTE patch[]={
        0x4c,0x8d,0x45,0xcf,             // lea r8, [rbp-31h] (lift)
        0x48,0xb8,0,0,0,0,0,0,0,0,      // mov rax, component
        0xff,0xd0,                       // call rax
        0x48,0x89,0xc3,                  // mov rbx, rax
        0xe9,0x6f,0x01,0,0               // jmp 6709bf (stock iterator test)
    };
    // clang-format on
    _Static_assert(sizeof patch == 0x18, "Unexpected patch length");
    uintptr_t target = (uintptr_t)component;
    memcpy(patch + 6, &target, sizeof target);
    HMODULE pinned;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                            (LPCWSTR)component, &pinned))
        return;
    DWORD old, ignored;
    if (!VirtualProtect(game + 0x670838, sizeof patch, PAGE_EXECUTE_READWRITE, &old)) return;
    memcpy(game + 0x670838, patch, sizeof patch);
    FlushInstructionCache(GetCurrentProcess(), game + 0x670838, sizeof patch);
    VirtualProtect(game + 0x670838, sizeof patch, old, &ignored);
    LOG(0, 1);
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
#ifdef MEASURE
        report();
#endif
        install((BYTE *)GetModuleHandleW(NULL));
    }
    return TRUE;
}
