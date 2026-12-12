"""Run on x86-64 Linux with GCC and MinGW. No game code is distributed."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile

tests = Path(__file__).resolve().parent
runtime = tests.parent / "runtime"
game = Path(sys.argv[1])
with tempfile.TemporaryDirectory() as folder:
    tmp = Path(folder)
    with game.open("rb") as exe:
        exe.seek(0xcc8f00)
        routines = exe.read(0x1018)
        if sha256(routines).hexdigest() != "d8ab30fb9fc9a8e0c03398c22d7347553d003ca0f4715a51de01429ad20f6538":
            sys.exit("Expected original 0.7.3.776 collision routines")
    (tmp / "tree.bin").write_bytes(routines[:0x59d])
    (tmp / "bounds.bin").write_bytes(routines[0x104:0x37f])
    (tmp / "children.bin").write_bytes(routines[0x6ee:0xd2f])

    def run(*command):
        subprocess.run(command, cwd=tmp, check=True)

    run("x86_64-w64-mingw32-gcc", "-c", runtime / "collision.S", "-o", "collision.o")
    run("x86_64-w64-mingw32-objcopy", "-O", "binary", "-j", ".text", "collision.o", "packed.bin")
    run("gcc", "-O2", "-Wall", "-Wextra", "-Werror", tests / "compare.c", tests / "compare.S",
        "-o", "compare", "-lm")
    run("./compare")
