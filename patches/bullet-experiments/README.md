# Bullet Experiments

An independent solver patch for Scrap Mechanic 0.7.3.776. It works alongside Physics Performance 0.9.0 and intercepts the concrete Bullet solver after that patch's group dispatch.

## Install

Open the Linux x86-64 Patch Manager AppImage from the [Bullet Experiments release](https://github.com/Freezermod/scrap-mechanic-patch-manager/releases/tag/bullet-experiments-v0.2.0). Click **Enable** or **Update to 0.2.0** under **Bullet Experiments**, then choose a profile and restart the game. The update preserves your current profile. Networking Fix includes the required SM-DLL-Injector 1.8.

## Profiles

| Profile | Solver behavior |
| --- | --- |
| 160 contact passes + callback skipping | Combines the 160-contact schedule with verified legacy callback skipping. Runs up to 210 joint passes. |
| All experiments | Combines verified callback skipping, 160 contact passes, 190 total passes and contact warm starting. |
| Skip redundant joint callbacks | Keeps the stock solver budgets. Once Bullet has established the body mappings, skips repeat lookup and callback work when an entire group uses verified empty legacy callbacks. |
| 160 contact passes (aggressive) | Keeps 210 joint passes. Spreads 50 contact, friction and rolling-friction skips through the middle, with full contact solving in the first and last 20 passes. Loaded joints can transmit less impulse. |
| 190 solver passes | Cuts the stock 210-pass budget to 190. Loaded joints can transmit less impulse. |
| Baseline | Uses stock solver behavior with the module installed. |

The selectable profiles target the verified Simple 4 solver configuration at 25 ms, a requested budget of 210, mode 256 and zero residual threshold. Use Bullet and start in single-player. Test assemblies in a disposable world when trying either reduced-pass profile. Performance and motion depend on the scene.

Build the module with x86-64 MinGW.

```sh
x86_64-w64-mingw32-gcc -std=c11 -O2 -Wall -Wextra -Werror -shared -static -s \
  -Wl,--no-insert-timestamp patches/bullet-experiments/runtime/bullet_experiments.c \
  -o patches/bullet-experiments/runtime/BulletExperiments.dll
```

For a manual trial, copy the module into `Release/DLLModules` in a disposable installation with SM-DLL-Injector 1.8. Set `SM_BULLET_PROFILE` to `combined`, `all`, `callbacks`, `contact160`, `190` or `baseline` before launch. The launch setting takes precedence over the Patch Manager profile. The diagnostic values `200` and `warmstart` select a 200-pass budget or stock-budget warm starting. The module is inactive when no profile or tracing is configured.

Set `SM_BULLET_TRACE=1` to record elapsed solver time, bodies, manifolds, joints, actual passes and aggregate skip counts in `Release/bullet-experiments.bin`. The trial uses per-call settings and the stock solver still honors explicit joint iteration overrides.

Use the same starting save, fixed inputs and camera for comparisons. Restore the starting save between runs. To remove the experiment, close the test game and remove its DLL.
