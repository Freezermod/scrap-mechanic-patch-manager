# Bullet Experiments

An independent solver patch for Scrap Mechanic 0.7.3.776. It works alongside Physics Performance 0.9.0 through 0.12.0 and intercepts the concrete Bullet solver after that patch's group dispatch.

## Installation and versions

Patch Manager 1.10.0 lists versions 0.2.0 through 0.13.0 online. Close the game, choose a version in Physics → Solver, select a profile, and restart on a disposable single-player save. The previous selection is retained when supported. Check your profile after a downgrade because older versions support fewer choices. These are experiments. Network synchronization with a remote client remains untested.

**Try Dynamic on Simple 6 for trains.** New installations select Parallel. During an upgrade, check the profile in the manager as it keeps an existing choice such as Auto. Change the physics quality inside the game. Parallel, Auto and Traction use the native Simple settings below starting with 0.9.0.

### Version 0.13.0

**Dynamic** now computes the angular and linear dot products for each body together in one 256-bit AVX instruction. Each half uses the same three components as before. Joint and friction rows skip the two limit corrections only when every impulse component is strictly inside its bounds. Ties, out-of-range and unordered comparisons follow the existing correction path. This requires the same verified game functions as 0.12.0. The pass count, order, zero-friction filter and worker policy are unchanged. Native Parallel still uses the selected game functions.

Tests with all friction rows retained matched the reference on 21,327 solver passes from trains and dense contacts. In a separate four-train test with the usual Dynamic filter, 52,155 passes matched on body state, joints, normal contacts and residual. Only the sign of zero differed in friction data. This compares individual passes on equal inputs. Test driving and multiplayer separately.

For comparisons, keep Simple quality fixed and Dynamic at 0.13.0 and switch Collisions between 0.11.0 and 0.12.0 to isolate the effect of sensor sweeps.

### Version 0.12.0

**Native Parallel works with Physics Performance 0.10 enabled.** This is a useful everyday combination. Turn off **Physics → Collisions** to isolate scheduling with the original game functions. For an A/B test of solver profiles, keep the same Collisions setting throughout. The game can split independent groups differently with Collisions on. That can change when a group reaches zero residual. Both modules retain the same requested iteration limit for a given Simple level.

**Dynamic 0.12** computes eligible joint, normal and friction rows in three contiguous loops. It avoids calling the game function for each row. The implementation keeps the three-component dot products, separate initial multiply and subtraction, fused updates, strict comparisons at the bounds and residual division. The game must already have selected the verified AVX/FMA functions. Native Parallel and the fixed ceilings still call the selected game functions directly. Use 0.11 to compare the previous Dynamic on the same scene.

For two-thread Dynamic groups with at least 340 passes, 1,024 joint rows and at least twice as many joints as contacts, the planner now groups up to 255 joint rows per slot instead of 240. This reduces transfers between workers in the train fixture. All other capacities are unchanged. Each group still uses its own plan.

The shared pool now tells all helpers to sleep as soon as the last scheduled parallel pass completes. The game handles any remaining joint-specific iterations and finalization. Early exits still return helpers at group teardown. A zero or nonfinite initial residual keeps these profiles on the original loop. This guard does not guarantee meaningful results for invalid or nonfinite physics inputs.

With Physics Performance 0.10 on in a solo Simple 6 test, the diagnostic DLL compared 24,705 Native Parallel passes on three long trains against the active sequential pass and found identical bytes. Across 32,940 Dynamic passes with four long trains the only differences were signed zeros in friction data. These checks compare solver state at equal inputs. They cannot establish identical motion across separate launches or network synchronization.

### CPU profiles since 0.11.0

Use Patch Manager 1.10.0 or later and choose **Physics → Solver** with the game closed. To return to the reference build, select **Parallel** and version **0.10.0** in the same manager.

| Profile | Per-group ceiling, including the caller | Friction rows |
| --- | --- | --- |
| Native Parallel | Four, or two during overlapping solves | Keep all original rows |
| Dynamic | Two, four or six | Same zero-friction filter as Parallel |
| Parallel 4, 6, 8 | Requested maximum subject to available workers | Same filter as Parallel |

**Native Parallel** uses the current row functions. The game supplies the original functions when **Collisions** is off. The game still initializes the group, runs the first iteration and decides when to stop. The patch changes how later iterations are scheduled. It skips verified empty callbacks and preserves per-body order, including the shared fixed body. All five profiles retain the Simple 1–8 pass budget. Smart, Advanced and unsupported solver layouts use the game loop. Other patches can still affect simulation.

**Dynamic** requests six threads for a single group with at least 340 passes, 1,024 joint rows and at least twice as many joint rows as normal contacts. Otherwise it requests four. Both adaptive profiles request two during overlapping eligible solves and for 180 ms afterwards. This is a workload heuristic. There is no feedback from the frame rate. The fixed profiles are intended for controlled comparisons. More threads can increase the longest frame times.

