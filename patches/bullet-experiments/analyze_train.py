"""Measure sampled train motion and nominal wheel clearance in the local fixtures.

    python analyze_train.py v5-b-sprint.log v5-c-sprint.log
    python analyze_train.py --json observe-01.log

TOUCHPOSE and BASEPOSE describe different saves. Tilt measures the angle
between chassis +Z and world +Z. Above 90° the chassis is inverted. Local Y
speed measures transverse chassis motion. Only RAILWHEEL covers the X4300's
wooden bridge (0 < world Y < 128 m). The projected gaps test nominal geometry,
without contact forces, wheel slip or data between samples.
TGVTRACK summarizes 44 wheel centers every five ticks on the straight test track.
Offsets are measured from the rail assigned to each wheel at spawn.
"""

import argparse
import json
import math
from pathlib import Path
import re


TOUCH_TICKS = (120, 200, 400, 600, 800, 1000, 1200, 1240)
BASE_TICKS = range(240, 4401, 80)
MARKER = re.compile(r"\b(TOUCHPOSE|BASEPOSE|RAILWHEEL|TGVTRACK)\b")

# X4300 shape IDs in the physics-test save, ordered from lead to tail.
# Each pair is ordered by decreasing world X on the northbound straight.
AXLES = ((1126, 1370), (244, 240), (677, 1379), (366, 365),
         (1369, 1129), (1373, 1124), (675, 1374), (797, 241))
RAILS_X = (-187.125, -188.625)
RAIL_HALF_WIDTH = 0.125
WHEEL_HALF_WIDTH = 0.125
WHEEL_RADIUS = 0.375


def parse(lines):
    records = {"TOUCHPOSE": {}, "BASEPOSE": {}, "RAILWHEEL": {}, "TGVTRACK": {}}
    for number, line in enumerate(lines, 1):
        match = MARKER.search(line)
        if not match:
            continue
        tag = match[1]
        fields = line[match.end():].split()
        if tag == "TGVTRACK":
            if len(fields) != 10:
                raise ValueError(f"Malformed {tag} at line {number}")
            tick = int(fields[0])
            values = tuple(map(float, fields[1:8]))
            outside, clear = map(int, fields[8:])
            if (tick in records[tag] or not all(map(math.isfinite, values))
                    or not 0 <= clear <= outside <= 44 or not 0 <= values[6] <= values[5]
                    or values[1] > values[2] or values[3] > values[4]):
                raise ValueError(f"Invalid {tag} at line {number}")
            records[tag][tick] = (*values, outside, clear)
            continue
        if len(fields) != (5 if tag == "RAILWHEEL" else 12):
            raise ValueError(f"Malformed {tag} at line {number}")
        tick, item = map(int, fields[:2])
        values = tuple(map(float, fields[2:]))
        frame = records[tag].setdefault(tick, {})
        if item in frame or not all(map(math.isfinite, values)):
            raise ValueError(f"Duplicate or non-finite {tag} at line {number}")
        # Canonical order is position, quaternion (xyzw), velocity.
        if tag == "BASEPOSE":
            values = values[:3] + values[6:] + values[3:6]
        frame[item] = values
    return records


def motion(pose):
    x, y, z, w = pose[3:7]
    norm = math.hypot(x, y, z, w)
    if abs(norm - 1) > 0.001:
        raise ValueError("Invalid chassis quaternion")
    tilt = math.degrees(2 * math.atan2(math.hypot(x, y), math.hypot(z, w)))
    # Dot world velocity with column 2 of the normalized rotation matrix.
    vx, vy, vz = pose[7:]
    lateral = vy + 2 * ((x*y - w*z)*vx - (x*x + z*z)*vy + (y*z + w*x)*vz) / norm**2
    return tilt, abs(lateral)


