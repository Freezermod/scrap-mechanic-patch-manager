#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>

extern const BYTE sync_ticks[], sync_ticks_end[], sync_inputs[], sync_inputs_end[];
static volatile LONG stopping;

static bool install_timing(void)
{
    BYTE *game = (BYTE *)GetModuleHandleW(NULL);
    IMAGE_DOS_HEADER *dos = (IMAGE_DOS_HEADER *)game;
    IMAGE_NT_HEADERS64 *nt = (IMAGE_NT_HEADERS64 *)(game + dos->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != 0x675841f5 || nt->OptionalHeader.SizeOfImage < 0x1267640 ||
        (uintptr_t)sync_ticks_end - (uintptr_t)sync_ticks != 65 ||
        (uintptr_t)sync_inputs_end - (uintptr_t)sync_inputs != 27) return false;

    // Check the entire frame routine, including the host branch and both call sites.
    BYTE *frame = game + 0x42e300;
    uint32_t signature = 2166136261u;
    for (size_t i = 0; i < 0x2cf; ++i) signature = (signature ^ frame[i]) * 16777619u;
    if (signature != 0x7dfba00f) return false;
    DWORD protection;
    if (!VirtualProtect(frame, 0x2cf, PAGE_EXECUTE_READWRITE, &protection)) return false;
    memcpy(game + 0x42e573, sync_inputs, 27);
    memcpy(game + 0x42e3be, sync_ticks, 65);
    FlushInstructionCache(GetCurrentProcess(), frame, 0x2cf);
    VirtualProtect(frame, 0x2cf, protection, &protection);
    return true;
}

// Flat SteamNetworkingSockets012 API. Only the documented leading status fields
// are consumed. Leave room for reserved fields across versions of Steamworks.
typedef struct {
    int32_t state, ping;
    float local_quality, remote_quality;
    float outgoing_packets, outgoing_bytes, incoming_packets, incoming_bytes;
    int32_t rate, pending_unreliable, pending_reliable, unacknowledged;
    int64_t queue_us;
    uint32_t reserved[32];
} ConnectionStatus;
_Static_assert(offsetof(ConnectionStatus, queue_us) == 48, "Unexpected Steamworks status layout");
typedef void *(*GetSockets)(void);
typedef int (*GetStatus)(void *, uint32_t, ConnectionStatus *, int, void *);
typedef void (*ReleaseMemory)(void);

static bool read_status(uint32_t connection, ConnectionStatus *stats)
{
    if (!connection) return false;
    HMODULE steam = GetModuleHandleW(L"steam_api64.dll");
    if (!steam) return false;
    GetSockets sockets = (GetSockets)(void *)GetProcAddress(steam, "SteamAPI_SteamNetworkingSockets_SteamAPI_v012");
    GetStatus status = (GetStatus)(void *)GetProcAddress(steam, "SteamAPI_ISteamNetworkingSockets_GetConnectionRealTimeStatus");
    ReleaseMemory release = (ReleaseMemory)(void *)GetProcAddress(steam, "SteamAPI_ReleaseCurrentThreadMemory");
    if (!sockets || !status) return false;
    void *api = sockets();
    bool ok = api && status(api, connection, stats, 0, NULL) == 1 && stats->state == 3;
    if (release) release();
    return ok;
}

typedef struct {
    uint32_t pending, active;
    bool connected;
    char line[256];
    size_t used;
} LogReader;

// Use the game's own client connection notification. Never retain player IDs,
// join addresses or chat. A connection must also be live in Steamworks.
static void parse_event(LogReader *reader)
{
    const char *event = strstr(reader->line, "[Network] \t");
    if (!event) return;
    event += strlen("[Network] \t");
    unsigned int handle;
    if (sscanf(event, "Connection handle: %u", &handle) == 1) {
        reader->pending = handle;
        reader->connected = false;
    } else if (strncmp(event, "State: ", 7) == 0) {
        reader->connected = strstr(event, " -> Connected") != NULL;
    } else if (strncmp(event, "Handled by CLIENT", 17) == 0) {
        if (reader->connected) reader->active = reader->pending;
        else if (reader->active == reader->pending) reader->active = 0;
        reader->pending = 0;
    }
}

static void poll_log(HANDLE log, LogReader *reader)
{
    char chunk[8192];
    DWORD size;
    for (int block = 0; block < 32; ++block) {
        if (!ReadFile(log, chunk, sizeof chunk, &size, NULL) || !size) break;
        for (DWORD i = 0; i < size; ++i) {
            if (chunk[i] == '\n') {
                reader->line[reader->used] = 0;
                parse_event(reader);
                reader->used = 0;
            } else if (reader->used < sizeof reader->line - 1) {
                reader->line[reader->used++] = chunk[i];
            }
        }
        if (size < sizeof chunk) break;
    }
}

