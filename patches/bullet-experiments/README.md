# Bullet Experiments

An independent solver patch for Scrap Mechanic 0.7.3.776. It works alongside Physics Performance 0.9.0 and intercepts the concrete Bullet solver after that patch's group dispatch.

## Install

With Scrap Mechanic closed, open [Patch Manager 1.8.0](https://github.com/Freezermod/scrap-mechanic-patch-manager/releases/tag/manager-v1.8.0). Click **Enable** or **Update to 0.3.0** under **Bullet Experiments**, select a profile and restart the game. Updating preserves your current selection. Networking Fix includes the required SM-DLL-Injector 1.8. The [published 0.2.0 build](https://github.com/Freezermod/scrap-mechanic-patch-manager/releases/tag/bullet-experiments-v0.2.0) only supports the earlier profiles.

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

The selectable profiles target the verified Simple 4 solver configuration at 25 ms, a requested budget of 210, mode 256 and zero residual threshold. Use Bullet and start in single-player. Test assemblies in a disposable world when trying reduced-pass profiles. Performance and motion depend on the scene.

The 0.3.0 beta keeps all previously published profiles. The local Balanced prototype was withdrawn after a train lifted during testing. Upgrading from that selection switches to Combined.

Performance spreads 40 skips across the middle passes, with all contacts enabled for the first and last 20 scheduled passes. It preserves the existing warm-start setting and timestep. The schedule is fixed across machines. Different contact histories can still produce different trajectories. Multiplayer validation with a real guest is pending. Choose Combined to return to the previous combined behavior or Baseline to omit these experiments while retaining other patches.

Build the module with x86-64 MinGW.

```sh
x86_64-w64-mingw32-gcc -std=c11 -O2 -Wall -Wextra -Werror -shared -static -s \
  -Wl,--no-insert-timestamp patches/bullet-experiments/runtime/bullet_experiments.c \
  -o patches/bullet-experiments/runtime/BulletExperiments.dll
```

For a manual trial, copy the module into `Release/DLLModules` in a disposable installation with SM-DLL-Injector 1.8. Set `SM_BULLET_PROFILE` to `performance`, `combined`, `all`, `callbacks`, `contact160`, `190` or `baseline` before launch. The launch setting takes precedence over the Patch Manager profile. The diagnostic values `200` and `warmstart` select a 200-pass budget or stock-budget warm starting. The module is inactive when no profile or tracing is configured.

Set `SM_BULLET_TRACE=1` to record elapsed solver time, bodies, manifolds, joints, actual passes and aggregate skip counts in `Release/bullet-experiments.bin`. The trial uses per-call settings and the stock solver still honors explicit joint iteration overrides.

Use the same starting save, fixed inputs and camera for comparisons. Restore the starting save between runs. To remove the experiment, close the test game and remove its DLL.

## Reading the trace

After the game exits, run the following command from this directory, substituting the path to your capture and the solver group size.

```sh
python analyze_trace.py /path/to/Release/bullet-experiments.bin --bodies 277
```

The file is overwritten at the next traced launch. Version 0.3.0 keeps the original header, record array and counters at their original offsets. It appends details for the first 4,096 calls. Each entry contains four unsigned row counts and up to 210 single-precision residuals. A set sign bit marks a scheduled contact omission, including negative zero. The report excludes those passes when computing residual medians. Residual is a solver metric and cannot be interpreted as penetration in meters. Diagnostics are off by default.
