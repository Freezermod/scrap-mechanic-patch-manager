"""Check the isolated Creative sensor fixtures and compare tick-by-tick output."""

import argparse
import math
from pathlib import Path

TICKS = range(180, 901)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path, onboard):
    rows = {}
    ids = set()
    tag = "BOARDSTATE" if onboard else "COLORSTATE"
    for line in path.read_text(errors="replace").splitlines():
        require("PILEERROR" not in line, line)
        if onboard and "BOARDSENSOR" in line:
            index, sensor, target, *_ = line.partition("BOARDSENSOR")[2].split()
            require(sensor == target, line)
            ids.add(int(index))
        if tag in line:
            tick, *masks, x, y, z = line.partition(tag)[2].split()
            t = int(tick)
            require(t not in rows, f"Duplicate sample at {t}")
            state = tuple(map(int, masks))
            position = tuple(map(float, (x, y, z)))
            require(len(state) == (2 if onboard else 1), line)
            require(all(0 <= mask < 64 for mask in state), line)
            require(all(map(math.isfinite, position)), line)
            rows[t] = state, position
    if onboard:
        require(ids == set(range(1, 13)), "Expected 12 targets on the same body")
    require(rows.keys() == set(TICKS), "Expected exactly one sample per tick from 180 to 900")
    return rows


def crossings(rows):
    masks = {t: rows[t][0][0] for t in TICKS}
    for start, stop, expected in [(180, 200, 0), (210, 240, 63), (250, 280, 32), (290, 320, 53),
                                  (330, 360, 42), (410, 440, 0), (850, 901, 0)]:
        for t in range(start, stop):
            require(masks[t] == expected, f"Unexpected color response at tick {t}")
    for t in range(364, 400):
        require({masks[t-1], masks[t]} == {32, 63}, f"Missed rapid change at tick {t}")
    lengths = []
    for i in range(16):
        start = 440 + i * 25
        expected = (63, 32, 53, 42)[i // 4]
        active = [t for t in range(start, start + 25) if masks[t]]
        require(active and active[-1] - active[0] + 1 == len(active), f"Invalid pulse on pass {i}")
        require(all(masks[t] == expected for t in active), f"Unexpected mask on pass {i}")
        require(min(abs(rows[t][1][1]) for t in range(start + 1, start + 19)) <= 0.13,
                f"First target missed the beam on pass {i}")
        lengths.append(len(active))
    print("36 rapid color changes and 16 crossings, pulse lengths", lengths)


def buttons(t):
    # Lua exposes the new state two updates after the paint change.
    if 362 <= t < 402:
        return 63 if t % 2 == 0 else 32
    if 642 <= t < 802:
        return 63 if (t - 2) % 16 < 8 else 32
    for end, value in [(202, 32), (242, 63), (282, 32), (322, 53), (362, 42), (442, 63),
                       (482, 32), (562, 42), (602, 53), (642, 32), (842, 63)]:
        if t < end:
            return value
    return 0


def same_body(rows, moving=False):
    previous, latched = 32, 32
    for t in TICKS:
        expected = buttons(t)
        latched ^= expected & ~previous
        require(rows[t][0] == (expected, latched), f"Wrong button or latch state at {t}")
        previous = expected
    distance = math.dist(rows[640][1], rows[800][1])
    if moving:
        require(distance >= 0.5, "The creation did not move")
    else:
        require(distance < 0.001, "The creation moved before target removal")
    print(f"Same-body button and latch checks passed over {distance:.3f} m")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", choices=["colors", "onboard", "mobile"])
    parser.add_argument("logs", type=Path, nargs="+")
    args = parser.parse_args()
    onboard = args.scene != "colors"
    reference = None
    for path in args.logs:
        print(path)
        rows = read(path, onboard)
        if onboard:
            same_body(rows, moving=args.scene == "mobile")
        else:
            crossings(rows)
        if reference is None:
            reference = rows
            continue
        for t in TICKS:
            require(rows[t][0] == reference[t][0], f"Signal mismatch at tick {t}")
        print(f"{len(TICKS) * (12 if onboard else 6)} identical sensor states")


if __name__ == "__main__":
    main()
