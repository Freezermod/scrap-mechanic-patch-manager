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
struct Candidate {
    fs::path path;
    Id id;
    fs::path payload;
    bool blueprint;
    bool allowed(bool inMenu) const { return blueprint || inMenu; }
};

struct Stamp {
    fs::file_time_type directory, description;
    uintmax_t size;
    fs::file_time_type modified{};
    uintmax_t bytes{};
    bool operator==(const Stamp &other) const {
        return directory == other.directory && description == other.description && size == other.size &&
               modified == other.modified && bytes == other.bytes;
    }
};

static Stamp stamp(const fs::path &dir, const fs::path &payload = {}) {
    Stamp result{fs::last_write_time(dir), fs::last_write_time(dir / "description.json"),
            fs::file_size(dir / "description.json")};
    if (!payload.empty()) {
        result.modified = fs::last_write_time(payload);
        result.bytes = fs::file_size(payload);
    }
    return result;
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

static bool validJson(const fs::path &path) {
    std::ifstream file(path);
    return file && Json::accept(file);
}

// Match the type names accepted by UgcManager's folder importer.
static bool complete(const fs::path &dir, const std::string &type) {
    if (type == "Blueprint") return validJson(dir / "blueprint.json");
    if (type == "Custom Game") return validJson(dir / "config.json");
    if (type == "World" || type == "Tile") {
        for (auto &entry : fs::directory_iterator(dir)) {
            if (entry.path().extension() == (type == "World" ? ".world" : ".tile") &&
                entry.is_regular_file() && entry.file_size()) return true;
        }
        return false;
    }
    return type == "Blocks and Parts" || type == "Terrain Assets" ||
           type == "Challenge Pack" || type == "Challenge Level";
}

struct Scan {
    fs::path root, mods;
    bool inMenu = true;
    std::set<Id> known;
    std::map<fs::path, Stamp> checked, pending;
    std::vector<Candidate> ready;

    void run() {
        ready.clear();
        std::map<fs::path, Stamp> next, waiting;
        for (const auto *base : {&root, &mods}) {
            std::error_code ec;
            if (base->empty()) continue;
            fs::directory_iterator it(*base, ec);
            for (; !ec && it != fs::directory_iterator(); it.increment(ec)) {
                const auto &dir = it->path();
                try {
                    if (!it->is_directory() || it->is_symlink()) continue;
                    auto old = checked.find(dir);
                    // A known folder needs no file reads while its directory is unchanged.
                    if (old != checked.end() && old->second.directory == fs::last_write_time(dir)) {
                        next.emplace(*old);
                        continue;
                    }
                    auto state = stamp(dir);
                    std::ifstream meta(dir / "description.json");
                    auto desc = Json::parse(meta, nullptr, false);
                    Id id;
                    if (!desc.is_object() || !parseId(desc.value("localId", ""), id)) continue;
                    auto type = desc.value("type", "");
                    bool blueprint = type == "Blueprint";
                    if (!blueprint && base != &mods) continue;
                    if (!known.count(id)) {
                        fs::path payload;
                        if (blueprint) payload = dir / "blueprint.json";
                        if (type == "Custom Game") payload = dir / "config.json";
                        if (!payload.empty()) state = stamp(dir, payload);
                        // Wait for a quiet interval before registering multi-file mods.
                        auto previous = pending.find(dir);
                        if (!blueprint && (!inMenu || previous == pending.end() || !(previous->second == state))) {
                            waiting.emplace(dir, state);
                            continue;
                        }
                        if (!complete(dir, type) || !(state == stamp(dir, payload))) continue;
                        ready.push_back({dir, id, payload, blueprint});
                    }
                    next.emplace(dir, state);
                } catch (const fs::filesystem_error &) {
                    // Incomplete copies are retried.
                } catch (const Json::exception &) {}
            }
        }
        checked.swap(next);
        pending.swap(waiting);
        known.clear();
    }

    bool unchanged(const Candidate &item) {
        try {
            if (checked.at(item.path) == stamp(item.path, item.payload)) return true;
        } catch (const fs::filesystem_error &) {}
        checked.erase(item.path);
        return false;
    }
};

#ifndef SCAN_TEST
static BYTE *game;
template<typename T> static T at(size_t rva) { return reinterpret_cast<T>(game + rva); }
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

static fs::path resolve(size_t rva) {
    String path{};
    at<String *(*)(void *, String *, String *)>(0x5407d0)(
        *at<void **>(0x1267810), &path, at<String *>(rva));
    fs::path result;
    if (path.capacity > 7) result = static_cast<wchar_t *>(path.ptr);
    at<void (*)(String *)>(0x26cb70)(&path);
    return result;
}

static void poll(bool inMenu) {
    static ULONGLONG next;
    auto manager = *at<Manager **>(0x12677a0);
    if (!manager || state == Running) return;
    if (state == Done) {
        state = Idle;
        if (!scan.ready.empty()) {
            auto ids = registered(manager);
            // SteamWorkshopManager also calls 0x614dd0. Registration queues
            // native per-type callbacks dispatched by 0x619cb0 each frame.
            for (auto &item : scan.ready) {
                if (!item.allowed(inMenu)) {
                    scan.checked.erase(item.path);
                    continue;
                }
                if (!scan.unchanged(item) || !ids.insert(item.id).second) continue;
                auto path = item.path.u8string();
                std::replace(path.begin(), path.end(), '\\', '/');
                String folder{path.data(), 0, path.size(), path.size()};
                Shared result{};
                at<Shared *(*)(Manager *, Shared *, String *)>(0x614dd0)(manager, &result, &folder);
                if (!result.object) {
                    scan.checked.erase(item.path);
                    ids.erase(item.id);
                }
                at<void (*)(Shared *)>(0x28bf80)(&result);
            }
        }
    }
    if (GetTickCount64() < next) return;
    next = GetTickCount64() + 900;
    if (scan.root.empty()) {
        scan.mods = resolve(0x11cb7f0);
        if (scan.mods.empty()) return;
        scan.root = resolve(0x11cba70);
        if (scan.root.empty()) return;
        scan.known = registered(manager);
    }
    scan.inMenu = inMenu;
    state = Running;
    if (!QueueUserWorkItem(worker, nullptr, WT_EXECUTEDEFAULT)) state = Idle;
}

using Update = void (*)(void *, float);
static void menuUpdate(void *menu, float dt) {
    at<Update>(0x3f8990)(menu, dt);
    try { poll(true); } catch (...) {}
}

static void playUpdate(void *play, float dt) {
    at<Update>(0x42e300)(play, dt);
    try { poll(false); } catch (...) {}
}

static void install(HMODULE module) {
    game = reinterpret_cast<BYTE *>(GetModuleHandleW(nullptr));
    auto nt = at<IMAGE_NT_HEADERS64 *>(at<IMAGE_DOS_HEADER *>(0)->e_lfanew);
    if (nt->FileHeader.TimeDateStamp != 0x675841f5 || nt->OptionalHeader.SizeOfImage < 0x13e9000) return;
    struct Region { unsigned rva, size, hash; };
    static constexpr Region regions[] = {
        {0x3f8990, 0x3c, 0x1380491a},
        {0x42e300, 0x300, 0x8490927b},
        {0x619cb0, 0x4a0, 0x12f843d5},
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
    auto menu = at<Update *>(0xf85540);
    auto play = at<Update *>(0xf88ab8);
    if (*menu != at<Update>(0x3f8990) || *play != at<Update>(0x42e300)) return;
    HMODULE pinned;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                            reinterpret_cast<LPCWSTR>(module), &pinned)) return;
    DWORD oldMenu, oldPlay, ignored;
    if (!VirtualProtect(menu, sizeof *menu, PAGE_READWRITE, &oldMenu)) return;
    if (VirtualProtect(play, sizeof *play, PAGE_READWRITE, &oldPlay)) {
        *menu = menuUpdate;
        *play = playUpdate;
        VirtualProtect(play, sizeof *play, oldPlay, &ignored);
    }
    VirtualProtect(menu, sizeof *menu, oldMenu, &ignored);
}

BOOL WINAPI DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) install(module);
    return TRUE;
}
#endif
