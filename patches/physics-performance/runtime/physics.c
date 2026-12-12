#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <string.h>

extern const BYTE bounds_code[], bounds_end[], children_code[], children_end[];

static void install(BYTE *game)
{
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)game;
    const IMAGE_NT_HEADERS64 *nt = (const IMAGE_NT_HEADERS64 *)(game + dos->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != 0x675841f5 ||
        nt->OptionalHeader.SizeOfImage < 0x13e9000 ||
        (uintptr_t)bounds_end - (uintptr_t)bounds_code != 0x27b ||
        (uintptr_t)children_end - (uintptr_t)children_code != 0x641) return;

    // Both routines, including surrounding control flow, must still match.
    // The installer also checks the SHA-256 on disk before enabling.
    BYTE *routines = game + 0xcc9b00;
    const SIZE_T size = 0x1018;
    uint32_t fingerprint = 2166136261u;
    for (SIZE_T i = 0; i < size; i++)
        fingerprint = (fingerprint ^ routines[i]) * 16777619u;
    if (fingerprint != 0x778f4668) return;

    DWORD previous;
    if (!VirtualProtect(routines, size, PAGE_EXECUTE_READWRITE, &previous)) return;
    memcpy(routines + 0x104, bounds_code, 0x27b);
    memcpy(routines + 0x6ee, children_code, 0x641);
    FlushInstructionCache(GetCurrentProcess(), routines, size);
    VirtualProtect(routines, size, previous, &previous);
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
