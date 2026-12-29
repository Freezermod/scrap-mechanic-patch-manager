# Native solver scheduling in Scrap Mechanic 0.7.3.776

The game already sends independent simulation islands to the Microsoft Parallel Patterns Library (PPL). A large connected train can still occupy a single solver instance for most of a tick. Increasing the worker count alone cannot divide that task.

This note describes the x86-64 executable and the 0.10.0 patch baseline. All addresses below are hexadecimal relative virtual addresses (RVAs). The original executable used for inspection has SHA-256 `e9bee2ca8f5888fdea9e8f668e69729b95526f3b0377babe848e1a85ce945626`. No game files or traces are required to build the patch.

## From a world to a solver call

1. World setup at `74baa0` installs the PPL scheduler if none exists (`ca2200`, `ca2110`, `ca2240`). The scheduler object at `11af040` points to vtable `f28828`. Its name at `f28870` is `PPL`.
2. The world stores a solver pool at offset `128` and an optional second solver at `1f0`. The construction path through `74bb70` and `759b90` supplies a null second solver. At `a5e306` the game copies both pointers into a stack descriptor and calls the island manager at `a5e34c`.
3. `buildAndProcessIslands` at `d01ac0` checks the split flag at manager offset `68`. If clear, it has a single whole-world solver path at `d01c2d`. Otherwise it constructs the island lists and invokes the dispatch pointer at manager offset `100`. The constructor sets this pointer to `parallelIslandDispatch` (`d02b60`) at `d00b62`.
4. `d02b60` can solve a leading run of large islands serially **only when the second solver is present**. Its threshold at `11af5f0` starts at 250 manifold records. With a null second solver, the comparison at `d02ba5` sends the entire list to the parallel loop. The remaining range goes to `ca2210` at `d02c4c` with grain 1. The callback at `d01e20` walks its assigned indices in order. Each iteration calls virtual slot `10` of the primary solver pool at `d01ecb`.
5. The pool vtable at `faee20` points to `a5b880` in slot `10`. The fixed Simple path acquires an instance at `a5b984`, calls its concrete solver at `a5dfc5`, releases the instance at `a5dfcd`, then returns zero. The concrete solver stays on that worker for the call.

Island count and creation count can differ. For instance, `d014e0` can accumulate small sets of bodies in a pending island. Its threshold at manager offset `fc` starts at 32. The additional batching routine at `d02750` uses the score `bodies + 8 × manifolds + 4 × joints`. Its gate at `d01c60` requires the manager's `f8` value to exceed 1. Inspect the active fields before attributing grouping to a constructor default. Large creations can also share one broadphase island until their final joint and contact lists are known.

## Three different limits

| Resource | Evidence and implications |
| --- | --- |
| Task manager policy | `7ac03f` calls `Concurrency::GetProcessorCount`. The first scheduler policy uses the count clamped to at least two at `7ac1c5`–`7ac20b`. Physics Performance 0.10 substitutes eight only on the full 8-core, 16-logical-CPU topology checked in [physics.c](runtime/physics.c). `SM_PHYSICS_KEEP_WORKERS=1` retains the native count. The startup log reports this configured value. |
| Parallel loop | `ca2210` calls scheduler slot `20`, here `ca23b0`. An empty range does no work. A range fitting one grain runs its callback directly at `ca246b`. Larger ranges reach `ca0bb0`. That helper queries the current scheduler's virtual processor count at `ca0c17`, initially partitions the chunks across at most that many lanes, schedules tasks at `ca0de5`, then calls `_RunAndWait` at `ca0e8e`. A single island at grain 1 takes the direct path. |
| Solver instances | The constructor `74b420` sets a count of 16 at `74b499` and builds two arrays with a 64-byte slot stride at `74b710`–`74b764`. Simple selects the array at pool offset `58` with count at `4c`. This is scratch capacity. Actual concurrency also depends on runnable work and the active scheduler. |

## Where workers might wait

- `a5b7d0` begins at the Bullet thread index modulo the solver count. It tries a compare-and-exchange on slot offset 8 (`ca2810`), then probes successive slots circularly until one succeeds. The release at `ca2820` stores zero. Holding a slot while recursively requesting more slots can exhaust the pool.
- `ca20b0` obtains the Bullet thread index from thread-local storage. An uninitialized thread enters the short registration lock at `ca20e2`. The counter wraps at 64. It does not measure active solver count.
- The spin loops at `ca23f3` and `ca24c0` protect updates of an active-loop counter. They release the lock before range execution and after completion respectively. The synchronous `_RunAndWait` can include useful work on the caller. Its elapsed time alone cannot measure wasted time.