The game already schedules independent islands. See [native thread dispatch](../physics-performance/NATIVE-THREADS.md). The new pool supplements that scheduler within large solves. The pool allows 0, 1, 3, 5 or 7 helpers across all simultaneous groups for fewer than 4, 4–7, 8–11, 12–15 or 16+ available logical CPUs respectively. An unavailable affinity mask keeps the single-helper limit. A slot stays reserved through the final parallel pass. No caller waits to acquire a busy slot. Capacity or validation failures fall back to fewer lanes or the game loop. A helper that is preempted during a pass can delay the entire group.

The planner requires at least 128 contacts and 1,536 total rows before filtering. It partitions the ordered rows into lanes, recording each body's latest owner. A lane can start a batch once its actual predecessors have published completion. All lanes join at the end of each pass, before the maximum residual is returned. The plan and all dependencies are rebuilt for each group. The worker threads persist and sleep between groups.

#### Validation

Run the tests from this patch directory. [Thread accounting](profiling/README.md) measures CPU execution and run-queue delay. [Row replay](replay/README.md) compares intermediate solver state, with either generated scenes or a local capture. The pool stress test uses the production worker code with a POSIX implementation of the Win32 primitives. It covers concurrent slot claims, failed wakeups, rejected plans, friction allocation failures and reuse.

```sh
python -B -m unittest discover
python -B -m unittest discover -s profiling
sh tests/check_workers.sh
```

For a **diagnostic build only**, add `-DSM_COMPARE_NATIVE` to the compiler invocation below. Use a disposable solo installation. Start with no `Release/bullet-native-check.bin` file, select Native Parallel, close the game after the run, then run `python analyze_native.py /path/to/Release/bullet-native-check.bin`. Use a separate file for every run. The diagnostic DLL appends counters, and its additional work affects timing. The regular DLL contains no comparison recorder.

After the first native pass, the diagnostic build samples one eligible group in 32, clones the four mutable solver arrays and runs the original pass function on that copy after each experimental pass and compares the two states. It counts differing 32-bit words in bodies, normal contacts, joints and friction, checks the peak residual bitwise and reports signed-zero differences separately. This covers the sampled iterations and arrays only. It does not prove equal trajectories, callback timing or multiplayer determinism.

### Parallel in 0.10.0

Parallel now admits up to two concurrent groups to the two-thread solver if at least eight logical CPUs are available to the process. With fewer CPUs or an unknown affinity mask the original single helper remains. The second helper is created on demand. Each group owns its worker and plan until the final barrier. Another group can continue without waiting for a free worker. Auto and the reduced-pass profiles keep the existing scheduling behavior.

Inside each lane, Parallel buckets the joint prefix by dependency level once per group. A joint gets the next level after the last joint using either of its bodies, including a shared fixed body. This gives the CPU independent instructions to execute together. The stable sort preserves each body’s impulse order, joint iteration limits and the existing contact and friction order. It changes no row function, timestep or pass budget.

### Quality settings

| Simple level | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Requested passes | 50 | 80 | 130 | 210 | 340 | 550 | 890 | 1,440 |

The runtime checks the caller and settings on each group. The fixed path returns to RVA `0xa5dfc9` in the verified dispatcher. It requires a 25 ms step, mode 256, zero residual threshold and a known budget. Smart can also request 1,440 passes with mode 256 from a different site. Its shared call site uses a different mode. Smart, Advanced and unrecognized configurations use the stock group solver. Reduced-pass profiles and the other historical experiments still require Simple 4. These checks apply to Bullet Experiments independently of any other modules you enable.

| Introduced | Profile | Passes on large groups at Simple 4 | Approach |
| --- | --- | ---: | --- |
| 0.5 | Traction | 210 | Keep the native order. Remove only friction rows with zero coefficient and no accumulated impulse after the first pass. |
| 0.6 | Parallel | 210 | Schedule independent constraints on two threads, retaining the order for each body. |
| 0.6 | Express | 150 | Use Parallel and cut the budget on large groups. |
| 0.7 | Momentum | 150 | Estimate additional impulse changes every five passes, gain 0.5. |
| 0.7 | Momentum 120 | 120 | More aggressive estimate with gain 0.9375. |
| 0.8 | Auto | 210 | Choose between Traction and Parallel separately for each solve. |

Auto remains available. Its decision uses the contact and joint rows in a group. After the 2,048 raw row gate, at least 1,792 rows must survive the friction filter. The planner counts potential overlap on the shorter lane of each batch with at least 32 rows per lane, subtracts 160 cost units per such batch and requires 20% overlap overall. The weights are 10 per joint row, 9 per normal and 4 per friction row. These are heuristics based on single-player train measurements. A busy or unavailable helper falls back to Traction. Auto retains the stock iteration budget and does not extrapolate impulses. The older Adaptive profile still reduces the budget and skips some contacts.

