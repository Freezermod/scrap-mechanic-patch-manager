#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <string.h>
#include <cpuid.h>

extern const BYTE standalone_code[], standalone_end[];
extern const BYTE sphere_code[], sphere_end[], mesh_code[], mesh_end[];
extern const BYTE box_code[], box_end[], tail_code[], tail_end[];

typedef struct {
    DWORD rva, size, fingerprint;
    DWORD offset, length;
    const BYTE *start, *end;
} Region;

static const Region regions[] = {
    {0x7224c0, 0x166, 0x8a106d47, 0x5f, 0xc9, standalone_code, standalone_end},
    {0x6dc1b0, 0x6b, 0x7a6f96d9, 0, 0x6b, sphere_code, sphere_end},
    {0x6de780, 0x1b6, 0xc0d2a91d, 0xa6, 0x52, mesh_code, mesh_end},
    {0x8b87a0, 0x29e, 0x693c6660, 0xe6, 0x173, box_code, box_end},
    {0x8b8a3e, 0x78, 0xb98bca0f, 0, 0xc, tail_code, tail_end},
};

// The register form of VBROADCASTSS needs AVX2. Check that the OS also
// saves the upper halves of YMM registers before executing any AVX code.
static BOOL available(void)
{
    unsigned a, b, c, d;
    if (!__get_cpuid(1, &a, &b, &c, &d) || !(c & bit_AVX) || !(c & bit_OSXSAVE))
        return FALSE;
    __asm__("xgetbv" : "=a"(a), "=d"(d) : "c"(0));
    return (a & 6) == 6 && __get_cpuid_count(7, 0, &a, &b, &c, &d) && (b & bit_AVX2);
}

static void install(BYTE *game)
{
    if (!available()) return;
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)game;
    const IMAGE_NT_HEADERS64 *nt = (const IMAGE_NT_HEADERS64 *)(game + dos->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != 0x675841f5 ||
        nt->OptionalHeader.SizeOfImage < 0x13e9000) return;

    DWORD previous[ARRAYSIZE(regions)];
    size_t protected = 0;
    for (size_t i = 0; i < ARRAYSIZE(regions); ++i) {
        const Region *r = &regions[i];
        const BYTE *data = game + r->rva;
        uint32_t hash = 2166136261u;
        for (size_t n = 0; n < r->size; ++n) hash = (hash ^ data[n]) * 16777619u;
        if (hash != r->fingerprint || r->offset + r->length > r->size ||
            (uintptr_t)r->end - (uintptr_t)r->start != r->length) return;
    }
    while (protected < ARRAYSIZE(regions)) {
        const Region *r = &regions[protected];
        if (!VirtualProtect(game + r->rva, r->size, PAGE_EXECUTE_READWRITE,
                            &previous[protected])) goto restore;
        ++protected;
    }
    for (size_t i = 0; i < ARRAYSIZE(regions); ++i) {
        const Region *r = &regions[i];
        BYTE *target = game + r->rva + r->offset;
        memcpy(target, r->start, r->length);
        FlushInstructionCache(GetCurrentProcess(), target, r->length);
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