static HANDLE open_log(const wchar_t *root)
{
    FILETIME created, exit_time, kernel, user;
    if (!GetProcessTimes(GetCurrentProcess(), &created, &exit_time, &kernel, &user))
        return INVALID_HANDLE_VALUE;
    wchar_t path[MAX_PATH];
    swprintf(path, MAX_PATH, L"%ls\\Logs\\game-*.log", root);
    WIN32_FIND_DATAW file;
    HANDLE search = FindFirstFileW(path, &file);
    if (search == INVALID_HANDLE_VALUE) return INVALID_HANDLE_VALUE;
    HANDLE log = INVALID_HANDLE_VALUE;
    do {
        if (CompareFileTime(&file.ftLastWriteTime, &created) < 0) continue;
        if (swprintf(path, MAX_PATH, L"%ls\\Logs\\%ls", root, file.cFileName) < 0) continue;
        log = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                          NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
        if (log != INVALID_HANDLE_VALUE) break;
    } while (FindNextFileW(search, &file));
    FindClose(search);
    return log;
}

static DWORD WINAPI monitor(LPVOID unused)
{
    (void)unused;
    wchar_t root[MAX_PATH], path[MAX_PATH], temporary[MAX_PATH];
    DWORD length = GetModuleFileNameW(NULL, root, MAX_PATH);
    if (!length || length + 48 >= MAX_PATH) return 0;
    for (int i = 0; i < 2; ++i) {
        wchar_t *slash = wcsrchr(root, L'\\');
        if (!slash) return 0;
        *slash = 0;
    }
    swprintf(path, MAX_PATH, L"%ls\\Data\\MultiplayerSync\\status.json", root);
    swprintf(temporary, MAX_PATH, L"%ls\\Data\\MultiplayerSync\\status.tmp", root);
    HANDLE log = INVALID_HANDLE_VALUE;
    LogReader reader = {0};
    const volatile DWORD *game_tick = (const volatile DWORD *)((const BYTE *)GetModuleHandleW(NULL) + 0x126763c);
    bool visible = true, held = false;
    ULONGLONG next_sample = 0, next_search = 0;
    while (!InterlockedCompareExchange(&stopping, 0, 0)) {
        ULONGLONG now = GetTickCount64();
        DWORD foreground = 0;
        GetWindowThreadProcessId(GetForegroundWindow(), &foreground);
        bool down = foreground == GetCurrentProcessId() && (GetAsyncKeyState(VK_F6) & 0x8000);
        if (down && !held) {
            visible = !visible;
            next_sample = 0;
        }
        held = down;
        if (now >= next_sample) {
            next_sample = now + 1000;
            if (log == INVALID_HANDLE_VALUE && now >= next_search) {
                log = open_log(root);
                next_search = now + 5000;
            }
            if (log != INVALID_HANDLE_VALUE) poll_log(log, &reader);
            ConnectionStatus status = {0};
            bool valid = visible && read_status(reader.active, &status);
            int ping = valid ? status.ping : -1;
            int queue = valid && status.queue_us >= 0 ? (int)(status.queue_us / 1000) : -1;
            int quality = valid && status.local_quality >= 0 && status.local_quality <= 1
                ? (int)(status.local_quality * 1000 + 0.5f) : -1;
            char json[256];
            int size = snprintf(json, sizeof json,
                "{\"visible\":%s,\"sample\":%llu,\"tick\":%lu,\"ping\":%d,\"queue\":%d,\"quality\":%d}\n",
                visible ? "true" : "false", (unsigned long long)now, *game_tick, ping, queue, quality);
            HANDLE output = CreateFileW(temporary, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS,
                                        FILE_ATTRIBUTE_NORMAL, NULL);
            if (output != INVALID_HANDLE_VALUE) {
                DWORD written;
                bool ok = WriteFile(output, json, size, &written, NULL) && written == (DWORD)size;
                CloseHandle(output);
                if (ok) MoveFileExW(temporary, path, MOVEFILE_REPLACE_EXISTING);
            }
        }
        Sleep(40);
    }
    if (log != INVALID_HANDLE_VALUE) CloseHandle(log);
    return 0;
}

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(instance);
        if (install_timing()) {
            HANDLE thread = CreateThread(NULL, 0, monitor, NULL, 0, NULL);
            if (thread) CloseHandle(thread);
        }
    } else if (reason == DLL_PROCESS_DETACH) {
        InterlockedExchange(&stopping, 1);
    }
    return TRUE;
}
