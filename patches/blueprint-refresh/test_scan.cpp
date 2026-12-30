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
}
