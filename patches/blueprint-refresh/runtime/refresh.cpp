#define NOMINMAX
#ifndef SCAN_TEST
#include <windows.h>
#endif
#include <algorithm>
#include <cctype>
#include <vector>
#include <nlohmann/json.hpp>
#include <array>
#include <atomic>
#include <filesystem>
#include <fstream>
#include <map>
#include <set>

namespace fs = std::filesystem;
using Json = nlohmann::json;
using Id = std::array<unsigned char, 16>;
struct Candidate { fs::path path; Id id; };
struct Stamp {
    fs::file_time_type description, blueprint;
    uintmax_t size, metadataSize;
    bool operator==(const Stamp &other) const {
        return description == other.description && blueprint == other.blueprint
               && size == other.size && metadataSize == other.metadataSize;
    }
};

static Stamp stamp(const fs::path &dir) {
    return {fs::last_write_time(dir / "description.json"), fs::last_write_time(dir / "blueprint.json"),
            fs::file_size(dir / "blueprint.json"), fs::file_size(dir / "description.json")};
}

static bool parseId(const std::string &s, Id &id) {
    if (s.size() != 36) return false;
    size_t i = 0;
    for (auto &byte : id) {
        if (i == 8 || i == 13 || i == 18 || i == 23)
            if (s[i++] != '-') return false;
        byte = 0;
        for (int j = 0; j < 2; j++) {
            int c = std::tolower(static_cast<unsigned char>(s[i++]));
            if (!std::isxdigit(c)) return false;
            byte = byte * 16 + (c <= '9' ? c - '0' : c - 'a' + 10);
        }
    }
    return id != Id{};
}

// Validate new files on a worker. Cache successful checks until either file changes.
struct Scan {
    fs::path root;
    std::set<Id> known;
    std::map<fs::path, Stamp> checked;
    std::vector<Candidate> ready;

    void run() {
        ready.clear();
        std::map<fs::path, Stamp> next;
        for (auto &entry : fs::directory_iterator(root)) {
            const auto &dir = entry.path();
            try {
                if (!entry.is_directory() || entry.is_symlink()) continue;
                auto state = stamp(dir);
                auto old = checked.find(dir);
                if (old != checked.end() && old->second == state) {
                    next.emplace(dir, state);
                    continue;
                }
                std::ifstream meta(dir / "description.json");
                auto desc = Json::parse(meta, nullptr, false);
                Id id;
                if (!desc.is_object() || desc.value("type", "") != "Blueprint" ||
                    !parseId(desc.value("localId", ""), id)) continue;
                if (!known.count(id)) {
                    std::ifstream data(dir / "blueprint.json");
                    if (!Json::accept(data) || !(state == stamp(dir))) continue;
                    ready.push_back({dir, id});
                }
                next.emplace(dir, state);
            } catch (const fs::filesystem_error &) {
                // Files may still be arriving.
            } catch (const Json::exception &) {}
        }
        checked.swap(next);
        known.clear(); // Only skip parsing existing creations on the initial scan.
    }

    // The lift may have closed while the worker finished. Check again before loading.
    bool unchanged(const Candidate &item) {
        try {
            if (checked.at(item.path) == stamp(item.path)) return true;
        } catch (const fs::filesystem_error &) {}
        checked.erase(item.path);
        return false;
    }
};

#ifndef SCAN_TEST
static BYTE *game;
template<typename T> static T at(size_t rva) { return reinterpret_cast<T>(game + rva); }
static void *field(void *object, size_t offset) {
    return *reinterpret_cast<void **>(static_cast<BYTE *>(object) + offset);
}

// MSVC x64 layouts, borrowed strings and shared_ptrs. The game frees its own values.
struct String { void *ptr; size_t padding, length, capacity; };
struct Shared { void *object, *control; };
struct Manager { SRWLOCK lock; Shared *first, *last; };
static std::set<Id> registered(Manager *manager) {
    std::set<Id> ids;
    struct Guard {
        SRWLOCK *lock;
        ~Guard() { ReleaseSRWLockShared(lock); }
    };
    AcquireSRWLockShared(&manager->lock);
    Guard guard{&manager->lock};
    for (auto p = manager->first; p != manager->last; ++p) {
        Id id;
        at<Id *(*)(void *, Id *)>(0x61ef90)(p->object, &id);
        ids.insert(id);
    }
    return ids;
}

