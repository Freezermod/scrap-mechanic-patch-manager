"""Exercise the native and first-hit water lookups on generated trees."""
from pathlib import Path
import subprocess
import sys
import tempfile

tests = Path(__file__).resolve().parent
sys.path.insert(0, str(tests.parent))
from water_performance import REGIONS, supported_build

with tempfile.TemporaryDirectory() as folder, Path(sys.argv[1]).open("rb") as game:
    if not supported_build(game):
        sys.exit("Expected Scrap Mechanic 0.7.3.776 water and spatial query routines")
    offset, size, _ = REGIONS[1]
    game.seek(offset)
    (Path(folder) / "query.bin").write_bytes(game.read(size))
    subprocess.run(["gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                    tests / "compare.c", tests / "compare.S", "-o", "compare"],
                   cwd=folder, check=True)
    subprocess.run(["./compare"], cwd=folder, check=True)
