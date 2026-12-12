#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <string.h>

#define BLOCK(name) extern const BYTE name##_code[], name##_end[]
BLOCK(tree);
BLOCK(children);
BLOCK(cached);
BLOCK(residual);
BLOCK(islands);
BLOCK(scatter);
BLOCK(activation);
BLOCK(limits);
BLOCK(contact);

typedef struct {
    DWORD rva, size, fingerprint;
} Region;

static const Region regions[] = {
    {0xcc9b00, 0x1fc9, 0xf439d55e},
    {0xcf26f0, 0x77c, 0xf6f4e941},
    {0xd4b9b0, 0x27e, 0xc119dbb0},
    {0xcf89d0, 0x80, 0xf5764d7e},
    {0xcee2a0, 0x15e, 0x3cf2381c},
    {0xcee880, 0x104, 0x7e7038b6},
};

typedef struct {
    DWORD rva, size;
    const BYTE *start, *end;
} Edit;

#define EDIT(name, rva, size) {rva, size, name##_code, name##_end}
static const Edit edits[] = {
    EDIT(tree, 0xcc9bd6, 0x2a9),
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
    EDIT(scatter, 0xd4b9e0, 0x9c),
    EDIT(islands, 0xd4bab2, 0x48),
    EDIT(activation, 0xcf89f1, 0x48),
    EDIT(limits, 0xcee315, 0xdf),
    EDIT(contact, 0xcee8d1, 0xae),
};

static void install(BYTE *game)
{
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)game;
    const IMAGE_NT_HEADERS64 *nt = (const IMAGE_NT_HEADERS64 *)(game + dos->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != 0x675841f5 ||
        nt->OptionalHeader.SizeOfImage < 0x13e9000) return;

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

    // Some routines share a page. Restore protections in reverse order, also
    // when any request fails before the first write.
    DWORD previous[ARRAYSIZE(regions)];
    size_t protected = 0;
    while (protected < ARRAYSIZE(regions)) {
        const Region *r = &regions[protected];
        if (!VirtualProtect(game + r->rva, r->size, PAGE_EXECUTE_READWRITE,
                            &previous[protected])) goto restore;
        ++protected;
    }
    for (size_t i = 0; i < ARRAYSIZE(edits); ++i) {
        const Edit *edit = &edits[i];
        size_t length = (uintptr_t)edit->end - (uintptr_t)edit->start;
        memcpy(game + edit->rva, edit->start, length);
        // One COMISS uses an extended XMM register and occupies an extra byte.
        if (length < edit->size) game[edit->rva + length] = 0x90;
        FlushInstructionCache(GetCurrentProcess(), game + edit->rva, edit->size);
    }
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
