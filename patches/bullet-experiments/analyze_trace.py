"""Summarize per-pass diagnostics from a Bullet Experiments 0.3 or later trace."""

import argparse
from collections import Counter
import math
from pathlib import Path
from statistics import median
from struct import Struct


HEADER = Struct("<IIIIiIq")
RECORD = Struct("<qq7If")
COUNTERS = Struct("<qqq")
DETAIL = Struct("<4I210f")
CONTACT_STATS = Struct("<3I")
LIMIT = 4096


def analyze(raw, bodies):
    if len(raw) < HEADER.size:
        raise ValueError("Missing trace header")
    version, width, capacity, _, count, profile, frequency = HEADER.unpack_from(raw)
    counters = HEADER.size + width * capacity
    details = counters + COUNTERS.size
    stats = details + LIMIT * DETAIL.size
    if (version != 1 or width != RECORD.size or not 0 < count <= capacity or frequency <= 0
            or len(raw) not in (stats, stats + LIMIT * CONTACT_STATS.size)):
        raise ValueError("Expected a complete 0.3 or later trace with per-pass diagnostics")
    visits = skipped = refreshed = eligible = 0
    rows, curves, budgets, final = [], [], Counter(), []
    for index in range(min(count, LIMIT)):
        record = RECORD.unpack_from(raw, HEADER.size + index * width)
        _, duration, size, _, _, _, budget, passes, mode, _ = record
        if size != bodies or duration <= 0 or passes == 0:
            continue
        detail = DETAIL.unpack_from(raw, details + index * DETAIL.size)
        if len(raw) > stats:
            seen, omitted, rounds = CONTACT_STATS.unpack_from(raw, stats + CONTACT_STATS.size * index)
            if omitted > seen:
                raise ValueError("Invalid contact visit counters")
            visits += seen
            skipped += omitted
            refreshed += rounds
            eligible += seen > 0
        rows.append(detail[:4])
        # Larger Simple settings still use the v1 prefix of 210 samples.
        # The record stores the actual final residual and pass count separately.
        curve = detail[4:4 + min(passes, 210)]
        if not math.isfinite(record[-1]):
            raise ValueError(f"Non-finite final residual in solve {index}")
        final.append(record[-1])
        if not all(map(math.isfinite, curve)):
            raise ValueError(f"Non-finite residual in solve {index}")
        curves.append(curve)
        omitted = sum(math.copysign(1, value) < 0 for value in curve)
        budgets[budget, passes, mode, omitted] += 1
    if not rows:
        raise ValueError(f"No completed groups of {bodies} bodies in the first {LIMIT} records")
    print(f"Profile {profile}, {len(rows)} solves of {bodies} bodies, {count} records overall")
    print("Whole trace (contact skips, callback skips, warm starts)", COUNTERS.unpack_from(raw, counters))
    print("Group (budget, actual passes, mode, skips within first 210 passes)", dict(budgets))
    print(f"Median final residual {median(final):.6g}")
    print("Median rows (contact, joint, friction, rolling)", tuple(map(median, zip(*rows))))
    if visits and profile >= 14:
        print(f"Skipped {skipped}/{visits} friction indices ({100*skipped/visits:.2f}%) in {eligible} groups")
        if 20 <= profile <= 24:
            print(f"Joined {refreshed} helper tasks")
        elif profile in (15, 16, 17, 18, 19):
            print(f"Joined {refreshed} parallel batches")
    elif visits:
        print(f"Filtered {skipped}/{visits} contact pairs across passes ({100*skipped/visits:.2f}%), "
              f"{refreshed} list rebuilds in {eligible} eligible groups")
    for index, values in enumerate(zip(*curves), 1):
        full = [x for x in values if math.copysign(1, x) > 0]
        if full and (index == 1 or index % 10 == 0):
            print(f"Pass {index:3d} with contacts enabled, n={len(full)}, median residual {median(full):.6g}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--bodies", type=int, default=277)
    args = parser.parse_args()
    analyze(args.trace.read_bytes(), args.bodies)
