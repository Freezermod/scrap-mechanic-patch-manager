# Bullet Experiments

An independent solver patch for Scrap Mechanic 0.7.3.776. It works alongside Physics Performance 0.9.0 and 0.10.0 and intercepts the concrete Bullet solver after that patch's group dispatch.

## Installation and versions

Patch Manager 1.9.0 lists versions 0.2.0 through 0.10.0 online. Close the game, choose a version in Physics → Solver, select a profile, and restart on a disposable single-player save. The previous selection is retained when supported. An unavailable profile resets to the callback-only default on the older builds. These are experiments. Network synchronization with a remote client remains untested.

**Start with Parallel for trains.** New installations select Parallel. During an upgrade, check the profile in the manager as it keeps an existing choice such as Auto. Change the physics quality inside the game. Parallel, Auto and Traction use the native Simple settings below starting with 0.9.0.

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
- The planner uses only validated native row functions, the expected array layout, identity order and matching body IDs for friction and its normal. The usual minimum is 2,048 total constraint rows. Parallel at Simple 5–8 also accepts 1,792–2,047 rows if at least 1,536 tasks remain after zero friction filtering. A stopped train can otherwise lose the worker as the contact count drops. This threshold is a heuristic from the long TGV fixture. Pass zero runs natively. A body can appear on just one lane of any batch. The next batch starts only when both lanes finish. Each worker inherits the caller’s floating-point control settings and sleeps outside solves. Groups that cannot claim a worker run serially. A missing plan falls back to the native pass with the selected budget and applicable friction shortcut.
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

For a manual trial, copy the module into `Release/DLLModules` in a disposable installation with SM-DLL-Injector 1.8. Set `SM_BULLET_PROFILE` to `auto`, `traction`, `parallel`, `express`, `momentum`, `momentum120`, `performance`, `combined`, `all`, `callbacks`, `contact160`, `190` or `baseline` before launch. The launch setting takes precedence over the Patch Manager profile. The diagnostic values `200` and `warmstart` select a 200-pass budget or stock-budget warm starting. The module is inactive when no profile or tracing is configured.

Set `SM_BULLET_TRACE=1` to record elapsed solver time, bodies, manifolds, joints, actual passes and aggregate skip counts in `Release/bullet-experiments.bin`. The trial uses per-call settings and the stock solver still honors explicit joint iteration overrides.

Use the same starting save, fixed inputs and camera for comparisons. Restore the starting save between runs. To remove the experiment, close the test game and remove its DLL.

## Reading the trace

After the game exits, run the following command from this directory, substituting the path to your capture and the solver group size.

```sh
python analyze_trace.py /path/to/Release/bullet-experiments.bin --bodies 277
```

Version 0.4.0 appends three unsigned 32-bit counters for each of the first 4,096 solves after the complete 0.3.0 data. These count eligible normal-row visits before filtering, omitted visits and index list rebuilds. Each omitted normal row also omits its paired friction row. The analyzer accepts both formats.

The file is overwritten at the next traced launch. Version 0.3.0 keeps the original header, record array and counters at their original offsets. It appends details for the first 4,096 calls. Each entry contains four unsigned row counts and up to 210 single-precision residuals. For longer solves the detail series covers the first 210 passes. The main record provides the final residual. A set sign bit marks a scheduled contact omission, including negative zero. The report excludes those passes when computing residual medians. Residual is a solver metric and cannot be interpreted as penetration in meters. Diagnostics are off by default.
