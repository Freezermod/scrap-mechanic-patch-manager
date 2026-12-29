"""Estimate CPU use, run-queue delays and time asleep by Linux thread."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import signal
import sys
import threading
import time


@dataclass
class Task:
    name: str
    state: str
    cpu: int
    channel: str
    running: int
    queued: int
    slices: int
    allowed: str = ""
    switches: tuple = ()


def affinity(tid):
    try:
        cpus = sorted(os.sched_getaffinity(tid))
    except (OSError, AttributeError):
        return ""
    ranges = []
    for cpu in cpus:
        if ranges and cpu == ranges[-1][1] + 1:
            ranges[-1][1] = cpu
        else:
            ranges.append([cpu, cpu])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in ranges)


def read_stat(path):
    # comm can contain spaces, parentheses and even newlines.
    prefix, _, suffix = path.read_text(errors="replace").rpartition(")")
    fields = suffix.split()  # fields 3 through 52
    return int(fields[19]), prefix.partition("(")[2], fields[0], int(fields[36])


def read_switches(directory):
    try:
        lines = (directory / "sched").read_text(errors="replace").splitlines()
        counters = {k.strip(): v.strip() for k, _, v in (line.partition(":") for line in lines)}
        return tuple(int(counters[key]) for key in
                     ("nr_voluntary_switches", "nr_involuntary_switches", "se.nr_migrations"))
    except (KeyError, ValueError, OSError):
        return ()  # optional counters are kernel dependent


def read_task(directory, switches):
    start, name, state, cpu = read_stat(directory / "stat")
    running, queued, slices = map(int, (directory / "schedstat").read_text().split())
    channel = ""
    if state in "SD":
        try:
            channel = (directory / "wchan").read_text().strip()
        except OSError:
            pass  # permission and kernel dependent
    tid = int(directory.name)
    extra = read_switches(directory) if switches else ()
    return (tid, start), Task(name, state, cpu, channel, running, queued, slices, affinity(tid), extra)


def snapshot(process, birth, switches):
    begin = time.monotonic_ns()
    tasks = {}
    for directory in (process / "task").iterdir():
        try:
            key, task = read_task(directory, switches)
        except (FileNotFoundError, ProcessLookupError):
            continue
        tasks[key] = task
    # Reject a frame if the process exited or its ID was recycled during the scan.
    start, _, state, _ = read_stat(process / "stat")
    if start != birth or state in "ZX":
        return None
    end = time.monotonic_ns()
    return (begin + end) // 2, end - begin, tasks


def frame(before, after):
    start_ns, _, old = before
    end_ns, scan_ns, new = after
    rows = []
    masks = defaultdict(list)
    switches = {}
    for (tid, birth), task in new.items():
        prev = old.get((tid, birth))
        if prev is None:
            continue
        run = task.running - prev.running
        rq = task.queued - prev.queued
        slices = task.slices - prev.slices
        if min(run, rq, slices) < 0:
            continue
        if task.allowed:
            masks[task.allowed].append(tid)
        if task.switches and prev.switches:
            diff = [new - old for new, old in zip(task.switches, prev.switches)]
            if min(diff) >= 0:
                switches[str(tid)] = diff
        rows.append([tid, birth, task.name, run, rq, slices, task.cpu, task.state, task.channel])
    return dict(start_ns=start_ns, end_ns=end_ns, scan_ns=scan_ns, affinity=dict(masks), switches=switches,
                unmatched_start=len(old) - len(rows), unmatched_end=len(new) - len(rows), rows=rows)


def capture(pid, interval, seconds, stop, switches=False):
    process = Path("/proc") / str(pid)
    birth, name, _, _ = read_stat(process / "stat")
    allowed = affinity(pid)
    before = snapshot(process, birth, switches)
    if not before:
        raise ValueError("PID exited before the initial sample")
    end = before[0] + int(seconds * 1e9) if seconds else None
    frames = []
    cpu_start = time.process_time_ns()
    while True:
        next_ns = before[0] + int(interval * 1e9)
        if end:
            next_ns = min(next_ns, end)
        stop.wait(max(0, (next_ns - time.monotonic_ns()) / 1e9))
        try:
            after = snapshot(process, birth, switches)
        except (FileNotFoundError, ProcessLookupError):
            break
        if not after:
            break
        frames.append(frame(before, after))
        if stop.is_set() or (end and after[0] >= end):
            break
        before = after
    return dict(pid=pid, name=name, start_ticks=birth, allowed=allowed,
                observer_cpu_ns=time.process_time_ns() - cpu_start,
                row_fields="tid birth_ticks name cpu_ns queue_ns slices last_cpu state wchan".split(),
                frames=frames)


def tick_window(path, ticks):
    stamps = {}
    for line in path.read_text().splitlines():
        if line.strip():
            tick, _, _, _, stamp = map(int, line.split())
            if tick in ticks and tick in stamps:
                raise ValueError(f"Ambiguous tick {tick}")
            stamps[tick] = stamp
    if any(t not in stamps for t in ticks) or stamps[ticks[0]] >= stamps[ticks[1]]:
        raise ValueError("Expected two distinct tick markers in chronological order")
    return stamps[ticks[0]], stamps[ticks[1]]


def summarize(data, window=None):
    frames = data["frames"]
    if window:
        if not frames or frames[0]["start_ns"] > window[0] or frames[-1]["end_ns"] < window[1]:
            raise ValueError("Recording does not cover the requested tick range")
        frames = [f for f in frames if f["start_ns"] >= window[0] and f["end_ns"] <= window[1]]
    if not frames:
        raise ValueError("No complete sampling interval")
    wall = frames[-1]["end_ns"] - frames[0]["start_ns"]
    # Name is useful for worker families, identity survives migration and renaming.
    stats = defaultdict(Counter)
    cpus = defaultdict(set)
    allowed = defaultdict(set)
    states = defaultdict(Counter)
    names = {}
    members = defaultdict(set)
    for f in frames:
        masks = {tid: mask for mask, tids in f.get("affinity", {}).items() for tid in tids}
        for tid, birth, name, run, rq, slices, cpu, state, channel in f["rows"]:
            identity = (tid, birth)
            members[name].add(identity)
            names[identity] = name
            extra = f.get("switches", {}).get(str(tid))
            for key in (identity, name):
                stats[key].update(cpu_ns=run, queue_ns=rq, slices=slices,
                                  observed_ns=f["end_ns"] - f["start_ns"])
                if extra:
                    stats[key].update(voluntary=extra[0], involuntary=extra[1], migrations=extra[2],
                                      switch_observed_ns=f["end_ns"] - f["start_ns"])
                cpus[key].add(cpu)
                if tid in masks:
                    allowed[key].add(masks[tid])
                states[key][channel if channel not in ("", "0") else state] += 1
    running = sum(stats[key]["cpu_ns"] for key in names)
    queued = sum(stats[key]["queue_ns"] for key in names)
    if not names:
        raise ValueError("No thread appeared in two consecutive samples")

    def report(key):
        s = stats[key]
        # A queue delta can cover a wait that began before the first sample.
        # Subtract only after aggregation and flag over-accounting.
        idle = s["observed_ns"] - s["cpu_ns"] - s["queue_ns"]
        result = dict(s, cpus_seen=sorted(cpus[key]), sampled_states=dict(states[key]),
                      allowed_seen=sorted(allowed[key]),
                      cpu_pct=round(100 * s["cpu_ns"] / wall, 3),
                      asleep_est_ns=max(0, idle) if queued else None,
                      excess_ns=max(0, -idle))
        if isinstance(key, str):
            result.update(name=key, count=len(members[key]))
        else:
            result.update(name=names[key], tid=key[0], birth_ticks=key[1])
        return result

    def ranking(keys):
        return sorted(map(report, keys), key=lambda row: -row["cpu_ns"])

    return dict(start_ns=frames[0]["start_ns"], end_ns=frames[-1]["end_ns"],
                wall_ns=wall, samples=len(frames), cpu_equivalents=running / wall,
                cpu_ns=running, queue_ns=queued, queue_observed=bool(queued),
                missed_endpoints=sum(f["unmatched_start"] + f["unmatched_end"] for f in frames),
                max_scan_ns=max(f["scan_ns"] for f in frames),
                threads=ranking(names), groups=ranking(members))


def print_report(summary, limit):
    print(f'{summary["wall_ns"]/1e9:.3f} s, {summary["samples"]} intervals, '
          f'{len(summary["threads"])} threads, {summary["cpu_equivalents"]:.2f} logical CPUs on average')
    print(f'{summary["missed_endpoints"]} unmatched thread endpoints, '
          f'max scan {summary["max_scan_ns"]/1e6:.2f} ms')
    if not summary["cpu_ns"]:
        print("No CPU activity measured. Check PID, schedstat support and sampling duration.")
    threads = summary["threads"]
    if any("voluntary" in row for row in threads):
        print("Observed switches and migrations", {k: sum(t.get(k, 0) for t in threads)
                                                    for k in ("voluntary", "involuntary", "migrations")})
    if not summary["queue_observed"]:
        print("All queue counters were zero. Queue accounting may be unavailable.")
    for section, column in (("threads", "TID"), ("groups", "count")):
        print(f'\n{column:>7}  {"name":<20} {"CPU %":>7} {"CPU ms":>10} {"queue ms":>10} '
              f'{"sleep~ ms":>10} {"slices":>9}  most sampled state or wait channel')
        for row in summary[section][:limit]:
            states = row["sampled_states"]
            state = max(states, key=states.get)
            name = "".join(ch if ch.isprintable() else "?" for ch in row["name"])
            sleep = row["asleep_est_ns"]
            sleep_ms = "?" if sleep is None else f'{sleep / 1e6:.1f}'
            print(f'{row.get("tid", row.get("count")):7}  {name:<20} {row["cpu_pct"]:7.1f} '
                  f'{row["cpu_ns"]/1e6:10.1f} {row["queue_ns"]/1e6:10.1f} {sleep_ms:>10} '
                  f'{row["slices"]:9}  {state} ({states[state]})')
    print("\n100% = one logical CPU. Queue = runnable. Sleep is a residual estimate.")
    print("Sampled states are snapshots. Counters include spin waits in CPU time.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pid", type=int, nargs="?")
    parser.add_argument("--report", type=Path, help="Summarize an existing recording instead")
    parser.add_argument("--interval", type=float, default=0.25, help="Seconds between samples")
    parser.add_argument("--seconds", type=float, help="Otherwise stop on process exit or INT/TERM")
    parser.add_argument("--switches", action="store_true", help="Also sample context switches and migrations")
    parser.add_argument("--output", type=Path, help="New JSON path, raw and summary when recording")
    parser.add_argument("--clock", type=Path, help="Five-column benchmark tick clock")
    parser.add_argument("--ticks", nargs=2, type=int, metavar=("START", "END"))
    parser.add_argument("--top", type=int, default=12)
    args = parser.parse_args()
    if bool(args.pid) == bool(args.report):
        parser.error("Specify either a PID or --report")
    if bool(args.clock) != bool(args.ticks):
        parser.error("--clock and --ticks must be supplied together")
    if (not math.isfinite(args.interval) or args.interval < 0.01 or args.top < 1 or
            (args.seconds is not None and (not math.isfinite(args.seconds) or args.seconds <= 0))):
        parser.error("Use an interval >= 0.01 and positive duration and row count")
    if args.output and args.output.exists():
        parser.error("Output file already exists")
    try:
        if args.report:
            data = json.loads(args.report.read_text())
        else:
            stop = threading.Event()
            for sig in (signal.SIGINT, signal.SIGTERM):
                signal.signal(sig, lambda *_: stop.set())
            data = capture(args.pid, args.interval, args.seconds, stop, args.switches)
        window = tick_window(args.clock, args.ticks) if args.clock else None
        summary = summarize(data, window)
        if args.output:
            with args.output.open("x") as f:
                json.dump(summary if args.report else dict(data, summary=summary), f)
        print_report(summary, args.top)
    except (OSError, KeyError, ValueError) as error:
        sys.exit(f"thread_waits: {error}")


if __name__ == "__main__":
    main()
