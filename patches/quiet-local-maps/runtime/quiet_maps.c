// Scrap Mechanic 0.7.3.776, new-world unpublished-content notification.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <string.h>

static void install(void)
{
    uint8_t *game = (uint8_t *)GetModuleHandleW(NULL);
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)game;
    const IMAGE_NT_HEADERS64 *pe = (const IMAGE_NT_HEADERS64 *)(game + dos->e_lfanew);
    if (pe->FileHeader.TimeDateStamp != 0x675841f5 || pe->OptionalHeader.SizeOfImage < 0x13e9000) return;

    const uint8_t dispatch[] = {
        0x8b,0x51,0x08, 0x83,0xea,0x02, 0x0f,0x84,0x6f,0x01,0,0,
        0x83,0xea,0x01, 0x0f,0x84,0xcf,0,0,0, 0x83,0xfa,0x03, 0x74,0x15
    };
    const uint8_t cleanup[] = {0x48,0x8d,0x45,0x38,0x48,0x89,0x44,0x24,0x40,0x48,0x8b,0x45,0xa0};
    if (memcmp(game + 0x2775ac, dispatch, sizeof(dispatch)) ||
        memcmp(game + 0x277a78, cleanup, sizeof(cleanup)) ||
        memcmp(game + 0xf6d5c0, " #{ERRMSG_UGC_UNPUBLISHED_LINE_1}", 33)) return;

    // EDX is type - 2, with type 2 already handled. Unsigned <= 2 selects
    // only Tile (3) and World (4). Jump to the normal stream destructor.
    // ChallengePack (6) now compares against 4 since we omit the second SUB.
    const uint8_t quiet[] = {
        0x83,0xfa,0x02, 0x0f,0x86,0xb7,0x04,0,0, 0x83,0xfa,0x04
    };
    uint8_t *site = game + 0x2775b8;
    DWORD old, unused;
    if (!VirtualProtect(site, sizeof(quiet), PAGE_EXECUTE_READWRITE, &old)) return;
    memcpy(site, quiet, sizeof(quiet));
    VirtualProtect(site, sizeof(quiet), old, &unused);
    FlushInstructionCache(GetCurrentProcess(), site, sizeof(quiet));
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        install();
    }
    return TRUE;
}