An earlier offline two-train contact run under Proton with Physics Performance 0.9.0 and the Combined experiment provided 71,107 user-cycle samples, including 34,447 inside the game image. The two row kernels accounted for 8,359 samples. The Simple slot search and lock primitives accounted for zero, and the two PPL counter lock loops for two. This single sample set provides little evidence of sustained spinning at these sites. Sampling CPU cycles misses sleeping threads and cannot establish that scheduler waits are negligible. It also cannot describe contention on a new profile or a larger scene.

## Consequences for a native solver experiment

- Start with the original pool entry and untouched row kernels. Physics Performance 0.10 also edits row arithmetic and collision paths. Disabling only its group split with `SM_PHYSICS_SERIAL_GROUPS=1` leaves these edits and the game's ordinary island scheduler active.
- [groups.h](runtime/groups.h) in 0.10 dispatches two balanced batches **before** acquiring any solver slot. It checks final manifold and joint endpoints, with a fallback for cross-links, unfamiliar data and unsupported quality settings. More batches can only help when more independent components exist inside one call. Widely separated trains already have access to the outer scheduler.
- For one connected creation, any within-pass parallelism must preserve per-body update order, including writes to shared fixed-body scratch. Account for the joint callback at `cf2a45`, friction's dependence on normal impulses and the residual comparison at `cf21bb`. A zero threshold still permits termination at zero. Splitting a solve can change its termination decisions even with identical requested iteration counts.
- Compare native runs against each other first. Then compare one change at a time using captured solver inputs, intermediate impulses, pass counts and complete body states on matching ticks. The [earlier 0.9 test](README.md#version-090) matched 388,800 body records on one scene. It does not prove universal equivalence, network determinism or identical callback side effects.

## Reproducing the checks

Use a local copy of the original executable with GNU binutils. These examples only read files. The preferred image base for this build is `140000000`.

```sh
exe="/path/to/ScrapMechanic.exe"
sha256sum "$exe"
objdump -p "$exe" | grep -E 'GetProcessorCount|_GetNumberOfVirtualProcessors|_Schedule@_StructuredTaskCollection|_RunAndWait@_StructuredTaskCollection'
inspect_rva() {
    objdump -d -Mintel --no-show-raw-insn \
        --start-address=$((0x140000000 + $1)) --stop-address=$((0x140000000 + $2)) "$exe"
}
inspect_rva 0xd02b60 0xd02c80
inspect_rva 0xd01e20 0xd01ef2
inspect_rva 0xca23b0 0xca24fa
inspect_rva 0xca0bb0 0xca0f24
inspect_rva 0x74b420 0x74b786
inspect_rva 0xa5b7d0 0xa5b87f
inspect_rva 0xa5dfb9 0xa5dfd5
```

For an existing `perf` recording of one game process, set `base` to the actual module base from that process's memory map. The following script aggregates instruction pointers across threads. Keep the capture and memory map local.

```sh
base=0x140000000
perf script -i game.perf -F ip | python3 -c '
import sys
base = int(sys.argv[1], 0)
samples = [int(line, 16) - base for line in sys.stdin if line.strip()]
for label, spans in [
    ("row kernels", [(0xcee2a0, 0xcee3fe), (0xcee880, 0xcee984)]),
    ("slot search and lock", [(0xa5b7d0, 0xa5b87f), (0xca2810, 0xca282a)]),
    ("PPL counter locks", [(0xca23f3, 0xca23ff), (0xca24c0, 0xca24cc)]),
]:
    print(label, sum(any(a <= ip < b for a, b in spans) for ip in samples))
' "$base"
```

## Moving trains with Dynamic 0.13.0 and Physics Performance 0.11.0

The main loop in `2d8050` schedules work through `7ac410`. The job entry `7ac600` calls the virtual method at offset 8 with the current frame delta. After `2d9180` the loop joins the task collection at `2d8d6f`. Elapsed time at this join includes outstanding simulation work. It also includes any tasks executed by the joining thread.

Two separate diagnostic passes used the solo Simple 6 fixture, a fixed camera and one impulse per train at tick 500. The motion window spans 160 ticks beginning at tick 520. Each long train has 180 bodies and 5,153 shapes. These figures diagnose the timing of events. The reviewers should use separate runs without the extra instrumentation to compare frame rates.

| Observation | Three trains | Four trains |
| --- | ---: | ---: |
| First recording, joins overlapping zero, one or two calls to `cf7dc0` | 134 / 160 / 0 | 0 / 76 / 42 |
| Mean join duration per frame | 7.13 ms | 25.29 ms |
| Mean overlap with `cf7dc0` per frame | 4.29 ms | 13.19 ms |
| Second recording, joins overlapping one or two calls | 160 / 0 | 100 / 30 |
| Median elapsed time from physics return to join completion on single-step frames | 5.51 ms | 9.49 ms |

For the second recording the diagnostic module timed each task scheduled through the game job entry. The job at `343030` finished last among the recorded jobs in all 160 and 130 motion frames with at least one overlapping physics step. The physics job at `74c320` finished close to the end of `cf7dc0`. The job at `343030` also processes world and Lua updates. When two simulation steps run in a frame it joins several other jobs and signals the event at RVA `127cec0`. Waiting at those sites protects cross-step ordering. A shorter solver can help the frame while leaving several milliseconds of concurrent work outstanding.

For further profiling, correlate job start and end timestamps with the physics intervals on a common clock. For a join [a,b) and a physics interval [s,e), count max(0, min(b,e) − max(a,s)). Merge overlapping physics intervals first. Do not add nested task durations or treat all time after physics as idle. The setup used one machine with Proton and a flat test world. It does not measure rail stability or remote synchronization.

### Sensors on the game update task

The long train contains 28 sensors. The game update job at `343030` iterates a linked list and calls slot `130` at `3432b7`. Both SensorController and SurvivalSensorController use `968920` in this slot. It prepares the sensor geometry, calls the convex sweep at `ca6c90` from `96908c` and interprets the result. The result callback at `968880` checks the ignored body and shape index. The update can also inspect the selected shape's color. Skipping the entire owner would hide legitimate hits on other parts of the same creation.

On four moving trains the diagnostic timed 40,320 complete sensor updates in 360 physics ticks. All returned to `3432bd` and ran on the thread of the corresponding game update job. The thread identity varied between jobs, but the sensor intervals never overlapped. They totaled 1.86 ms per tick on average, including 1.60 ms overlapping the main loop's join. This covers the entire callback including any preemption. It does not isolate the cost of the convex sweep. A separate uninstrumented control retained the same body count, total mass and shapes, while making the sensors inert and removing their connections. It ran faster. Disconnecting outputs alone did not reproduce that gain.

Do not infer that the live callbacks are independent from the absence of overlap. Preserve read and write order, the ignored shape, tie behavior, detection range and color semantics. A sensor may have to detect a brief signal on a passing train or react to another moving object even when its own train is stopped. Validate the sequence of detected targets and controller outputs before considering a faster query path.

### Physics Performance 0.12.0 sensor sweeps

The scan through compound shapes at `ca4e90` now tests each node on all three axes with SSE2. Subtract the query extents before the origin. Keep the original near/far signs, comparison order, open range endpoints, and order of operands for MINSS and MAXSS. The pending stack still contains the same two child pointers in the same order. The walk reloads its inputs after calls and stack growth. This common path also serves non-sensor sweeps.

The only early leaf rejection requires the sensor callback table at `fcb858`, an exact collision object and child index match, and a direct convex child (type below 20). For a convex hit, `ca8470` leaves shape information empty. The wrapper at `ca5be0` supplies the current child index to `ca6a60`, which fills that missing field. Then `968880` returns without updating the result for precisely this object and child. Triangles and nested compounds may supply different shape information. They must still reach the game. Both callback targets and the relevant code regions are checked before applying edits.

A private diagnostic on four moving trains replayed each sensor compound query on the same inputs using the original traversal and a copy of the incoming callback. It compared all 128 bytes of the callback after the two walks. All 158,104 comparisons agreed, including 85,229 owner queries. The output had a non-null hit object after 30,437 walks, which can include earlier hits carried into the query. The diagnostic and its extra calls are absent from the release DLL.

Two timed launches per version in A/B/B/A order measured all 40,320 updates per launch from ticks 520 through 879. Mean sensor time per tick fell from 1.896 to 0.965 ms on four trains. The profiling hooks were kept separate from the main FPS runs. Measurements include scheduling delays and are specific to this workload.
