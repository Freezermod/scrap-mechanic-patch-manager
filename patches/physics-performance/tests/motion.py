"""Compare motion traces from two runs of the same copied world."""
import argparse
import math
from pathlib import Path
import statistics


def read(path):
    frames = {}
    totals = {}
    for line in path.read_text(errors="replace").splitlines():
        if "PTERROR " in line:
            raise ValueError(line)
        if "PTTOTAL " in line:
            tick, count = map(int, line.split("PTTOTAL ", 1)[1].split())
            if tick in totals:
                raise ValueError(f"Multiple worlds or sessions at tick {tick}")
            totals[tick] = count
            frames.setdefault(tick, {})
        if "PTDATA " not in line:
            continue
        tick, data = line.split("PTDATA ", 1)[1].split(" ", 1)
        bodies = frames.setdefault(int(tick), {})
        for sample in data.split("|"):
            key, *fields = sample.split()
            values = tuple(map(float, fields))
            if len(values) != 13 or not all(map(math.isfinite, values)) or int(key) in bodies:
                raise ValueError(f"Invalid or duplicate body {key} at tick {tick}")
            bodies[int(key)] = values
    if not frames or {tick: len(group) for tick, group in frames.items()} != totals:
        raise ValueError(f"Missing or incomplete snapshots in {path}")
    return frames


def angle(a, b):
    # q and -q describe the same rotation.
    dot = sum(x * y for x, y in zip(a, b))
    cosine = abs(dot) / (math.hypot(*a) * math.hypot(*b))
    return math.degrees(2 * math.acos(min(1.0, cosine)))


def compare(first, second):
    if first.keys() != second.keys():
        raise ValueError("Snapshot ticks differ. Use the same run duration.")
    print("tick bodies  median/max differences for position, velocity, angular velocity, rotation (degrees)")
    for tick in sorted(first):
        x, y = first[tick], second[tick]
        if not x or x.keys() != y.keys():
            raise ValueError(f"Missing bodies or different body IDs at tick {tick}")
        differences = []
        for i in x:
            vectors = [math.dist(x[i][k:k+3], y[i][k:k+3]) for k in (0, 3, 6)]
            differences.append((*vectors, angle(x[i][9:], y[i][9:])))
        print(tick, len(x), *(f"{statistics.median(v):.6g}/{max(v):.6g}" for v in zip(*differences)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    args = parser.parse_args()
    compare(read(args.first), read(args.second))
