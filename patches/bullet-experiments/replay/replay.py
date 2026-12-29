"""Compare all native rows serially and on a team of Linux worker threads."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
KERNELS = (
    ("generic", 0xCEE2A0, 0x15E, "968eafd20bb9a2f25512ba40817d85262201c96e6c3d89d3dcca4f45344f9f7f"),
    ("contact", 0xCEE880, 0x104, "c7e0f85ec12aa690c19bc3c725e7058bc3fdbc812603e39e8c77158f8b40b81c"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path, help="ScrapMechanic.exe 0.7.3.776")
    parser.add_argument("capture", type=Path, nargs="?", help="Row snapshots. Omit for synthetic tests")
    parser.add_argument("--expected", type=Path, help="Recorded final solver states in matching order")
    parser.add_argument("--passes", type=int, default=550, help="Budget including initial pass")
    parser.add_argument("--threads", nargs="+", type=int, default=[2, 4, 6, 8])
    parser.add_argument("--capacity", nargs="+", type=int, default=[0], help="Zero uses defaults")
    parser.add_argument("--repeat", type=int, default=3, help="Timed runs per configuration")
    parser.add_argument("--limit", type=int, default=0, help="Maximum records, zero for all")
    parser.add_argument("--dependencies", action="store_true", help="Wait only for dependent lanes within a pass")
    parser.add_argument("--inline-rows", action="store_true", help="Use Dynamic row math and capacity, keep all friction rows")
    parser.add_argument("--check-all", action="store_true", help="Extra untimed verification after every pass")
    parser.add_argument("--pin", action="store_true", help="Use the first available logical CPUs in order")
    parser.add_argument("--sanitize", action="store_true", help="Compile with ASan and UBSan")
    args = parser.parse_args()
    if not (2 <= args.passes <= 4096 and 1 <= args.repeat <= 101 and 0 <= args.limit <= 100000):
        parser.error("Invalid pass count, repeat count or record limit")
    if not all(2 <= n <= 8 for n in args.threads) or not all(0 <= c <= 1000000 for c in args.capacity):
        parser.error("Use 2–8 threads and capacities from 0 to 1000000")
    with tempfile.TemporaryDirectory() as directory, args.game.open("rb") as game:
        tmp = Path(directory)
        for name, rva, size, digest in KERNELS:
            game.seek(rva - 0xC00)
            data = game.read(size)
            if sha256(data).hexdigest() != digest:
                parser.error(f"Unrecognized {name} row function")
            (tmp / f"{name}.bin").write_bytes(data)
        flags = ["-fsanitize=address,undefined"] if args.sanitize else []
        compiler = ["gcc", "-std=c11", "-O3", "-ffp-contract=off", "-pthread",
                    "-Wall", "-Wextra", "-Werror", *flags, HERE / "kernels.S"]
        if args.inline_rows and args.check_all:
            subprocess.run([*compiler, HERE / "test_inline.c", "-o", "check"],
                           cwd=tmp, check=True)
            subprocess.run([tmp / "check"], cwd=tmp, check=True)
        subprocess.run([*compiler, HERE / "replay.c", "-o", "replay"], cwd=tmp, check=True)
        options = [args.passes, args.repeat, args.limit, int(args.dependencies), int(args.check_all),
                   int(args.pin), int(args.inline_rows)]
        for a in args.threads:
            for cap in args.capacity:
                options.extend([a, cap])
        if args.capture is None:
            from fixtures import write_fixture
            args.capture = tmp / "synthetic.dat"
            write_fixture(args.capture)
        expected = args.expected.resolve() if args.expected else ""
        subprocess.run([tmp / "replay", args.capture.resolve(), expected, *map(str, options)],
                       cwd=tmp, check=True)


if __name__ == "__main__":
    main()