// State publishes ownership of scan between the game thread and one pool worker.
static Scan scan;
enum State { Idle, Running, Done };
static std::atomic<State> state{Idle};
static DWORD WINAPI worker(void *) {
    try { scan.run(); } catch (...) { scan.ready.clear(); }
    state = Done;
    return 0;
}

static void poll(void *gui) {
    static ULONGLONG next;
    auto manager = *at<Manager **>(0x12677a0);
    if (!manager || state == Running) return;
    if (state == Done) {
        state = Idle;
        if (!scan.ready.empty()) {
            auto ids = registered(manager);
            bool changed = false;
            for (auto &item : scan.ready) {
                if (!scan.unchanged(item) || !ids.insert(item.id).second) continue;
                auto path = item.path.u8string();
                std::replace(path.begin(), path.end(), '\\', '/');
                String folder{path.data(), 0, path.size(), path.size()};
                Shared result{};
                at<Shared *(*)(Manager *, Shared *, String *)>(0x614dd0)(manager, &result, &folder);
                if (result.object) {
                    changed = true;
                } else {
                    scan.checked.erase(item.path);
                    ids.erase(item.id);
                }
                at<void (*)(Shared *)>(0x28bf80)(&result);
            }
            if (changed) at<void (*)(void *)>(0x31e560)(gui);
        }
    }
    if (GetTickCount64() < next) return;
    next = GetTickCount64() + 900;
    if (scan.root.empty()) {
        String root{};
        at<String *(*)(void *, String *, String *)>(0x5407d0)(
            *at<void **>(0x1267810), &root, at<String *>(0x11cba70));
        if (root.capacity > 7) scan.root = static_cast<wchar_t *>(root.ptr);
        at<void (*)(String *)>(0x26cb70)(&root);
        if (scan.root.empty()) return;
        scan.known = registered(manager);
    }
    state = Running;
    if (!QueueUserWorkItem(worker, nullptr, WT_EXECUTEDEFAULT)) state = Idle;
}

using Update = void (*)(void *, float);
// Lift GUI vtable, with the same float delta as the original update.
// Only the import panel should poll, never the save dialog.
static void update(void *lift, float dt) {
    at<Update>(0x395010)(lift, dt);
    auto gui = field(lift, 0x30);
    if (gui && field(gui, 8) && (*at<bool (**)(void *)>(0xeda9f0))(field(gui, 8))) {
        try { poll(gui); } catch (...) {}
    }
}

static void install(HMODULE module) {
    game = reinterpret_cast<BYTE *>(GetModuleHandleW(nullptr));
    auto nt = at<IMAGE_NT_HEADERS64 *>(at<IMAGE_DOS_HEADER *>(0)->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != 0x675841f5 || nt->OptionalHeader.SizeOfImage < 0x13e9000) return;
    struct Region { unsigned rva, size, hash; };
    static constexpr Region regions[] = {
        {0x395010, 0x15e, 0xaf23591f},
        {0x31e560, 0x74, 0x1e0f0937},
        {0x614dd0, 0xb30, 0x3da446e1},
        {0x5407d0, 0x50, 0x2b18caf},
        {0x26cb70, 0x40, 0x79ef1207},
        {0x61ef90, 0x70, 0x374199de},
        {0x28bf80, 0x50, 0x285d3852},
    };
    for (auto r : regions) {
        unsigned hash = 2166136261u;
        for (unsigned i = 0; i < r.size; ++i) hash = (hash ^ game[r.rva+i]) * 16777619u;
        if (hash != r.hash) return;
    }
    auto slot = at<Update *>(0xf7fb38);
    if (*slot != at<Update>(0x395010)) return;
    HMODULE pinned;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                            reinterpret_cast<LPCWSTR>(module), &pinned)) return;
    DWORD old, ignored;
    if (!VirtualProtect(slot, sizeof *slot, PAGE_READWRITE, &old)) return;
    *slot = update;
    VirtualProtect(slot, sizeof *slot, old, &ignored);
}

BOOL WINAPI DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) install(module);
    return TRUE;
}
#endif
