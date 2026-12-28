// Quiet Error Popups for Scrap Mechanic 0.7.3.776.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <string.h>
#include "popup.h"

typedef void (*Display)(void *, const Popup *);
static Display display;
static void (*accept)(void *);

static void filtered_display(void *manager, const Popup *popup)
{
    int dismiss = error_popup(popup);
    display(manager, popup);
    // Run on the UI thread after the game has installed the OK callback,
    // before the next frame. The handler also advances the pending queue.
    if (dismiss) accept(manager);
}

static int all_errors(void)
{
    WCHAR path[MAX_PATH];
    DWORD length = GetModuleFileNameW(NULL, path, MAX_PATH);
    if (!length || length >= MAX_PATH) return 0;
    WCHAR *leaf = wcsrchr(path, L'\\');
    const WCHAR name[] = L"QuietLocalMaps.mode";
    if (!leaf || leaf + 1 - path + sizeof(name) / sizeof(WCHAR) > MAX_PATH) return 0;
    memcpy(leaf + 1, name, sizeof(name));
    HANDLE file = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (file == INVALID_HANDLE_VALUE) return 0;
    char data[4];
    DWORD count;
    int enabled = ReadFile(file, data, sizeof(data), &count, NULL) &&
                  count == 3 && !memcmp(data, "all", 3);
    CloseHandle(file);
    return enabled;
}

// RIP-relative indirect jump with the absolute target immediately following it.
// Preserve RAX, which holds the original stack pointer in the copied prologue.
static void jump(uint8_t *code, uintptr_t address)
{
    memcpy(code, "\xff\x25\0\0\0\0", 6);
    memcpy(code + 6, &address, sizeof(address));
}

static void filter_errors(uint8_t *game)
{
    uint8_t *site = game + 0x51b2a0;
    const uint8_t prologue[] = {
        0x48,0x8b,0xc4, 0x48,0x89,0x58,0x18, 0x48,0x89,0x70,0x20, 0x55,0x57,0x41,0x56
    };
    const uint8_t ok[] = {0x48,0x8b,0x89,0x48,0x01,0,0,0x48,0x85,0xc9,0x75,0x07};
    if (memcmp(site, prologue, sizeof(prologue)) || memcmp(game + 0x51c797, ok, sizeof(ok))) return;

    const size_t size = sizeof(prologue) + 14;
    uint8_t *original = VirtualAlloc(NULL, size, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!original) return;
    memcpy(original, prologue, sizeof(prologue));
    jump(original + sizeof(prologue), (uintptr_t)(site + sizeof(prologue)));
    DWORD old, unused;
    if (!VirtualProtect(original, size, PAGE_EXECUTE_READ, &old) ||
        !VirtualProtect(site, sizeof(prologue), PAGE_EXECUTE_READWRITE, &old)) {
        VirtualFree(original, 0, MEM_RELEASE);
        return;
    }
    FlushInstructionCache(GetCurrentProcess(), original, size);
    display = (Display)original;
    accept = (void (*)(void *))(game + 0x51c770);
    jump(site, (uintptr_t)filtered_display);
    VirtualProtect(site, sizeof(prologue), old, &unused);
    FlushInstructionCache(GetCurrentProcess(), site, sizeof(prologue));
}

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
    if (all_errors()) filter_errors(game);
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