def chassis(samples):
    angles, speeds = zip(*(motion(pose) for pose in samples.values()))
    inverted = [t for t, angle in zip(samples, angles) if angle > 90]
    heights = [pose[2] for pose in samples.values()]
    start = samples[min(samples)]
    return {
        "end_xyz_m": samples[max(samples)][:3],
        "max_abs_dy_m": max(abs(pose[1] - start[1]) for pose in samples.values()),
        "z_range_m": max(heights) - min(heights),
        "max_abs_vz_m_s": max(abs(pose[9]) for pose in samples.values()),
        "max_abs_local_vy_m_s": max(speeds),
        "max_tilt_deg": max(angles),
        "first_inverted_tick": min(inverted, default=None),
        "inverted_samples": len(inverted),
    }


def axle_geometry(first, second):
    # Infer the cylinder axis from opposite wheel centers. Project both
    # the half-width and the circular cross section onto world X.
    length = math.dist(first, second)
    if not length:
        raise ValueError("Coincident wheel centers")
    cos_x = abs(first[0] - second[0]) / length
    extent = WHEEL_HALF_WIDTH * cos_x + WHEEL_RADIUS * math.sqrt(max(0, 1 - cos_x**2))
    offsets = tuple(abs(p[0] - rail) for p, rail in zip((first, second), RAILS_X))
    gaps_mm = tuple(1000 * (d - RAIL_HALF_WIDTH - extent) for d in offsets)
    skew = math.degrees(math.atan2(abs(first[1] - second[1]), abs(first[0] - second[0])))
    return offsets, gaps_mm, skew


def bridge(frames):
    results = []
    ordered = sorted(frames.items())
    for pair in AXLES:
        samples = {}
        centers_outside = []
        max_offset = max_skew = 0
        for tick, wheels in ordered:
            if not all(w in wheels for w in pair):
                raise ValueError(f"Incomplete axle {pair} at tick {tick}")
            points = [wheels[w] for w in pair]
            if all(0 < p[1] < 128 for p in points):
                offsets, samples[tick], skew = axle_geometry(*points)
                max_offset = max(max_offset, *offsets)
                max_skew = max(max_skew, skew)
                if min(offsets) > RAIL_HALF_WIDTH:
                    centers_outside.append(tick)
        any_clear = [t for t, gaps in samples.items() if max(gaps) > 0]
        clear = [t for t in any_clear if min(samples[t]) > 0]
        results.append({
            "wheels": pair, "bridge_samples": len(samples),
            "max_offset_mm": 1000 * max_offset if samples else None,
            "max_skew_deg": max_skew if samples else None,
            "both_centers_outside": len(centers_outside),
            "first_outside_tick": centers_outside[0] if centers_outside else None,
            "one_or_both_clear": len(any_clear),
            "first_any_tick": any_clear[0] if any_clear else None,
            "first_any_gaps_mm": samples[any_clear[0]] if any_clear else None,
            "both_clear": len(clear),
            "first_both_tick": clear[0] if clear else None,
            "last_both_tick": clear[-1] if clear else None,
            "first_gaps_mm": samples[clear[0]] if clear else None,
        })
    return results


def analyze(lines):
    records = parse(lines)
    touch, base, wheels = records["TOUCHPOSE"], records["BASEPOSE"], records["RAILWHEEL"]
    track = records["TGVTRACK"]
    if track:
        if touch or base or wheels:
            raise ValueError("Mixed train fixtures")
        ticks = range(500, 881, 5)
        if set(ticks) - track.keys():
            raise ValueError("Incomplete TGV run")
        samples = [track[t] for t in ticks]
        return {
            "fixture": "TGV", "samples": len(samples),
            "travel_m": samples[-1][0] - samples[0][0],
            "max_offset_mm": 1000 * max(s[5] for s in samples),
            "rms_offset_mm": 1000 * math.hypot(*(s[6] for s in samples)) / math.sqrt(len(samples)),
            "z_range_mm": 1000 * (max(s[4] for s in samples) - min(s[3] for s in samples)),
            "outside_wheel_samples": sum(s[7] for s in samples),
            "first_outside_tick": next((t for t in ticks if track[t][7]), None),
        }
    if touch and (base or wheels):
        raise ValueError("Mixed train fixtures")
    if not (touch or base or wheels):
        raise ValueError("No train samples")
    result = {"fixture": "touching" if touch else "X4300"}
    if touch or base:
        frames = touch or base
        expected = TOUCH_TICKS if touch else BASE_TICKS
        bodies = (646, 1300) if touch else (2067, 2059)
        ticks = sorted(t for t in frames if expected[0] <= t <= expected[-1])
        missing = set(expected) - set(ticks)
        if missing:
            raise ValueError(f"Missing pose ticks {sorted(missing)}")
        for t in ticks:
            for body in bodies:
                if body not in frames[t]:
                    raise ValueError(f"Missing body {body} at tick {t}")
        result.update(ticks=ticks, chassis={
            b: chassis({t: frames[t][b] for t in ticks}) for b in bodies
        })
        if touch and all(640 in frames[t] for t in ticks):
            result["max_z640_m"] = max(frames[t][640][2] for t in ticks)
    if wheels:
        result["wheel_ticks"] = sorted(wheels)
        result["axles"] = bridge(wheels)
    return result


