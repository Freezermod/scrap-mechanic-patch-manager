"""Read SM_COMPARE_NATIVE diagnostics. A nonzero exit flags any unequal bits."""

import argparse
from collections import Counter
import csv
from pathlib import Path
from struct import Struct
import sys

RECORD = Struct("<10I")
COLUMNS = ("sample", "threads", "passes", "budget", "bodies", "contacts",
           "joints", "friction", "residual", "signed_zero")


def analyze(raw):
    if not raw or len(raw) % RECORD.size:
        raise ValueError("Empty or truncated native comparison file")
    rows = sorted(RECORD.iter_unpack(raw))
    widths = Counter()
    totals = Counter()
    for index, row in enumerate(rows):
        ordinal, width, passes, budget, *counts = row
        if ordinal != 1 + 32*index:
            raise ValueError("Missing sample or mixed runs. Use a fresh file per launch.")
        if not (2 <= width <= 8 and 0 < passes < budget <= 1440):
            raise ValueError("Invalid team size or pass count")
        if counts[-1] > sum(counts[:4]):
            raise ValueError("Signed zero count exceeds the array difference count")
        widths[width] += 1
        totals.update(dict(zip(COLUMNS[2:], row[2:])))
    return rows, widths, totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--csv", type=Path, help="Write sample counters to a new CSV file")
    args = parser.parse_args()
    try:
        rows, widths, totals = analyze(args.file.read_bytes())
        if args.csv:
            with args.csv.open("x", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(COLUMNS)
                writer.writerows(rows)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"{len(rows)} samples, {totals['passes']} passes, teams {dict(widths)}")
    print("Differing 32-bit words", {k: totals[k] for k in COLUMNS[4:9]})
    print("Of those array words, signed zero only", totals["signed_zero"])
    return int(any(totals[k] for k in COLUMNS[4:9]))


if __name__ == "__main__":
    sys.exit(main())
