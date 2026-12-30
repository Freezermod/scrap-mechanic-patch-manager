#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <string.h>

static void install(BYTE *game)
{
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)game;
    const IMAGE_NT_HEADERS64 *nt = (const IMAGE_NT_HEADERS64 *)(game + dos->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != 0x675841f5 ||
        nt->OptionalHeader.SizeOfImage < 0x13e9000) return;

    // ZoomOut loads ECX once before choosing the standing or seated counter.
    // Validate both branches, then change only the immediate in mov ecx, 10.
    BYTE *handler = game + 0x411194;
    uint32_t hash = 2166136261u;
    for (size_t i = 0; i < 0x42; ++i) hash = (hash ^ handler[i]) * 16777619u;
    if (hash != 0x13213c2d) return;

    // The camera also clamps the smoothed distance to its ten-step value.
    // Keep the lower bound and the sphere cast that prevents wall clipping.
    BYTE *distance = game + 0x3c277c;
    hash = 2166136261u;
    for (size_t i = 0; i < 0x1e; ++i) hash = (hash ^ distance[i]) * 16777619u;
    if (hash != 0xa34a79bb) return;

    BYTE *upper = distance + 16; // minss xmm8,xmm3
    BYTE *limit = handler + 10;
    const int32_t maximum = INT32_MAX - 1; // Keep the stock signed increment defined.
    DWORD old, oldDistance, ignored;
    if (!VirtualProtect(limit, sizeof maximum, PAGE_EXECUTE_READWRITE, &old)) return;
    if (VirtualProtect(upper, 5, PAGE_EXECUTE_READWRITE, &oldDistance)) {
        memcpy(limit, &maximum, sizeof maximum);
        memset(upper, 0x90, 5);
        FlushInstructionCache(GetCurrentProcess(), upper, 5);
        FlushInstructionCache(GetCurrentProcess(), limit, sizeof maximum);
        VirtualProtect(upper, 5, oldDistance, &ignored);
    }
    VirtualProtect(limit, sizeof maximum, old, &ignored);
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
