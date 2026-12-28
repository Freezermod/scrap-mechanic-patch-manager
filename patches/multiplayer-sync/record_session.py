#!/usr/bin/env python3
"""Save local simulation and guest network counters from Multiplayer Sync to CSV."""

import argparse
import csv
from datetime import datetime
import json
from pathlib import Path
from statistics import median
import time


def read_sample(path):
    try:
        data = json.loads(path.read_bytes())
        values = tuple(data[key] for key in ("sample", "tick", "ping", "queue", "quality"))
        if all(type(value) is int for value in values):
            return values
    except (OSError, UnicodeError, ValueError, KeyError, TypeError):
        pass
    return None


def interval(previous, current):
    ms, tick, ping, queue, quality = current
    elapsed = ms - previous[0]
    delta = (tick - previous[1]) % (1 << 32)
    if not 800 <= elapsed <= 3000 or delta > elapsed / 10:
        return None
    return (tick, round(1000 * delta / elapsed, 2), ping if ping >= 0 else "",
            queue if queue >= 0 else "", quality / 10 if 0 <= quality <= 1000 else "")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--seconds", type=int, default=120)
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error("Choose a positive duration")
    path = args.game / "Data/MultiplayerSync/status.json"
    if not path.parent.is_dir():
        parser.error("Check --game and enable Multiplayer Sync")
    output = Path.cwd() / datetime.now().strftime("simulation-%Y%m%d-%H%M%S-%f.csv")
    print("Recording to", output, flush=True)
    rates = []
    previous = None
    # Ignore a potentially stale status.json until it changes.
    initial = read_sample(path)
    started = time.monotonic()
    with output.open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("elapsed_s", "tick", "local_tps", "ping_ms", "queue_ms", "in_order_percent"))
        try:
            while time.monotonic() - started < args.seconds:
                current = read_sample(path)
                if current and current != previous and (previous or current != initial):
                    row = interval(previous, current) if previous else None
                    if row:
                        writer.writerow((round(time.monotonic() - started, 2), *row))
                        stream.flush()
                        rates.append(row[1])
                    previous = current
                time.sleep(.2)
        except KeyboardInterrupt:
            pass
    if not rates:
        raise SystemExit("No live samples. Check the game path and Multiplayer Sync.")
    print(f"{len(rates)} intervals, median {median(rates):.2f} local ticks/s")


if __name__ == "__main__":
    main()