def report(run):
    print(f"{run['log']} ({run['fixture']})")
    if run["fixture"] == "TGV":
        print(f"  {run['samples']} samples per wheel, ΔX {run['travel_m']:.2f} m, "
              f"peak offset {run['max_offset_mm']:.2f} mm, RMS {run['rms_offset_mm']:.2f} mm, "
              f"centers >125 mm {run['outside_wheel_samples']}")
        return
    if "chassis" in run:
        ticks = run["ticks"]
        print(f"  {len(ticks)} poses per body, ticks {ticks[0]}–{ticks[-1]}")
        for body, row in run["chassis"].items():
            xyz = ", ".join(f"{v:.2f}" for v in row["end_xyz_m"])
            print(f"  {body} end ({xyz}) m, max |ΔY| {row['max_abs_dy_m']:.2f} m, "
                  f"Z range {row['z_range_m']:.3f} m, peak |Vz| {row['max_abs_vz_m_s']:.2f} "
                  f"and |local Vy| {row['max_abs_local_vy_m_s']:.2f} m/s, "
                  f"peak tilt {row['max_tilt_deg']:.2f}°, inverted {row['inverted_samples']} "
                  f"(first tick {row['first_inverted_tick'] or '–'})")
        if "max_z640_m" in run:
            print(f"  640 peak Z {run['max_z640_m']:.3f} m")
    if "axles" not in run:
        print("  No wheel samples. Rail alignment unknown.")
        return
    ticks = run["wheel_ticks"]
    print(f"  {len(ticks)} positions per wheel, ticks {ticks[0]}–{ticks[-1]}")
    print("  Bridge axle skew from world X, center offset from rail, positive nominal tread gaps")
    for row in run["axles"]:
        first, second = row["wheels"]
        if not row["bridge_samples"]:
            print(f"  {first}/{second} no samples on bridge")
            continue
        outside = ""
        if row["both_centers_outside"]:
            outside = f" (first tick {row['first_outside_tick']})"
        extra = ""
        if row["both_clear"]:
            a, b = row["first_gaps_mm"]
            extra = (f", first both at tick {row['first_both_tick']} ({a:.2f}, {b:.2f} mm), "
                     f"last both at tick {row['last_both_tick']}")
        elif row["one_or_both_clear"]:
            a, b = row["first_any_gaps_mm"]
            extra = f", first at tick {row['first_any_tick']} ({a:.2f}, {b:.2f} mm)"
        print(f"  {first}/{second} {row['bridge_samples']} samples, "
              f"peak skew {row['max_skew_deg']:.2f}°, peak offset {row['max_offset_mm']:.2f} mm, "
              f"both centers >125 mm {row['both_centers_outside']}{outside}, "
              f"gaps on ≥1 tread {row['one_or_both_clear']}, both {row['both_clear']}{extra}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--json", action="store_true", help="Emit a JSON array of runs")
    args = parser.parse_args()
    runs = []
    for log in args.logs:
        try:
            with log.open(encoding="utf-8", errors="replace") as stream:
                runs.append({"log": str(log), **analyze(stream)})
        except (ValueError, OSError) as error:
            parser.error(f"{log} {error}")
    if args.json:
        print(json.dumps(runs, indent=2, allow_nan=False))
    else:
        for run in runs:
            report(run)
