#define SCAN_TEST
#include "runtime/refresh.cpp"
#include <cassert>

int main(int argc, char **argv) {
    assert(argc == 2);
    Scan scan;
    scan.root = argv[1];
    auto dir = scan.root / "copie été";
    assert(fs::create_directory(dir));
    auto meta = dir / "description.json";
    auto data = dir / "blueprint.json";
    Id id;
    assert(!parseId("00000000-0000-0000-0000-000000000000", id));
    assert(!parseId("01234567-89ab-cdef-0123-456789abcdeg", id));
    assert(parseId("01234567-89ab-cdef-0123-456789abcdef", id));
    assert(id[0] == 1 && id[15] == 239);
    std::ofstream(meta) << R"({"type":"Blueprint","localId":"01234567-89AB-CDEF-0123-456789abcdef"})";
    scan.run();
    assert(scan.ready.empty());
    std::ofstream(data) << "{";
    scan.run();
    assert(scan.ready.empty());
    std::ofstream(data) << R"({"bodies":[]})";
    scan.run();
    assert(scan.ready.size() == 1 && scan.ready.front().id == id);
    assert(scan.unchanged(scan.ready.front()));
    fs::remove(data);
    assert(!scan.unchanged(scan.ready.front()));
    std::ofstream(data) << "{}";
    scan.run();
    assert(scan.ready.size() == 1);
    scan.run();
    assert(scan.ready.empty());
    scan.checked.clear();
    scan.known.insert(id);
    scan.run();
    assert(scan.ready.empty());
    std::ofstream(meta) << R"({"type":"Tile","localId":"01234567-89AB-CDEF-0123-456789abcdef"})";
    scan.run();
    assert(scan.ready.empty());

    scan.mods = scan.root / "Mods";
    fs::create_directory(scan.mods);
    auto mod = scan.mods / "1234";
    fs::create_directory(mod);
    auto describe = [&](const std::string &type) {
        Json desc = {{"type", type}, {"localId", "01234567-89ab-cdef-0123-456789abcdef"}};
        std::ofstream(mod / "description.json") << desc;
        scan.checked.clear();
        scan.pending.clear();
    };
    scan.inMenu = false;
    describe("Blueprint");
    std::ofstream(mod / "blueprint.json") << R"({"bodies":[]})";
    scan.run();
    assert(scan.ready.size() == 1 && scan.ready.front().allowed(false));
    std::ofstream(mod / "blueprint.json") << "{";
    assert(!scan.unchanged(scan.ready.front()));
    scan.run();
    assert(scan.ready.empty());

    describe("Custom Game");
    std::ofstream(mod / "config.json") << "{";
    scan.run();
    scan.run();
    assert(scan.ready.empty());
    std::ofstream(mod / "config.json") << "{}";
    scan.run();
    scan.run();
    assert(scan.ready.empty());
    scan.inMenu = true;
    scan.run();
    assert(scan.ready.size() == 1 && !scan.ready.front().allowed(false));
    assert(scan.ready.front().allowed(true));
    scan.run();
    assert(scan.ready.empty());

    for (auto type : {"Tile", "World", "Unknown"}) {
        describe(type);
        scan.run();
        scan.run();
        assert(scan.ready.empty());
    }
    std::ofstream(mod / "sample.tile") << "test";
    std::ofstream(mod / "sample.world") << "test";
    for (auto type : {"Tile", "World", "Terrain Assets", "Blocks and Parts",
                      "Challenge Pack", "Challenge Level"}) {
        describe(type);
        scan.run();
        assert(scan.ready.empty());
        scan.run();
        assert(scan.ready.size() == 1 && scan.ready.front().path == mod);
        scan.run();
        assert(scan.ready.empty());
    }
}
