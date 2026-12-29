# Linux thread accounting

Run the observer as the same user as the target. Choose the Linux PID of the game process, excluding the launcher and compositor. For a bounded test, replace `$pid` with that PID and use a fresh output path.

```sh
python -B thread_waits.py "$pid" --interval 0.25 --seconds 20 --output run.json
python -B thread_waits.py --report run.json --top 20
python -B -m unittest discover
```

Without `--seconds`, sampling stops when the process exits or the observer receives SIGINT or SIGTERM. The recording stores intervals in memory until it stops. Use a finite duration for unattended recordings. The tool reads procfs and affinity without changing the game, scheduler or tracing configuration. Python 3 and a Linux kernel with readable per-thread `schedstat` are required.

## Select a scene

If the benchmark has an accompanying clock, record from before the first requested marker until after the last. The five integer columns of the clock are the local tick, world tick, frame, wall-clock second of day and observer timestamp in Python `time.monotonic_ns()` on the same host. The optional output of report mode contains the selected summary only.

```sh
python -B thread_waits.py --report run.json --clock run.clock --ticks 240 880 --output scene.json
```

Only complete sampling intervals inside the markers count. Check `wall_ns` for the actual time covered. Samples use the midpoint of a non-atomic scan and the clock markers include log delivery delay. `max_scan_ns` and the recording's `observer_cpu_ns` help quantify observer cost. Capture a separate unprofiled control for timing comparisons.

## Interpret the report

- `cpu_equivalents` is the sum of measured CPU time divided by elapsed time. One fully occupied logical CPU gives 1.0 or 100%. SMT siblings share execution resources.
- The thread table follows Linux TID and birth tick across CPU migrations and name changes. The group table aggregates by sampled thread name. Names may be truncated and shared between unrelated Proton workers. Per-thread `allowed_seen` records observed affinity lists, whereas `cpus_seen` contains the sampled last CPUs. The recording's `allowed` field describes the leader only.
- `cpu_ns`, `queue_ns` and `slices` are deltas from `/proc/PID/task/TID/schedstat`. Queue time is runnable time waiting for a CPU. CPU time includes active spinning. All-zero queue counters can mean kernel accounting is unavailable, so the sleep estimate is suppressed in this case. Validate using the synthetic single-CPU contention test.
- `--switches` optionally reads one additional `sched` file per task per scan. When supported, `voluntary`, `involuntary` and `migrations` give switch and CPU migration counts during `switch_observed_ns`. The raw frame maps thread IDs to deltas in this order. Voluntary switches include normal blocking and yielding, while spin loops can consume CPU without a single switch.
- `asleep_est_ns` is observed thread time minus CPU time and queue delay, floored at zero. Counters can cross interval boundaries, especially for unfinished waits. `excess_ns` flags over-accounting. Summing times across sleeping workers can exceed elapsed time many times over. This does not establish that those waits delay a frame.
- `sampled_states` counts point samples of the scheduler state or a readable wait channel for sleeping tasks. A futex or NT synchronization channel alone cannot identify an avoidable wait, lock owner or physics thread. Periodic sampling may favor a specific phase of the game loop.
- `missed_endpoints` counts unmatched thread samples due to creation, termination or invalid counter deltas. Work outside a thread's paired samples is excluded. Threads entirely between scans are invisible. Only one process is measured, excluding external services, child processes and GPU execution.
