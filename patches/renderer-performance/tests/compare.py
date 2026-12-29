"""Compare the local game's visibility checks with the MinGW replacement code."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

tests = Path(__file__).resolve().parent
runtime = tests.parent / "runtime"
sys.path.insert(0, str(tests.parent))
from renderer_performance import REGIONS, supported_build, supports_avx2

if not supports_avx2():
    sys.exit("Requires AVX2")

with tempfile.TemporaryDirectory() as folder, Path(sys.argv[1]).open("rb") as game:
    tmp = Path(folder)

    def run(*args):
        subprocess.run(args, check=True, cwd=tmp)

    if not supported_build(game):
        sys.exit("Expected original Scrap Mechanic 0.7.3.776 culling routines")
    run("x86_64-w64-mingw32-gcc", "-c", runtime / "visibility.S", "-o", "visibility.o")
    run("x86_64-w64-mingw32-objcopy", "-O", "binary", "-j", ".text", "visibility.o", "code.bin")
    code = (tmp / "code.bin").read_bytes()
    listing = subprocess.check_output(["x86_64-w64-mingw32-nm", "visibility.o"], cwd=tmp, text=True)
    symbols = {s: int(n, 16) for n, s in re.findall(r"^([0-9a-f]+) T (\w+)$", listing, re.M)}
    regions = re.findall(
        r"\{(0x\w+), (0x\w+), (0x\w+), (\w+), (0x\w+), (\w+)_code, \6_end\}",
        (runtime / "renderer.c").read_text())
    assert len(regions) == len(REGIONS) == 5
    for (pos, size, _), (*fields, name) in zip(REGIONS, regions):
        rva, length, digest, offset, span = (int(v, 0) for v in fields)
        assert (pos + 0xc00, size) == (rva, length)
        game.seek(pos)
        original = game.read(size)
        h = 2166136261
        for byte in original:
            h = (h ^ byte) * 16777619 & 0xffffffff
        assert h == digest
        replacement = code[symbols[name + "_code"]:symbols[name + "_end"]]
        assert len(replacement) == span and offset + span <= size
        if name == "standalone":
            assert offset == 0x5f and span == 0xc9
            assert (runtime / "RendererPerformance.dll").read_bytes().count(replacement) == 1
            patched = original[:offset] + replacement + original[offset+span:]
            (tmp / "original_standalone.bin").write_bytes(original)
            (tmp / "patched_standalone.bin").write_bytes(patched)
            continue
        if name == "mesh":
            assert offset == 0xa6 and span == 0x52
        if name == "box":
            assert offset == 0xe6 and span == 0x173
            # Keep the original queue insertion between the two edits.
            batch = original[offset:]
            patched = replacement + batch[span:]
            assert len(batch) == 0x1b8
            continue
        if name == "tail":
            assert offset == 0 and span == 12
            assert symbols["tail_code"] - symbols["box_code"] == len(batch)
            (tmp / "original_batch.bin").write_bytes(batch + original[:span])
            (tmp / "patched_batch.bin").write_bytes(patched + replacement)
            continue
        (tmp / f"original_{name}.bin").write_bytes(original[offset:offset+span])
        (tmp / f"patched_{name}.bin").write_bytes(replacement)
    run("gcc", "-O3", "-ffp-contract=off", "-Wall", "-Wextra", "-Werror",
        tests / "standalone.c", tests / "standalone.S", "-o", "standalone")
    run("./standalone")
    if "--standalone" in sys.argv:
        sys.exit(0)
    run("gcc", "-O2", "-ffp-contract=off", "-Wall", "-Wextra", "-Werror",
        tests / "compare.c", tests / "compare.S", "-lm", "-o", "compare")
    run("./compare")
    run("gcc", "-O2", "-ffp-contract=off", "-Wall", "-Wextra", "-Werror",
        tests / "batch.c", tests / "compare.S", "-lm", "-o", "batch")
    run("./batch")
