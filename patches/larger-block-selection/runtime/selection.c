#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <string.h>

// The first block is included before each signed displacement is applied.
enum { BLOCK_DELTA = 5 * 16 - 1 };
static const BYTE *delete_return;

// The paint eraser also uses this routine. Only extend the normal block
// deletion caller. Its return address sits above seven pushes and 0xd0
// bytes of locals. The next slot holds the original Builder Bot flag.
static unsigned drag_limit(const BYTE *frame)
{
    if (frame[0x110]) return 63;
    const BYTE *caller;
    memcpy(&caller, frame + 0x108, sizeof caller);
    return caller == delete_return ? BLOCK_DELTA : 15;
}

static const struct { DWORD rva, size, fingerprint; } regions[] = {
    {0x2c5d87, 0x7c, 0xea82827d},   // placement
    {0x2ad110, 0x496, 0x10cd778b},  // shared drag routine, including frame layout
    {0x33130a, 0x13, 0x54f6aab8},   // block deletion call site
};

static void install(BYTE *game)
{
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)game;
    const IMAGE_NT_HEADERS64 *nt = (const IMAGE_NT_HEADERS64 *)(game + dos->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != 0x675841f5 ||
        nt->OptionalHeader.SizeOfImage < 0x13e9000) return;

    for (size_t i = 0; i < ARRAYSIZE(regions); ++i) {
        const BYTE *data = game + regions[i].rva;
        uint32_t hash = 2166136261u;
        for (size_t n = 0; n < regions[i].size; ++n) hash = (hash ^ data[n]) * 16777619u;
        if (hash != regions[i].fingerprint) return;
    }

    // Replace only the limit calculation. The original routine already
    // reserves Win64 shadow space and has no live volatile registers here.
    BYTE select_limit[] = {
        0x48, 0x89, 0xe1,                        // mov rcx, rsp
        0x48, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0,     // mov rax, drag_limit
        0xff, 0xd0,                              // call rax
        0x89, 0xc1,                              // mov ecx, eax
        0x0f, 0x1f, 0x40, 0x00                   // nop
    };
    _Static_assert(sizeof select_limit == 0x2ad4d1 - 0x2ad4bc, "drag instruction span");
    uintptr_t function = (uintptr_t)drag_limit;
    memcpy(select_limit + 5, &function, sizeof function);
    delete_return = game + 0x331319;

    BYTE *place = game + 0x2c5d8e; // low byte of mov r14d, 15
    BYTE *drag = game + 0x2ad4bc;
    DWORD old_place, old_drag, unused;
    if (!VirtualProtect(place, 1, PAGE_EXECUTE_READWRITE, &old_place)) return;
    if (VirtualProtect(drag, sizeof select_limit, PAGE_EXECUTE_READWRITE, &old_drag)) {
        *place = BLOCK_DELTA;
        memcpy(drag, select_limit, sizeof select_limit);
        FlushInstructionCache(GetCurrentProcess(), place, 1);
        FlushInstructionCache(GetCurrentProcess(), drag, sizeof select_limit);
        VirtualProtect(drag, sizeof select_limit, old_drag, &unused);
    }
    VirtualProtect(place, 1, old_place, &unused);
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
