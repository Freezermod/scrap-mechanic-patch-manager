
#include <windows.h>
#include <stdint.h>
#include <string.h>
#include <xmmintrin.h>

enum { QUERY_RVA = 0x5f2630, CALL_RVA = 0x6bcd69 };

typedef struct Node {
    float min[4];
    float max[4];
    uint64_t reserved;
    union {
        const struct Node *left;
        int index;
    };
    const struct Node *right;
} Node;

typedef struct {
    const int *first;
    const int *end;
    const int *capacity;
} IntVector;

typedef void (*Query)(void *, const Node *, const float *, IntVector *);

typedef struct {
    volatile LONG64 total, checked, mismatches, depth_fallbacks, extra_indices;
} Validation;

static Query original;
static Validation *validation;
static volatile LONG64 sequence;

static int find_first(const Node *node, const float *bounds, BOOL *overflow)
{
    if (!node) return -1;
    const __m128 query_min = _mm_loadu_ps(bounds);
    const __m128 query_max = _mm_loadu_ps(bounds + 4);
    const Node *pending[256];
    unsigned depth = 0;
    for (;;) {
        const __m128 before = _mm_cmplt_ps(_mm_loadu_ps(node->max), query_min);
        const __m128 after = _mm_cmplt_ps(query_max, _mm_loadu_ps(node->min));
        // The fourth lane is padding in the native bounding box.
        if ((_mm_movemask_ps(_mm_or_ps(before, after)) & 7) == 0) {
            if (!node->right) return node->index;
            if (depth == ARRAYSIZE(pending)) {
                *overflow = TRUE;
                return -1;
            }
            pending[depth++] = node->left;
            node = node->right;
        } else {
            if (!depth) return -1;
            node = pending[--depth];
        }
    }
}

static int first_query(void *context, const Node *node, const float *bounds, IntVector *out)
{
    BOOL overflow = FALSE;
    const int first = find_first(node, bounds, &overflow);
    if (validation) {
        const LONG64 n = InterlockedIncrement64(&sequence);
        if (overflow) InterlockedIncrement64(&validation->depth_fallbacks);
        if ((n & 63) == 0 || overflow) {
            InterlockedExchange64(&validation->total, n);
            original(context, node, bounds, out);
            const int expected = out->first != out->end ? *out->first : -1;
            if (first != expected && !overflow) InterlockedIncrement64(&validation->mismatches);
            InterlockedIncrement64(&validation->checked);
            if (out->first != out->end) {
                InterlockedAdd64(&validation->extra_indices, out->end - out->first - 1);
            }
            return expected;
        }
    }
    if (overflow) {
        original(context, node, bounds, out);
        return out->first != out->end ? *out->first : -1;
    }
    return first;
}
static uint8_t *relay_near(uint8_t *game)
{
    SYSTEM_INFO info;
    GetSystemInfo(&info);
    const uintptr_t alignment = info.dwAllocationGranularity;
    const uintptr_t start = ((uintptr_t)game + 0x1400000 + alignment - 1) & ~(alignment - 1);
    for (uintptr_t address = start; address - (uintptr_t)game < 0x70000000; address += alignment) {
        uint8_t *relay = VirtualAlloc((void *)address, 16, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
        if (!relay) continue;
        const uintptr_t destination = (uintptr_t)first_query;
        uint8_t code[] = {0x48, 0xb8, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xe0};
        memcpy(code + 2, &destination, sizeof(destination));
        memcpy(relay, code, sizeof(code));
        DWORD old;
        if (!VirtualProtect(relay, sizeof(code), PAGE_EXECUTE_READ, &old)) {
            VirtualFree(relay, 0, MEM_RELEASE);
            return NULL;
        }
        FlushInstructionCache(GetCurrentProcess(), relay, sizeof(code));
        return relay;
    }
    return NULL;
}


static Validation *open_validation(void)
{
    HANDLE file = CreateFileW(L"water-first.bin", GENERIC_READ | GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return NULL;
    HANDLE map = CreateFileMappingW(file, NULL, PAGE_READWRITE, 0, sizeof(Validation), NULL);
    CloseHandle(file);
    if (!map) return NULL;
    Validation *result = MapViewOfFile(map, FILE_MAP_WRITE, 0, 0, sizeof(Validation));
    CloseHandle(map);
    return result;
}

static void install(HINSTANCE module)
{
    uint8_t *game = (uint8_t *)GetModuleHandleW(NULL);
    const IMAGE_DOS_HEADER *dos = (const IMAGE_DOS_HEADER *)game;
    const IMAGE_NT_HEADERS64 *pe = (const IMAGE_NT_HEADERS64 *)(game + dos->e_lfanew);
    if (pe->FileHeader.TimeDateStamp != 0x675841f5 || pe->OptionalHeader.SizeOfImage < 0x13e9000) return;
    uint8_t *call = game + CALL_RVA;
    const uint8_t stock[] = {
        0xe8, 0xc2, 0x58, 0xf3, 0xff, 0x48, 0x8b, 0x5c, 0x24, 0x30,
        0x48, 0x3b, 0x5c, 0x24, 0x38, 0x74, 0x3a, 0x8b, 0x2b
    };
    const uint8_t tested_query[] = {0x66, 0x0f, 0x73, 0xd9, 0x08, 0x66, 0x0f, 0x7e, 0xc8, 0x0b, 0xc8};
    if (memcmp(call, stock, sizeof(stock)) ||
        memcmp(game + 0x5f271b, tested_query, sizeof(tested_query))) return;

    // Keep the vector pointer so the original cleanup handles depth fallback.
    // Use the returned index directly, including the native -1 miss value.
    uint8_t replacement[] = {
        0xe8, 0, 0, 0, 0, 0x48, 0x8b, 0x5c, 0x24, 0x30,
        0x89, 0xc5, 0x83, 0xf8, 0xff, 0x74, 0x3a, 0x66, 0x90
    };
    uint8_t *relay = relay_near(game);
    if (!relay) return;
    const int32_t displacement = (int32_t)((intptr_t)relay - (intptr_t)(call + 5));
    memcpy(replacement + 1, &displacement, sizeof(displacement));
    original = (Query)(game + QUERY_RVA);
    wchar_t verify[4];
    if (GetEnvironmentVariableW(L"SM_WATER_FIRST_VERIFY", verify, ARRAYSIZE(verify)) == 1 &&
        verify[0] == L'1') {
        validation = open_validation();
        if (!validation) return;
    }
    HMODULE pinned;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                           (LPCWSTR)module, &pinned)) return;
    DWORD old, unused;
    if (!VirtualProtect(call, sizeof(replacement), PAGE_EXECUTE_READWRITE, &old)) return;
    memcpy(call, replacement, sizeof(replacement));
    VirtualProtect(call, sizeof(replacement), old, &unused);
    FlushInstructionCache(GetCurrentProcess(), call, sizeof(replacement));
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        install(module);
    }
    return TRUE;
}
