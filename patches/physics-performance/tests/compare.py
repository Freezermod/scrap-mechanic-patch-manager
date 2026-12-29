"""Run on x86-64 Linux with GCC and MinGW. No game code is distributed."""
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

tests = Path(__file__).resolve().parent
runtime = tests.parent / "runtime"
sys.path.insert(0, str(tests.parent))
from physics_performance import REGIONS, supported_build

game = Path(sys.argv[1])
with tempfile.TemporaryDirectory() as folder:
    tmp = Path(folder)

    def run(*command):
        subprocess.run(command, cwd=tmp, check=True)

    run("x86_64-w64-mingw32-gcc", "-c", runtime / "collision.S", "-o", "collision.o")
    run("x86_64-w64-mingw32-objcopy", "-O", "binary", "-j", ".text", "collision.o", "packed.bin")
    packed = (tmp / "packed.bin").read_bytes()
    names = subprocess.check_output(["x86_64-w64-mingw32-nm", "collision.o"], cwd=tmp, text=True)
    symbols = {s: int(n, 16) for n, s in re.findall(r"^([0-9a-f]+) T (\w+)$", names, re.M)}
    source = (runtime / "physics.c").read_text()
    edits = re.findall(r"EDIT\((\w+), (0x\w+), (\w+)\)", source)
    fingerprints = {int(addr, 16): (int(size, 16), int(digest, 16))
                    for addr, size, digest in re.findall(r"\{(0x\w+), (0x\w+), (0x\w+)\}", source)}
    checked = set()
    assert len(REGIONS) == len(fingerprints)
    with game.open("rb") as exe:
        if not supported_build(exe):
            sys.exit("Expected original 0.7.3.776 routines")
        # The dispatch hook swaps a vtable entry. Check the on-disk
        # target separately from the instruction edits and their hashes.
        slot = int(re.search(r"void \*\*slot = \(void \*\*\)\(game \+ (0x\w+)\)", source)[1], 16)
        target = int(re.search(r"void \*expected = game \+ (0x\w+)", source)[1], 16)
        exe.seek(slot - 0xe00)  # .rdata
        assert struct.unpack("<Q", exe.read(8))[0] == 0x140000000 + target
        assert any(base <= target < base + length for base, (length, _) in fingerprints.items())
        # Direct convex hits get the compound child index before the
        # sensor callback can reject the sensor's own shape.
        callbacks = re.findall(r"\*\(BYTE \*\*\)\(game \+ (0x\w+)\) != game \+ (0x\w+)", source)
        assert len(callbacks) == 2
        for address, target in callbacks:
            exe.seek(int(address, 16) - 0xe00)
            assert struct.unpack("<Q", exe.read(8))[0] == 0x140000000 + int(target, 16)
            assert int(target, 16) in fingerprints
        # compare.S relocates RIP-relative constants from .rdata into
        # the harness. Check the original values at each load site.
        for displacement, expected in (
            (0xca2ee0 + 0x41, 0xff7fffff),
            (0xca3273 + 0x12, 0x80000000),
            (0xcdd0ca + 0x78, 0x80000000),
            (0xcaf8e4 + 4, 0x7fffffff),
        ):
            exe.seek(displacement - 0xc00)  # .text
            target = displacement + 4 + struct.unpack("<i", exe.read(4))[0]
            exe.seek(target - 0xe00)  # .rdata
            assert struct.unpack("<I", exe.read(4))[0] == expected
        for offset, length, _ in REGIONS:
            exe.seek(offset)
            routine = exe.read(length)
            base = offset + 0xc00
            fingerprint = 2166136261
            for byte in routine:
                fingerprint = (fingerprint ^ byte) * 16777619 & 0xffffffff
            assert fingerprints[base] == (length, fingerprint)
            (tmp / "region.bin").write_bytes(routine)
            listing = subprocess.check_output(
                ["x86_64-w64-mingw32-objdump", "-D", "-b", "binary", "-m", "i386:x86-64",
                 "--no-show-raw-insn", "region.bin"], cwd=tmp, text=True)
            boundaries = {int(n, 16) for n in re.findall(r"^\s*([0-9a-f]+):", listing, re.M)}
            patched = bytearray(routine)
            for name, rva, span in edits:
                start = int(rva, 16) - base
                if not 0 <= start < length:
                    continue
                size = int(span, 0)
                assert start in boundaries and start + size in boundaries
                assert rva not in checked
                checked.add(rva)
                code = packed[symbols[name + "_code"]:symbols[name + "_end"]]
                assert len(code) == size or (rva == "0xcf2bf5" and len(code) == size - 1)
                if name == "update":
                    # Validate the game CALL and the replacement LEA passed to
                    # the helper. Both must address the same update function.
                    assert routine[start+0x2d] == 0xe8
                    original = int(rva, 16) + 0x32 + struct.unpack_from("<i", routine, start+0x2e)[0]
                    assert code[:6] == bytes.fromhex("4889d9488d15")
                    callback = int(rva, 16) + 10 + struct.unpack_from("<i", code, 6)[0]
                    assert original == callback == 0xcab9e0
                    assert symbols["update_address"] - symbols["update_code"] == 12
                    assert code[10:22] == bytes.fromhex("48b8") + bytes(8) + bytes.fromhex("ffd0")
                if name == "islands":
                    assert symbols["islands_address"] - symbols["islands_code"] == 5
                    assert code[:13] == bytes.fromhex("4889f948b8") + bytes(8)
                    assert code[13:19] == bytes.fromhex("ffd089c2eb35")
                    assert len(code) == 19 + 0x35
                if name == "scatter":
                    assert symbols["scatter_address"] - symbols["scatter_code"] == 2
                    assert code == bytes.fromhex("48b8") + bytes(8) + bytes.fromhex("ffe0")
                if name == "workers":
                    # Replace only the indirect processor count call with mov eax, 8 and a nop.
                    assert routine[start:start+2] == b"\xff\x15"
                    assert code == b"\xb8\x08\x00\x00\x00\x90"
                if name == "activation":
                    assert symbols["activation_address"] - symbols["activation_code"] == 2
                    assert code[:12] == bytes.fromhex("48b8") + bytes(8) + bytes.fromhex("ffd0")
                    assert routine[0x14:0x17] == bytes.fromhex("488bf1")  # RSI = RCX
                    for block, call in [(routine[start:start+size], 0x38), (code, 0x3b)]:
                        assert block[call] == 0xe8
                        displacement = struct.unpack_from("<i", block, call + 1)[0]
                        assert int(rva, 16) + call + 5 + displacement == 0xcea040
                patched[start:start+size] = code.ljust(size, b"\x90")
                (tmp / (name+"_code.bin")).write_bytes(code)
                (tmp / (rva+".bin")).write_bytes(routine[start:start+size])
            if base == 0xcc9b00:
                (tmp / "tree.bin").write_bytes(routine[:0x59d])
                (tmp / "bounds.bin").write_bytes(routine[0x104:0x37f])
                (tmp / "children.bin").write_bytes(routine[0x6ee:0xd2f])
            if base == 0xd4b9b0:
                (tmp / "old_scatter.bin").write_bytes(routine[:0xdd])
            if base == 0xcad1b0:
                for pos, target in ((0x74, 0xca0b70), (0xb6, 0xca0b80),
                                    (0x16a, 0xca0b70), (0x1b8, 0xca0b80)):
                    assert routine[pos] == 0xe8
                    assert base + pos + 5 + struct.unpack_from("<i", routine, pos+1)[0] == target
            if base == 0xca4e90:
                # sweep.S supplies the cookie, allocation helpers and callback.
                assert length == 0x5a2
                assert base + 0x1d + struct.unpack_from("<i", routine, 0x19)[0] == 0x11b06c0
                for pos, target in ((0x9b, 0xca0b70), (0xd3, 0xca0b80), (0x160, 0xd42814),
                                    (0x3d1, 0xca0b70), (0x411, 0xca0b80), (0x482, 0xd42814),
                                    (0x533, 0xca5be0), (0x592, 0xd3f340)):
                    assert routine[pos] == 0xe8
                    assert base + pos + 5 + struct.unpack_from("<i", routine, pos+1)[0] == target
            if base in (0xcee2a0, 0xcee880, 0xca2ee0, 0xcad1b0, 0xca4e90):
                (tmp / f"old_{base:x}.bin").write_bytes(routine)
                (tmp / f"new_{base:x}.bin").write_bytes(patched)

    assert len(checked) == len(edits)
    print(f"Checked {len(checked)} edit sites in {len(REGIONS)} original code regions.", flush=True)
    run("gcc", "-O2", "-Wall", "-Wextra", "-Werror", tests / "broadphase.c",
        tests / "broadphase.S", "-o", "broadphase")
    run("./broadphase")
    run("gcc", "-O2", "-Wall", "-Wextra", "-Werror", tests / "sweep.c",
        tests / "sweep.S", "-o", "sweep", "-lm")
    run("./sweep")
    run("gcc", "-O2", "-Wall", "-Wextra", "-Werror", tests / "point.c", tests / "point.S",
        "-o", "point")
    run("./point")
    run("gcc", "-O2", "-Wall", "-Wextra", "-Werror", tests / "compare.c", tests / "compare.S",
        "-o", "compare", "-lm", "-pthread")
    run("./compare")
    run("gcc", "-O2", "-Wall", "-Wextra", "-Werror", tests / "groups.c", "-o", "groups", "-pthread")
    run("./groups")