Traction is the single-thread alternative. Traction, Parallel and Auto keep the normal contact and joint pass budgets at every supported quality. The large-group thresholds for Express are 128 bodies and 2,048 manifolds. The Momentum profiles also require 128 joints for a reduced budget. Thresholds apply per solve. Crossing them during a collision can change the response. The original timestep, residual threshold and explicit joint overrides remain in use.

- The friction shortcut requires the verified one-to-one ordering used by the 0.4 experiments, zero rolling rows, a positive finite normal-sized inverse diagonal and zero impulse in all four lanes of the candidate row. The friction interval stays at zero regardless of future normal load. Signed zeros can differ. All normal contacts stay in the schedule.
- The planner requires verified game row functions, the expected array layout, identity order and matching body IDs for friction and its normal. The usual minimum is 2,048 total constraint rows. Parallel at Simple 5–8 also accepts 1,792–2,047 rows if at least 1,536 tasks remain after zero friction filtering. A stopped train can otherwise lose the worker as the contact count drops. This threshold is a heuristic from the long TGV fixture. Pass zero runs natively. A body can appear on just one lane of any batch. The next batch starts only when both lanes finish. Each worker inherits the caller’s floating-point control settings and sleeps outside solves. Groups that cannot claim a worker run serially. A missing plan falls back to the native pass with the selected budget and applicable friction shortcut.
- The predictor stores impulses after 20 passes, extrapolates the change since its last sample, projects onto joint or contact bounds and updates both bodies. The last 20 passes have no extrapolation. It needs a valid plan and history allocation. No predictor state is retained across frames. The solver does not use elapsed time to make scheduling decisions.
- The trace retains the 0.4 layout. For profile IDs 14–19 the three counters describe friction index visits considered, omitted indices and completed parallel batches. The reported ratios exclude the first native pass. An omitted index can correspond to a friction row that would already have been skipped by the original force check. The ratio is not a time saving.

Run the Python tests and the portable C checks from this folder. The prediction test needs FMA. The train analyzer accepts archived game logs with TOUCHPOSE, BASEPOSE, TGVTRACK or RAILWHEEL records.

```sh
python -m unittest discover
cc -std=c11 -O3 -Wall -Wextra -Werror test_simple_quality.c -o /tmp/sm-quality && /tmp/sm-quality
cc -std=c11 -O3 -Wall -Wextra -Werror test_joint_order.c -o /tmp/sm-order && /tmp/sm-order
cc -std=c11 -O3 -ffp-contract=off -Wall -Wextra -Werror test_row_plan.c -o /tmp/sm-plan && /tmp/sm-plan
cc -std=c11 -O3 -ffp-contract=off -Wall -Wextra -Werror test_momentum.c -o /tmp/sm-predict && /tmp/sm-predict
python analyze_train.py --json /path/to/trial.log
```

## Profiles added in 0.4.0

Close the game, update Bullet Experiments, select a profile and restart. Test on a disposable save in single-player. Choose Performance to restore the previous 150/110 schedule.

| Profile | Joint passes | Contact passes | Contact handling |
| --- | ---: | ---: | --- |
| Performance (0.3 reference) | 150 | 110 | Revisit every contact on scheduled passes |
| Continuous | 90 | 90 | Revisit every contact on every pass |
| Sprint | 105 | 75 | Leave the first and last 20 passes intact |
| Adaptive | 150 | 110 | Filter inactive contacts between full passes |
| Turbo | 105 | 75 | Same filter as Adaptive |

**Both filtered profiles produced large train lifts in testing.** They are diagnostic options for studying collision response. Neither is recommended for persistent worlds. Even without filtering, fewer passes can affect contact forces and joint stiffness. Multiplayer behavior is unverified.

The filter runs only for the verified solver mode with 128–32,768 normal rows, one corresponding friction row per normal, identity index lists and zero rolling rows. Inside the middle window, one scheduled contact pass out of six processes every row. After that full pass, the solver visits pairs with nonzero normal impulse for the next five scheduled contact passes. A previously unloaded pair can start carrying load during this interval. Its reaction can be delayed until the next full pass. The first and last 20 iterations always include all rows. Indices are local to each solve and the original arrays are restored after every call. Allocation failure or an unsupported mapping leaves the profile’s regular unfiltered schedule in place.

## Earlier releases

