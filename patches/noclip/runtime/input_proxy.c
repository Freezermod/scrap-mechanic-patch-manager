#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>

static volatile LONG stopping;
static HINSTANCE module;
static bool held[256];
static unsigned presses[256];
static const BYTE us_letter_scans[26] = {
    0x1e, 0x30, 0x2e, 0x20, 0x12, 0x21, 0x22, 0x23, 0x17, 0x24, 0x25, 0x26, 0x32,
    0x31, 0x18, 0x19, 0x10, 0x13, 0x1f, 0x14, 0x16, 0x2f, 0x11, 0x2d, 0x15, 0x2c
};

static bool replace_json(const wchar_t *path, const wchar_t *temporary, const char *buffer, size_t used)
{
    HANDLE stream = CreateFileW(temporary, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS,
                                FILE_ATTRIBUTE_NORMAL, NULL);
    if (stream == INVALID_HANDLE_VALUE) return false;
    DWORD written;
    bool ok = WriteFile(stream, buffer, (DWORD)used, &written, NULL) && written == used;
    CloseHandle(stream);
    return ok && MoveFileExW(temporary, path, MOVEFILE_REPLACE_EXISTING);
}

// Keep the destination fixed. Lua only supplies validated settings, never a path.
bool write_noclip_settings(int speed, int sprint, int key, bool azerty)
{
    wchar_t path[MAX_PATH], temporary[MAX_PATH];
    DWORD length = GetModuleFileNameW(module, path, MAX_PATH);
    if (!length || length >= MAX_PATH) return false;
    wchar_t *separator = wcsrchr(path, L'\\');
    if (!separator || (separator - path) + 57 >= MAX_PATH) return false;
    *separator = L'\0';
    swprintf(temporary, MAX_PATH, L"%ls\\..\\Data\\ScrapNoclip\\settings-%lu.tmp", path, GetCurrentProcessId());
    wcscat(path, L"\\..\\Data\\ScrapNoclip\\binding.json");

    char name[4], buffer[160];
    if (key >= VK_F1 && key <= VK_F12) snprintf(name, sizeof name, "F%d", key - VK_F1 + 1);
    else snprintf(name, sizeof name, "%c", key);
    int used = snprintf(buffer, sizeof buffer,
        "{\"key\":\"%s\",\"virtual_key\":%d,\"speed\":%d,\"sprintSpeed\":%d,\"azerty\":%s}\n",
        name, key, speed, sprint, azerty ? "true" : "false");
    bool ok = used > 0 && (size_t)used < sizeof buffer && replace_json(path, temporary, buffer, used);
    if (!ok) DeleteFileW(temporary);
    return ok;
}

static bool write_input(const wchar_t *path, const wchar_t *temporary, ULONGLONG generation,
                        bool focused, bool cursor_visible, HKL keyboard_layout)
{
    char buffer[8192];
    size_t used = (size_t)snprintf(buffer, sizeof buffer,
        "{\"generation\":%llu,\"focused\":%s,\"cursor_visible\":%s,\"keys\":{",
        (unsigned long long)generation, focused ? "true" : "false", cursor_visible ? "true" : "false");
    const char *separator = "";
    for (int key = 8; key < 255; ++key) {
        if (presses[key] || held[key]) {
            used += (size_t)snprintf(buffer + used, sizeof buffer - used,
                "%s\"%d\":[%u,%s]", separator, key, presses[key], held[key] ? "true" : "false");
            separator = ",";
        }
    }
    used += (size_t)snprintf(buffer + used, sizeof buffer - used, "},\"physical_letters\":{");
    separator = "";
    for (int i = 0; i < 26 && keyboard_layout; ++i) {
        UINT physical = MapVirtualKeyExW(us_letter_scans[i], MAPVK_VSC_TO_VK_EX, keyboard_layout);
        int binding = 'A' + i;
        if (physical >= 'A' && physical <= 'Z' && physical != (UINT)binding) {
            used += (size_t)snprintf(buffer + used, sizeof buffer - used,
                                    "%s\"%d\":%u", separator, binding, physical);
            separator = ",";
        }
    }
    used += (size_t)snprintf(buffer + used, sizeof buffer - used, "}}\n");
    return replace_json(path, temporary, buffer, used);
}

// The shared Lua runtime can also be installed for Gravity Tool or MCP alone.
// Their native callbacks do not need Noclip's keyboard polling or input file.
static bool flight_installed(const wchar_t *directory)
{
    wchar_t script[MAX_PATH];
    swprintf(script, MAX_PATH, L"%ls\\..\\Data\\Scripts\\game\\BasePlayer.lua", directory);
    FILE *source = _wfopen(script, L"rb");
    if (!source) return false;
    char line[256];
    bool found = false;
    while (fgets(line, sizeof line, source)) {
        if (strstr(line, "-- BEGIN Scrap Mechanic Patch Manager: Noclip")) {
            found = true;
            break;
        }
    }
    fclose(source);
    return found;
}

static DWORD WINAPI poll_input(LPVOID unused)
{
    (void)unused;
    wchar_t path[MAX_PATH];
    wchar_t temporary[MAX_PATH];
    DWORD length = GetModuleFileNameW(module, path, MAX_PATH);
    if (length == 0 || length >= MAX_PATH) return 0;
    wchar_t *separator = wcsrchr(path, L'\\');
    if (!separator) return 0;
    *separator = L'\0';
    if (wcslen(path) + 57 >= MAX_PATH) return 0;
    if (!flight_installed(path)) return 0;
    DWORD pid = GetCurrentProcessId();
    swprintf(temporary, MAX_PATH, L"%ls\\..\\Data\\ScrapNoclip\\input-%lu.tmp", path, pid);
    wcscat(path, L"\\..\\Data\\ScrapNoclip\\input.json");

    ULONGLONG generation = GetTickCount64();
    bool was_focused = false;
    bool was_cursor_visible = false;
    HKL previous_layout = NULL;
    bool dirty = true;
    while (!InterlockedCompareExchange(&stopping, 0, 0)) {
        DWORD foreground_pid = 0;
        DWORD foreground_thread = GetWindowThreadProcessId(GetForegroundWindow(), &foreground_pid);
        bool focused = foreground_pid == pid;
        HKL keyboard_layout = focused ? GetKeyboardLayout(foreground_thread) : previous_layout;
        CURSORINFO cursor = { .cbSize = sizeof cursor };
        /* Proton can report CURSOR_SHOWING for a null (hidden) cursor. */
        bool cursor_visible = GetCursorInfo(&cursor) && cursor.hCursor
            && (cursor.flags & CURSOR_SHOWING);
        dirty |= focused != was_focused || cursor_visible != was_cursor_visible ||
            keyboard_layout != previous_layout;
        for (int key = 8; key < 255; ++key) {
            bool down = focused && (GetAsyncKeyState(key) & 0x8000);
            if (down && !held[key] && was_focused) ++presses[key];
            dirty |= down != held[key];
            held[key] = down;
        }
        was_focused = focused;
        was_cursor_visible = cursor_visible;
        previous_layout = keyboard_layout;
        if (dirty && write_input(path, temporary, generation, focused, cursor_visible, keyboard_layout)) dirty = false;
        Sleep(12);
    }
    DeleteFileW(temporary);
    return 0;
}

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        module = instance;
        DisableThreadLibraryCalls(instance);
        HANDLE thread = CreateThread(NULL, 0, poll_input, NULL, 0, NULL);
        if (thread) CloseHandle(thread);
    } else if (reason == DLL_PROCESS_DETACH) {
        InterlockedExchange(&stopping, 1);
    }
    return TRUE;
}
