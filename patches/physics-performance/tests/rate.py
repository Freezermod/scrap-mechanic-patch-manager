"""Estimate render and simulation rates from one-second game log timestamps."""
import argparse
from pathlib import Path
import re
from statistics import mean

MARK = re.compile(r"(\d\d):(\d\d):(\d\d) \((\d+)/(\d+)\).*?\bTESTTICK (\d+)\b")


def rates(path, start=240, end=1200):
    samples = {}
    for line in path.read_text(errors="replace").splitlines():
        match = MARK.search(line)
        if match:
            h, m, s, world, frame, tick = map(int, match.groups())
            if tick in samples:
                raise ValueError(f"Duplicate tick {tick} in {path}")
            samples[tick] = (3600*h + 60*m + s, world, frame)
    times = []
    for tick in range(start, end + 1, 40):
        if tick not in samples:
            raise ValueError(f"Missing tick {tick} in {path}")
        seconds, world, frame = samples[tick]
        if times:
            previous, old_world, old_frame = times[-1]
            seconds += previous // 86400 * 86400
            if seconds < previous:
                seconds += 86400
            if seconds - previous > 43200 or world != old_world + 40 or frame < old_frame:
                raise ValueError(f"Discontinuous counters at tick {tick} in {path}")
        times.append((seconds, world, frame))
    elapsed = times[-1][0] - times[0][0]
    if elapsed <= 0:
        raise ValueError(f"No elapsed time in {path}")
    return (times[-1][2] - times[0][2]) / elapsed, (end - start) / elapsed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", type=Path)
    args = parser.parse_args()
    rows = []
    for log in args.logs:
        fps, tps = rates(log)
        rows.append(fps)
        print(f"{log.name}  {fps:.2f} FPS  {tps:.2f} ticks/s")
    print(f"Mean FPS  {mean(rows):.2f}")