To reproduce the original Performance beta, select 0.3.0 in **Physics → Solver** with the game closed. Networking Fix includes the required SM-DLL-Injector 1.8. The [published 0.2.0 build](https://github.com/Freezermod/scrap-mechanic-patch-manager/releases/tag/bullet-experiments-v0.2.0) only supports the earlier profiles.

## Profiles

| Profile | Solver behavior |
| --- | --- |
| Performance | Up to 150 joint passes and 110 contact passes. Skips verified empty callbacks. Check wheel slip and piston travel under load. |
| Combined | Combines the 160-contact schedule with verified legacy callback skipping. Runs up to 210 joint passes. |
| All experiments | Combines verified callback skipping, 160 contact passes, 190 total passes and contact warm starting. |
| Skip redundant joint callbacks | Keeps the stock solver budgets. Once Bullet has established the body mappings, skips repeat lookup and callback work when an entire group uses verified empty legacy callbacks. |
| 160 contact passes (aggressive) | Keeps 210 joint passes. Spreads 50 contact, friction and rolling-friction skips through the middle, with full contact solving in the first and last 20 passes. Loaded joints can transmit less impulse. |
| 190 solver passes | Cuts the stock 210-pass budget to 190. Loaded joints can transmit less impulse. |
| Baseline | Uses stock solver behavior with the module installed. |

The profiles in this older release target the verified Simple 4 solver configuration at 25 ms, a requested budget of 210, mode 256 and zero residual threshold. Use Bullet and start in single-player. Test assemblies in a disposable world when trying reduced-pass profiles. Performance and motion depend on the scene.

The 0.3.0 beta keeps all previously published profiles. The local Balanced prototype was withdrawn after a train lifted during testing. Upgrading from that selection switches to Combined.

Performance spreads 40 skips across the middle passes, with all contacts enabled for the first and last 20 scheduled passes. It preserves the existing warm-start setting and timestep. The schedule is fixed across machines. Different contact histories can still produce different trajectories. Multiplayer validation with a real guest is pending. Choose Combined to return to the previous combined behavior or Baseline to omit these experiments while retaining other patches.

Build the module with x86-64 MinGW.

```sh
x86_64-w64-mingw32-gcc -std=c11 -O3 -ffp-contract=off -Wall -Wextra -Werror -shared -static -s \
  -Wl,--no-insert-timestamp,--image-base,0x290b70000 patches/bullet-experiments/runtime/bullet_experiments.c \
  -o patches/bullet-experiments/runtime/BulletExperiments.dll
```

For a byte-for-byte rebuild of the earlier 0.9.0 preview, use the same MinGW toolchain, add `--image-base,0x290b70000` to the linker options (after `--no-insert-timestamp`, separated by a comma), and name the output `high.dll` in a temporary directory. Rename that file to `BulletExperiments.dll`. This preserves the original benchmark module’s PE export name and preferred base. Its SHA-256 is `cbee14a659ff464c7acec8ea02398cf13d54cd13cb4ecde54c7e483a11470f58`.

For a manual trial, copy the module into `Release/DLLModules` in a disposable installation with SM-DLL-Injector 1.8. Set `SM_BULLET_PROFILE` to `native`, `dynamic`, `parallel4`, `parallel6`, `parallel8`, `auto`, `traction`, `parallel`, `express`, `momentum`, `momentum120`, `performance`, `combined`, `all`, `callbacks`, `contact160`, `190` or `baseline` before launch. The launch setting takes precedence over the Patch Manager profile. The diagnostic values `200` and `warmstart` select a 200-pass budget or stock-budget warm starting. The module is inactive when no profile or tracing is configured.

Set `SM_BULLET_TRACE=1` to record elapsed solver time, bodies, manifolds, joints, actual passes and aggregate skip counts in `Release/bullet-experiments.bin`. The trial uses per-call settings and the stock solver still honors explicit joint iteration overrides.

Use the same starting save, fixed inputs and camera for comparisons. Restore the starting save between runs. To remove the experiment, close the test game and remove its DLL.

## Reading the trace

After the game exits, run the following command from this directory, substituting the path to your capture and the solver group size.

```sh
python analyze_trace.py /path/to/Release/bullet-experiments.bin --bodies 277
```

Version 0.4.0 appends three unsigned 32-bit counters for each of the first 4,096 solves after the complete 0.3.0 data. These count eligible normal-row visits before filtering, omitted visits and index list rebuilds. Each omitted normal row also omits its paired friction row. The analyzer accepts both formats.

The file is overwritten at the next traced launch. Version 0.3.0 keeps the original header, record array and counters at their original offsets. It appends details for the first 4,096 calls. Each entry contains four unsigned row counts and up to 210 single-precision residuals. For longer solves the detail series covers the first 210 passes. The main record provides the final residual. A set sign bit marks a scheduled contact omission, including negative zero. The report excludes those passes when computing residual medians. Residual is a solver metric and cannot be interpreted as penetration in meters. Diagnostics are off by default.
